#!/usr/bin/env python3
"""Phase 1 camera census — LIVE RTSP snapshots + VLM intelligence profile.

For every enabled camera in the live VMS DB: decrypt the RTSP credentials
(replicating the API's resolveFullRtspUrl AES-256-GCM format), snapshot one
frame with ffmpeg, then profile it with the kimi-k2.6 VLM.

Safety:
  - DB access is read-only.
  - The RTSP key is read from the vms-api-1 container env at runtime and never
    printed or written to disk.
  - ffmpeg connects read-only to cameras.
  - Secrets never logged: only camera names/ids and error classes.

Usage:
  python3 phase1_census_live.py [--workers-snap 8] [--workers-vlm 4] [--limit N]
Output:
  census/frames/<safe>.jpg, census/profiles/<safe>.json,
  census/failed.json, census/census_summary.ndjson
"""
import argparse
import base64
import concurrent.futures as cf
import hashlib
import json
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from urllib.parse import quote

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

BASE = os.path.dirname(os.path.abspath(__file__))
CENSUS_DIR = os.path.join(BASE, "census")
FRAMES_DIR = os.path.join(CENSUS_DIR, "frames")
PROFILES_DIR = os.path.join(CENSUS_DIR, "profiles")

API_URL = "https://llm.airawat.org/v1/chat/completions"
MODEL = os.environ.get("VLM_MODEL", "kimi-k2.6")

PROMPT_FILE = os.path.join(BASE, "census_prompt.txt")


def get_cameras():
    """Read-only camera list via psql inside the postgres container."""
    sql = (
        'SELECT id, name, "rtspUrl", COALESCE(rtsp_username,\'\'), '
        'COALESCE(rtsp_password_ciphertext,\'\'), lat, lng, ward, zone '
        'FROM "Camera" WHERE enabled = true ORDER BY name'
    )
    out = subprocess.run(
        ["docker", "exec", "vms-postgres-1", "psql", "-U", "vms_app", "-d", "vms",
         "-t", "-A", "-F", "\t", "-c", sql],
        timeout=60, capture_output=True, text=True, check=True,
    ).stdout
    cams = []
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) < 9:
            continue
        cid, name, url, user, cipher, lat, lng, ward, zone = parts[:9]
        cams.append(dict(id=cid, name=name, url=url, user=user, cipher=cipher,
                         lat=lat, lng=lng, ward=ward, zone=zone, status="enabled"))
    return cams


_key_cache = None
def get_key():
    """AES-256-GCM key derived from RTSP_ENCRYPTION_KEY (SHA-256), read from the
    api container env. Never logged."""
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


def safe_name(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_")[:120]


def cam_key(cam) -> str:
    """Unique output key: sanitized name + short id suffix (names can duplicate)."""
    return f"{safe_name(cam['name'])}__{cam['id'][-6:]}"


def grab_frame(url, path):
    cmd = [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-rtsp_transport", "tcp",
        "-timeout", "8000000",
        "-i", url, "-frames:v", "1", "-q:v", "3", "-y", path,
    ]
    try:
        subprocess.run(cmd, timeout=30, capture_output=True)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    if os.path.exists(path) and os.path.getsize(path) > 15000:
        return True, None
    return False, "no_frame_or_small"


def extract_json(text: str):
    for m in re.finditer(re.escape('"scene_summary"'), text):
        start = text.rfind("{", 0, m.start())
        while start != -1:
            depth, in_str, esc = 0, False, False
            endpos = -1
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
                        endpos = i
                        break
            if endpos != -1:
                try:
                    return json.loads(text[start:endpos + 1])
                except Exception:
                    pass
            start = text.rfind("{", 0, start)
    return None


def vlm_profile(frame_path):
    key = os.environ["AIRAWAT_API_KEY"]
    b64 = base64.b64encode(open(frame_path, "rb").read()).decode()
    prompt = open(PROMPT_FILE).read()
    payload = {
        "model": MODEL,
        "messages": [{"role": "user", "content": [
            {"type": "text", "text": prompt},
            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{b64}"}},
        ]}],
        "temperature": 0.1,
        "max_tokens": 8000,
    }
    req = urllib.request.Request(
        API_URL, data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        resp = json.load(r)
    text = resp["choices"][0]["message"]["content"]
    return extract_json(text), resp.get("usage", {}), text


printlock = threading.Lock()
def log(msg):
    with printlock:
        print(msg, flush=True)


def do_vlm(cam):
    sname = safe_name(cam["name"])
    frame_path = os.path.join(FRAMES_DIR, sname + ".jpg")
    raw = ""
    for attempt in (1, 2):
        try:
            parsed, usage, raw = vlm_profile(frame_path)
        except Exception as e:
            if attempt == 2:
                return {"name": cam["name"], "stage": "vlm", "error": f"{type(e).__name__}: {e}"[:200]}
            time.sleep(15)
            continue
        if parsed is not None:
            parsed.update(
                _camera_id=cam["id"], _camera_name=cam["name"],
                _lat=cam["lat"], _lng=cam["lng"], _ward=cam["ward"], _zone=cam["zone"],
                _frame=os.path.basename(frame_path),
                _captured_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                _model=MODEL, _usage=usage,
            )
            with open(os.path.join(PROFILES_DIR, sname + ".json"), "w") as f:
                json.dump(parsed, f, indent=2)
            return {"name": cam["name"], "ok": True}
        time.sleep(5)
    if raw:
        with open(os.path.join(PROFILES_DIR, sname + ".json.raw"), "w") as f:
            f.write(raw[-4000:])
    return {"name": cam["name"], "stage": "vlm", "error": "unparsable response"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers-vlm", type=int, default=4)
    ap.add_argument("--workers-snap", type=int, default=8)
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--skip-snapshot", action="store_true", help="reuse existing frames")
    args = ap.parse_args()

    os.makedirs(FRAMES_DIR, exist_ok=True)
    os.makedirs(PROFILES_DIR, exist_ok=True)

    cams = get_cameras()
    if args.limit:
        cams = cams[: args.limit]
    todo = [c for c in cams if not os.path.exists(os.path.join(PROFILES_DIR, safe_name(c["name"]) + ".json"))]
    log(f"cameras: {len(cams)} enabled, {len(todo)} to process")

    fail_meta = []
    t0 = time.time()

    if not args.skip_snapshot:
        with cf.ThreadPoolExecutor(max_workers=args.workers_snap) as ex:
            fut = {}
            for c in todo:
                try:
                    url = full_rtsp_url(c)
                except Exception as e:
                    fail_meta.append({"name": c["name"], "stage": "decrypt", "error": type(e).__name__})
                    continue
                fut[ex.submit(grab_frame, url, os.path.join(FRAMES_DIR, safe_name(c["name"]) + ".jpg"))] = c
            snapped = []
            snap_failed = list(fail_meta)
            for i, f in enumerate(cf.as_completed(fut), 1):
                c = fut[f]
                ok, err = f.result()
                (snapped if ok else snap_failed).append((c, err))
                if i % 25 == 0:
                    log(f"[snap] {i}/{len(fut)} done, {len(snap_failed)} failed, {time.time()-t0:.0f}s")
        log(f"[snap] complete: {len(snapped)} ok, {len(snap_failed)} failed, {time.time()-t0:.0f}s")
        # error records only (no URLs)
        snap_failed_records = [{"name": c["name"], "stage": "snapshot", "error": e} for c, e in snap_failed]
    else:
        snapped = [(c, None) for c in todo if os.path.exists(os.path.join(FRAMES_DIR, safe_name(c["name"]) + ".jpg"))]
        snap_failed_records = []

    streams_ok = [c for c, _ in snapped]
    results = list(snap_failed_records)
    with cf.ThreadPoolExecutor(max_workers=args.workers_vlm) as ex:
        fut = {ex.submit(do_vlm, c): c for c in streams_ok}
        for i, f in enumerate(cf.as_completed(fut), 1):
            r = f.result()
            results.append(r)
            if i % 10 == 0 or r.get("ok"):
                log(f"[vlm] {i}/{len(streams_ok)} done, ok={sum(1 for x in results if x.get('ok'))}, {time.time()-t0:.0f}s")

    failed = [r for r in results if not r.get("ok") and not r.get("skipped")]
    with open(os.path.join(CENSUS_DIR, "failed.json"), "w") as f:
        json.dump(failed, f, indent=2)
    with open(os.path.join(CENSUS_DIR, "census_summary.ndjson"), "w") as f:
        for fn in sorted(os.listdir(PROFILES_DIR)):
            if fn.endswith(".json"):
                f.write(json.dumps(json.load(open(os.path.join(PROFILES_DIR, fn)))) + "\n")
    n_ok = sum(1 for r in results if r.get("ok"))
    log(f"DONE. profiles={n_ok}/{len(cams)} failed={len(failed)} elapsed={time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
