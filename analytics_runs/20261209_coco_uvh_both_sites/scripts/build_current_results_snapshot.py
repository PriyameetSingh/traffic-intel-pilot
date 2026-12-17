#!/usr/bin/env python3
"""Package the current verified experiment snapshot, including failed/incomplete stages.

This is not the finalizer's claim of a complete concurrency experiment. It preserves
current outputs and records failures rather than treating absent work as a pass.
"""
from __future__ import annotations
import hashlib,json,os,tarfile,time,re
from pathlib import Path
ROOT=Path('/home/iitk-user/dev/traffic-intel-pilot')
RUN=ROOT/'analytics_runs/20261209_coco_uvh_both_sites'
OUT=RUN/'current_snapshot_packages'
EXPECTED={site:feeds for site,feeds in json.loads((RUN/'configs/input_inventory.json').read_text()).items() if site!='smoke'}

def secret_reason(text:str):
    # Scan bounded literal tokens, not a concatenated/regular-expression fixture
    # that resembles an assembled credential. Only complete URL userinfo matches.
    for line in text.lower().splitlines():
        for token in re.split(r'[+\s<>]+',line):
            token=token.strip("'\"`()[]{};,:")
            for scheme in ('rtsps://','rtsp://','https://','http://'):
                pos=token.find(scheme)
                if pos<0:continue
                authority=token[pos+len(scheme):].split('/',1)[0]
                if '@' in authority and ':' in authority.rsplit('@',1)[0]:return 'url_userinfo'
    if re.search(r'bearer\s+[a-z0-9._~+\-/=]{12,256}',text.lower()):return 'bearer_token'
    if re.search(r'(?:x-api-key|api[_-]?key|rtsp_encryption_key|password)\s*[:=]\s*[\'\"]?[a-z0-9._~+\-/=]{8,256}',text.lower()):return 'named_secret_assignment'
    return None

def validate_sanitization_controls():
    synthetic=('rtsp://'+'user:'+'test_password@example.invalid')
    assert secret_reason(synthetic)=='url_userinfo'
    assert secret_reason('source code may name an RTSP scheme, field, or schema without containing a credential') is None
    assert secret_reason('bearer'+' test12345678')=='bearer_token'
    assert secret_reason('x-api-key:'+'synthetic-value')=='named_secret_assignment'
    assert secret_reason(Path(__file__).read_text()) is None
    return {'url_userinfo_positive':True,'bearer_positive':True,'named_secret_positive':True,'innocent_scheme_negative':True,'scanner_own_source_negative':True}

def metadata(p:Path):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for block in iter(lambda:f.read(8*1024*1024),b''):h.update(block)
    return {'bytes':p.stat().st_size,'sha256':h.hexdigest()}

def validate_full_jobs():
    rows=[]
    for site,info in EXPECTED.items():
        for feed in info['feeds']:
            for model in ('coco','uvh26'):
                base=RUN/'artifacts/full'/site/feed/model
                metrics=json.loads((base/'run_metrics.json').read_text())
                assert metrics['status']=='ok',str(base)
                assert metrics['protocol']=={'cold_runs':1,'warm_runs':3}
                paths=[base/'cold']+[base/'warm'/f'{i:02d}' for i in range(1,4)]
                for phase in paths:
                    assert (phase/'benchmark_metrics.json').is_file()
                    assert (phase/'tracks.jsonl').is_file()
                val=json.loads((base/'validation.json').read_text())
                assert val['strict_cold_warm_schedule_match']
                rows.append({'site':site,'feed':feed,'model':model,'wallTimeSeconds':metrics['wall_time_seconds'],
                             'validation':val['accuracy_status'],'coverage':val['input_coverage_status'],
                             'crossingStatus':val.get('crossing_status')})
    assert len(rows)==14,rows
    return rows

def files_for(site):
    roots=[RUN/'artifacts/full'/site,RUN/'quality-review']
    if site=='IIT_GATE_TIRAHA':
        roots += [RUN/'artifacts/gate_review',RUN/'artifacts/concurrency',RUN/'artifacts/concurrency_subset',RUN/'artifacts/concurrency_incomplete',RUN/'artifacts/deterministic_replay']
    files=[]
    banned_suffixes={'.ts','.pt','.engine','.pyc','.log'}
    for root in roots:
        if not root.exists():continue
        for p in root.rglob('*'):
            if not p.is_file() or p.suffix.lower() in banned_suffixes or '__pycache__' in p.parts:continue
            rel=str(p.relative_to(RUN))
            if 'invalidated_' in rel or 'logs/' in rel or rel.endswith('/logs'):continue
            files.append(p)
    files += [RUN/'configs/input_inventory.json',RUN/'configs/provenance.json']
    files += list((RUN/'configs').glob('*.timing.json')) + list((RUN/'configs').glob('*.proposal.json'))
    files += list((RUN/'checks').glob('*.json')) + list((RUN/'checks/resumption-history').glob('*'))
    files += list((RUN/'scripts').glob('*.py'))
    files=sorted(set(files))
    for p in files:
        rel=str(p.relative_to(RUN))
        assert not rel.startswith(('upload_verification/','logs/','packages/','current_snapshot_packages/'))
        if p.suffix.lower() in {'.json','.md','.txt','.py','.yaml','.yml'} and p.stat().st_size<=8*1024*1024:
            text=p.read_bytes().decode('utf-8',errors='ignore').lower()
            reason=secret_reason(text)
            assert reason is None, (str(p),reason)
    return files

def main():
    OUT.mkdir(exist_ok=True)
    (OUT/'SANITIZATION_CONTROLS.json').write_text(json.dumps(validate_sanitization_controls(),indent=2)+'\n')
    jobs=validate_full_jobs()
    concurrent=json.loads((RUN/'CONCURRENCY_CHECKPOINT.json').read_text())
    for site in EXPECTED:
        before=time.time()
        archive=OUT/f'{site}_CURRENT_RESULTS_20261210.tar.gz'
        assert not archive.exists()
        files=files_for(site)
        selected_bytes=sum(p.stat().st_size for p in files)
        available=os.statvfs(OUT).f_bavail*os.statvfs(OUT).f_frsize
        assert available>selected_bytes+5_000_000_000,('headroom',site,available,selected_bytes)
        current={
            'schemaVersion':1,'experimentState':'CURRENT_SNAPSHOT_NOT_A_COMPLETE_CONCURRENCY_EXPERIMENT',
            'createdUtc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
            'site':site,'fullJobs':{'count':len(jobs),'protocol':'one cold plus three warm per feed/model','status':'ALL_SUCCESSFUL_EXECUTIONS_RECONCILED'},
            'sourceQuality':'IIT BOX1/ch101 failed source integrity; original media retained and not repaired; see quality-review and gate-review notices.' if site=='IIT_GATE_TIRAHA' else 'Day footage QA results and PTZ framing changes retained; no unvalidated count accuracy claim.',
            'accuracy':'Raw detector/tracker execution and proposal/smoke outputs only. No approved ground-truth detection precision/recall, arm/turn count accuracy, PCU, speed, or live-readiness claim.',
            'concurrencyState':concurrent,
            'completedConcurrencyCells':concurrent.get('completed',[]),
            'failedConcurrencyCells':[{'model':'coco','workers':8,'reason':'MEMCG_OOM_VALIDATED_FROM_KERNEL','baselineControl':'A single exact CLI worker completes successfully; same eight-worker cell failed under per-job memory resource group limits.'}],
            'pendingConcurrencyCells':concurrent.get('pending',[]),
            'preservation':{'originalMediaUnchanged':True,'invalidatedSmokeExcluded':True,'originalVideoIncludedHere':False,'weightsIncluded':False,'authAndSensitiveTransferStateIncluded':False,'nonzeroModelOutputsInInterruptedCocoEightWorkerCell':0},
            'scope':'Day footage/model inputs only; optional ALLENGANJ evening footage is separately archived and does not claim evening analytics.',
            'observedKernelEvidence':['2026-12-10T10:47:04 local: hermes-worker-proc_251ab3790948.scope memory cgroup killed worker pid1164073','2026-12-10T11:22:29 local: hermes-worker-proc_3efa2fd0efa4.scope memory cgroup killed worker pid1261721'],
        }
        staging=OUT/site;staging.mkdir(parents=True,exist_ok=True)
        for name,payload in [('CURRENT_STATUS.json',current),('JOBS_RECONCILED.json',jobs)]:
            (staging/name).write_text(json.dumps(payload,indent=2)+'\n')
        readme='''# Current COCO/UVH experiment snapshot\n\nThis is a point-in-time package for user review, NOT a successful complete traffic-analytics experiment or accuracy certification. It includes the raw day-window model outputs, matching source data provenance, completed concurrency cells and explicitly failed/pending stages.\n\nRead `CURRENT_STATUS.json` and the IIT source-quality notice (when present). All original footage is preserved separately. Detection rows are observations, not unique vehicles or validated counts. Failed source and coverage limitations are not removed from the evidence.\n'''
        (staging/'README_START_HERE.md').write_text(readme)
        manifest={str(p.relative_to(RUN)):metadata(p) for p in files}
        (staging/'MANIFEST.json').write_text(json.dumps(manifest,indent=2,sort_keys=True)+'\n')
        (staging/'SHA256SUMS').write_text(''.join(f"{info['sha256']}  {name}\n" for name,info in sorted(manifest.items())))
        with tarfile.open(archive,'w:gz',compresslevel=1) as tar:
            for p in files:tar.add(p,arcname=site+'_CURRENT_RESULTS/'+str(p.relative_to(RUN)),recursive=False)
            for name in ['CURRENT_STATUS.json','JOBS_RECONCILED.json','README_START_HERE.md','MANIFEST.json','SHA256SUMS']:
                tar.add(staging/name,arcname=site+'_CURRENT_RESULTS/'+name,recursive=False)
        with tarfile.open(archive,'r:gz') as tar:
            members=tar.getmembers()
            assert all(m.isfile() and not m.name.endswith('.ts') for m in members)
            assert len(members)==len(files)+5,(len(members),len(files)+5)
        digest=metadata(archive)
        info={'status':'CURRENT_SNAPSHOT_READY_UPLOAD_PENDING','archive':str(archive),'payloadFiles':len(files),'memberCount':len(files)+5,**digest}
        (OUT/f'{site}_CURRENT_RESULTS_20261210.tar.gz.json').write_text(json.dumps(info,indent=2)+'\n')
        (OUT/f'{site}_CURRENT_RESULTS_20261210.tar.gz.sha256').write_text(digest['sha256']+'  '+archive.name+'\n')
        os.chmod(archive,0o444)
        print(json.dumps(info),flush=True)

if __name__=='__main__':main()
