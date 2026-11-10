#!/usr/bin/env python3
"""E1 — detection + tracking pipeline for the traffic-intel pilot.

Replays captured .ts segments from e0_capture/ through YOLO + ByteTrack at a
reduced fps, projects each tracked object's ground contact (bbox bottom-center)
through the camera's homography H (junction-node-relative metres), attributes
it to a junction arm by bearing, and emits per-track JSONL + 5-min binned
per-arm counts + run metrics.

Inputs:
  - video: e0_capture/<WINDOW>/<CAM_KEY>/seg_*.ts  (any number of segments;
    gaps between segments are wall-clock-bounded by e0_capture's manifest)
  - calibration: analytics.sqlite (built by ingest_calibration.py) — per-camera
    H, arm bearings, junction node lat/lng. Ground frame convention: x=east,
    y=north metres relative to junction node (flagged assumption; flip in
    _ground() if a preview QA proves otherwise).

Outputs (into e1_results/<WINDOW>/<CAM_KEY>/):
  - tracks.jsonl         one row per tracked-object-per-processed-frame
  - counts_5min.csv      5-min wall-clock bins x arm x class (unique track ids)
  - run_metrics.json     throughput / decode / inference stats (fleet sizing)
  - preview_frames/      every --preview-every-th frame with overlays (QA)

Usage:
  .venv/bin/python e1_pipeline.py --window 20261030T123154+0530 \
      --camera IIT_GATE_TIRAHA__BOX2__wzyld3 --fps 8
  .venv/bin/python e1_pipeline.py --segment <path-to-one-seg>  # quick test
"""
import argparse
import bisect
import collections
import csv
import datetime as dt
import json
import math
import os
import re
import sqlite3
import subprocess
import sys
import time

import numpy as np

BASE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(BASE, "analytics.sqlite")
MANIFEST = os.path.join(BASE, "e0_capture", "manifest.jsonl")

COCO_KEEP = {0: "person", 1: "bicycle", 2: "car", 3: "motorcycle",
             5: "bus", 7: "truck"}
# Kanpur reality: COCO has no auto-rickshaw; stock-model auto->car confusion
# is measured and reported (fine-tune trigger), not silently merged.


# ------------------------------------------------------------- calibration
def load_cam_cal(cam_name):
    """camera row by fuzzy name (handles KEY__id suffix and spacing)."""
    want = re.sub(r"[^A-Za-z0-9]", "", cam_name).upper()
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    best = None
    for r in con.execute("SELECT * FROM cameras"):
        key = re.sub(r"[^A-Za-z0-9]", "", r["camera"]).upper()
        if key in want or want.startswith(key) or key.startswith(want):
            if best is None or len(key) > len(re.sub(r"[^A-Za-z0-9]", "",
                                                    best["camera"]).upper()):
                best = r
    if not best:
        raise SystemExit(f"no calibration row for {cam_name}")
    H = np.array(json.loads(best["h_ground_to_px"]), dtype=float).reshape(3, 3)
    site = con.execute("SELECT * FROM sites WHERE site=?",
                       (best["site"],)).fetchone()
    arms = [dict(a) for a in con.execute(
        "SELECT * FROM site_arms WHERE site=?", (best["site"],))]
    return best, np.linalg.inv(H), site, arms   # inv: px -> junction-rel metres


def ground_of(invH, u, v):
    w = invH @ np.array([u, v, 1.0])
    return w[0] / w[2], w[1] / w[2]   # x=east m, y=north m (assumed convention)


def bearing_of(x, y):
    return math.degrees(math.atan2(x, y)) % 360.0


def arm_of(bearing, arms):
    """nearest arm bearing; None if beyond half-gap to the two adjacent arms."""
    if not arms:
        return None, None
    def angdist(a, b):
        d = abs((a - b) % 360)
        return min(d, 360 - d)
    bs = sorted(float(a["bearing"]) for a in arms)
    best = min(bs, key=lambda c: angdist(bearing, c))
    d_best = angdist(bearing, best)
    if len(bs) == 1:
        halfwing = 180.0
    else:
        i = bs.index(best)
        prev_deg = bs[i - 1]
        nxt_deg = bs[(i + 1) % len(bs)]
        halfwing = min(angdist(best, prev_deg), angdist(best, nxt_deg)) / 2.0
    if d_best <= halfwing:
        a = [a for a in arms if float(a["bearing"]) == best][0]
        names = [x["way_name"] for x in arms if x["way_name"]]
        base_name = a["way_name"] or f"arm"
        # disambiguate when two arms share the way name (e.g. NH34 fwd/rev)
        if names.count(a["way_name"]) > 1 or not a["way_name"]:
            label = f'{a["way_name"] or "arm"}@{best:.0f}'
        else:
            label = a["way_name"]
        return label, best
    return None, None


# ------------------------------------------------------------ wall clock map
def segment_wall_map(cam_name, cam_dir):
    """manifest segment_open -> wall start per segment file within this dir."""
    evs = {}
    if not os.path.exists(MANIFEST):
        return evs
    with open(MANIFEST) as f:
        for line in f:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("name") == cam_name and e.get("kind") == "segment_open":
                evs[e["file"]] = dt.datetime.fromisoformat(e["wall"])
    return evs


# ------------------------------------------------------------------ pipeline
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--window", help="e0_capture window dir name")
    ap.add_argument("--camera", help="cam key dir inside the window")
    ap.add_argument("--segment", help="single .ts file quick test")
    ap.add_argument("--cal-name", help="override calibration camera name")
    ap.add_argument("--fps", type=float, default=8.0)
    ap.add_argument("--model", default="yolo11n.pt")
    ap.add_argument("--preview-every", type=int, default=50, help="0 = none")
    ap.add_argument("--conf", type=float, default=0.25)
    args = ap.parse_args()

    import cv2
    from ultralytics import YOLO

    if args.segment:
        segs = [os.path.abspath(args.segment)]
        cam_name = args.cal_name or os.path.basename(os.path.dirname(args.segment))
        cam_dir = os.path.dirname(os.path.abspath(args.segment))
        window = os.path.basename(os.path.dirname(cam_dir))
        cam_key = os.path.basename(cam_dir)
    else:
        cam_dir = os.path.join(BASE, "e0_capture", args.window, args.camera)
        segs = sorted(os.path.join(cam_dir, f)
                      for f in os.listdir(cam_dir) if f.endswith(".ts"))
        cam_key = args.camera
        cam_name = args.cal_name or re.sub(r"__[^_]+$", "",
                                           args.camera).replace("_", " ")
        cam_name = cam_name.replace(" BOX", " _BOX").replace("  ", " ")
        window = args.window
    if not segs:
        raise SystemExit("no segments")

    cal, invH, site, arms = load_cam_cal(cam_name)
    walls = segment_wall_map(cal["camera"], cam_dir)
    print(f"calibration: {cal['camera']} grade={cal['grade']} "
          f"verdict={cal['vlm_verdict']} med={cal['med_fit_px']}px; "
          f"{len(segs)} segments, {len(arms)} arms at site")

    out_dir = os.path.join(BASE, "e1_results", window, cam_key)
    os.makedirs(out_dir, exist_ok=True)
    prev_dir = os.path.join(out_dir, "preview_frames")
    if args.preview_every:
        os.makedirs(prev_dir, exist_ok=True)
    tracks_fp = open(os.path.join(out_dir, "tracks.jsonl"), "w")

    model = YOLO(args.model)
    tgt_dt = 1.0 / args.fps

    stats = dict(src_frames=0, proc_frames=0, decode_fail_segs=0,
                 infer_ms=[])
    traces = {}   # track_id -> last (t, x, y) for speed
    speed_ema = {}
    # bins[(bin_start_iso, arm, cls)] = set(track_ids)
    bins = collections.defaultdict(set)

    t_all = time.time()
    fps_src = None
    wall_cursor = None  # wall time of current frame being processed
    proc_wall_offset = None

    for seg in segs:
        cap = cv2.VideoCapture(seg)
        if not cap.isOpened():
            stats["decode_fail_segs"] += 1
            continue
        if fps_src is None:
            fps_src = cap.get(cv2.CAP_PROP_FPS) or 25.0
        seg_name = os.path.basename(seg)
        wall0 = walls.get(seg_name)
        if wall0 is None:
            wall0 = dt.datetime.fromtimestamp(os.path.getmtime(seg)).astimezone()
        frame_i = 0
        acc = 0.0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            stats["src_frames"] += 1
            t_frame = wall0 + dt.timedelta(seconds=frame_i / fps_src)
            frame_i += 1
            acc += 1.0 / fps_src
            if acc < tgt_dt:
                continue
            acc = 0.0
            t0 = time.time()
            res = model.track(frame, persist=True, tracker="bytetrack.yaml",
                              classes=sorted(COCO_KEEP), conf=args.conf,
                              verbose=False)[0]
            stats["infer_ms"].append((time.time() - t0) * 1000)
            stats["proc_frames"] += 1
            px_rows = []
            if res.boxes is not None and res.boxes.id is not None:
                ids = res.boxes.id.int().tolist()
                for b, tid, cls_, cf in zip(res.boxes.xyxy.tolist(), ids,
                                            res.boxes.cls.int().tolist(),
                                            res.boxes.conf.tolist()):
                    x1, y1, x2, y2 = b
                    u, v = (x1 + x2) / 2, y2          # ground contact approx
                    gx, gy = ground_of(invH, u, v)
                    brg = bearing_of(gx, gy)
                    arm, arm_b = arm_of(brg, arms)
                    # speed: EMA over consecutive processed frames
                    sp = None
                    if tid in traces:
                        dt_s = (t_frame - traces[tid][0]).total_seconds()
                        if dt_s > 0:
                            d = math.hypot(gx - traces[tid][1],
                                           gy - traces[tid][2]) / dt_s
                            prev = speed_ema.get(tid)
                            sp = d if prev is None else 0.6 * prev + 0.4 * d
                            if sp is not None:
                                speed_ema[tid] = sp
                    traces[tid] = (t_frame, gx, gy)
                    if sp is not None:
                        speed_ema[tid] = sp
                    rec = dict(ts=t_frame.isoformat(timespec="milliseconds"),
                               cam=cal["camera"], tid=tid,
                               cls=COCO_KEEP.get(cls_, cls_), conf=round(cf, 3),
                               bbox=[round(x, 1) for x in (x1, y1, x2, y2)],
                               px=[round(u, 1), round(v, 1)],
                               g=[round(gx, 2), round(gy, 2)],
                               brg=round(brg, 1), arm=arm, arm_brg=arm_b,
                               speed_ms=round(speed_ema.get(tid, 0.0), 2))
                    tracks_fp.write(json.dumps(rec) + "\n")
                    px_rows.append((b, tid, rec))
                    bin5 = t_frame.replace(minute=t_frame.minute // 5 * 5,
                                           second=0, microsecond=0)
                    bins[(bin5.isoformat(), arm or "none",
                          rec["cls"])].add(tid)
            if args.preview_every and stats["proc_frames"] % args.preview_every == 0:
                img = frame.copy()
                for a in arms:
                    import itertools  # noqa - arm ring drawn below
                for b, tid, rec in px_rows:
                    x1, y1, x2, y2 = [int(q) for q in b]
                    color = (0, 255, 0) if rec["arm"] else (0, 0, 255)
                    cv2.rectangle(img, (x1, y1), (x2, y2), color, 2)
                    cv2.putText(img, f'{tid}:{rec["cls"]} {rec["arm"] or ""}',
                                (x1, y1 - 4), cv2.FONT_HERSHEY_SIMPLEX, 0.45,
                                color, 1)
                cv2.imwrite(os.path.join(
                    prev_dir, f'f{stats["proc_frames"]:06d}.jpg'), img,
                    [cv2.IMWRITE_JPEG_QUALITY, 80])
        cap.release()

    tracks_fp.close()
    elapsed = time.time() - t_all
    ims = stats["infer_ms"]
    metrics = dict(
        window=window, camera=cal["camera"], model=args.model,
        target_fps=args.fps, source_fps=fps_src,
        source_frames=stats["src_frames"], processed_frames=stats["proc_frames"],
        decode_fail_segs=stats["decode_fail_segs"],
        wall_s=round(elapsed, 1),
        throughput_proc_fps=round(stats["proc_frames"] / max(elapsed, 1e-9), 2),
        infer_ms_p50=round(float(np.percentile(ims, 50)), 1) if ims else None,
        infer_ms_p95=round(float(np.percentile(ims, 95)), 1) if ims else None,
        tracks=len(traces),
        counts_rows=sum(len(v) for v in bins.values()),
    )
    with open(os.path.join(out_dir, "run_metrics.json"), "w") as f:
        json.dump(metrics, f, indent=2)
    with open(os.path.join(out_dir, "counts_5min.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bin_start", "camera", "arm", "class", "unique_tracks"])
        for (b5, arm, cls_) in sorted(bins):
            w.writerow([b5, cal["camera"], arm, cls_, len(bins[(b5, arm, cls_)])])
    print(json.dumps(metrics, indent=2))
    print("out:", os.path.relpath(out_dir, BASE))


if __name__ == "__main__":
    main()
