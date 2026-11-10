#!/usr/bin/env python3
"""IRC re-profile pass — F-item extraction over banked census frames.

Reads every still in census/frames/*.jpg, sends it through the airawat VLM with
irc/irc_profile_prompt.txt, writes irc/profiles/<camera_key>.json:
  {camera, capture_time, model, status: ok|parse_error, profile: <dict>, raw_tail?}

Machinery is imported from audit/step2_vlm.py (retry/backoff/blocked/5-worker cap,
resume via existing outputs). OH: ~268 frames ~= 2-2.5 h at 5-concurrency.
"""
import concurrent.futures as cf, datetime as dt, json, os, sys, threading, time

BASE = "/home/iitk-user/dev/traffic-intel-pilot"
sys.path.insert(0, os.path.join(BASE, "audit"))
import step2_vlm  # call_vlm, tail_json, MAX_TOK_FRAME, WORKERS

PROMPT = open(os.path.join(BASE, "irc", "irc_profile_prompt.txt")).read()
IN_DIR = os.path.join(BASE, "census", "frames")
OUT_DIR = os.path.join(BASE, "irc", "profiles")
os.makedirs(OUT_DIR, exist_ok=True)

lock = threading.Lock()
stats = {"ok": 0, "parse_error": 0, "error": 0, "skipped": 0}

def one(path):
    key = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(OUT_DIR, key + ".json")
    if os.path.exists(out):
        try:
            prev = json.load(open(out))
            if prev.get("status") == "ok" and prev.get("profile"):
                with lock: stats["skipped"] += 1
                return key, "skipped"
        except Exception:
            pass
    cap = dt.datetime.fromtimestamp(
        os.lstat(path).st_mtime, dt.timezone(dt.timedelta(hours=5, minutes=30))).isoformat()
    try:
        model, parsed, raw = step2_vlm.call_vlm(
            PROMPT, path, max_tok=24000)  # IRC envelope is large; 16k still clips verbose frames
    except step2_vlm.Blocked:
        raise
    except Exception as e:
        row = {"camera": key, "capture_time": cap, "status": "error",
               "error": str(e)[:300]}
        with lock: stats["error"] += 1
    else:
        ok = isinstance(parsed, dict) and isinstance(parsed.get("view_meta"), dict)
        row = {"camera": key, "capture_time": cap, "model": model,
               "status": "ok" if ok else "parse_error",
               "profile": parsed if ok else None}
        if not ok:
            row["raw_tail"] = raw[-600:]
        with lock: stats[ok and "ok" or "parse_error"] += 1
    with lock:
        tmp = out + ".tmp"
        with open(tmp, "w") as f:
            json.dump(row, f, indent=1)
        os.replace(tmp, out)
    return key, row["status"]

def main():
    frames = sorted(
        os.path.join(IN_DIR, f) for f in os.listdir(IN_DIR)
        if f.lower().endswith((".jpg", ".jpeg", ".png")))
    print(f"frames={len(frames)}")
    t0 = time.time()
    with cf.ThreadPoolExecutor(max_workers=step2_vlm.WORKERS) as ex:
        futs = [ex.submit(one, p) for p in frames]
        for i, fu in enumerate(cf.as_completed(futs), 1):
            key, status = fu.result()  # Blocked propagates -> abort, partial on disk
            if i % 20 == 0:
                print(f"  {i}/{len(frames)} ({stats}) elapsed={int(time.time()-t0)}s", flush=True)
    print(f"DONE elapsed={int(time.time()-t0)}s {stats}")

if __name__ == "__main__":
    main()
