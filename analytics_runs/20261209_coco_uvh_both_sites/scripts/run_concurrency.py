#!/usr/bin/env python3
"""Matched full-pipeline 1/2/4/8-way offline concurrency on one bounded clip.

The full day-feed controller must finish first. Within each cell, N independent CLI
processes replay the same local TS at 8 scheduled FPS, conf=.25, 640, PyTorch,
ByteTrack and the same proposal gate. No live readiness or accuracy is inferred.
"""
from __future__ import annotations
import hashlib
import json
import math
import os
import subprocess
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
import psutil

REPO = Path('/home/iitk-user/dev/traffic-intel-pilot')
RUN = REPO / 'analytics_runs/20261209_coco_uvh_both_sites'
SUBSET = RUN / 'artifacts/concurrency_subset/manifest.json'
OUT = RUN / 'artifacts/concurrency'
CHECKPOINT = RUN / 'CONCURRENCY_CHECKPOINT.json'

def now(): return datetime.now(timezone.utc).isoformat()
def atomic(path, doc):
    tmp = path.with_suffix(path.suffix + '.tmp'); tmp.write_text(json.dumps(doc, indent=2, sort_keys=True)+'\n'); os.replace(tmp,path)

def nearest(values, quantile):
    if not values: return None
    values=sorted(values); return values[max(0,math.ceil(quantile*len(values))-1)]

def gpu_sample():
    row={'gpu_available':False}
    try:
        import pynvml
        pynvml.nvmlInit(); count=pynvml.nvmlDeviceGetCount(); devices=[]
        # Only the first CUDA device is used by these jobs; retain device scope explicitly.
        if count:
            h=pynvml.nvmlDeviceGetHandleByIndex(0)
            mem=pynvml.nvmlDeviceGetMemoryInfo(h)
            util=pynvml.nvmlDeviceGetUtilizationRates(h)
            def optional(fn, *args):
                try: return float(fn(*args))
                except Exception as e: return {'unavailable':type(e).__name__}
            power = optional(pynvml.nvmlDeviceGetPowerUsage, h)
            devices.append({'index':0,'utilization_gpu_percent':util.gpu,'utilization_memory_percent':util.memory,
                            'vram_used_bytes':mem.used,'vram_total_bytes':mem.total,
                            'clock_sm_mhz':optional(pynvml.nvmlDeviceGetClockInfo,h,pynvml.NVML_CLOCK_SM),
                            'clock_memory_mhz':optional(pynvml.nvmlDeviceGetClockInfo,h,pynvml.NVML_CLOCK_MEM),
                            'temperature_c':optional(pynvml.nvmlDeviceGetTemperature,h,pynvml.NVML_TEMPERATURE_GPU),
                            'power_watts':power/1000.0 if isinstance(power,(int,float)) else power})
            row={'gpu_available':True,'devices':devices}
        pynvml.nvmlShutdown()
    except Exception as e: row={'gpu_available':False,'error':type(e).__name__}
    return row

def monitor(stop, path, workers):
    with path.open('w') as f:
        while not stop.wait(1.0):
            vm=psutil.virtual_memory(); procs=[]
            for index,p in workers:
                try:
                    proc=psutil.Process(p.pid); children=proc.children(recursive=True)
                    cpu=sum(x.cpu_percent(None) for x in [proc]+children if x.is_running())
                    rss=sum(x.memory_info().rss for x in [proc]+children if x.is_running())
                    procs.append({'worker':index,'pid':p.pid,'running':p.poll() is None,'cpu_percent':cpu,'rss_bytes':rss})
                except (psutil.NoSuchProcess,psutil.AccessDenied): pass
            f.write(json.dumps({'ts':now(),'system_cpu_percent':psutil.cpu_percent(None),
                                'system_rss_used_bytes':vm.used,'workers':procs,**gpu_sample()},sort_keys=True)+'\n'); f.flush()

def validate_worker(path, manifest):
    metrics=json.loads((path/'run_metrics.json').read_text())
    assert metrics['protocol']=={'cold_runs':1,'warm_runs':3}
    phases=[('cold',path/'cold')]+[(f'warm{i:02d}',path/'warm'/f'{i:02d}') for i in range(1,4)]
    totals={'source':0,'scheduled':0,'processed':0,'dropped':0,'scheduling_drops':0,'processing_drops':0}
    lat={'decode_ms':[],'detect_track_ms':[],'observation_ms':[]}
    schedules=[]
    phase_docs=[]
    for phase,p in phases:
        m=json.loads((p/'benchmark_metrics.json').read_text())
        assert m['frames']['source']==manifest['expected_frames']
        assert m['frames']['processing_drops']==0 and m['errors']['inference']==0 and m['errors']['decode_missing_frames']==0
        for k in totals: totals[k]+=m['frames'][k]
        sch=hashlib.sha256()
        for line in (p/'frame_metrics.jsonl').open():
            row=json.loads(line)
            if row['scheduled']:
                sch.update(json.dumps([row['frame_index'],row['source_seconds'],row['ts']],separators=(',',':')).encode()+b'\n')
                for k in lat: lat[k].append(row[k])
        schedules.append(sch.hexdigest())
        assert (p/'crossing_events.jsonl').is_file() and (p/'arm_flow_5min.csv').is_file() and (p/'turn_flow_15min.csv').is_file() and (p/'incomplete_tracks.jsonl').is_file()
        phase_docs.append(m)
    assert len(set(schedules))==1
    latency={k:{'samples':len(v),'p50_ms':nearest(v,.5),'p95_ms':nearest(v,.95),'p99_ms':nearest(v,.99),'min_ms':min(v) if v else None,'max_ms':max(v) if v else None,'mean_ms':sum(v)/len(v) if v else None} for k,v in lat.items()}
    return {'frame_totals':totals,'schedule_sha256':schedules[0],'strict_cold_warm_schedule_match':True,'latency':latency,'phases':phase_docs}

def main():
    checkpoint=json.loads((RUN/'CHECKPOINT.json').read_text())
    if checkpoint['status']!='ALL_SELECTED_FULL_JOBS_COMPLETE':
        raise SystemExit('Refusing concurrency during full jobs: '+checkpoint['status'])
    manifest=json.loads(SUBSET.read_text()); OUT.mkdir(parents=True,exist_ok=True)
    state={'status':'RUNNING','started_utc':now(),'completed':[],'pending':[(m,c) for m in ('coco','uvh26') for c in (1,2,4,8)],'failed':None,'subset':manifest}
    atomic(CHECKPOINT,state)
    try:
        for model in ('coco','uvh26'):
            for concurrency in (1,2,4,8):
                cell=OUT/model/f'c{concurrency}'
                if (cell/'validation.json').exists():
                    state['completed'].append([model,concurrency]); continue
                if cell.exists(): raise RuntimeError('incomplete cell not rerun: '+str(cell))
                cell.mkdir(parents=True)
                state.update({'in_progress':[model,concurrency],'pending':[[m,c] for m in ('coco','uvh26') for c in (1,2,4,8) if [m,c] not in state['completed']+[ [model,concurrency] ]]})
                atomic(CHECKPOINT,state)
                workers=[]; logs=[]; wall=time.perf_counter()
                for index in range(concurrency):
                    out=cell/f'worker{index:02d}'
                    cmd=[str(REPO/'.venv/bin/python'),'-m','experiments.video_benchmark.cli','--video',manifest['clip'],
                         '--camera',manifest['camera'],'--model-key',model,'--timing-config',manifest['timing_config'],
                         '--crossing-config',manifest['crossing_config'],'--output-dir',str(out),'--fps','8','--conf','0.25',
                         '--imgsz','640','--device','0','--backend','pytorch','--warm-repetitions','3']
                    log=(cell/f'worker{index:02d}.log').open('w'); logs.append(log)
                    workers.append((index,subprocess.Popen(cmd,cwd=REPO,stdout=log,stderr=subprocess.STDOUT)))
                stop=threading.Event(); monitor_thread=threading.Thread(target=monitor,args=(stop,cell/'system_resource_telemetry.jsonl',workers),daemon=True); monitor_thread.start()
                rcs=[]
                for index,p in workers: rcs.append((index,p.wait()))
                wall_seconds=time.perf_counter()-wall; stop.set(); monitor_thread.join()
                for log in logs: log.close()
                if any(rc for _,rc in rcs): raise RuntimeError(f'{model}/c{concurrency} worker failures: {rcs}')
                worker_docs=[validate_worker(cell/f'worker{i:02d}',manifest) for i in range(concurrency)]
                assert len({d['schedule_sha256'] for d in worker_docs})==1
                totals={k:sum(d['frame_totals'][k] for d in worker_docs) for k in worker_docs[0]['frame_totals']}
                latency = {}
                # Exact aggregate percentiles from raw rows rather than averaging percentiles.
                raw={k:[] for k in ('decode_ms','detect_track_ms','observation_ms')}
                for i in range(concurrency):
                    for p in [cell/f'worker{i:02d}'/'cold']+[cell/f'worker{i:02d}'/'warm'/f'{j:02d}' for j in range(1,4)]:
                        for line in (p/'frame_metrics.jsonl').open():
                            row=json.loads(line)
                            if row['scheduled']:
                                for k in raw: raw[k].append(row[k])
                for k,values in raw.items():
                    latency[k]={'samples':len(values),'p50_ms':nearest(values,.5),'p95_ms':nearest(values,.95),'p99_ms':nearest(values,.99),'min_ms':min(values),'max_ms':max(values),'mean_ms':sum(values)/len(values)}
                doc={'status':'COMPLETE_RECONCILED','model':model,'concurrency':concurrency,'completed_utc':now(),
                     'protocol':'each of N workers: 1 cold +3 warm full decode-detect-track-proposal_gate-events-storage replays',
                     'bounded_input_frames_per_replay':manifest['expected_frames'],'replay_count':4*concurrency,
                     'frame_totals':totals,'strict_same_schedule_all_workers':True,
                     'aggregate_wall_seconds_all_workers':wall_seconds,
                     'aggregate_scheduled_frames_per_wall_second':totals['scheduled']/wall_seconds,
                     'aggregate_media_seconds_per_wall_second':manifest['expected_frames']/25.0*4*concurrency/wall_seconds,
                     'latency':latency,'workers':worker_docs,'telemetry':'system_resource_telemetry.jsonl plus per-worker resource_telemetry.jsonl',
                     'scope_warnings':['offline fast replay not a live simulation or live-readiness evidence','GPU power is device-only never whole-system energy','proposal gate outputs are not accuracy']
                     }
                atomic(cell/'validation.json',doc)
                state['completed'].append([model,concurrency]); state['in_progress']=None; state['updated_utc']=now(); atomic(CHECKPOINT,state)
        state.update({'status':'ALL_CELLS_COMPLETE','completed_utc':now(),'pending':[]}); atomic(CHECKPOINT,state)
    except Exception as e:
        state.update({'status':'STOPPED_WITH_EXACT_PENDING_WORK','failed':{'type':type(e).__name__,'message':str(e)},'updated_utc':now()}); atomic(CHECKPOINT,state); raise

if __name__=='__main__': main()
