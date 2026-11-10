#!/usr/bin/env python3
"""IRC re-profile pass over banked census frames.

Successful output means parsed and contract-valid, not visually approved.
Resume requires the same prompt hash and a valid existing profile. Invalid
responses are retried across both models and retained, including full raw text.
"""
import argparse
import concurrent.futures as cf
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import sys
import threading
import time

BASE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BASE / "audit"))
import step2_vlm

from profile_validation import SCHEMA_PATH, frame_size, semantic_warnings, validate_profile

PROMPT_PATH = Path(__file__).with_name("irc_profile_prompt.txt")
PROMPT = PROMPT_PATH.read_text()
PROMPT_SHA256 = hashlib.sha256(PROMPT.encode()).hexdigest()
IN_DIR = BASE / "census/frames"
OUT_DIR = BASE / "irc/profiles"
OUT_DIR.mkdir(parents=True, exist_ok=True)
MAX_TOKENS = 24000

LOCK = threading.Lock()
stats = {"ok": 0, "invalid": 0, "parse_error": 0, "error": 0, "skipped": 0,
         "warning_profiles": 0}


def save_result(path, row):
    tmp = path.with_suffix(".json.tmp")
    with LOCK:
        tmp.write_text(json.dumps(row, indent=1))
        os.replace(tmp, path)


def one(path):
    path = Path(path)
    key = path.stem
    out = OUT_DIR / f"{key}.json"
    if out.exists():
        try:
            previous = json.loads(out.read_text())
        except (OSError, json.JSONDecodeError):
            previous = {}
        if previous.get("status") == "ok" and previous.get("prompt_sha256") == PROMPT_SHA256:
            if not validate_profile(previous.get("profile"), frame_size(path)):
                with LOCK:
                    stats["skipped"] += 1
                return key, "skipped"
    cap = dt.datetime.fromtimestamp(
        path.stat().st_mtime, dt.timezone(dt.timedelta(hours=5, minutes=30))).isoformat()
    started = time.monotonic()
    metadata = {}
    frame = {"path": str(path.relative_to(BASE))}
    try:
        dimensions = frame_size(path)
        frame.update(width=dimensions[0], height=dimensions[1])
        prompt = (f"{PROMPT}\nINPUT_FRAME_PIXEL_SIZE: "
                  f"width={dimensions[0]}, height={dimensions[1]}.\n")
        model, parsed, raw = step2_vlm.call_vlm(
            prompt, str(path), retries=1, max_tok=MAX_TOKENS,
            response_format={"type": "json_object"}, strict_json=True,
            response_check=lambda candidate: validate_profile(candidate, dimensions),
            metadata=metadata)
    except step2_vlm.Blocked:
        raise
    except Exception as error:
        row = {
            "camera": key, "capture_time": cap, "model": None, "status": "error",
            "profile": None, "error": str(error)[:300],
        }
    else:
        errors = validate_profile(parsed, dimensions)
        warnings = semantic_warnings(parsed)
        status = "parse_error" if not isinstance(parsed, dict) else (
            "invalid" if errors else "ok")
        row = {
            "camera": key, "capture_time": cap, "model": model, "status": status,
            "profile": parsed if isinstance(parsed, dict) else None,
            "review_status": "pending" if status == "ok" else "not_eligible",
        }
        if errors:
            row["validation_errors"] = errors
        if warnings:
            row["semantic_warnings"] = warnings
        if status != "ok":
            row["raw_response"] = raw
        with LOCK:
            stats[status] += 1
            if warnings:
                stats["warning_profiles"] += 1
    row.update(
        schema=SCHEMA_PATH.name, prompt_sha256=PROMPT_SHA256,
        response=metadata, latency_seconds=round(time.monotonic() - started, 3),
        extracted_at=dt.datetime.now(dt.timezone.utc).isoformat(), frame=frame)
    save_result(out, row)
    with LOCK:
        if row["status"] == "error":
            stats["error"] += 1
    return key, row["status"]


def main(argv=None):
    global OUT_DIR

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", nargs="+", metavar="NAME",
                        help="only these frame/profile basenames; no suffix needed")
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR,
                        help="output directory (default: irc/profiles)")
    args = parser.parse_args(argv)
    frames = sorted(
        path for path in IN_DIR.iterdir()
        if path.suffix.lower() in (".jpg", ".jpeg", ".png"))
    if args.camera:
        requested = set(args.camera)
        available = {path.stem: path for path in frames}
        missing = requested - available.keys()
        if missing:
            parser.error(f"unknown camera/frame basename(s): {', '.join(sorted(missing))}")
        frames = [available[name] for name in sorted(requested)]
    OUT_DIR = args.out_dir
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    print(f"frames={len(frames)}")
    t0 = time.monotonic()
    with cf.ThreadPoolExecutor(max_workers=step2_vlm.WORKERS) as pool:
        futures = [pool.submit(one, path) for path in frames]
        try:
            for i, future in enumerate(cf.as_completed(futures), 1):
                key, status = future.result()
                if i % 20 == 0:
                    print(f"  {i}/{len(frames)} ({stats}) elapsed={int(time.monotonic()-t0)}s", flush=True)
        except BaseException:
            for future in futures:
                future.cancel()
            raise
    print(f"DONE elapsed={int(time.monotonic()-t0)}s {stats}")


if __name__ == "__main__":
    main()
