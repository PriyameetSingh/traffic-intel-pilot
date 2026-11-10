#!/usr/bin/env python3
"""E0 — pilot-side recording capture for the Kanpur traffic-intel pilot.

Why this exists: the VMS rtsp-recorder has no usable backfill for the pilot
junctions (IIT GATE TIRAHA rows are purge-deleted; retention ~hours-days; only
MOTI JHEEL streams record today). So E0 = we record the pilot cameras
ourselves, live, into pilot storage. Read-only consumers of the public RTSP
feeds — zero writes to the VMS DB or VMS volumes.

Design:
  - Enumerates pilot cameras from the live VMS DB (read-only), filtered by a
    name LIKE pattern or explicit IDs; decrypts RTSP creds the same way as
    phase1_census_live.py / daynight_probe.py (key from container env at
    runtime, NEVER persisted).
  - TCP-probes :554 first; starts one ffmpeg per reachable camera with the
    codec COPIED (cheap; E1 decodes later at the pilot fps, so the master
    keeps the camera's native rate), segmented into N-second .ts files.
  - Manifest (append-only JSONL) records per segment: sanitized URL, file,
    size, and CAPTURE-HOST WALL-CLOCK at segment open/close. Cross-arm sync
    uses the host clock only (mo camera NTP trust); 5-min analytics bins make
    ~1 s wall-clock jitter irrelevant.
  - Passwords are never written to the manifest or filenames; the only place
    the full URL exists is the live ffmpeg process cmdline (same exposure the
    VMS recorder accepts).

Safety: all writes land under e0_capture/ inside this repo; DB read-only;
no containers touched; camera count is tiny (a junction, not the fleet).

Usage:
  python3 e0_capture.py --like "IIT GATE TIRAHA %" --minutes 180
  python3 e0_capture.py --ids cmty6jm0n005vo3fiapcv96vl --minutes 30 --segment-time 300
"""
import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE = os.path.dirname(os.path.abspath(__file__))
OUT_DIR = os.path.join(BASE, "e0_capture")
MANIFEST = os.path.join(OUT_DIR, "manifest.jsonl")

TCP_TIMEOUT = 3.0

STOP = threading.Event()
manifest_lock = threading.Lock()


# ------------------------------------------------------------ credentials/db
_key_cache = None
def get_key():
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
        return stored
    raw = base64.b64decode(stored[3:])
    iv, tag, data = raw[:12], raw[12:28], raw[28:]
    return AESGCM(get_key()).decrypt(iv, data + tag, None).decode()


def get_cameras(like, ids):
    cond = '("name" ILIKE %s)' % ("'" + like.replace("'", "''") + "'") if like \
        else '(id = ANY(ARRAY[%s]))' % ",".join("'%s'" % i.replace("'", "''") for i in ids)
    sql = (
        'SELECT id, name, "rtspUrl", COALESCE(rtsp_username,\'\'), '
        'COALESCE(rtsp_password_ciphertext,\'\'), enabled '
        f'FROM "Camera" WHERE {cond} ORDER BY name'
    )
    out = subprocess.run(
        ["docker", "exec", "vms-postgres-1", "psql", "-U", "vms_app", "-d", "vms",
         "-t", "-A", "-F", "\t", "-c", sql],
        timeout=60, capture_output=True, text=True, check=True,
    ).stdout
    cams = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) < 6:
            continue
        cams.append(dict(id=p[0], name=p[1], url=p[2], user=p[3], cipher=p[4],
                         enabled=(p[5] == "t")))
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


def probe_tcp(host, port):
    s = socket.socket()
    s.settimeout(TCP_TIMEOUT)
    try:
        s.connect((host, port))
        return True
    except Exception:
        return False
    finally:
        s.close()


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120]


def cam_key(cam) -> str:
    return f"{safe_name(cam['name'])}__{cam['id'][-6:]}"


# ------------------------------------------------------------- capture worker
def wall_now():
    return dt.datetime.now().astimezone().isoformat(timespec="milliseconds")


def add_manifest(rec):
    with manifest_lock, open(MANIFEST, "a") as f:
        f.write(json.dumps(rec) + "\n")


def capture_camera(cam, window_dir, deadline, segment_time):
    """One ffmpeg per camera, segmented copy-codec recording until deadline
    or STOP, WITH RECONNECT: cameras on this fleet stall frequently (~50-60%
    offline at any time), an 8 s I/O stall kills ffmpeg, so respawn it with
    backoff and CONTINUE segment numbering. Every death/restart is logged to
    the manifest — the stall timeline itself is a flakiness metric."""
    key = cam_key(cam)
    url = full_rtsp_url(cam)
    cdir = os.path.join(window_dir, key)
    os.makedirs(cdir, exist_ok=True)
    add_manifest(dict(camera_id=cam["id"], name=cam["name"], kind="stream_start",
                      wall=wall_now(), dir=os.path.relpath(cdir, BASE)))

    seen, closed_segs = {}, set()
    attempt = 0
    while not STOP.is_set() and (not deadline or time.time() < deadline):
        existing = [f for f in os.listdir(cdir) if f.endswith(".ts")]
        n = len(existing)
        attempt += 1
        cmd = [
            "ffmpeg", "-hide_banner", "-loglevel", "warning",
            "-rtsp_transport", "tcp", "-timeout", "8000000",
            "-i", url,
            "-c", "copy", "-an",
            "-f", "segment", "-segment_time", str(segment_time),
            "-segment_start_number", str(n),
            "-reset_timestamps", "1", "-strftime", "0",
            os.path.join(cdir, "seg_%04d.ts"),
        ]
        if attempt > 1:
            add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                              kind="stream_reconnect", attempt=attempt,
                              wall=wall_now(), resume_at_segment=n))
        proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
        proc_dead = None
        while True:
            if proc.poll() is not None and proc_dead is None:
                proc_dead = time.time()
                add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                                  kind="stream_died", wall=wall_now(),
                                  rc=proc.returncode, attempt=attempt))
            if STOP.is_set() or (deadline and time.time() >= deadline):
                break
            if proc_dead is not None:
                break
            # wall-clock bound segments
            try:
                files = sorted(f for f in os.listdir(cdir) if f.endswith(".ts"))
            except FileNotFoundError:
                files = []
            for f in files:
                p = os.path.join(cdir, f)
                if f not in seen:
                    seen[f] = wall_now()
                    add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                                      kind="segment_open", file=f,
                                      wall=seen[f]))
                elif len(files) > 1 and f != files[-1] and f not in closed_segs:
                    closed_segs.add(f)
                    add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                                      kind="segment_close", file=f,
                                      wall=wall_now(),
                                      size_bytes=os.path.getsize(p)))
            time.sleep(2.0)
        # stop or deadline: terminate if still running
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
        if STOP.is_set() or (deadline and time.time() >= deadline):
            break
        # reconnect backoff
        wait_s = min(5 * attempt, 60) + 5
        t_end = time.time() + wait_s
        while not STOP.is_set() and time.time() < t_end:
            if deadline and time.time() >= deadline:
                break
            time.sleep(1.0)

    for f in sorted(x for x in os.listdir(cdir) if x.endswith(".ts")):
        if f not in closed_segs:
            add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                              kind="segment_close", file=f, wall=wall_now(),
                              size_bytes=os.path.getsize(os.path.join(cdir, f))))
    add_manifest(dict(camera_id=cam["id"], name=cam["name"],
                      kind="stream_stop", wall=wall_now(), attempts=attempt))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--like", default='IIT GATE TIRAHA %',
                    help="SQL ILIKE pattern on Camera.name")
    ap.add_argument("--ids", nargs="*", default=None,
                    help="explicit camera IDs (overrides --like)")
    ap.add_argument("--minutes", type=float, default=180)
    ap.add_argument("--segment-time", type=int, default=300)
    ap.add_argument("--probe-only", action="store_true")
    args = ap.parse_args()

    os.makedirs(OUT_DIR, exist_ok=True)
    cams = get_cameras(args.like if not args.ids else None, args.ids)
    print(f"cameras matched: {len(cams)}")
    for c in cams:
        print(f"  {'enabled' if c['enabled'] else 'DISABLED':8} {c['id']}  {c['name']}")

    live = []
    for c in cams:
        u = full_rtsp_url(c)
        host, port = hostport(u)
        ok = bool(host) and probe_tcp(host, port)
        print(f"  tcp {host}:{port} -> {'OK' if ok else 'FAIL':4}  {c['name']}")
        if ok:
            live.append(c)

    if args.probe_only or not live:
        print(json.dumps({"matched": len(cams), "reachable": len(live)}, indent=2))
        return 0

    window = dt.datetime.now().astimezone().strftime("%Y%m%dT%H%M%S%z")
    window_dir = os.path.join(OUT_DIR, window)
    os.makedirs(window_dir)
    deadline = time.time() + args.minutes * 60
    add_manifest(dict(kind="window_open", wall=wall_now(),
                      window=os.path.relpath(window_dir, BASE),
                      minutes=args.minutes, cams=[c["id"] for c in live]))

    def _sig(*_):
        STOP.set()
    signal.signal(signal.SIGINT, _sig)
    signal.signal(signal.SIGTERM, _sig)

    threads = [threading.Thread(target=capture_camera,
                                args=(c, window_dir, deadline, args.segment_time),
                                daemon=True)
               for c in live]
    for t in threads:
        t.start()
    print(f"capturing {len(live)} streams for up to {args.minutes} min "
          f"-> {os.path.relpath(window_dir, BASE)} (Ctrl-C to stop early)")
    t0 = time.time()
    while any(t.is_alive() for t in threads) and not STOP.is_set():
        time.sleep(3)
    for t in threads:
        t.join(timeout=20)

    add_manifest(dict(kind="window_close", wall=wall_now()))
    total = sum(os.path.getsize(os.path.join(dp, f))
                for dp, _, fs in os.walk(window_dir) for f in fs)
    nseg = sum(1 for dp, _, fs in os.walk(window_dir)
               for f in fs if f.endswith(".ts"))
    print(json.dumps({
        "window": os.path.relpath(window_dir, BASE),
        "streams": len(live), "segments": nseg,
        "bytes": total, "elapsed_s": round(time.time() - t0, 1),
        "manifest": os.path.relpath(MANIFEST, BASE),
    }, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
