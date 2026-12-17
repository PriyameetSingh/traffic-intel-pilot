#!/usr/bin/env python3
"""Serialized, checkpointed full matched offline COCO/UVH day-feed controller.

Only completed 1-cold+3-warm jobs get COMPLETE markers. Existing unmarked outputs
are treated as incomplete and never rerun automatically or packaged as full.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import math
import os
import subprocess
import sys
import time
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

REPO = Path('/home/iitk-user/dev/traffic-intel-pilot')
RUN = REPO / 'analytics_runs/20261209_coco_uvh_both_sites'
INVENTORY = RUN / 'configs/input_inventory.json'
CHECKPOINT = RUN / 'CHECKPOINT.json'
GATE_BY_FEED = {
    ('IIT_GATE_TIRAHA', 'BOX2__ch102'): RUN / 'configs/IIT_GATE_TIRAHA__BOX2.sub102.proposal.json'
}


def now():
    return datetime.now(timezone.utc).isoformat()


def atomic_json(path, doc):
    tmp = path.with_suffix(path.suffix + '.tmp')
    tmp.write_text(json.dumps(doc, indent=2, sort_keys=True) + '\n')
    os.replace(tmp, path)


def schedule_and_counts(path, expected_source):
    counts = {'source': 0, 'scheduled': 0, 'processed': 0, 'errors': 0}
    schedule = hashlib.sha256()
    first_source_seconds = {}
    for line in (path / 'frame_metrics.jsonl').open():
        row = json.loads(line)
        counts['source'] += 1
        counts['scheduled'] += bool(row['scheduled'])
        counts['processed'] += row.get('detect_track_ms') is not None and not row.get('error')
        counts['errors'] += bool(row.get('error'))
        first_source_seconds.setdefault(row['video'], row['source_seconds'])
        if row['scheduled']:
            schedule.update(json.dumps([row['video'], row['frame_index'], row['source_seconds'], row['ts'], row['timestamp_source']], sort_keys=True, separators=(',', ':')).encode() + b'\n')
    # FFmpeg full-decode counts are immutable expectations; OpenCV can expose
    # fewer frames on damaged segments. Return actual counts and preserve the
    # signed difference as coverage evidence rather than dropping it or passing E0.
    return counts, schedule.hexdigest(), first_source_seconds


def tracks_summary_and_preview(job_dir, output_dir):
    votes = defaultdict(lambda: defaultdict(float))
    supports = defaultdict(float)
    positions = {}
    ids_seen = set()
    first_row = None
    for line in (job_dir / 'tracks.jsonl').open():
        row = json.loads(line)
        assert isinstance(row['tid'], int) and isinstance(row['model_class_id'], int)
        assert isinstance(row['conf'], (int, float)) and math.isfinite(row['conf'])
        assert len(row['bbox']) == 4 and len(row['px']) == 2
        assert all(isinstance(x, (int, float)) and math.isfinite(x) for x in row['bbox'] + row['px'])
        if first_row is None:
            first_row = row
        key = row['tid']
        ids_seen.add(key)
        weight = float(row['conf']) if row['conf'] >= 0.25 else 0.0
        votes[key][row['cls']] += weight
        supports[key] += weight
        positions.setdefault(key, []).append(row['px'])
    summaries = []
    for tid in sorted(ids_seen):
        ranked = sorted(votes[tid].items(), key=lambda x: (-x[1], x[0]))
        total = supports[tid]
        winner, weight = ranked[0]
        pts = positions[tid]
        displacement = math.hypot(pts[-1][0] - pts[0][0], pts[-1][1] - pts[0][1])
        if displacement <= 5.0:
            motion = 'stationary_candidate_pixel_displacement_le_5'
        else:
            motion = 'nonzero_displacement_not_a_validated_speed_or_moving_classification'
        summaries.append({'tid': tid, 'voted_class': winner if total >= 0.5 and weight / total >= 0.5 else 'unknown',
                          'winner_weight': weight, 'total_weight': total,
                          'winner_fraction': weight / total if total else None,
                          'observation_count': len(pts), 'first_last_displacement_px': displacement,
                          'motion_evidence': motion})
    atomic_json(job_dir / 'track_life_summary.json', {
        'schema_version': '1.0', 'track_count': len(summaries),
        'class_vote': 'confidence-weighted; min total 0.5 and winner fraction 0.5; detailed model labels preserved',
        'motion_warning': 'Pixel displacement and track life are diagnostics only. Tracker IDs fragment; no speed validated, parked removal, safety or congestion assertion. Source gaps and occlusions can mimic motion/stationarity.',
        'tracks': summaries,
    })
    if first_row:
        import cv2
        target = None
        with (job_dir / 'frame_metrics.jsonl').open() as f:
            for line in f:
                row = json.loads(line)
                if row['ts'] == first_row['ts']:
                    target = row
                    break
        if target:
            cap = cv2.VideoCapture(target['video'])
            cap.set(cv2.CAP_PROP_POS_FRAMES, target['frame_index'])
            ok, frame = cap.read()
            cap.release()
            assert ok, 'preview decode failed'
            boxes = []
            with (job_dir / 'tracks.jsonl').open() as f:
                for line in f:
                    row = json.loads(line)
                    if row['ts'] == first_row['ts']:
                        boxes.append(row)
            for row in boxes[:40]:
                x1, y1, x2, y2 = [int(round(v)) for v in row['bbox']]
                cv2.rectangle(frame, (x1, y1), (x2, y2), (30, 220, 30), 2)
                label = f"{row['cls']} id={row['model_class_id']} tid={row['tid']} {row['conf']:.3f}"
                cv2.putText(frame, label, (max(0, x1), max(24, y1 - 6)), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (30, 220, 30), 2, cv2.LINE_AA)
            cv2.putText(frame, f"raw detection+ByteTrack | offline full feed | UNVALIDATED | {target['ts']}", (12, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.65, (0, 200, 255), 2, cv2.LINE_AA)
            preview_dir = output_dir / 'previews'
            preview_dir.mkdir(exist_ok=True)
            assert cv2.imwrite(str(preview_dir / 'cold_first_detection_labelled.jpg'), frame)
            atomic_json(preview_dir / 'preview.json', {'source_video': target['video'], 'source_frame_index': target['frame_index'], 'ts': target['ts'], 'boxes_drawn': min(40, len(boxes)), 'accuracy_status': 'raw detections; not ground truth'})


def validate_complete(out, model, feed_info, gate):
    protocol = json.loads((out / 'run_metrics.json').read_text())
    assert protocol['status'] == 'ok'
    assert protocol['protocol'] == {'cold_runs': 1, 'warm_runs': 3}
    phases = [('cold', out / 'cold')] + [('warm/%02d' % i, out / 'warm' / ('%02d' % i)) for i in range(1, 4)]
    docs, digests, first_pts = {}, {}, {}
    for name, p in phases:
        m = json.loads((p / 'benchmark_metrics.json').read_text())
        counts, digest, first = schedule_and_counts(p, feed_info['expected_frames'])
        assert counts['source'] == m['frames']['source']
        assert counts['scheduled'] == m['frames']['scheduled']
        assert counts['processed'] == m['frames']['processed']
        assert m['errors']['decode_missing_frames'] == feed_info['expected_frames'] - counts['source'], (
            'decode deficit must equal immutable audit expectation minus OpenCV source frames',
            feed_info['expected_frames'], counts['source'], m['errors'],
        )
        assert m['errors']['inference'] == 0
        assert m['frames']['processing_drops'] == 0
        docs[name], digests[name], first_pts[name] = m, digest, first
        if gate:
            for artifact in ('crossing_events.jsonl', 'arm_flow_5min.csv', 'turn_flow_15min.csv', 'incomplete_tracks.jsonl', 'analysis_metrics.json'):
                assert (p / artifact).is_file(), (p, artifact)
    assert len(set(digests.values())) == 1, 'cold/warm schedule differs'
    manifest = json.loads((out / 'run_manifest.json').read_text())
    run = manifest['run']
    assert run['model_key'] == model and run['backend'] == 'pytorch' and run['tracker'] == 'bytetrack.yaml'
    assert run['conf'] == 0.25 and run['imgsz'] == 640 and run['target_fps'] == 8.0 and run['fp16'] is False
    assert run['class_filter'] is None and len(run['videos']) == feed_info['segment_count']
    for video in run['videos']:
        assert Path(video).suffix == '.ts'
    tracks_summary_and_preview(out / 'cold', out)
    doc = {'status': 'COMPLETE_RECONCILED', 'completed_utc': now(),
           'model': model, 'camera': feed_info['camera'], 'source_frames_expected_from_full_ffmpeg_audit': feed_info['expected_frames'],
           'source_frames_decoded_by_opencv_per_phase': {n: m['frames']['source'] for n, m in docs.items()},
           'decode_deficit_ffmpeg_expected_minus_opencv': feed_info['expected_frames'] - docs['cold']['frames']['source'],
           'input_coverage_status': 'COMPLETE' if docs['cold']['frames']['source'] == feed_info['expected_frames'] else 'FAILED_OR_INCOMPLETE_RETAINED_NOT_DROPPED',
           'phases': {n: {'frames': m['frames'], 'wall_time_seconds': m['wall_time_seconds'],
                          'full_pipeline_wall_time_seconds': m['full_pipeline_wall_time_seconds'],
                          'latency_ms': m['latency_ms']} for n, m in docs.items()},
           'schedule_sha256_by_phase': digests, 'strict_cold_warm_schedule_match': True,
           'opencv_first_pos_msec_by_phase': first_pts,
           'crossing_status': 'PROPOSAL_SMOKE_ONLY_NOT_COUNT_ACCURACY' if gate else 'NOT_RUN_NO_COMPATIBLE_REVIEWED_GATE_CONFIG',
           'accuracy_status': 'null_no_exact_compatible_approved_frozen_detection_labels',
           'resource_scope': 'raw process/CPU/RSS and best-effort GPU only; GPU power never whole-system energy; offline FPS not live-readiness'}
    atomic_json(out / 'validation.json', doc)
    return doc


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--sites', nargs='+', default=['IIT_GATE_TIRAHA', 'ALLENGANJ'])
    parser.add_argument('--models', nargs='+', default=['coco', 'uvh26'])
    args = parser.parse_args()
    inv = json.loads(INVENTORY.read_text())
    tasks = [{'site': site, 'feed': fk, 'model': model}
             for site in args.sites for model in args.models
             for fk in inv[site]['feeds']]
    base = {'status': 'RUNNING', 'updated_utc': now(), 'tasks_total': len(tasks),
            'completed': [t for t in tasks if (RUN / 'artifacts/full' / t['site'] / t['feed'] / t['model'] / 'COMPLETE.json').is_file()], 'in_progress': None, 'pending': [], 'failed': None,
            'constraint': 'one heavy full job at a time; no source mutation/network/live camera/DB',
            'accuracy_and_gate_status': 'raw detector benchmark; no approved detection accuracy; gates only proposal smoke where configured'}
    atomic_json(CHECKPOINT, base)
    try:
        for task in tasks:
            site, fk, model = task['site'], task['feed'], task['model']
            feed = inv[site]['feeds'][fk]
            out = RUN / 'artifacts/full' / site / fk / model
            marker = out / 'COMPLETE.json'
            if marker.exists():
                continue
            if out.exists():
                # Adopt only an already complete four-phase raw protocol. Never
                # rerun inference or convert a partial phase set into a full job.
                gate = GATE_BY_FEED.get((site, fk))
                if (out / 'run_metrics.json').is_file() and (out / 'warm/03/benchmark_metrics.json').is_file():
                    validation = validate_complete(out, model, feed, gate)
                    atomic_json(marker, validation)
                    base['completed'].append(task)
                    base.update({'updated_utc': now(), 'in_progress': None,
                                 'pending': tasks[tasks.index(task) + 1:]})
                    atomic_json(CHECKPOINT, base)
                    continue
                raise RuntimeError('incomplete existing output is not rerun or counted: ' + str(out))
            base.update({'updated_utc': now(), 'in_progress': task,
                         'pending': [t for t in tasks[tasks.index(task) + 1:]]})
            atomic_json(CHECKPOINT, base)
            (RUN / 'logs/full').mkdir(parents=True, exist_ok=True)
            log = RUN / 'logs/full' / f'{site}__{fk}__{model}.log'
            gate = GATE_BY_FEED.get((site, fk))
            cmd = [str(REPO / '.venv/bin/python'), '-m', 'experiments.video_benchmark.cli']
            videos = [s['path'] for s in feed['segments']]
            for v in videos:
                cmd += ['--video', v]
            cmd += ['--camera', feed['camera'], '--model-key', model,
                    '--timing-config', feed['timing_config'], '--output-dir', str(out),
                    '--fps', '8', '--conf', '0.25', '--imgsz', '640', '--device', '0',
                    '--backend', 'pytorch', '--warm-repetitions', '3']
            if gate:
                cmd += ['--crossing-config', str(gate)]
            with log.open('w') as logf:
                logf.write(json.dumps({'started_utc': now(), 'site': site, 'feed': fk,
                                       'model': model, 'video_count': len(videos),
                                       'settings': {'fps': 8, 'conf': 0.25, 'imgsz': 640,
                                                    'backend': 'pytorch', 'tracker': 'bytetrack.yaml',
                                                    'half': False, 'warm_repetitions': 3}}) + '\n')
                logf.flush()
                result = subprocess.run(cmd, cwd=REPO, stdout=logf, stderr=subprocess.STDOUT)
            if result.returncode:
                raise RuntimeError(f'CLI failed rc={result.returncode}; see {log}')
            validation = validate_complete(out, model, feed, gate)
            atomic_json(marker, validation)
            base['completed'].append(task)
            base.update({'updated_utc': now(), 'in_progress': None,
                         'pending': [t for t in tasks[tasks.index(task) + 1:]]})
            atomic_json(CHECKPOINT, base)
        base.update({'status': 'ALL_SELECTED_FULL_JOBS_COMPLETE', 'updated_utc': now(),
                     'in_progress': None, 'pending': []})
        atomic_json(CHECKPOINT, base)
    except Exception as e:
        base.update({'status': 'STOPPED_WITH_EXACT_PENDING_WORK', 'updated_utc': now(),
                     'failed': {'type': type(e).__name__, 'message': str(e)}})
        atomic_json(CHECKPOINT, base)
        raise

if __name__ == '__main__':
    main()
