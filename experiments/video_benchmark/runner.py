"""Offline video decode, unfiltered YOLO/ByteTrack replay, and raw observations."""

import json
import time
from dataclasses import dataclass, replace
from datetime import timedelta
from pathlib import Path

from experiments.video_benchmark.mapping import ClassMapper
from experiments.video_benchmark.telemetry import latency_summary
from experiments.video_benchmark.timing import FrameScheduler


@dataclass
class ReplayConfig:
    videos: list
    camera: str
    model_key: str
    mapping_path: Path
    timing: object
    output_dir: Path
    target_fps: float
    conf: float
    imgsz: int
    fp16: bool
    backend: str
    device: object = None
    phase: str = "cold"
    crossing_config_path: object = None


def _extract_rows(result, timestamp, camera, mapper, names):
    if result.boxes is None or result.boxes.id is None:
        return []
    rows = []
    boxes = result.boxes.xyxy.tolist()
    ids = result.boxes.id.int().tolist()
    classes = result.boxes.cls.int().tolist()
    confidences = result.boxes.conf.tolist()
    for bbox, track_id, class_id, confidence in zip(boxes, ids, classes, confidences):
        x1, y1, x2, y2 = [float(value) for value in bbox]
        rows.append({
            "ts": timestamp.isoformat(timespec="milliseconds"),
            "cam": camera,
            "tid": int(track_id),
            "cls": mapper.label(class_id, names),
            "conf": float(confidence),
            "bbox": [x1, y1, x2, y2],
            "px": [(x1 + x2) / 2.0, y2],
            "g": None,
            "arm": None,
            "model_class_id": int(class_id),
        })
    return rows


def replay(config, model, cv2_module, monotonic=time.perf_counter):
    """Replay local files through one model instance; no camera/network/DB access."""
    started = monotonic()
    config.output_dir.mkdir(parents=True, exist_ok=True)
    mapper = ClassMapper.load(config.mapping_path, config.model_key)
    names = mapper.validate_names(model.names)
    counts = {"source": 0, "scheduled": 0, "processed": 0, "dropped": 0}
    errors = {"inference": 0, "decode_open": 0, "decode_early_eof": 0, "decode_missing_frames": 0, "decode_failures": 0}
    inference_ms = []
    observation_ms = []
    first_observation_from_start = None
    timestamp_gaps = []
    previous_timestamp = None
    previous_source_timestamp = None
    timestamp_regressions = []
    gap_threshold_seconds = 1.5 / config.target_fps
    with (
        (config.output_dir / "tracks.jsonl").open("w", encoding="utf-8", newline="\n") as tracks_file,
        (config.output_dir / "frame_metrics.jsonl").open("w", encoding="utf-8", newline="\n") as raw_file,
    ):
        for video in config.videos:
            segment_clock = config.timing.for_segment(video)
            capture = cv2_module.VideoCapture(str(video))
            try:
                if not capture.isOpened():
                    errors["decode_open"] += 1
                    continue
                fps = capture.get(cv2_module.CAP_PROP_FPS)
                scheduler = FrameScheduler(config.target_fps)
                frame_index = 0
                while True:
                    observation_started = monotonic()
                    decode_started = monotonic()
                    ok, frame = capture.read()
                    decode_ms = (monotonic() - decode_started) * 1000.0
                    if not ok:
                        break
                    pts_ms = capture.get(cv2_module.CAP_PROP_POS_MSEC)
                    source_seconds, timestamp_source = segment_clock.relative_seconds(frame_index, fps, pts_ms)
                    timestamp = segment_clock.start_ts + timedelta(seconds=source_seconds)
                    if previous_source_timestamp is not None:
                        delta_seconds = (timestamp - previous_source_timestamp).total_seconds()
                        if delta_seconds < -0.001:
                            timestamp_regressions.append({
                                "from_ts": previous_source_timestamp.isoformat(timespec="milliseconds"),
                                "to_ts": timestamp.isoformat(timespec="milliseconds"),
                                "seconds": round(delta_seconds, 6),
                                "video": str(video),
                            })
                    previous_source_timestamp = timestamp
                    raw = {
                        "video": str(video), "frame_index": frame_index,
                        "source_seconds": source_seconds, "ts": timestamp.isoformat(timespec="milliseconds"),
                        "timestamp_source": timestamp_source, "decode_ms": decode_ms,
                        "scheduled": False, "detect_track_ms": None,
                        "track_storage_ms": None, "observation_ms": None,
                    }
                    frame_index += 1
                    counts["source"] += 1
                    if not scheduler.due(source_seconds):
                        raw["observation_ms"] = (monotonic() - observation_started) * 1000.0
                        raw_file.write(json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
                        continue
                    raw["scheduled"] = True
                    counts["scheduled"] += 1
                    kwargs = {
                        "persist": True, "tracker": "bytetrack.yaml", "verbose": False,
                        "conf": config.conf, "imgsz": config.imgsz,
                    }
                    if config.fp16:
                        kwargs["half"] = True
                    if config.device is not None:
                        kwargs["device"] = config.device
                    inference_started = monotonic()
                    try:
                        result = model.track(frame, **kwargs)[0]
                    except Exception as error:
                        raw["detect_track_ms"] = (monotonic() - inference_started) * 1000.0
                        raw["error"] = f"inference: {type(error).__name__}: {error}"
                        raw["observation_ms"] = (monotonic() - observation_started) * 1000.0
                        raw_file.write(json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
                        errors["inference"] += 1
                        continue
                    detect_track_ms = (monotonic() - inference_started) * 1000.0
                    raw["detect_track_ms"] = detect_track_ms
                    inference_ms.append(detect_track_ms)
                    counts["processed"] += 1
                    if previous_timestamp is not None:
                        gap_seconds = (timestamp - previous_timestamp).total_seconds()
                        if gap_seconds > gap_threshold_seconds:
                            timestamp_gaps.append({
                                "from_ts": previous_timestamp.isoformat(timespec="milliseconds"),
                                "to_ts": timestamp.isoformat(timespec="milliseconds"),
                                "seconds": round(gap_seconds, 6),
                            })
                    previous_timestamp = timestamp
                    storage_started = monotonic()
                    rows = _extract_rows(result, timestamp, config.camera, mapper, names)
                    for row in rows:
                        tracks_file.write(json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
                    raw["track_storage_ms"] = (monotonic() - storage_started) * 1000.0
                    raw["track_rows"] = len(rows)
                    observation_latency = (monotonic() - observation_started) * 1000.0
                    raw["observation_ms"] = observation_latency
                    observation_ms.append(observation_latency)
                    if first_observation_from_start is None:
                        first_observation_from_start = monotonic() - started
                    raw_file.write(json.dumps(raw, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n")
                if segment_clock.expected_frames is not None and frame_index < segment_clock.expected_frames:
                    missing = segment_clock.expected_frames - frame_index
                    errors["decode_early_eof"] += 1
                    errors["decode_missing_frames"] += missing
            finally:
                capture.release()
    counts["dropped"] = counts["source"] - counts["processed"]
    errors["decode_failures"] = errors["decode_open"] + errors["decode_early_eof"]
    counts["scheduling_drops"] = counts["source"] - counts["scheduled"]
    counts["processing_drops"] = counts["scheduled"] - counts["processed"]
    metrics = {
        "frames": counts, "errors": errors, "timestamp_gaps": timestamp_gaps,
        "timestamp_regressions": timestamp_regressions,
        "latency_ms": {"inference": latency_summary(inference_ms), "observation": latency_summary(observation_ms)},
        "first_inference_seconds": inference_ms[0] / 1000.0 if inference_ms else None,
        "first_observation_from_replay_start_seconds": first_observation_from_start,
        "wall_time_seconds": monotonic() - started,
    }
    (config.output_dir / "benchmark_metrics.json").write_text(json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return metrics


def run_crossing_analysis(tracks_path, crossing_config_path, output_dir, monotonic=time.perf_counter):
    """Invoke PR1's validated offline analyzer without a subprocess or network."""
    from experiments.crossing_flow.cli import main as crossing_main

    started = monotonic()
    status = crossing_main([
        "--tracks", str(tracks_path), "--config", str(crossing_config_path),
        "--output-dir", str(output_dir),
    ])
    if status != 0:
        raise RuntimeError(f"crossing analyzer returned status {status}")
    crossing_metrics_path = output_dir / "run_metrics.json"
    analysis_metrics_path = output_dir / "analysis_metrics.json"
    crossing_metrics_path.replace(analysis_metrics_path)
    return monotonic() - started


def _finish_phase(config, metrics, monotonic):
    if config.crossing_config_path is not None:
        crossing_seconds = run_crossing_analysis(
            config.output_dir / "tracks.jsonl", config.crossing_config_path,
            config.output_dir, monotonic=monotonic,
        )
        metrics["crossing"] = {
            "wall_time_seconds": crossing_seconds,
            "metrics_path": "analysis_metrics.json",
        }
        metrics["full_pipeline_wall_time_seconds"] = metrics["wall_time_seconds"] + crossing_seconds
    else:
        metrics["full_pipeline_wall_time_seconds"] = metrics["wall_time_seconds"]
    (config.output_dir / "benchmark_metrics.json").write_text(
        json.dumps(metrics, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )


def run_benchmark(config, model_path, model_factory, cv2_module, warm_repetitions=0,
                  resource_factory=None, monotonic=time.perf_counter):
    """One cold load/replay followed by warm replays on the same model instance."""
    from experiments.video_benchmark import CODE_VERSION
    from experiments.video_benchmark.provenance import code_provenance, environment, sha256_file
    from experiments.video_benchmark.telemetry import ResourceTelemetry

    if warm_repetitions < 0:
        raise ValueError("warm_repetitions must be non-negative")
    config.output_dir.mkdir(parents=True, exist_ok=True)
    monitor = (resource_factory or ResourceTelemetry)(config.output_dir / "resource_telemetry.jsonl")
    monitor.start()
    benchmark_started = monotonic()
    try:
        load_started = monotonic()
        model = model_factory(model_path, config.backend)
        model_load_seconds = monotonic() - load_started

        cold_config = replace(config, output_dir=config.output_dir / "cold", phase="cold")
        cold_metrics = replay(cold_config, model, cv2_module, monotonic=monotonic)
        cold_metrics["cold"] = {
            "model_load_seconds": model_load_seconds,
            "first_inference_seconds": cold_metrics["first_inference_seconds"],
            "cold_to_first_observation_seconds": (
                model_load_seconds + cold_metrics["first_observation_from_replay_start_seconds"]
                if cold_metrics["first_observation_from_replay_start_seconds"] is not None else None
            ),
        }
        _finish_phase(cold_config, cold_metrics, monotonic)

        warm_metrics = []
        for repetition in range(1, warm_repetitions + 1):
            if hasattr(model, "predictor"):
                model.predictor = None
            warm_config = replace(
                config, output_dir=config.output_dir / "warm" / f"{repetition:02d}", phase="warm",
            )
            phase_metrics = replay(warm_config, model, cv2_module, monotonic=monotonic)
            _finish_phase(warm_config, phase_metrics, monotonic)
            warm_metrics.append(phase_metrics)
        monitor.close()
        summary = {
            "schema_version": "1.0", "status": "ok", "code_version": CODE_VERSION,
            "protocol": {"cold_runs": 1, "warm_runs": warm_repetitions},
            "phases": {"cold": cold_metrics, "warm": warm_metrics},
            "wall_time_seconds": monotonic() - benchmark_started,
            "resource_telemetry": {
                "path": "resource_telemetry.jsonl",
                "sample_count": len(monitor.rows),
                "interval_seconds": monitor.interval_seconds,
                "scope": "GPU power/utilization are device-only, never whole-system energy",
            },
        }
        (config.output_dir / "run_metrics.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        code = code_provenance()
        code["module_version"] = CODE_VERSION
        manifest = {
            "schema_version": "1.0", "code": code, "environment": environment(cv2_module),
            "run": {
                "camera": config.camera, "model_key": config.model_key,
                "model_path": str(model_path), "backend": config.backend,
                "tracker": "bytetrack.yaml", "persist": True, "class_filter": None,
                "conf": config.conf, "imgsz": config.imgsz, "fp16": config.fp16,
                "target_fps": config.target_fps, "device": config.device,
                "videos": [str(path) for path in config.videos],
                "timestamp_mode": config.timing.mode,
                "timestamp_assumption": config.timing.assumption,
                "pts_fallback": config.timing.pts_fallback,
                "pts_fallback_assumption": config.timing.fallback_assumption,
                "warm_repetitions": warm_repetitions,
                "crossing_config_path": str(config.crossing_config_path) if config.crossing_config_path else None,
            },
            "sha256": {
                "model": sha256_file(model_path),
                "class_mapping": sha256_file(config.mapping_path),
                "timing_config": config.timing.source_sha256,
                "crossing_config": sha256_file(config.crossing_config_path) if config.crossing_config_path else None,
                "videos": {str(path): sha256_file(path) for path in config.videos},
            },
        }
        (config.output_dir / "run_manifest.json").write_text(
            json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8",
        )
        return summary
    finally:
        monitor.close()

