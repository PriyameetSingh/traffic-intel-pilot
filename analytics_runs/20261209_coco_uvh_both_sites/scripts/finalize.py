#!/usr/bin/env python3
"""Reconcile, deterministically replay gates, report, and freeze both site archives."""
from __future__ import annotations
import csv
import gzip
import hashlib
import json
import os
import subprocess
import tarfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

REPO=Path('/home/iitk-user/dev/traffic-intel-pilot')
RUN=REPO/'analytics_runs/20261209_coco_uvh_both_sites'
GATE=RUN/'configs/IIT_GATE_TIRAHA__BOX2.sub102.proposal.json'
ART=('crossing_events.jsonl','arm_flow_5min.csv','turn_flow_15min.csv','incomplete_tracks.jsonl')

def now(): return datetime.now(timezone.utc).isoformat()
def sha(p):
 h=hashlib.sha256()
 with p.open('rb') as f:
  for b in iter(lambda:f.read(8*1024*1024),b''): h.update(b)
 return h.hexdigest()
def atomic(p,d):
 tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(json.dumps(d,indent=2,sort_keys=True)+'\n');os.replace(tmp,p)
def lines(p):
 if p.stat().st_size==0:return []
 return [json.loads(x) for x in p.read_text().splitlines()]
def csvrows(p):
 with p.open(newline='') as f:return list(csv.DictReader(f))

def coverage(site,feed,validation):
 inv=json.loads((RUN/'configs/input_inventory.json').read_text())
 if site=='IIT_GATE_TIRAHA':
  durations={'BOX1__ch101':9908.392,'BOX2__ch102':10798.977,'PTZ__ch101':8518.050}
  wall=10805.234
 else:
  durations={f['feed_key']:f['usable_duration_seconds_from_decoded_closed_segments'] for f in json.loads((REPO/'e0_capture/ALLENGANJ_20261209_SYNCED_CAPTURE/ANALYSIS_READY.json').read_text())['inputs']['feeds']}
  wall=10805.240
 use=durations[feed]; pct=100*use/wall
 return {'wall_window_seconds':wall,'usable_presentation_seconds':use,'percent_of_capture_wall_window':pct,
         'e0_99_percent_gate':'PASS' if pct>=99 else 'FAIL_OR_INCOMPLETE',
         'note':'Presentation ranges include their documented internal decode gaps; this ratio is not proof of gap-free wall coverage.',
         'ffmpeg_audit_expected_frames':inv[site]['feeds'][feed]['expected_frames'],
         'opencv_source_frames':validation['source_frames_decoded_by_opencv_per_phase'],
         'decode_deficit':validation['decode_deficit_ffmpeg_expected_minus_opencv'],
         'decode_reconciliation':'PASS' if validation['input_coverage_status']=='COMPLETE' else 'FAIL_OR_INCOMPLETE_RETAINED'}

def reconcile_phase(p):
 events=lines(p/'crossing_events.jsonl'); arms=csvrows(p/'arm_flow_5min.csv'); turns=csvrows(p/'turn_flow_15min.csv')
 ae=sum(int(r['event_count']) for r in arms);te=sum(int(r['turn_count']) for r in turns)
 assert ae==len(events),(ae,len(events),p)
 assert te==sum(r['turn_status']=='completed' for r in events),(te,p)
 incomplete=lines(p/'incomplete_tracks.jsonl')
 by_arm=Counter((r['bin_start'],r['arm_id'],r['movement'],r['vehicle_class'],r['rollup']) for r in arms for _ in range(int(r['event_count'])))
 by_turn=Counter((r['bin_start'],r['entry_arm'],r['exit_arm'],r['vehicle_class'],r['rollup']) for r in turns for _ in range(int(r['turn_count'])))
 reason=Counter(r.get('reason') or r.get('exclusion_reason') or 'present_unclassified' for r in incomplete)
 return {'confirmed_arm_events':len(events),'completed_turns':te,'incomplete_track_rows':len(incomplete),
         'incomplete_reason_counts':dict(sorted(reason.items())),
         'arm_5min_rows':arms,'turn_15min_rows':turns,
         'product_status':'SMOKE_PROPOSAL_ONLY_NOT_COUNT_ACCURACY'}

def main():
 full=json.loads((RUN/'CHECKPOINT.json').read_text());conc=json.loads((RUN/'CONCURRENCY_CHECKPOINT.json').read_text())
 if full['status']!='ALL_SELECTED_FULL_JOBS_COMPLETE' or conc['status']!='ALL_CELLS_COMPLETE':
  raise SystemExit('finalization blocked: full/convergence prerequisites incomplete')
 inv=json.loads((RUN/'configs/input_inventory.json').read_text())
 global_reports={}; gate_products={}; deterministic={}
 # Cross-model exact input schedule reconciliation.
 for site in inv:
  if site=='smoke':continue
  for feed in inv[site]['feeds']:
   docs={}; products={}
   for model in ('coco','uvh26'):
    out=RUN/'artifacts/full'/site/feed/model
    val=json.loads((out/'validation.json').read_text());docs[model]=val
    assert val['strict_cold_warm_schedule_match']
    assert len({v for v in val['source_frames_decoded_by_opencv_per_phase'].values()})==1
    if (site,feed)==('IIT_GATE_TIRAHA','BOX2__ch102'):
     products[model]={}
     src=out/'cold'
     replay=RUN/'artifacts/deterministic_replay'/site/feed/model
     if replay.exists():
      for name in ART:
       if (src/name).read_bytes()!=(replay/name).read_bytes():raise AssertionError('preexisting replay mismatch '+str(src/name))
     else:
      cmd=[str(REPO/'.venv/bin/python'),'-m','experiments.crossing_flow.cli','--tracks',str(src/'tracks.jsonl'),'--config',str(GATE),'--output-dir',str(replay)]
      subprocess.run(cmd,cwd=REPO,check=True,stdout=subprocess.DEVNULL)
     for name in ART:
      if (src/name).read_bytes()!=(replay/name).read_bytes():raise AssertionError('nondeterministic '+str(src/name))
     for name,p in [('cold',out/'cold')]+[(f'warm{i:02d}',out/'warm'/f'{i:02d}') for i in range(1,4)]:
      products[model][name]=reconcile_phase(p)
     deterministic[site+'/'+feed+'/'+model]={'cold_replay_dir':str(replay),'byte_identical_artifacts':list(ART),'passed':True}
   vals=list(docs.values())
   assert len({v['schedule_sha256_by_phase']['cold'] for v in vals})==1,'COCO/UVH frame schedule differs'
   assert len({v['source_frames_decoded_by_opencv_per_phase']['cold'] for v in vals})==1
   for model,val in docs.items():
    global_reports[f'{site}/{feed}/{model}']={'execution':val,'coverage':coverage(site,feed,val)}
   if products:gate_products[f'{site}/{feed}']=products
 concurrency_gate_reconciliation={}
 (RUN/'checks').mkdir(exist_ok=True)
 for model in ('coco','uvh26'):
  for concurrency in (1,2,4,8):
   cell=RUN/'artifacts/concurrency'/model/f'c{concurrency}'
   for worker in range(concurrency):
    out=cell/f'worker{worker:02d}'; phases={}
    for name,p in [('cold',out/'cold')]+[(f'warm{i:02d}',out/'warm'/f'{i:02d}') for i in range(1,4)]:
     measured=reconcile_phase(p)
     phases[name]={k:measured[k] for k in ('confirmed_arm_events','completed_turns','incomplete_track_rows','incomplete_reason_counts','product_status')}
     key=f'{model}/c{concurrency}/worker{worker:02d}/{name}'
     concurrency_gate_reconciliation[key]=phases[name]
    replay=RUN/'artifacts/deterministic_replay/concurrency'/model/f'c{concurrency}'/f'worker{worker:02d}'
    if replay.exists():
     for name in ART:
      if (out/'cold'/name).read_bytes()!=(replay/name).read_bytes():raise AssertionError('preexisting concurrency replay mismatch '+str(out/'cold'/name))
    else:
     subprocess.run([str(REPO/'.venv/bin/python'),'-m','experiments.crossing_flow.cli','--tracks',str(out/'cold/tracks.jsonl'),'--config',str(GATE),'--output-dir',str(replay)],cwd=REPO,check=True,stdout=subprocess.DEVNULL)
    for name in ART:
     if (out/'cold'/name).read_bytes()!=(replay/name).read_bytes():raise AssertionError('nondeterministic concurrency '+str(out/'cold'/name))
    deterministic[f'concurrency/{model}/c{concurrency}/worker{worker:02d}']={'cold_replay_dir':str(replay),'byte_identical_artifacts':list(ART),'passed':True}
 atomic(RUN/'checks/concurrency_gate_reconciliation.json',concurrency_gate_reconciliation)
 stage_gates={
  'E0_capture_and_coverage':{'status':'FAIL_OR_INCOMPLETE','reason':'one or more feeds below 99% wall-window coverage or with OpenCV/FFmpeg decode deficits; no affected feed dropped'},
  'E1_detection_precision_recall':{'status':'INSUFFICIENT_EVIDENCE','precision':None,'recall':None,'reason':'no exact-compatible approved frozen human labels; detector agreement is not P/R'},
  'E1_raw_decode_detect_track':{'status':'PASS_EXECUTION_ONLY','reason':'all declared jobs have one cold+3 warm; scheduled frames processed without inference loss; coverage deficits remain separately failed'},
  'E2_arm_counts_accuracy':{'status':'INSUFFICIENT_EVIDENCE','reason':'IIT BOX2 proposal/partial-review gates only, no reviewed count ground truth; no other compatible reviewed views'},
  'E3_turning_counts_accuracy':{'status':'INSUFFICIENT_EVIDENCE','reason':'same gate/ground-truth constraints; no +/-10% claim'},
  'crossing_mechanics_deterministic_replay':{'status':'PASS','replays':deterministic},
  'full_pipeline_cold_warm_1_2_4_8':{'status':'PASS_MEASUREMENT_NOT_LIVE_READINESS','checkpoint':str(RUN/'CONCURRENCY_CHECKPOINT.json')},
  'PCU':{'status':'INSUFFICIENT_EVIDENCE','reason':'no explicit approved factor table'},
  'speed_person_cycle_rickshaw_congestion_safety':{'status':'NOT_MEASURED_OR_UNSUPPORTED','reason':'no calibrated speed/ground truth; UVH Others never person or cycle-rickshaw'},
  'detector_rollup_semantics':{'status':'PASS_SCHEMA_ONLY','reason':'detailed model class IDs/labels retained; COCO auto not invented; UVH Others unmapped; MUV/Van unmapped'},
  'whole_system_energy':{'status':'NOT_MEASURED','reason':'only best-effort GPU device power, not system energy'},
  'live_readiness':{'status':'NOT_MEASURED','reason':'offline fast replay is not live pacing or queueing'},
 }
 summary={'created_utc':now(),'experiment':'offline matched COCO YOLO11n + ByteTrack versus UVH-26 official YOLO11-S + ByteTrack',
          'settings':{'fps':8,'conf':0.25,'imgsz':640,'backend':'pytorch','fp16':False,'tracker':'bytetrack.yaml','protocol':'1 cold +3 warm'},
          'models':{'coco':{'path':'models/coco/yolo11n.pt','sha256':sha(REPO/'models/coco/yolo11n.pt')},'uvh26':{'path':'models/uvh26/UVH-26-MV-YOLOv11-S.pt','sha256':sha(REPO/'models/uvh26/UVH-26-MV-YOLOv11-S.pt')},'mapping_sha256':sha(REPO/'experiments/indian_vehicle_zero_shot/model_mappings.json')},
          'code_git_commit':'7e2adf10ad4aaf78d6287d59eeeab298499d50e0','input_inventory_sha256':sha(RUN/'configs/input_inventory.json'),
          'test_results':{'indian_vehicle_zero_shot':'48 passed','crossing_flow':'27 passed','video_benchmark':'17 passed','total':'92 passed'},
          'schedule_and_model_feed_reconciliation':'14 jobs /7 feeds /2 models; exact per-model cold+warm schedules matched',
          'stage_gates':stage_gates,'feeds':global_reports,'proposal_gate_products':gate_products,
          'honesty':'Raw detector/tracker results and proposal analytic outputs are complete; validated detector accuracy and traffic-flow accuracy are not established.'}
 atomic(RUN/'COMBINED_REPORT.json',summary)
 lines_md=['# Offline COCO/UVH matched experiment — combined status','',f"Created: {summary['created_utc']}",'',
 'Raw 1-cold +3-warm detector/tracker/protocol execution is reconciled for seven day feeds and both models. This is not validated detection or traffic-count accuracy.','',
 '| Stage | Status | Evidence/limit |','|---|---|---|']
 for k,v in stage_gates.items():lines_md.append(f"| {k} | {v['status']} | {v.get('reason','see JSON detail')} |")
 lines_md += ['','## Proposal gate output','', 'IIT BOX2 only. `main_road` is visually aligned with overlong endpoints; `nh34_318` is partial/unclear. All arm/turn tables below and in raw artifacts are **SMOKE/PROPOSAL**, never operational flows or accuracy passes. Deterministic cold replay is byte-identical for all four data artifacts for both models.','']
 for feed,models in gate_products.items():
  for model,phases in models.items():
   for phase,p in phases.items():lines_md.append(f"- {feed} {model} {phase}: arm events={p['confirmed_arm_events']}, completed turns={p['completed_turns']}, incomplete track rows={p['incomplete_track_rows']}")
 (RUN/'COMBINED_REPORT.md').write_text('\n'.join(lines_md)+'\n')
 (RUN/'checks').mkdir(exist_ok=True)
 for site in ('IIT_GATE_TIRAHA','ALLENGANJ'):
  roots=[RUN/'artifacts/full'/site]
  if site=='IIT_GATE_TIRAHA':roots += [RUN/'artifacts/gate_review',RUN/'artifacts/deterministic_replay',RUN/'artifacts/concurrency',RUN/'artifacts/concurrency_subset']
  files=[]
  for root in roots:
   for p in root.rglob('*'):
    if p.is_file() and p.suffix.lower() not in ('.ts','.pt','.engine','.pyc') and '__pycache__' not in p.parts:files.append(p)
  files += [RUN/'configs/input_inventory.json',RUN/'configs/provenance.json',RUN/'COMBINED_REPORT.json',RUN/'COMBINED_REPORT.md',RUN/'checkpoints/smoke_validation_v2.json',RUN/'checkpoints/custom_validation_smoke.json']
  files += list((RUN/'checks').glob('*.json'))
  files += list((RUN/'scripts').glob('*.py'))
  # Only selected proposals/timing files, no secret-bearing transfer state or raw process logs.
  files += list((RUN/'configs').glob('*.timing.json')) + list((RUN/'configs').glob('*.proposal.json'))
  files=sorted(set(files));payload={str(p.relative_to(RUN)):{'bytes':p.stat().st_size,'sha256':sha(p)} for p in files}
  meta=RUN/'packages'/site;meta.mkdir(parents=True,exist_ok=True)
  archive=RUN/'packages'/f'{site}_COCO_UVH_ANALYSIS_20261209.tar.gz';digestfile=archive.with_suffix(archive.suffix+'.sha256')
  manifest={'schema_version':'1.0','site':site,'created_utc':now(),'archive_name':archive.name,'payload_files':payload,
            'excluded':['all original and derived .ts media','weights/engines','invalidated runs','authentication/cookies/digests/share URLs','raw process logs','transfer/download verification copies','changing checkpoints'],
            'coverage_status':'failed/incomplete feeds retained and explicitly reported','accuracy_status':'raw and proposal outputs; no approved detection/count accuracy',
            'manifest_self_sha256':'excluded by definition; archive digest is external and in sibling .sha256'}
  mp=meta/'MANIFEST.json';atomic(mp,manifest)
  checksums=meta/'SHA256SUMS';checksums.write_text(''.join(f"{v['sha256']}  {k}\n" for k,v in sorted(payload.items())))
  sp=meta/'SITE_REPORT.json';atomic(sp,{'site':site,'combined_report':'COMBINED_REPORT.json','source_capture_count_validation':('validation.json quality/privacy passed; ANALYSIS_READY.json reviewed' if site=='ALLENGANJ' else 'recomputed archive privacy/content; source REPORT/decode/manifest'),'gate_status':'proposal smoke only' if site=='IIT_GATE_TIRAHA' else 'no compatible reviewed gates; crossing not run'})
  with tarfile.open(archive,'w:gz',compresslevel=1) as t:
   for p in files:t.add(p,arcname=site+'_ANALYSIS/'+str(p.relative_to(RUN)),recursive=False)
   t.add(mp,arcname=site+'_ANALYSIS/MANIFEST.json',recursive=False);t.add(checksums,arcname=site+'_ANALYSIS/SHA256SUMS',recursive=False);t.add(sp,arcname=site+'_ANALYSIS/SITE_REPORT.json',recursive=False)
  ah=sha(archive);digestfile.write_text(f'{ah}  {archive.name}\n');os.chmod(archive,0o444)
  with tarfile.open(archive,'r:gz') as t:
   members=t.getmembers();assert all(not m.name.endswith('.ts') for m in members);assert len(members)==len(files)+3
  atomic(archive.with_suffix(archive.suffix+'.json'),{'status':'IMMUTABLE_PACKAGE_READY_UPLOAD_PENDING','archive':str(archive),'bytes':archive.stat().st_size,'sha256':ah,'members':len(files)+3,'payload_files':len(files),'no_original_videos':True,'remote_verified':False})
  print(json.dumps({'site':site,'archive':str(archive),'bytes':archive.stat().st_size,'sha256':ah,'members':len(files)+3}))
 atomic(RUN/'FINALIZATION_CHECKPOINT.json',{'status':'BOTH_PACKAGES_READY_UPLOAD_PENDING','combined_report':str(RUN/'COMBINED_REPORT.json'),'created_utc':now(),'pending':['anonymous upload each archive to exact junction subfolder','exact remote Length','full redownload SHA256','external transfer reports']})
if __name__=='__main__':main()
