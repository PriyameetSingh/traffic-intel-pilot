"""Timestamp-to-media review evidence (implemented test-first)."""

import subprocess

from .coverage import _wall


def probe_media_duration(path, runner=None):
    run = runner or subprocess.run
    try:
        result = run(
            [
                "ffprobe", "-v", "error", "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1", str(path),
            ],
            capture_output=True, text=True, check=True, timeout=30,
        )
        duration = float(result.stdout.strip())
    except (OSError, subprocess.SubprocessError, TypeError, ValueError):
        return None
    return duration if duration > 0 else None


def map_timestamps(records, audit, tolerance_seconds=2.0, duration_provider=None):
    """Map wall timestamps to closed segments for human video review only."""
    segments = []
    for window in audit.get("windows", []):
        for camera in window.get("cameras", []):
            for segment in camera.get("closed_segments", []):
                segments.append((window, camera, segment))
    segments.sort(key=lambda item: (item[2]["wall_open"], item[2]["path"]))
    durations = {}
    results = []
    for source_index, record in enumerate(records):
        timestamp_value = record.get("ts")
        if timestamp_value is None:
            timestamp_value = record.get("observed_crossing", {}).get("timestamp")
        timestamp = _wall(timestamp_value)
        candidates = []
        for window, camera, segment in segments:
            camera_match = any(
                record.get(key) == camera[key]
                for key in ("camera_id", "camera_name", "camera_view")
                if record.get(key) is not None
            ) or (record.get("cam") == camera.get("camera_name"))
            if not camera_match:
                continue
            path = segment["path"]
            if path not in durations:
                measured = duration_provider(segment) if duration_provider else None
                durations[path] = (measured, "ffprobe" if measured is not None else "wall_close_interval")
            duration, duration_source = durations[path]
            if duration is None:
                duration = segment.get("wall_duration_seconds")
                if duration is None:
                    duration = (_wall(segment["wall_close"]) - _wall(segment["wall_open"])).total_seconds()
            media_seconds = (timestamp - _wall(segment["wall_open"])).total_seconds()
            if -tolerance_seconds <= media_seconds <= duration + tolerance_seconds:
                candidates.append({
                    "window": window["window"], "camera_id": camera["camera_id"],
                    "camera_view": camera["camera_view"], "camera_name": camera.get("camera_name"),
                    "segment": segment, "duration": duration, "duration_source": duration_source,
                    "media_seconds": media_seconds,
                })
        row = {
            "schema_version": "junction-review-evidence-v1",
            "source_index": source_index,
            "source_event_id": record.get("event_id"),
            "source_track_key": record.get("track_key"),
            "wall_timestamp": timestamp_value,
            "tolerance_seconds": tolerance_seconds,
            "candidate_segments": [c["segment"]["path"] for c in candidates],
        }
        if len(candidates) == 1:
            candidate = candidates[0]
            duration = candidate["duration"]
            estimate = candidate["media_seconds"]
            row.update({
                "status": "mapped",
                "segment_path": candidate["segment"]["path"],
                "window": candidate["window"],
                "camera_id": candidate["camera_id"],
                "camera_view": candidate["camera_view"],
                "segment_wall_open": candidate["segment"]["wall_open"],
                "segment_wall_close": candidate["segment"]["wall_close"],
                "media_time_seconds": estimate,
                "media_review_interval_seconds": {
                    "start": max(0.0, estimate - tolerance_seconds),
                    "end": min(duration, estimate + tolerance_seconds),
                },
                "measured_media_duration_seconds": candidate["duration"],
                "provenance": {
                    "manifest_path": audit.get("manifest_path"),
                    "wall_open_source": "segment_open.wall",
                    "duration_source": candidate["duration_source"],
                    "caution": "estimate_requires_video_review",
                },
            })
        else:
            row.update({
                "status": "ambiguous" if candidates else "unmapped",
                "segment_path": None,
                "media_time_seconds": None,
                "media_review_interval_seconds": None,
                "provenance": {
                    "manifest_path": audit.get("manifest_path"),
                    "wall_open_source": "segment_open.wall",
                    "duration_source": None,
                    "caution": "estimate_requires_video_review",
                },
            })
        results.append(row)
    return results


def make_review_queue(audit, gate_configs, duration_provider=None):
    """Create empty review tasks, never synthesized crossing observations."""
    configs = {config["camera_view"]: config for config in gate_configs}
    queue = []
    for window in audit.get("windows", []):
        for camera in window.get("cameras", []):
            config = configs.get(camera.get("camera_view"))
            if config is None:
                continue
            for segment in camera.get("closed_segments", []):
                duration = duration_provider(segment) if duration_provider else None
                if duration is None:
                    duration = segment.get("wall_duration_seconds")
                if duration is None:
                    duration = (_wall(segment["wall_close"]) - _wall(segment["wall_open"])).total_seconds()
                for gate in config.get("gates", []):
                    queue_id = "|".join([
                        window["window"], camera["camera_view"], segment["path"], gate["gate_id"],
                    ])
                    queue.append({
                        "schema_version": "junction-review-queue-item-v1",
                        "queue_id": queue_id,
                        "window": window["window"],
                        "camera_id": camera["camera_id"],
                        "camera_view": camera["camera_view"],
                        "gate_id": gate["gate_id"],
                        "arm_id": gate["arm_id"],
                        "direction": gate["movement"],
                        "segment_path": segment["path"],
                        "wall_interval": {
                            "start": segment["wall_open"], "end": segment["wall_close"],
                        },
                        "media_interval_seconds": {"start": 0.0, "end": duration},
                        "observed_crossings": [],
                        "review": {"state": "pending", "reviewer": None},
                        "provenance": {
                            "method": "blank_video_and_gate_review_queue",
                            "manifest_path": audit.get("manifest_path"),
                            "config_version": config.get("config_version"),
                        },
                    })
    return queue
