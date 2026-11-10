#!/usr/bin/env python3
"""Run bounded, resumable IRC smoke work and leave durable result artifacts.

Does not overwrite irc/profiles and does not authorize the fleet or rollup gates.
Designed to run under nohup/setsid with stdout/stderr appended to irc/worker.log.
"""
import collections
import datetime as dt
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parents[1]
RESULT_JSON = BASE / "irc/RESULTS.json"
RESULT_MD = BASE / "irc/RESULTS.md"
PID_FILE = BASE / "irc/supervisor.pid"
SMOKE_DIR = BASE / "irc/reprofile_next"
CAMERAS = (
    "IIT_GATE_TIRAHA__Box4", "SALES_TAX_CHAURAHA__PTZ", "ALLENGANJ_PTZ",
    "SAKET_NAGAR_TIRAHA__BOX1", "GAUSHALA_PRATHAM_PTZ", "VANDE_MATRAM__BOX2",
    "KMC_ZONAL_-_4_OFFICE_PTZ", "DARSHAN_PURVA_CHAURAHA__PTZ",
    "GREEN_PARK_CHAURAHA_PTZ", "HARSH_NAGAR_TIRAHA_PTZ",
)
INITIAL_SMOKE = BASE / "irc/staging_profiles/IIT_GATE_TIRAHA__Box4.json"
child = None
started_at = dt.datetime.now(dt.timezone.utc)
terminal_status = "running"


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def log(message):
    print(f"{utc_now()} {message}", flush=True)


def read_json(path):
    try:
        return json.loads(path.read_text())
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return None


def write_atomic(path, text):
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(text)
    os.replace(temp, path)


def profile_records():
    records = []
    for name in CAMERAS:
        row = read_json(SMOKE_DIR / f"{name}.json")
        if row is None and name == "IIT_GATE_TIRAHA__Box4":
            row = read_json(INITIAL_SMOKE)
        if row is not None:
            records.append(row)
    return records


def comparison_records():
    directory = BASE / "irc/qa"
    if not directory.exists():
        return []
    return [row for path in sorted(directory.glob("*.vlm_review.json"))
            if (row := read_json(path)) is not None]


def snapshot(phase, run_status="running"):
    records = profile_records()
    comparisons = comparison_records()
    counts = collections.Counter(row.get("status", "missing") for row in records)
    comparison_counts = collections.Counter(row.get("status", "missing") for row in comparisons)
    elapsed = round(time.monotonic() - START_MONOTONIC, 3)
    legacy = read_json(BASE / "irc/validation_report.json") or {}
    result = {
        "updated_at": utc_now(), "started_at": started_at.isoformat(),
        "phase": phase, "run_status": run_status,
        "scope": "ten-frame staging and independent comparisons; no fleet rollout",
        "human_signoff": False, "ready_for_fleet_reprofile": False,
        "legacy_profiles_untouched": True,
        "smoke_directory": str(SMOKE_DIR.relative_to(BASE)),
        "smoke_counts": dict(counts), "smoke_elapsed_seconds": elapsed,
        "smoke_profiles": records,
        "comparison_counts": dict(comparison_counts),
        "comparisons_expected": len(CAMERAS), "comparisons_received": len(comparisons),
        "comparison_directory": "irc/qa",
        "legacy_contract_audit": legacy.get("counts", {}),
        "pending_gates": [
            "Review revised extraction against ten frames with an image-capable human reviewer",
            "Approve prompt and measured provider reliability before the full 268-frame pass",
            "Build rollup only after camera-profile quality gates pass",
        ],
        "artifacts": {
            "legacy_validation": "irc/validation_report.json",
            "initial_live_smoke": str(INITIAL_SMOKE.relative_to(BASE)),
            "qwen_capability_probe": "irc/staging_models/qwen-vl.probe.json",
            "worker_log": "irc/worker.log",
        },
    }
    write_atomic(RESULT_JSON, json.dumps(result, indent=1) + "\n")
    write_atomic(RESULT_MD, f"""# IRC work results

_Updated: {result['updated_at']} · phase: **{phase}**_

## Bounded staging

|Scope|Result|
|---|---|
|New profile statuses|{json.dumps(dict(counts), sort_keys=True)}|
|Independent comparisons|{len(comparisons)}/{len(CAMERAS)} received: {json.dumps(dict(comparison_counts), sort_keys=True)}|
|Legacy 175 `ok` profiles|All fail the stricter contract; see `irc/validation_report.json`|
|Fleet migration|Not approved or launched|
|Human inventory review|Pending|

- Staging outputs: `irc/reprofile_next/`
- Comparisons: `irc/qa/`
- Worker log: `irc/worker.log`
- Initial bounded Kimi timeout: `irc/staging_profiles/IIT_GATE_TIRAHA__Box4.json`
- Qwen probe: model rejected (HTTP 400); `irc/staging_models/qwen-vl.probe.json`

## Gate state

This is bounded work, not a completed re-profile. No original `irc/profiles/` rows
are overwritten by this worker. The worker retries incomplete staging outputs once
only after at least one fresh successful extraction demonstrates a working response
path. No retries continue indefinitely, and no junction rollup is launched.

Human review of the revised prompt/images and measured provider reliability remain
required before processing all 268 frames. Test output and per-attempt provider
results are in `irc/worker.log` and the per-profile JSON artifacts above.

Stop this supervisor, if still running: `kill "$(cat irc/supervisor.pid)"`.
Monitor it after reconnecting: `tail -f irc/worker.log`.
""")
    return result


def run_command(command, phase):
    global child
    snapshot(phase)
    log(f"START {phase}: {' '.join(command)}")
    with (BASE / "irc/worker.log").open("a", buffering=1) as output:
        child = subprocess.Popen(
            command, cwd=BASE, stdout=output, stderr=subprocess.STDOUT,
            start_new_session=True, close_fds=True)
        code = child.wait()
        child = None
    log(f"END {phase}: exit={code}")
    return code


def stop_handler(signum, _frame):
    raise SystemExit(128 + signum)


def main():
    global terminal_status
    if PID_FILE.exists():
        try:
            existing = int(PID_FILE.read_text().strip())
            os.kill(existing, 0)
        except (ProcessLookupError, ValueError):
            pass
        else:
            raise RuntimeError(f"Another supervisor is already running: {existing}")
    write_atomic(PID_FILE, f"{os.getpid()}\n")
    signal.signal(signal.SIGHUP, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, stop_handler)
    signal.signal(signal.SIGINT, stop_handler)
    snapshot("starting")
    log(f"Supervisor PID {os.getpid()}; bounded smoke frames={len(CAMERAS)}")
    if not os.environ.get("AIRAWAT_API_KEY"):
        raise RuntimeError("AIRAWAT_API_KEY is unavailable to the detached worker")
    code = run_command([sys.executable, "-m", "unittest", "discover",
                        "-s", "irc", "-t", "irc", "-p", "test_*.py", "-v"], "regression_tests")
    if code:
        raise RuntimeError(f"Regression suite failed with exit code {code}; no extraction called")
    snapshot("tests_passed")
    fresh_cameras = [name for name in CAMERAS if name != "IIT_GATE_TIRAHA__Box4"]
    code = run_extraction(fresh_cameras, "staging_nine_frames")
    if code:
        raise RuntimeError(f"Staging extraction failed with exit code {code}")
    records = profile_records()
    if any(row.get("status") == "ok" for row in records):
        incomplete = sorted(
            row["camera"] for row in records
            if row.get("status") in ("invalid", "parse_error", "error"))
        if incomplete:
            run_extraction(incomplete, "one_bounded_recovery_after_success")
    terminal_status = "completed_bounded_work"
    snapshot("awaiting_human_review", run_status=terminal_status)
    log("Bounded work complete. Human review is required; fleet and rollup remain gated.")
    return 0


def run_extraction(cameras, phase):
    return run_command([
        sys.executable, "irc/step3_profile.py", "--camera", *cameras,
        "--out-dir", str(SMOKE_DIR),
    ], phase)


START_MONOTONIC = time.monotonic()

if __name__ == "__main__":
    try:
        exit_code = main()
    except SystemExit as exc:
        terminal_status = f"stopped_exit_{exc.code}"
        raise
    except BaseException as exc:
        terminal_status = f"error_{type(exc).__name__}"
        log(f"SUPERVISOR_ERROR {type(exc).__name__}: {exc}")
        raise
    finally:
        if child is not None:
            log("Stopping the active child process")
            child.terminate()
            try:
                child.wait(timeout=10)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()
        try:
            snapshot(terminal_status, run_status=terminal_status)
        except Exception as report_error:
            log(f"Could not write final results: {type(report_error).__name__}: {report_error}")
        log(f"Supervisor ending: {terminal_status}")
        try:
            PID_FILE.unlink()
        except FileNotFoundError:
            pass
