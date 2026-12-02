"""Audit E0 capture coverage from the append-only recorder manifest."""

import datetime as dt
import json
from pathlib import Path, PurePosixPath


def _wall(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("manifest wall timestamps must include a timezone")
    return parsed


def _iso(value):
    return value.isoformat()


def _seconds(start, end):
    return max(0.0, (end - start).total_seconds())


def audit_manifest(manifest_path):
    """Return closed-segment coverage, keeping each stream's full directory.

    A stream_start is the only row carrying the directory.  Later rows inherit
    the latest stream for their camera, which is essential when windows
    interleave in the manifest.
    """
    windows = []
    open_windows = []
    latest_streams = {}
    warnings = []
    with Path(manifest_path).open(encoding="utf-8") as handle:
        rows = (json.loads(line) for line in handle if line.strip())
        for line_number, row in enumerate(rows, 1):
            kind = row.get("kind")
            if kind == "window_open":
                window = {
                    "window": row["window"],
                    "window_open": row["wall"],
                    "actual_close": None,
                    "planned_minutes": row["minutes"],
                    "cameras": [],
                    "_open": _wall(row["wall"]),
                }
                windows.append(window)
                open_windows.append(window)
            elif kind == "window_close":
                if open_windows:
                    window = open_windows.pop()
                    window["actual_close"] = row["wall"]
                else:
                    warnings.append({"line": line_number, "reason": "window_close_without_open"})
                continue
            elif kind == "stream_start":
                directory = PurePosixPath(row["dir"])
                window_name = str(directory.parent)
                matches = [w for w in windows if w["window"] == window_name]
                if not matches:
                    warnings.append({"line": line_number, "reason": "stream_directory_has_no_window", "dir": row["dir"]})
                    continue
                camera = {
                    "camera_id": row["camera_id"],
                    "camera_name": row.get("name"),
                    "camera_view": directory.name,
                    "stream_dir": str(directory),
                    "stream_started_at": row["wall"],
                    "closed_segments": [],
                    "unclosed_segments": [],
                    "stream_deaths": [],
                    "stream_reconnects": [],
                    "_open_segments": {},
                }
                matches[-1]["cameras"].append(camera)
                latest_streams[row["camera_id"]] = camera
            elif kind in {"segment_open", "segment_close"}:
                camera = latest_streams.get(row.get("camera_id"))
                if camera is None:
                    warnings.append({"line": line_number, "reason": "segment_without_stream_start", "file": row.get("file")})
                    continue
                path = str(PurePosixPath(camera["stream_dir"]) / row["file"])
                if kind == "segment_open":
                    camera["_open_segments"][row["file"]] = {
                        "path": path,
                        "wall_open": row["wall"],
                        "_open_dt": _wall(row["wall"]),
                    }
                else:
                    segment = camera["_open_segments"].pop(row["file"], None)
                    if segment is None:
                        warnings.append({"line": line_number, "reason": "segment_close_without_open", "path": path})
                        continue
                    close_dt = _wall(row["wall"])
                    segment.update({
                        "wall_close": row["wall"],
                        "wall_duration_seconds": _seconds(segment["_open_dt"], close_dt),
                        "size_bytes": row.get("size_bytes"),
                    })
                    camera["closed_segments"].append(segment)
            elif kind in {"stream_died", "stream_reconnect", "stream_stop"}:
                camera = latest_streams.get(row.get("camera_id"))
                if camera is None:
                    warnings.append({"line": line_number, "reason": "stream_event_without_stream_start"})
                elif kind == "stream_died":
                    camera["stream_deaths"].append(row)
                elif kind == "stream_reconnect":
                    camera["stream_reconnects"].append(row)

    for window in windows:
        planned_close = window["_open"] + dt.timedelta(minutes=window["planned_minutes"])
        window["planned_close"] = _iso(planned_close)
        window["planned_duration_seconds"] = _seconds(window["_open"], planned_close)
        for camera in window["cameras"]:
            camera["planned_open"] = window["window_open"]
            camera["planned_close"] = window["planned_close"]
            camera["planned_duration_seconds"] = window["planned_duration_seconds"]
            camera["unclosed_segments"] = sorted(
                camera.pop("_open_segments").values(), key=lambda item: item["path"]
            )
            intervals = sorted(
                ((max(s["_open_dt"], window["_open"]), min(_wall(s["wall_close"]), planned_close))
                 for s in camera["closed_segments"]),
                key=lambda pair: pair[0],
            )
            merged = []
            for start, end in intervals:
                if end <= start:
                    continue
                if merged and start <= merged[-1][1]:
                    merged[-1][1] = max(merged[-1][1], end)
                else:
                    merged.append([start, end])
            camera["closed_segment_union_seconds"] = round(
                sum(_seconds(start, end) for start, end in merged), 6
            )
            camera["coverage_ratio"] = (
                camera["closed_segment_union_seconds"] / camera["planned_duration_seconds"]
                if camera["planned_duration_seconds"] else 0.0
            )
            gaps = []
            cursor = window["_open"]
            for start, end in merged:
                if start > cursor:
                    gaps.append((cursor, start))
                cursor = max(cursor, end)
            if cursor < planned_close:
                gaps.append((cursor, planned_close))
            camera["gaps"] = [
                {"start": _iso(start), "end": _iso(end), "duration_seconds": _seconds(start, end)}
                for start, end in gaps
            ]
            for segment in camera["closed_segments"]:
                segment.pop("_open_dt", None)
            for segment in camera["unclosed_segments"]:
                segment.pop("_open_dt", None)
    for window in windows:
        window.pop("_open", None)
    return {
        "schema_version": "junction-coverage-audit-v1",
        "manifest_path": str(manifest_path),
        "windows": windows,
        "warnings": warnings,
    }
