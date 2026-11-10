#!/usr/bin/env python3
"""Phase 1 camera census: live snapshot + VLM intelligence profile per camera.

One-time exercise for the Kanpur VMS traffic-intelligence plan. For every stream
in the rtsp-recorder's SQLite DB (read-only), grab a live frame via ffmpeg, then
ask the kimi-k2.6 VLM for a structured intelligence profile (calibration +
digital-twin fields). Resumable: skips cameras with existing output JSON.

Ops safety:
  - Read-only DB access (file:...?mode=ro).
  - No live writes anywhere. No recorder restarts. No API calls to the VMS.
  - Snapshot RTSP sessions are short-lived, concurrency-capped.
  - Credentials never printed or written to disk.

Usage:
  AIRAWAT_API_KEY must be in env (Loaded from ~/.hermes/.env by the launcher).
  python3 phase1_census.py [--workers-snap 6] [--workers-vlm 4] [--limit N]

Outputs under ./census/:
  frames/<safe-name>.jpg         live snapshot
  profiles/<safe-name>.json      per-camera intelligence profile
  failed.json                    cameras that failed snapshot or VLM
  census_summary.ndjson          one JSON line per camera (all fields)
"""
import argparse
import base64
import concurrent.futures as cf
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import threading
import urllib.request

BASE = os.path.dirname(os.path.abspath(__file__))
DB = "/home/iitk-user/dev/kanpur-vms/rtsp-recorder/data/rtsp_recorder.db"
API_URL = "https://llm.airawat.org/v1/chat/completions"
MODEL = os.environ.get("VLM_MODEL", "kimi-k2.6")

CENSUS_DIR = os.path.join(BASE, "census")
FRAMES_DIR = os.path.join(CENSUS_DIR, "frames")
PROFILES_DIR = os.path.join(CENSUS_DIR, "profiles")

PROMPT = """You are building a camera-intelligence census for a city traffic-monitoring system.
Analyze this LIVE frame from one fixed traffic camera and respond with STRICT JSON only —
no reasoning, no prose, start your answer with '{' and end with '}'.

Schema (use exactly these keys):
{
 "scene_summary": "one sentence",
 "captured_conditions": {"time_of_day": "day|night|dusk", "visibility": "clear|haze|rain|glare|poor"},
 "road_geometry": {
   "kind": "four_arm_chauraha|t_junction|mid_block|flyover|underpass|rotary|other",
   "junction_arms_visible": 0,
   "lanes_main_carriageway": 0,
   "divided": true,
   "median_type": "none|paint|kerb|concrete_barrier|planted",
   "service_lane_visible": true,
   "footpath_visible": true,
   "footpath_condition": "good|poor|encroached|missing|unclear",
   "crosswalk_visible": true,
   "crosswalk_condition": "clear|faded|none|unclear",
   "traffic_signal_visible": true,
   "road_markup_quality": "clear|faded|worn|none"
 },
 "camera_view": {
   "mount_height_hint": "low_pole|medium_pole|high_mast|building",
   "tilt": "steep|moderate|shallow",
   "ground_plane_share": 0.0,
   "usability_for_analytics": "good|marginal|poor",
   "issues": ["blur","night_ir","glare","cable_occlusion","overgrown","tilted","fisheye","other"]
 },
 "gcp_candidates": [{"x":0,"y":0,"kind":"lane_marking_corner|crosswalk_corner|road_edge|kerb|pole_base|building_corner|manhole|other","desc":"short","confidence":"high|medium|low"}],
 "scene_context": {
   "land_use": "commercial|residential|mixed|industrial|institutional|open",
   "notable_fixed_objects": ["billboard","bus_stop","petrol_pump","metro_work","stalls_encroaching" ],
   "overlay_text_visible": "any camera-name/location text printed on the frame, transcribed"
 },
 "traffic_snapshot": {
   "vehicles_visible": {"car":0,"bus_or_truck":0,"auto_rickshaw":0,"two_wheeler":0,"cycle":0,"pedestrians":0},
   "current_density": "free_flow|moderate|congested|jammed",
   "parked_vehicles_on_carriageway": true
 },
 "calibration_priority": "high|medium|low",
 "calibration_priority_reason": "one line: enough fixed landmarks + spans => high; poor/occluded => low"
}

Rules:
- 6-10 gcp_candidates, well spread, only FIXED permanent features (never vehicles/people), prefer bottom half of frame. Coordinates in pixels for a 1920x1080 image.
- Be honest in usability_for_analytics: if the view is badly occluded/tilted/dark, say "poor".
- traffic_snapshot describes ONLY this instant, from this frame.
- JSON only."""


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120]


def load_streams():
    c = sqlite3.connect(f"file:{DB}?mode=ro", uri=True)
    rows = c.execute("SELECT name, rtsp_url, status FROM streams ORDER BY name").fetchall()
    c.close()
    out = []
    for name, url, status in rows:
        if not url:
            continue
        out.append({"name": name, "rtsp_url": url, "status": status})
    return out


def grab_frame(stream, path):
    url = stream["rtsp_url"]
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp",
        "-timeout", "8000000",          # socket-level timeout (us)
        "-i", url,
        "-frames:v", "1", "-q:v", "3", "-y", path,
    ]
    try:
        subprocess.run(cmd, timeout=25, capture_output=True)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    if os.path.exists(path) and os.path.getsize(path) > 15000:
        return True, None
    return False, "no_or_small_frame"


def extract_json(text: str):
    """Find the balanced JSON object that contains the census schema marker."""
    for marker in ('"scene_summary"',):
        for m in re.finditer(re.escape(marker), text):
            # walk backwards to the enclosing '{'
            start = text.rfind("{", 0, m.start())
            while start != -1:
                depth, in_str, esc = 0, False, False
                ok = False
                for i in range(start, len(text)):
                    ch = text[i]
                    if in_str:
                        if esc: esc = False
                        elif ch == "\\": esc = True
                        elif ch == '"': in_str = False
                        continue
                    if ch == '"': in_str = True
                    elif ch == "{": depth += 1
                    elif ch == "}":
                        depth -= 1
                        if depth == 0:
                            try:
                                return json.loads(text[start:i+1])
                            except Exception:
                                ok = False
                            break
                if ok is False and depth == 0:
                    pass
                start = text.rfind("{", 0, start)
    return None


def vlm_profile(frame_path):
    key = os.environ["AIRAWAT_API_KEY"]
    b64 = base64.b64encode(open(frame_path, "rb").read()).decode()
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": PROMPT},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}],
        "temperature": 0.1,
        "max_tokens": 8000,
    }
    req = urllib.request.Request(
        API_URL, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=300) as r:
        resp = json.load(r)
    text = resp["choices"][0]["message"]["content"]
    usage = resp.get("usage", {})
    parsed = extract_json(text)
    return parsed, usage, text


printlock = threading.Lock()
def log(msg):
    with printlock:
        print(msg, flush=True)


def process(stream):
    """Phase B only: VLM profiling for an already-snapshotted frame."""
    name = stream["name"]
    sname = safe_name(name)
    frame_path = os.path.join(FRAMES_DIR, sname + ".jpg")
    raw = ""
    for attempt in (1, 2):
        try:
            parsed, usage, raw = vlm_profile(frame_path)
        except Exception as e:
            if attempt == 2:
                return {"name": name, "stage": "vlm", "error": f"{type(e).__name__}: {e}"[:200]}
            time.sleep(10)
            continue
        if parsed is not None:
            parsed["_camera_name"] = name
            parsed["_frame"] = os.path.basename(frame_path)
            parsed["_captured_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            parsed["_model"] = MODEL
            parsed["_usage"] = usage
            with open(os.path.join(PROFILES_DIR, sname + ".json"), "w") as f:
                json.dump(parsed, f, indent=2)
            return {"name": name, "ok": True}
        time.sleep(5)
    # dump raw tail for debugging
    if raw:
        with open(os.path.join(PROFILES_DIR, sname + ".json.raw"), "w") as f:
            f.write(raw[-4000:])
    return {"name": name, "stage": "vlm", "error": "unparsable response"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers-vlm", type=int, default=4)
    ap.add_argument("--workers-snap", type=int, default=6)
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()

    os.makedirs(FRAMES_DIR, exist_ok=True)
    os.makedirs(PROFILES_DIR, exist_ok=True)

    streams = load_streams()
    if args.limit:
        streams = streams[: args.limit]
    todo = [s for s in streams if not os.path.exists(os.path.join(PROFILES_DIR, safe_name(s["name"]) + ".json"))]
    log(f"streams: {len(streams)} total, {len(todo)} to process")

    results = []
    t0 = time.time()

    # Phase A: snapshots with a bounded pool
    with cf.ThreadPoolExecutor(max_workers=args.workers_snap) as ex:
        fut = {ex.submit(grab_frame, s, os.path.join(FRAMES_DIR, safe_name(s["name"]) + ".jpg")): s for s in todo}
        snapped, snap_failed = [], []
        for i, f in enumerate(cf.as_completed(fut), 1):
            s = fut[f]
            ok, err = f.result()
            (snapped if ok else snap_failed).append((s, err))
            if i % 25 == 0:
                log(f"[snap] {i}/{len(todo)} done, {len(snap_failed)} failed, {time.time()-t0:.0f}s")
    for s, err in snap_failed:
        results.append({"name": s["name"], "stage": "snapshot", "error": err})
    log(f"[snap] complete: {len(snapped)} ok, {len(snap_failed)} failed, {time.time()-t0:.0f}s")

    # Phase B: VLM profiles
    streams_ok = [s for s, _ in snapped]
    with cf.ThreadPoolExecutor(max_workers=args.workers_vlm) as ex:
        fut = {ex.submit(process, s): s for s in streams_ok}
        for i, f in enumerate(cf.as_completed(fut), 1):
            r = f.result()
            results.append(r)
            if i % 10 == 0 or not r.get("ok"):
                log(f"[vlm] {i}/{len(streams_ok)} done, ok={sum(1 for x in results if x.get('ok'))}, {time.time()-t0:.0f}s")

    failed = [r for r in results if not r.get("ok") and not r.get("skipped")]
    with open(os.path.join(CENSUS_DIR, "failed.json"), "w") as f:
        json.dump(failed, f, indent=2)
    # master ndjson
    with open(os.path.join(CENSUS_DIR, "census_summary.ndjson"), "w") as f:
        for fn in sorted(os.listdir(PROFILES_DIR)):
            if fn.endswith(".json"):
                f.write(json.dumps(json.load(open(os.path.join(PROFILES_DIR, fn)))) + "\n")
    done = len(streams) - len(todo) + sum(1 for r in results if r.get("ok"))
    log(f"DONE. profiles={done}/{len(streams)} failed={len(failed)} elapsed={time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
