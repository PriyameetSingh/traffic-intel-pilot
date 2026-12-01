"""Command-line runner for offline crossing-flow analysis."""

import argparse
import csv
import hashlib
import json
import math
import platform
from datetime import datetime
from pathlib import Path
import time

from experiments.crossing_flow import CODE_VERSION
from experiments.crossing_flow.config import load_config
from experiments.crossing_flow.engine import analyze_tracks
from experiments.crossing_flow.flows import build_flow_rows


ARM_FIELDS = [
    "bin_start", "bin_end", "camera_view", "cam", "arm_id", "movement",
    "vehicle_class", "rollup", "config_version", "event_count",
]
TURN_FIELDS = [
    "bin_start", "bin_end", "camera_view", "cam", "entry_arm", "exit_arm",
    "vehicle_class", "rollup", "config_version", "turn_count",
]


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_tracks(path):
    rows = []
    required = {"ts", "cam", "tid", "cls", "conf", "px"}

    def number(value):
        return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)

    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError("row is not an object")
                missing = required.difference(row)
                if missing:
                    raise ValueError(f"missing: {', '.join(sorted(missing))}")
                timestamp = datetime.fromisoformat(row["ts"])
                if timestamp.tzinfo is None or timestamp.utcoffset() is None:
                    raise ValueError("timestamp must include a UTC offset")
                if not isinstance(row["cam"], str) or not row["cam"]:
                    raise ValueError("cam must be a non-empty string")
                if isinstance(row["tid"], bool) or not isinstance(row["tid"], (str, int)):
                    raise ValueError("tid must be a string or integer")
                if not isinstance(row["cls"], str) or not row["cls"]:
                    raise ValueError("cls must be a non-empty string")
                if not number(row["conf"]) or not 0 <= row["conf"] <= 1:
                    raise ValueError("conf must be in [0, 1]")
                if (not isinstance(row["px"], list) or len(row["px"]) != 2 or
                        not all(number(coordinate) for coordinate in row["px"])):
                    raise ValueError("px must contain two finite numbers")
            except (json.JSONDecodeError, TypeError, ValueError) as error:
                raise ValueError(f"track line {line_number}: {error}") from error
            rows.append(row)
    return rows


def _write_jsonl(path, rows):
    with Path(path).open("w", encoding="utf-8", newline="\n") as handle:
        for row in rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")


def _write_csv(path, rows, fieldnames):
    with Path(path).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def _code_hashes():
    root = Path(__file__).parent
    names = ("__init__.py", "config.py", "engine.py", "flows.py", "cli.py", "overlay.py")
    return {name: _sha256(root / name) for name in names if (root / name).exists()}


def main(argv=None):
    parser = argparse.ArgumentParser(description="Analyze existing track JSONL using directed image-space gates")
    parser.add_argument("--tracks", required=True, help="input track JSONL")
    parser.add_argument("--config", required=True, help="validated crossing config JSON")
    parser.add_argument("--output-dir", required=True, help="directory of count artifacts")
    args = parser.parse_args(argv)
    started = time.perf_counter()

    tracks_path = Path(args.tracks)
    config_path = Path(args.config)
    output = Path(args.output_dir)
    output.mkdir(parents=True, exist_ok=True)
    input_sha256 = _sha256(tracks_path)
    config_sha256 = _sha256(config_path)
    config = load_config(config_path)
    rows = _read_tracks(tracks_path)
    if "input_cameras" in config:
        for row in rows:
            if row["cam"] not in config["input_cameras"]:
                raise ValueError(
                    f"camera mismatch: input cam {row['cam']!r} is not in configured "
                    f"input_cameras {config['input_cameras']!r}"
                )
    result = analyze_tracks(rows, config)
    flows = build_flow_rows(result["events"], result["turns"], config)

    artifact_paths = {
        "crossing_events.jsonl": output / "crossing_events.jsonl",
        "arm_flow_5min.csv": output / "arm_flow_5min.csv",
        "turn_flow_15min.csv": output / "turn_flow_15min.csv",
        "incomplete_tracks.jsonl": output / "incomplete_tracks.jsonl",
    }
    _write_jsonl(artifact_paths["crossing_events.jsonl"], result["events"])
    _write_jsonl(artifact_paths["incomplete_tracks.jsonl"], result["incomplete_tracks"])
    _write_csv(artifact_paths["arm_flow_5min.csv"], flows["arm_flow_5min"], ARM_FIELDS)
    _write_csv(artifact_paths["turn_flow_15min.csv"], flows["turn_flow_15min"], TURN_FIELDS)
    output_sha256 = {name: _sha256(path) for name, path in artifact_paths.items()}
    wall_time = max(0.0, time.perf_counter() - started)
    metrics = {
        "schema_version": "1.0",
        "run_status": "ok",
        "code_version": CODE_VERSION,
        "config_version": config["config_version"],
        "camera_view": config["camera_view"],
        "input_file": tracks_path.name,
        "config_file": config_path.name,
        "input_sha256": input_sha256,
        "config_sha256": config_sha256,
        "code_sha256": _code_hashes(),
        "output_sha256": output_sha256,
        "python_version": platform.python_version(),
        "platform": platform.system(),
        "core_engine_dependencies": ["stdlib"],
        "input_rows": len(rows),
        "track_count": len({(row["cam"], str(row["tid"])) for row in rows}),
        "crossing_event_count": len(result["events"]),
        "completed_turn_count": len(result["turns"]),
        "incomplete_track_count": len(result["incomplete_tracks"]),
        "coverage_gap_track_count": sum(bool(record["coverage_gaps"]) for record in result["incomplete_tracks"]),
        "wall_time_seconds": round(wall_time, 6),
        "input_rows_per_second": round(len(rows) / wall_time, 6) if wall_time > 0 else 0.0,
    }
    (output / "run_metrics.json").write_text(
        json.dumps(metrics, sort_keys=True, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
