#!/usr/bin/env python3
"""Day/night camera frame probe for the Kanpur VMS traffic-intel pilot.

Goal: exactly TWO reference frames per camera — one daytime, one nighttime.

Each run (day or night, auto-detected from local time or forced with --mode):
  1. Enumerates enabled cameras from the live VMS postgres DB and decrypts
     RTSP credentials (same method as phase1_census_live.py).
  2. TCP-probes port 554 first (like probe_cameras.py), then grabs ONE frame
     with ffmpeg from reachable cameras.
  3. Stores frames under daynight/frames/<camera_key>/day.jpg|night.jpg.
     A camera that already has a valid frame for the current period is
     SKIPPED — existing good frames are never overwritten.
  4. Appends every newly stored frame to daynight/manifest.jsonl
     (camera id, name, period, capture timestamp, file path).
  5. Prints a run summary (probed / reachable / captured / missing).

Safety: DB access read-only; key read from container env at runtime, never
persisted; ffmpeg connects read-only; short timeouts; no containers touched.

Usage:
  python3 daynight_probe.py                 # auto mode by local time
  python3 daynight_probe.py --mode night    # force night
  python3 daynight_probe.py --limit 10 --workers 16
  python3 daynight_probe.py --day-start 08:00 --day-end 18:00
"""
import argparse
import base64
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "daynight")
FRAMES_DIR = os.path.join(OUT_DIR, "frames")
MANIFEST = os.path.join(OUT_DIR, "manifest.jsonl")

MIN_FRAME_BYTES = 15000          # same validity threshold as phase1_census_live.py
TCP_TIMEOUT = 3.0
FFMPEG_TIMEOUT = 20              # wall-clock cap per ffmpeg call (s)


# ---------------------------------------------------------------- camera list
_key_cache = None
def get_key():
    """AES-256-GCM key = SHA-256(RTSP_ENCRYPTION_KEY) from api container env."""
    global _key_cache
    if _key_cache is None:
        mat = subprocess.run(
            ["docker", "exec", "vms-api-1", "printenv", "RTSP_ENCRYPTION_KEY"],
            capture_output=True, text=True, check=True,
        ).stdout.strip()
        _key_cache = hashlib.sha256(mat.encode()).digest()
    return _key_cache


def decrypt(stored: str) -> str:
    if not stored:
        return ""
    if not stored.startswith("v1:"):
        return stored  # legacy plaintext
    raw = base64.b64decode(stored[3:])
    iv, tag, data = raw[:12], raw[12:28], raw[28:]
    return AESGCM(get_key()).decrypt(iv, data + tag, None).decode()


def get_cameras():
    sql = (
        'SELECT id, name, "rtspUrl", COALESCE(rtsp_username,\'\'), '
        'COALESCE(rtsp_password_ciphertext,\'\') '
        'FROM "Camera" WHERE enabled = true ORDER BY name'
    )
    out = subprocess.run(
        ["docker", "exec", "vms-postgres-1", "psql", "-U", "vms_app", "-d", "vms",
         "-t", "-A", "-F", "\t", "-c", sql],
        timeout=60, capture_output=True, text=True, check=True,
    ).stdout
    cams = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 5:
            continue
        cams.append(dict(id=p[0], name=p[1], url=p[2], user=p[3], cipher=p[4]))
    return cams


def full_rtsp_url(cam):
    sanitized = decrypt(cam["url"])
    password = decrypt(cam["cipher"])
    if not password:
        return sanitized
    m = re.match(r"^(rtsps?://)(.*)$", sanitized)
    if not m:
        return sanitized
    scheme, rest = m.groups()
    return f"{scheme}{quote(cam['user'], safe='')}:{quote(password, safe='')}@{rest}"


def hostport(url):
    """Extract host/port. Splits userinfo at the LAST '@' before the path —
    passwords may contain '@' (the 'Kscl@123' family; see the VMS api's
    parseRtspCredentials in GovVMS/services/api/src/utils/encryption.ts)."""
    m = re.match(r"^(rtsps?://)(.*)$", url)
    if not m:
        return None, None
    rest = m.group(2)
    slash = re.search(r"[/\\?#]", rest)
    authority = rest if slash is None else rest[:slash.start()]
    at = authority.rfind("@")
    hp = authority[at + 1:] if at != -1 else authority
    m2 = re.match(r"^([0-9a-zA-Z.\-]+)(?::(\d+))?$", hp)
    if not m2:
        return None, None
    return m2.group(1), int(m2.group(2) or 554)


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120]


def cam_key(cam) -> str:
    return f"{safe_name(cam['name'])}__{cam['id'][-6:]}"


# ---------------------------------------------------------------- probing
def probe_tcp(host, port):
    s = socket.socket()
    s.settimeout(TCP_TIMEOUT)
    try:
        s.connect((host, port))
        s.close()
        return True, None
    except Exception as e:
        s.close()
        return False, type(e).__name__


def grab_frame(url, path):
    tmp = path + f".tmp{os.getpid()}.jpg"
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp",
        "-timeout", "8000000",
        "-i", url, "-frames:v", "1", "-q:v", "3", "-y", tmp,
    ]
    try:
        subprocess.run(cmd, timeout=FFMPEG_TIMEOUT, capture_output=True)
    except subprocess.TimeoutExpired:
        ok, err = False, "timeout"
    else:
        ok, err = None, None
    if ok is not False and os.path.exists(tmp) and os.path.getsize(tmp) > MIN_FRAME_BYTES:
        os.replace(tmp, path)
        return True, None
    if os.path.exists(tmp):
        os.remove(tmp)
    return False, err or "no_frame_or_small"


def frame_valid(path):
    return os.path.exists(path) and os.path.getsize(path) > MIN_FRAME_BYTES


manifest_lock = threading.Lock()

def process_camera(cam, period):
    """TCP probe then grab one frame; append to manifest on success."""
    key = cam_key(cam)
    target = os.path.join(FRAMES_DIR, key, f"{period}.jpg")
    url = full_rtsp_url(cam)
    host, port = hostport(url)
    if not host:
        return dict(key=key, reachable=False, captured=False, error="bad_url")
    ok, terr = probe_tcp(host, port)
    if not ok:
        return dict(key=key, reachable=False, captured=False, error=terr)
    os.makedirs(os.path.dirname(target), exist_ok=True)
    ok, gerr = grab_frame(url, target)
    if not ok:
        return dict(key=key, reachable=True, captured=False, error=gerr)
    rec = dict(
        camera_id=cam["id"], name=cam["name"], period=period,
        captured_at=dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        path=os.path.relpath(target, BASE),
    )
    with manifest_lock, open(MANIFEST, "a") as f:
        f.write(json.dumps(rec) + "\n")
    return dict(key=key, reachable=True, captured=True, error=None, record=rec)


def parse_hhmm(s):
    h, m = s.split(":")
    return dt.time(int(h), int(m))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["auto", "day", "night"], default="auto")
    ap.add_argument("--day-start", default=os.environ.get("DAY_START", "08:00"))
    ap.add_argument("--day-end", default=os.environ.get("DAY_END", "18:00"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--workers", type=int, default=32)
    args = ap.parse_args()

    now = dt.datetime.now().time()
    day = parse_hhmm(args.day_start) <= now < parse_hhmm(args.day_end)
    period = ("day" if day else "night") if args.mode == "auto" else args.mode
    auto_tag = f" (auto: local {now.strftime('%H:%M')}, day window {args.day_start}-{args.day_end})" \
        if args.mode == "auto" else " (forced)"
    print(f"daynight_probe: period={period}{auto_tag}")

    os.makedirs(FRAMES_DIR, exist_ok=True)
    cams = get_cameras()
    if args.limit:
        cams = cams[:args.limit]
    print(f"cameras enumerated: {len(cams)}")

    # end goal: exactly 2 frames per camera (day+night) — skip period we have
    todo, already = [], 0
    for c in cams:
        t = os.path.join(FRAMES_DIR, cam_key(c), f"{period}.jpg")
        if frame_valid(t):
            already += 1
        else:
            todo.append(c)
    print(f"already have valid {period} frame: {already}; to probe now: {len(todo)}")

    t0 = time.time()
    results = []
    with cf.ThreadPoolExecutor(max_workers=args.workers) as ex:
        for i, r in enumerate(ex.map(lambda c: process_camera(c, period), todo), 1):
            results.append(r)
            if i % 50 == 0:
                print(f"  {i}/{len(todo)} ({time.time()-t0:.0f}s)")

    reachable = sum(1 for r in results if r["reachable"])
    captured = [r for r in results if r["captured"]]
    err_hist = {}
    for r in results:
        if not r["captured"] and r["error"]:
            err_hist[r["error"]] = err_hist.get(r["error"], 0) + 1

    # still-missing counts across the whole (possibly --limit'ed) list
    missing_day = missing_night = 0
    for c in cams:
        d = os.path.join(FRAMES_DIR, cam_key(c))
        if not frame_valid(os.path.join(d, "day.jpg")):
            missing_day += 1
        if not frame_valid(os.path.join(d, "night.jpg")):
            missing_night += 1

    print(json.dumps({
        "period": period,
        "cameras_in_list": len(cams),
        "skipped_already_have": already,
        "probed": len(results),
        "tcp_reachable": reachable,
        f"frames_captured_{period}": len(captured),
        "errors": err_hist,
        "still_missing": {"day": missing_day, "night": missing_night},
        "elapsed_s": round(time.time() - t0, 1),
        "manifest": os.path.relpath(MANIFEST, BASE),
    }, indent=2))


if __name__ == "__main__":
    sys.exit(main())
