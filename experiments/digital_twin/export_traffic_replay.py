#!/usr/bin/env python3
"""Export proposal-analytics tracks into the offline IITK replay schema."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import struct
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath
from typing import Iterator

MANIFEST_SCHEMA = "iitk-traffic-replay-v1"
RUN_SCHEMA = "iitk-traffic-run-v1"
NOTICE = (
    "Offline proposal analytics using an unvalidated homography; "
    "not accepted traffic measurements."
)


@dataclass(frozen=True)
class ExportConfig:
    tracks: Path
    events: Path | None
    frame_metrics: Path
    calibration: Path
    camera_key: str
    segment_id: str
    run_id: str
    label: str
    model: str
    media: Path
    source_resolution: tuple[int, int]
    calibration_resolution: tuple[int, int]
    title: str
    default_view: dict[str, float]
    output_dir: Path
    ground_radius_m: float = 300.0
    preserve_default: bool = False
    source_status: str | None = None
    source_note: str | None = None
    event_status: str | None = None
    crossing_allowed: bool = True


class GroundProjector:
    """Invert a 3x3 ground-to-pixel homography without third-party packages."""

    def __init__(
        self,
        h_ground_to_px: list[float],
        source_resolution: tuple[int, int],
        calibration_resolution: tuple[int, int],
        ground_radius_m: float,
    ) -> None:
        if len(h_ground_to_px) != 9 or not all(math.isfinite(v) for v in h_ground_to_px):
            raise ValueError("H_ground_to_px must contain nine finite numbers")
        if min(*source_resolution, *calibration_resolution) <= 0:
            raise ValueError("source and calibration resolutions must be positive")
        if not math.isfinite(ground_radius_m) or ground_radius_m <= 0:
            raise ValueError("ground radius must be a positive finite number")
        self.h = h_ground_to_px
        self.inverse = _invert_3x3(h_ground_to_px)
        self.scale_x = calibration_resolution[0] / source_resolution[0]
        self.scale_y = calibration_resolution[1] / source_resolution[1]
        self.ground_radius_m = ground_radius_m

    def project_ground(self, east_m: float, north_m: float) -> tuple[float, float, float]:
        """Return calibration pixel x/y and homogeneous k (useful for validation)."""
        a, b, c, d, e, f, g, h, i = self.h
        k = g * east_m + h * north_m + i
        if k == 0:
            raise ValueError("ground point lies on the horizon")
        return (
            (a * east_m + b * north_m + c) / k,
            (d * east_m + e * north_m + f) / k,
            k,
        )

    def project_source_pixel(
        self, pixel_x: float, pixel_y: float
    ) -> tuple[tuple[float, float] | None, str | None]:
        """Return ((east, north), None) or (None, rejection reason)."""
        if not (math.isfinite(pixel_x) and math.isfinite(pixel_y)):
            return None, "non_finite"
        x = pixel_x * self.scale_x
        y = pixel_y * self.scale_y
        a, b, c, d, e, f, g, h, i = self.inverse
        # This camera convention looks down negative z, so use -[u, v, 1].
        # The common homogeneous scale leaves east/north unchanged but makes
        # forward denominator signs physically meaningful (k < 0).
        q0 = -(a * x + b * y + c)
        q1 = -(d * x + e * y + f)
        k = -(g * x + h * y + i)
        if not all(math.isfinite(v) for v in (q0, q1, k)):
            return None, "non_finite"
        if k == 0:
            return None, "horizon"
        if k > 0:
            return None, "non_forward"
        east_m = q0 / k
        north_m = q1 / k
        if not (math.isfinite(east_m) and math.isfinite(north_m)):
            return None, "non_finite"
        if math.hypot(east_m, north_m) > self.ground_radius_m:
            return None, "outside_ground_radius"
        return (east_m, north_m), None


def _invert_3x3(m: list[float]) -> list[float]:
    a, b, c, d, e, f, g, h, i = m
    det = a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    if not math.isfinite(det) or det == 0:
        raise ValueError("H_ground_to_px is singular")
    return [
        (e * i - f * h) / det,
        (c * h - b * i) / det,
        (b * f - c * e) / det,
        (f * g - d * i) / det,
        (a * i - c * g) / det,
        (c * d - a * f) / det,
        (d * h - e * g) / det,
        (b * g - a * h) / det,
        (a * e - b * d) / det,
    ]


def _timestamp_key(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.utcoffset() is None:
        raise ValueError(f"timestamp must include a timezone: {value!r}")
    return parsed


def _segment_from_video(value: str) -> str:
    return PurePosixPath(value.replace("\\", "/")).stem


def _iter_jsonl(path: Path, digest: "hashlib._Hash") -> Iterator[dict]:
    with path.open("rb") as handle:
        for line_number, line in enumerate(handle, 1):
            digest.update(line)
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path.name}:{line_number}: expected a JSON object")
            yield row


def _media_time_ms(source_seconds: float, segment_start_seconds: float) -> int:
    return round((source_seconds - segment_start_seconds) * 1000.0)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy_verified_media(source: Path, media_dir: Path) -> tuple[str, str, float]:
    if not source.is_file():
        raise ValueError(f"media file does not exist: {source}")
    media_dir.mkdir(parents=True, exist_ok=True)
    destination = media_dir / source.name
    source_hash = _sha256_file(source)
    if destination.exists():
        if _sha256_file(destination) != source_hash:
            raise ValueError(
                f"refusing to replace different existing media: {destination.name}"
            )
    else:
        temporary = destination.with_name(destination.name + ".tmp")
        try:
            shutil.copyfile(source, temporary)
            if _sha256_file(temporary) != source_hash:
                raise OSError("copied media SHA-256 does not match its source")
            os.replace(temporary, destination)
        finally:
            if temporary.exists():
                temporary.unlink()
    return f"media/{source.name}", source_hash, _mp4_duration_seconds(destination)


def _mp4_duration_seconds(path: Path) -> float:
    """Read the movie-header duration directly from a local ISO-BMFF file."""
    with path.open("rb") as handle:
        moov = _find_mp4_box(handle, 0, path.stat().st_size, b"moov")
        if moov is None:
            raise ValueError("MP4 has no moov box")
        moov_start, moov_end = moov
        mvhd = _find_mp4_box(handle, moov_start, moov_end, b"mvhd")
        if mvhd is None:
            raise ValueError("MP4 has no mvhd box")
        mvhd_start, mvhd_end = mvhd
        handle.seek(mvhd_start)
        payload = handle.read(min(32, mvhd_end - mvhd_start))
    if len(payload) < 20:
        raise ValueError("MP4 movie header is truncated")
    version = payload[0]
    if version == 1:
        if len(payload) < 32:
            raise ValueError("MP4 version-1 movie header is truncated")
        timescale = struct.unpack_from(">I", payload, 20)[0]
        duration = struct.unpack_from(">Q", payload, 24)[0]
    elif version == 0:
        timescale = struct.unpack_from(">I", payload, 12)[0]
        duration = struct.unpack_from(">I", payload, 16)[0]
    else:
        raise ValueError(f"unsupported MP4 movie-header version: {version}")
    if timescale == 0:
        raise ValueError("MP4 movie header has a zero timescale")
    return duration / timescale


def _find_mp4_box(handle, start: int, end: int, wanted: bytes) -> tuple[int, int] | None:
    position = start
    while position + 8 <= end:
        handle.seek(position)
        header = handle.read(8)
        if len(header) != 8:
            break
        size, box_type = struct.unpack(">I4s", header)
        header_size = 8
        if size == 1:
            extended = handle.read(8)
            if len(extended) != 8:
                break
            size = struct.unpack(">Q", extended)[0]
            header_size = 16
        elif size == 0:
            size = end - position
        if size < header_size or position + size > end:
            raise ValueError("invalid MP4 box sizing")
        payload_start = position + header_size
        if box_type == wanted:
            return payload_start, position + size
        position += size
    return None


def _atomic_json_write(path: Path, value: dict, *, pretty: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    try:
        with temporary.open("w", encoding="utf-8", newline="\n") as handle:
            json.dump(
                value,
                handle,
                ensure_ascii=False,
                allow_nan=False,
                indent=2 if pretty else None,
                separators=None if pretty else (",", ":"),
            )
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()


def export_traffic_replay(config: ExportConfig) -> dict:
    """Export one run and merge its manifest entry without reloading run JSON."""
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", config.run_id):
        raise ValueError("run ID must be a safe filename component")
    config.output_dir.mkdir(parents=True, exist_ok=True)

    calibration_bytes = config.calibration.read_bytes()
    calibration_hash = hashlib.sha256(calibration_bytes).hexdigest()
    calibration = json.loads(calibration_bytes)
    try:
        camera = calibration[config.camera_key]
        h_ground_to_px = [float(v) for v in camera["H_ground_to_px"]]
        pole_lat = float(camera["pose"]["pole_lat"])
        pole_lng = float(camera["pose"]["pole_lng"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError(f"invalid calibration for camera {config.camera_key!r}") from exc
    if not (math.isfinite(pole_lat) and math.isfinite(pole_lng)):
        raise ValueError("camera pole coordinates must be finite")
    projector = GroundProjector(
        h_ground_to_px,
        config.source_resolution,
        config.calibration_resolution,
        config.ground_radius_m,
    )
    # Optional convex footprint in the camera's east/north metres, in cyclic
    # order. Limit an approximate fit to the surveyed-on-map approach segment.
    footprint = camera.get("replay_ground_footprint")
    edges = list(zip(footprint, footprint[1:] + footprint[:1])) if footprint else []

    metrics_hash = hashlib.sha256()
    scheduled_times: dict[datetime, float] = {}
    segment_start_seconds = math.inf
    segment_end_seconds = -math.inf
    source_start_iso = None
    source_end_iso = None
    for row in _iter_jsonl(config.frame_metrics, metrics_hash):
        if _segment_from_video(row["video"]) != config.segment_id:
            continue
        source_seconds = float(row["source_seconds"])
        if not math.isfinite(source_seconds):
            raise ValueError("frame metrics contain non-finite source_seconds")
        if source_seconds < segment_start_seconds:
            segment_start_seconds = source_seconds
            source_start_iso = row["ts"]
        if source_seconds > segment_end_seconds:
            segment_end_seconds = source_seconds
            source_end_iso = row["ts"]
        if row.get("scheduled"):
            key = _timestamp_key(row["ts"])
            previous = scheduled_times.get(key)
            if previous is not None and previous != source_seconds:
                raise ValueError("scheduled timestamp maps to multiple source times")
            scheduled_times[key] = source_seconds
    if not scheduled_times or source_start_iso is None or source_end_iso is None:
        raise ValueError(f"no scheduled metrics found for {config.segment_id}")
    duration_ms = _media_time_ms(segment_end_seconds, segment_start_seconds)
    if duration_ms <= 0:
        raise ValueError("selected segment has no positive duration")

    classes: list[str] = []
    class_indices: dict[str, int] = {}
    tracks: dict[object, list[list]] = {}
    all_track_ids: set[object] = set()
    rejections: Counter[str] = Counter()
    observations = 0
    accepted_observations = 0
    tracks_hash = hashlib.sha256()
    for row in _iter_jsonl(config.tracks, tracks_hash):
        if row.get("cam") != config.camera_key:
            continue
        source_seconds = scheduled_times.get(_timestamp_key(row["ts"]))
        if source_seconds is None:
            continue
        observations += 1
        tid = row["tid"]
        all_track_ids.add(tid)
        try:
            pixel_x, pixel_y = (float(v) for v in row["px"])
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError("track row has invalid source pixels") from exc
        ground, reason = projector.project_source_pixel(pixel_x, pixel_y)
        if ground is None:
            rejections[reason] += 1
            continue
        if edges:
            east, north = ground
            sides = [(bx - ax) * (north - ay) - (by - ay) * (east - ax)
                     for (ax, ay), (bx, by) in edges]
            if min(sides) < -1e-8 and max(sides) > 1e-8:
                rejections["outside_calibrated_approach"] += 1
                continue
        class_name = str(row["cls"])
        class_index = class_indices.get(class_name)
        if class_index is None:
            class_index = len(classes)
            class_indices[class_name] = class_index
            classes.append(class_name)
        confidence = float(row["conf"])
        tracks.setdefault(tid, []).append(
            [
                _media_time_ms(source_seconds, segment_start_seconds),
                ground[0],
                ground[1],
                pixel_x,
                pixel_y,
                confidence,
                class_index,
            ]
        )
        accepted_observations += 1

    track_documents = []
    for tid in sorted(tracks, key=lambda value: (str(type(value)), value)):
        samples = tracks[tid]
        samples.sort(key=lambda sample: sample[0])
        track_documents.append({"tid": tid, "samples": samples})

    events = []
    events_hash = hashlib.sha256()
    if config.events is not None:
        for row in _iter_jsonl(config.events, events_hash):
            if row.get("cam") != config.camera_key:
                continue
            source_seconds = scheduled_times.get(_timestamp_key(row["ts"]))
            if source_seconds is None:
                continue
            events.append(
                {
                    "event_id": row.get("event_id"),
                    "t_ms": _media_time_ms(source_seconds, segment_start_seconds),
                    "tid": row.get("tid"),
                    "class_name": row.get("class"),
                    "arm_id": row.get("arm_id"),
                    "movement": row.get("movement"),
                    "gate_id": row.get("gate_id"),
                    "turn_status": row.get("turn_status"),
                }
            )
    elif not config.event_status:
        raise ValueError("event-free export requires an explicit event_status")
    events.sort(key=lambda event: (event["t_ms"], str(event["event_id"])))

    media_url, media_hash, media_duration_s = _copy_verified_media(
        config.media, config.output_dir / "media"
    )
    rejected = sum(rejections.values())
    run = {
        "schema_version": RUN_SCHEMA,
        "run_id": config.run_id,
        "label": config.label,
        "model": config.model,
        "camera": config.camera_key,
        "segment_id": config.segment_id,
        "start_ms": 0,
        "end_ms": duration_ms,
        "duration_ms": duration_ms,
        "source_start_iso": source_start_iso,
        "source_end_iso": source_end_iso,
        "source_resolution": list(config.source_resolution),
        "calibration_resolution": list(config.calibration_resolution),
        "world_status": camera.get("world_status", "unvalidated_homography"),
        "pole": {"lat": pole_lat, "lng": pole_lng},
        "classes": classes,
        "tracks": track_documents,
        "events": events,
        "media": {
            "url": media_url,
            "duration_s": media_duration_s,
            "source_sha256": media_hash,
        },
        "quality": {
            "ground_radius_m": config.ground_radius_m,
            "original_observations": observations,
            "accepted_observations": accepted_observations,
            "rejected_ground_samples": rejected,
            "rejection_reasons": dict(sorted(rejections.items())),
            "original_tracks": len(all_track_ids),
            "exported_tracks": len(track_documents),
            "original_events": len(events),
            "source_sha256": {
                "tracks": tracks_hash.hexdigest(),
                "crossing_events": events_hash.hexdigest(),
                "frame_metrics": metrics_hash.hexdigest(),
                "calibration": calibration_hash,
            },
        },
    }
    run["crossing_allowed"] = config.crossing_allowed
    for key in ("source_status", "source_note", "event_status"):
        value = getattr(config, key)
        if value is not None:
            run[key] = value

    run_relative_url = f"runs/{config.run_id}.json"
    _atomic_json_write(config.output_dir / "runs" / f"{config.run_id}.json", run)

    manifest_path = config.output_dir / "manifest.json"
    existing_runs = []
    existing_default = None
    if manifest_path.exists():
        with manifest_path.open("r", encoding="utf-8") as handle:
            previous_manifest = json.load(handle)
        if previous_manifest.get("schema_version") != MANIFEST_SCHEMA:
            raise ValueError("existing manifest has an incompatible schema")
        existing_runs = previous_manifest.get("runs", [])
        existing_default = previous_manifest.get("default_run_id")
    summary = {
        "id": config.run_id,
        "label": config.label,
        "model": config.model,
        "camera": config.camera_key,
        "url": run_relative_url,
        "start_ms": 0,
        "end_ms": duration_ms,
        "duration_ms": duration_ms,
        "observations": observations,
        "accepted_observations": accepted_observations,
        "tracks": len(track_documents),
        "events": len(events),
        "media_url": media_url,
        "crossing_allowed": config.crossing_allowed,
    }
    for key in ("source_status", "source_note", "event_status"):
        value = getattr(config, key)
        if value is not None:
            summary[key] = value
    merged_runs = [entry for entry in existing_runs if entry.get("id") != config.run_id]
    replaced = len(merged_runs) != len(existing_runs)
    if replaced:
        insertion_index = next(
            index for index, entry in enumerate(existing_runs) if entry.get("id") == config.run_id
        )
        merged_runs.insert(insertion_index, summary)
    else:
        merged_runs.append(summary)
    default_run_id = (
        existing_default
        if config.preserve_default and existing_default in {r.get("id") for r in merged_runs}
        else config.run_id
    )
    manifest = {
        "schema_version": MANIFEST_SCHEMA,
        "id": config.output_dir.resolve().name,
        "title": config.title,
        "status": "proposal_analytics",
        "notice": NOTICE,
        "default_run_id": default_run_id,
        "default_view": config.default_view,
        "runs": merged_runs,
    }
    _atomic_json_write(manifest_path, manifest, pretty=True)

    return {
        "run_id": config.run_id,
        "observations": observations,
        "accepted_observations": accepted_observations,
        "tracks": len(track_documents),
        "events": len(events),
        "rejected_ground_samples": rejected,
        "rejection_reasons": dict(sorted(rejections.items())),
        "duration_ms": duration_ms,
        "manifest": str(manifest_path),
        "run": str(config.output_dir / "runs" / f"{config.run_id}.json"),
        "media_url": media_url,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tracks", type=Path, required=True)
    parser.add_argument("--events", type=Path)
    no_events = parser.add_mutually_exclusive_group()
    no_events.add_argument(
        "--no-events",
        "--events-not-run",
        dest="events_not_run",
        action="store_const",
        const="not_run_no_compatible_reviewed_gate_config",
        help="export no events and record the machine-readable not-run status",
    )
    parser.add_argument("--frame-metrics", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    parser.add_argument("--camera-key", required=True)
    parser.add_argument("--segment-id", default="seg_0000")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--label", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--source-resolution", type=int, nargs=2, required=True, metavar=("W", "H"))
    parser.add_argument("--calibration-resolution", type=int, nargs=2, required=True, metavar=("W", "H"))
    parser.add_argument("--title", required=True)
    parser.add_argument("--view-lat", type=float, required=True)
    parser.add_argument("--view-lon", type=float, required=True)
    parser.add_argument("--view-distance", type=float, required=True)
    parser.add_argument("--view-heading", type=float, required=True)
    parser.add_argument("--view-tilt", type=float, required=True)
    parser.add_argument("--ground-radius-m", type=float, default=300.0)
    parser.add_argument("--source-status")
    parser.add_argument("--source-note")
    parser.add_argument("--event-status")
    parser.add_argument("--crossing-allowed", action=argparse.BooleanOptionalAction, default=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument(
        "--preserve-default",
        action="store_true",
        help="keep the existing default run instead of selecting this run",
    )
    return parser


def main() -> None:
    parser = _parser()
    args = parser.parse_args()
    if args.events is None and args.events_not_run is None:
        parser.error("--events is required unless --no-events or --events-not-run is supplied")
    if args.events is not None and args.events_not_run is not None:
        parser.error("--events cannot be combined with --no-events or --events-not-run")
    event_status = args.event_status
    if args.events_not_run is not None:
        if event_status is not None and event_status != args.events_not_run:
            parser.error("--event-status conflicts with the explicit events-not-run status")
        event_status = args.events_not_run
    config = ExportConfig(
        tracks=args.tracks,
        events=args.events,
        frame_metrics=args.frame_metrics,
        calibration=args.calibration,
        camera_key=args.camera_key,
        segment_id=args.segment_id,
        run_id=args.run_id,
        label=args.label,
        model=args.model,
        media=args.media,
        source_resolution=tuple(args.source_resolution),
        calibration_resolution=tuple(args.calibration_resolution),
        title=args.title,
        default_view={
            "lat": args.view_lat,
            "lon": args.view_lon,
            "distance": args.view_distance,
            "heading": args.view_heading,
            "tilt": args.view_tilt,
        },
        output_dir=args.output_dir,
        ground_radius_m=args.ground_radius_m,
        preserve_default=args.preserve_default,
        source_status=args.source_status,
        source_note=args.source_note,
        event_status=event_status,
        crossing_allowed=args.crossing_allowed,
    )
    result = export_traffic_replay(config)
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
