#!/usr/bin/env python3
"""E1 AUDIT step 1 — deterministic sampling + frame/crop extraction.

Frame-index mapping (documented in the audit report):
  tracks.jsonl rows carry ts (wall clock of the PROCESSED frame, computed in
  e1_pipeline.py as wall0 + frame_src_idx / fps_src, fps_src=20). We invert:
    seg        = segment whose [wall0, wall0 + nframes/fps) contains ts
    frame_in_seg = round((ts - wall0) * 20)
    frame_idx  (global) = sum(frames of earlier segments) + frame_in_seg
  Sampling is per-TRACK (representative mid-life detection record) so crops
  are independent-ish VLM judgements, not near-duplicates of one object.

Seed: 20261030 (fixed).
"""
import base64, collections, datetime as dt, json, math, os, random, sys

import cv2
import numpy as np

BASE = "/home/iitk-user/dev/traffic-intel-pilot"
WINDOW = "20261030T123154+0530"
CAMS = ["IIT_GATE_TIRAHA__BOX1__9n2gvn", "IIT_GATE_TIRAHA__BOX2__wzyld3"]
AUDIT = os.path.join(BASE, "audit")
FPS_SRC = 20.0
SEED = 20261030
N_CROPS_PER_CAM = 100          # ~200 total
SMALL_FRAC = 0.40              # bottom area quartile gets ~40%
N_FRAMES_PER_CAM = 15          # ~30 full frames

random.seed(SEED)

# ---------------------------------------------------------------- manifest
def load_segment_walls():
    """manifest.jsonl: associate segment_open with the stream_start dir that
    precedes it for the same camera name. -> {cam_dir: {segfile: wall_iso}}"""
    cur_dir = {}
    out = collections.defaultdict(dict)
    with open(os.path.join(BASE, "e0_capture", "manifest.jsonl")) as f:
        for line in f:
            try:
                e = json.loads(line)
            except json.JSONDecodeError:
                continue
            if e.get("kind") == "stream_start":
                cur_dir[e["name"]] = e["dir"]
            elif e.get("kind") == "segment_open":
                d = cur_dir.get(e.get("name"))
                if d:
                    out[d][e["file"]] = e["wall"]
    return out

def seg_table(cam_key):
    """[(seg_path, wall0, nframes, fps, global_offset)] for one camera."""
    cam_dir = os.path.join(BASE, "e0_capture", WINDOW, cam_key)
    walls_all = load_segment_walls()
    rel = os.path.relpath(cam_dir, BASE)
    walls = walls_all.get(rel, {})
    rows, off = [], 0
    wait = dt.timedelta(seconds=0.6)
    for fn in sorted(x for x in os.listdir(cam_dir) if x.endswith(".ts")):
        p = os.path.join(cam_dir, fn)
        cap = cv2.VideoCapture(p)
        if not cap.isOpened():
            continue
        fps = cap.get(cv2.CAP_PROP_FPS) or FPS_SRC
        nf = 0            # DECODED frame count; CAP_PROP_FRAME_COUNT lies for
        while True:       # these .ts streams (grows after capture finalizes)
            ok, _fr = cap.read()
            if not ok:
                break
            nf += 1
        cap.release()
        if fn in walls:
            w0 = dt.datetime.fromisoformat(walls[fn])
        else:  # same fallback as e1_pipeline.py
            w0 = dt.datetime.fromtimestamp(os.path.getmtime(p)).astimezone()
        rows.append((p, w0, nf, fps, off))
        off += nf
    return rows

# ---------------------------------------------------------------- tracks
def load_tracks(cam_key, segs):
    path = os.path.join(BASE, "e1_results", WINDOW, cam_key, "tracks.jsonl")
    recs = []
    with open(path) as f:
        for ln, line in enumerate(f):
            r = json.loads(line)
            r["_ln"] = ln
            ts = dt.datetime.fromisoformat(r["ts"])
            hit = None
            # invert e1's t_frame = wall0 + frame_i/fps: choose the segment
            # whose wall0 yields a near-integer fis within decode bounds.
            best = None
            for s in segs:
                _p, w0, nf, fps, _o = s
                if ts < w0:
                    continue
                raw = (ts - w0).total_seconds() * fps
                fis = round(raw)
                frac = abs(raw - fis)
                if 0 <= fis <= max(0, nf - 1) and (best is None or frac < best[0]):
                    best = (frac, s)
            if best is not None:
                hit = best[1]
            if hit is None:
                seg = max(segs, key=lambda s: s[1] if s[1] <= ts else dt.datetime.min.replace(tzinfo=ts.tzinfo))
                hit = seg
            p, w0, nf, fps, off = hit
            fis = max(0, min(nf - 1, round((ts - w0).total_seconds() * fps)))
            r["_seg"] = os.path.basename(p)
            r["_fis"] = fis
            r["_fidx"] = off + fis
            x1, y1, x2, y2 = r["bbox"]
            r["_area"] = max(1.0, (x2 - x1) * (y2 - y1))
            recs.append(r)
    return recs

def track_reps(recs):
    """one representative record per track id: median by timeline order."""
    by_tid = collections.defaultdict(list)
    for r in recs:
        by_tid[r["tid"]].append(r)
    reps = []
    for tid, rs in by_tid.items():
        rs.sort(key=lambda r: r["_fidx"])
        reps.append(rs[len(rs) // 2])
    return reps

# ------------------------------------------------------------- sampling
def sample_crops(reps, n_target):
    areas = sorted(r["_area"] for r in reps)
    q1 = areas[len(areas) // 4]
    small = [r for r in reps if r["_area"] <= q1]
    large = [r for r in reps if r["_area"] > q1]
    n_small = round(n_target * SMALL_FRAC)
    n_large = n_target - n_small
    picked = []
    for pool, quota in ((small, n_small), (large, n_large)):
        by_cls = collections.defaultdict(list)
        for r in pool:
            by_cls[r["cls"]].append(r)
        total = sum(len(v) for v in by_cls.values())
        alloc, remain = {}, quota
        for c, rs in sorted(by_cls.items(), key=lambda kv: -len(kv[1])):
            a = max(1, round(quota * len(rs) / total))
            a = min(a, len(rs), remain)
            alloc[c] = a
            remain -= a
        # top up / trim to quota
        order = sorted(by_cls, key=lambda c: -len(by_cls[c]))
        while remain > 0:
            progressed = False
            for c in order:
                if alloc[c] < len(by_cls[c]) and remain > 0:
                    alloc[c] += 1; remain -= 1; progressed = True
            if not progressed:
                break
        while remain < 0:
            for c in sorted(order, key=lambda c: alloc[c]):
                if alloc[c] > 1 and remain < 0:
                    alloc[c] -= 1; remain += 1
            else:
                break
        for c, k in alloc.items():
            rs = sorted(by_cls[c], key=lambda r: (r["_fidx"]))
            # evenly spaced over the class timeline -> uniform time spread,
            # arms ride along (they interleave along the timeline).
            start = random.randint(0, max(0, len(rs) - 1))
            idxs = np.linspace(0, len(rs) - 1, num=k + 2)[1:-1]
            idxs = sorted(set(int(round(i)) for i in idxs))[:k]
            for i in idxs:
                picked.append(rs[i])
    picked.sort(key=lambda r: r["_fidx"])
    return picked, q1, len(small), len(reps)

def sample_frames(recs, n_target):
    by_ts = collections.defaultdict(list)
    for r in recs:
        by_ts[r["ts"]].append(r)
    tss = sorted(by_ts)
    idxs = np.linspace(0, len(tss) - 1, num=n_target).round().astype(int)
    idxs = sorted(set(int(i) for i in idxs))
    return [(tss[i], by_ts[tss[i]]) for i in idxs]

# ------------------------------------------------------------- decode+write
def main():
    os.makedirs(AUDIT, exist_ok=True)
    manifest_rows, frame_rows = [], []
    failed_writes = []
    for cam_key in CAMS:
        segs = seg_table(cam_key)
        recs = load_tracks(cam_key, segs)
        reps = track_reps(recs)
        picked, q1, nsmall_pool, nreps = sample_crops(reps, N_CROPS_PER_CAM)
        frames = sample_frames(recs, N_FRAMES_PER_CAM)
        print(f"{cam_key}: segs={len(segs)} detrecs={len(recs)} tracks={nreps} "
              f"small_pool={nsmall_pool} q1_area={q1:.0f} crops={len(picked)} "
              f"frames={len(frames)}")
        # needed frames per segment
        need = collections.defaultdict(dict)   # segbasename -> fis -> jobs
        crop_dir = os.path.join(AUDIT, "crops", cam_key)
        ff_dir = os.path.join(AUDIT, "full_frames", cam_key)
        os.makedirs(crop_dir, exist_ok=True)
        os.makedirs(ff_dir, exist_ok=True)
        for r in picked:
            out = os.path.join(crop_dir, f"{r['_fidx']:06d}_{r['tid']}.jpg")
            manifest_rows.append(dict(crop_path=out, camera=cam_key,
                                      frame_idx=r["_fidx"], track_id=r["tid"],
                                      **{"class": r["cls"]},
                                      bbox=r["bbox"], box_area=round(r["_area"], 1),
                                      conf=r["conf"], ts=r["ts"], arm=r["arm"],
                                      seg=r["_seg"], frame_in_seg=r["_fis"]))
            need[r["_seg"]].setdefault(r["_fis"], []).append(("crop", out, r))
        for ts, rs in frames:
            f0 = rs[0]
            out = os.path.join(ff_dir, f"{f0['_fidx']:06d}.jpg")
            dets = [dict(track_id=r["tid"], **{"class": r["cls"]}, conf=r["conf"],
                         bbox=r["bbox"], arm=r["arm"]) for r in rs]
            counts = dict(collections.Counter(d["class"] for d in dets))
            frame_rows.append(dict(frame_path=out, camera=cam_key,
                                   frame_idx=f0["_fidx"], ts=ts,
                                   seg=f0["_seg"], frame_in_seg=f0["_fis"],
                                   model_counts=counts, model_dets=dets))
            need[f0["_seg"]].setdefault(f0["_fis"], []).append(("frame", out, None))
        # one sequential decode pass per segment
        seg_by_name = {os.path.basename(s[0]): s for s in segs}
        for sname, jobs in sorted(need.items()):
            p, w0, nf, fps, off = seg_by_name[sname]
            cap = cv2.VideoCapture(p)
            targets = sorted(jobs)
            ti, fi = 0, 0
            while ti < len(targets):
                ok, frame = cap.read()
                if not ok:
                    break
                if fi == targets[ti]:
                    for kind, out, r in jobs[fi]:
                        if kind == "crop":
                            h, w = frame.shape[:2]
                            x1, y1, x2, y2 = r["bbox"]
                            pw, ph = (x2 - x1) * 0.4, (y2 - y1) * 0.4
                            c = frame[max(0, int(y1 - ph)):min(h, int(y2 + ph)),
                                      max(0, int(x1 - pw)):min(w, int(x2 + pw))]
                            if c.size:
                                cv2.imwrite(out, c, [cv2.IMWRITE_JPEG_QUALITY, 90])
                        else:
                            h, w = frame.shape[:2]
                            if w > 1600:
                                frame = cv2.resize(frame, (1600, int(h * 1600 / w)))
                            cv2.imwrite(out, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                    ti += 1
                fi += 1
            cap.release()
            missing = targets[ti:]
            if missing:
                print(f"  WARN {cam_key}/{sname}: {len(missing)} frames unread")
            # repair pass: seek near target, use closest decodable frame
            for fis_t in missing:
                cap = cv2.VideoCapture(p)
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, fis_t - 10))
                got, best = None, None
                for _ in range(25):
                    ok, fr = cap.read()
                    if not ok:
                        break
                    best = fr
                    got = int(cap.get(cv2.CAP_PROP_POS_FRAMES)) - 1
                    if got >= fis_t:
                        break
                cap.release()
                if best is None:
                    # last resort: ffmpeg time-seek (robust on copy-codec .ts)
                    import subprocess, tempfile
                    tmp = tempfile.mktemp(suffix=".png", dir=os.environ.get("TMPDIR", "/tmp"))
                    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error",
                                    "-ss", f"{fis_t / fps:.3f}", "-i", p,
                                    "-frames:v", "1", "-y", tmp],
                                   timeout=60, capture_output=True)
                    if os.path.exists(tmp) and os.path.getsize(tmp) > 1000:
                        best = cv2.imread(tmp)
                        os.unlink(tmp)
                if best is None:
                    print(f"  FAIL {cam_key}/{sname} fis={fis_t}: undecodable")
                    for kind, out, r in jobs[fis_t]:
                        failed_writes.append(out)
                    continue
                for kind, out, r in jobs[fis_t]:
                    frame = best
                    if kind == "crop":
                        h, w = frame.shape[:2]
                        x1, y1, x2, y2 = r["bbox"]
                        pw, ph = (x2 - x1) * 0.4, (y2 - y1) * 0.4
                        c = frame[max(0, int(y1 - ph)):min(h, int(y2 + ph)),
                                  max(0, int(x1 - pw)):min(w, int(x2 + pw))]
                        if c.size:
                            cv2.imwrite(out, c, [cv2.IMWRITE_JPEG_QUALITY, 90])
                    else:
                        h, w = frame.shape[:2]
                        if w > 1600:
                            frame = cv2.resize(frame, (1600, int(h * 1600 / w)))
                        cv2.imwrite(out, frame, [cv2.IMWRITE_JPEG_QUALITY, 85])

    with open(os.path.join(AUDIT, "sample_manifest.jsonl"), "w") as f:
        for r in sorted(manifest_rows, key=lambda r: (r["camera"], r["frame_idx"])):
            f.write(json.dumps(r) + "\n")
    with open(os.path.join(AUDIT, "frame_manifest.jsonl"), "w") as f:
        for r in sorted(frame_rows, key=lambda r: (r["camera"], r["frame_idx"])):
            f.write(json.dumps(r) + "\n")
    # verification pass
    bad = 0
    for r in manifest_rows:
        if not (os.path.exists(r["crop_path"]) and os.path.getsize(r["crop_path"]) > 500):
            print("MISSING crop:", r["crop_path"]); bad += 1
    for r in frame_rows:
        if not (os.path.exists(r["frame_path"]) and os.path.getsize(r["frame_path"]) > 2000):
            print("MISSING frame:", r["frame_path"]); bad += 1
    print(f"manifest rows: crops={len(manifest_rows)} frames={len(frame_rows)} missing={bad}")
    meta = dict(seed=SEED, window=WINDOW, cams=CAMS, fps_src=FPS_SRC,
                target_proc_fps=8.0,
                mapping="seg by ts containment; frame_in_seg=round((ts-wall0)*20); "
                        "frame_idx=sum(prior seg frames)+frame_in_seg; "
                        "crop=track-representative (median-life) record",
                small_frac=SMALL_FRAC)
    with open(os.path.join(AUDIT, "sampling_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)

if __name__ == "__main__":
    main()
