#!/usr/bin/env python3
"""Generate offline matched-run manifests and real-PTS timing configurations.

Writes only under the owner-disjoint analytics run root. Source is never modified.
Segment-open host observations are coarse anchors, not exact first-frame epochs.
"""
from __future__ import annotations
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path

REPO = Path('/home/iitk-user/dev/traffic-intel-pilot')
RUN = REPO / 'analytics_runs/20261209_coco_uvh_both_sites'
SITES = {
    'IIT_GATE_TIRAHA': REPO / 'e0_capture/IIT_GATE_TIRAHA_20261209_PROVEN3_DAYLIGHT',
    'ALLENGANJ': REPO / 'e0_capture/ALLENGANJ_20261209_SYNCED_CAPTURE',
}
SOURCE_HASHES = {}

def sha256(path: Path) -> str:
    cache_key = str(path.resolve())
    if cache_key in SOURCE_HASHES:
        return SOURCE_HASHES[cache_key]
    h = hashlib.sha256()
    with path.open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    digest = h.hexdigest()
    SOURCE_HASHES[cache_key] = digest
    return digest


def checkpoint_feeds(root: Path):
    events = {}
    for line in (root / 'checkpoint.jsonl').read_text().splitlines():
        row = json.loads(line)
        if row.get('kind') != 'segment_open':
            continue
        feed = row['feed_key']
        number = int(row['segment_number'])
        events[(feed, number)] = row
    return events


def config_for_feed(site: str, root: Path, feed: dict, opens: dict, selected=None):
    rows = []
    for index, seg in enumerate(feed['segments']):
        if site == 'IIT_GATE_TIRAHA':
            if not seg.get('usable'):
                continue
            rel = seg['file']
            expected = seg['frames']
            first_pts = seg['first_pts']
            last_pts = seg['last_pts']
            status = seg['status']
            gaps = len(seg.get('timestamp_gaps', []))
            regressions = len(seg.get('timestamp_regressions', []))
        else:
            if not (seg.get('returncode') == 0 and seg.get('decoded_frames', 0) > 0):
                continue
            rel = seg['file']
            expected = seg['decoded_frames']
            first_pts = seg['first_decoded_pts_seconds']
            last_pts = seg['last_decoded_pts_seconds']
            status = seg['decode_status']
            gaps = seg.get('timestamp_gap_count', 0)
            regressions = seg.get('timestamp_regression_count', 0)
        if selected is not None and rel not in selected:
            continue
        path = (root / rel).resolve()
        number = int(path.stem.split('_')[1])
        event = opens[(feed['feed_key'], number)]
        observed_open = datetime.fromisoformat(event['wall_utc'])
        # OpenCV CAP_PROP_POS_MSEC was verified on a real segment to be zero-based
        # within each file, even where ffprobe records nonzero absolute TS PTS.
        # Anchor that relative media clock directly to the coarse host observation.
        zero_pts_anchor = observed_open
        rows.append({
            'index': index, 'path': str(path), 'relative_path': rel,
            'bytes': path.stat().st_size, 'sha256': sha256(path),
            'expected_frames': int(expected), 'first_decoded_pts_seconds': float(first_pts),
            'last_decoded_pts_seconds': float(last_pts),
            'segment_open_wall_utc': event['wall_utc'],
            'start_ts_for_media_pts_zero': zero_pts_anchor.isoformat(timespec='milliseconds'),
            'decode_status': status, 'source_timestamp_gap_count': gaps,
            'source_timestamp_regression_count': regressions,
            'anchor_quality': 'coarse_segment_open_not_exact_first_frame_epoch',
        })
    segments = {}
    for row in rows:
        segments[row['path']] = {
            'start_ts': row['start_ts_for_media_pts_zero'],
            # Explicit measured median cadence is retained only as fallback evidence;
            # normal timestamps always come from decoded source PTS.
            'fps': None,
            'expected_frames': row['expected_frames'],
        }
        del segments[row['path']]['fps']  # schema's optional FPS must be numeric if present
    timing = {
        'schema_version': '1.0', 'mode': 'source_pts',
        'assumption': (
            'Each row uses OpenCV decoded CAP_PROP_POS_MSEC, verified on real footage to be a '
            'zero-based per-file relative media clock even when ffprobe reports nonzero absolute '
            'TS PTS. The declared start_ts is the coarse host segment_open UTC observation aligned '
            'to that zero, not an exact first-frame epoch. Absolute first/last TS PTS is retained '
            'in input_inventory.json for audit. Source PTS is not an epoch; cross-file wall '
            'continuity is unverified. No mtime, OSD, duration, or manufacturer 0/0 FPS is used '
            'as a timestamp substitute. Ordered segments and PTS gaps/regressions are preserved.'
        ),
        'segments': segments,
    }
    return rows, timing


def main():
    (RUN / 'configs').mkdir(parents=True, exist_ok=True)
    previous_path = RUN / 'configs/input_inventory.json'
    if previous_path.exists():
        previous = json.loads(previous_path.read_text())
        for site_doc in previous.values():
            for feed_doc in site_doc.get('feeds', {}).values():
                for row in feed_doc.get('segments', []):
                    if Path(row['path']).stat().st_size == row['bytes']:
                        SOURCE_HASHES[str(Path(row['path']).resolve())] = row['sha256']
    inventory = {}
    for site, root in SITES.items():
        if site == 'ALLENGANJ':
            ready = json.loads((root / 'ANALYSIS_READY.json').read_text())
            assert ready['status'] == 'ready' and ready['window'] == 'day'
            assert ready['quality_gate']['all_132_segments_decodable_rc0_with_frames']
            assert ready['quality_gate']['privacy_and_count_validation_passed']
        manifest = json.loads((root / 'MANIFEST.json').read_text())
        opens = checkpoint_feeds(root)
        site_out = {'source_root': str(root), 'feeds': {}}
        for feed in manifest['feeds']:
            key = feed['feed_key']
            rows, timing = config_for_feed(site, root, feed, opens)
            path = RUN / 'configs' / f'{site}__{key}.timing.json'
            path.write_text(json.dumps(timing, indent=2, sort_keys=True) + '\n')
            camera = feed.get('camera_name')
            site_out['feeds'][key] = {
                'camera': camera, 'segment_count': len(rows),
                'expected_frames': sum(r['expected_frames'] for r in rows),
                'bytes': sum(r['bytes'] for r in rows),
                'timing_config': str(path),
                'timing_sha256': sha256(path),
                'source_timestamp_gap_count': sum(r['source_timestamp_gap_count'] for r in rows),
                'source_timestamp_regression_count': sum(r['source_timestamp_regression_count'] for r in rows),
                'segments': rows,
            }
        inventory[site] = site_out
    # A short real clip, not a synthetic test and not a model-only full-run claim.
    iit_root = SITES['IIT_GATE_TIRAHA']
    manifest = json.loads((iit_root / 'MANIFEST.json').read_text())
    feed = next(f for f in manifest['feeds'] if f['feed_key'] == 'BOX1__ch101')
    short_rel = 'segments/day/BOX1/ch101/seg_000012.ts'
    rows, timing = config_for_feed('IIT_GATE_TIRAHA', iit_root, feed, checkpoint_feeds(iit_root), {short_rel})
    assert len(rows) == 1 and rows[0]['expected_frames'] > 0
    path = RUN / 'configs' / 'SMOKE__IIT_BOX1_short.timing.json'
    path.write_text(json.dumps(timing, indent=2, sort_keys=True) + '\n')
    inventory['smoke'] = {
        'camera': feed['camera_name'], 'videos': [rows[0]['path']],
        'timing_config': str(path), 'timing_sha256': sha256(path),
        'expected_frames': rows[0]['expected_frames'], 'gate_config': None,
        'scope': 'short real detector/tracker smoke only; no full-feed or accuracy claim',
    }
    out = RUN / 'configs/input_inventory.json'
    out.write_text(json.dumps(inventory, indent=2, sort_keys=True) + '\n')
    print(json.dumps({
        'output': str(out),
        'sites': {s: {k: {'segments': v['segment_count'], 'frames': v['expected_frames'], 'bytes': v['bytes']}
                      for k, v in d['feeds'].items()} for s, d in inventory.items() if s != 'smoke'},
        'smoke': inventory['smoke'],
    }, indent=2))

if __name__ == '__main__':
    main()
