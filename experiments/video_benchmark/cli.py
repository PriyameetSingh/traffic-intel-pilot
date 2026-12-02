"""CLI for local offline COCO/UVH video replay benchmarks."""

import argparse
import json
from pathlib import Path

from experiments.video_benchmark.runner import ReplayConfig, run_benchmark
from experiments.video_benchmark.telemetry import ResourceTelemetry
from experiments.video_benchmark.timing import TimingPlan


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MODELS = {
    "coco": REPO_ROOT / "models" / "coco" / "yolo11n.pt",
    "uvh26": REPO_ROOT / "models" / "uvh26" / "UVH-26-MV-YOLOv11-S.pt",
}
DEFAULT_MAPPING = REPO_ROOT / "experiments" / "indian_vehicle_zero_shot" / "model_mappings.json"


def build_parser():
    parser = argparse.ArgumentParser(description="Offline local .ts COCO/UVH + ByteTrack full-pipeline benchmark")
    parser.add_argument("--video", action="append", required=True, type=Path, help="local .ts path; repeat for ordered segments")
    parser.add_argument("--camera", required=True, help="exact camera/view label used by track rows and gate config")
    parser.add_argument("--model-key", choices=sorted(DEFAULT_MODELS), required=True)
    parser.add_argument("--model", type=Path, help="weights .pt or TensorRT .engine; model-key default if omitted")
    parser.add_argument("--mapping", type=Path, default=DEFAULT_MAPPING, help="mandatory model-specific class mapping JSON")
    parser.add_argument("--timing-config", required=True, type=Path, help="explicit segment wall/PTS mapping JSON")
    parser.add_argument("--crossing-config", type=Path, help="PR1 reviewed gate configuration JSON")
    parser.add_argument("--output-dir", required=True, type=Path)
    parser.add_argument("--backend", choices=("pytorch", "tensorrt"), default="pytorch")
    parser.add_argument("--fp16", action="store_true")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--fps", type=float, default=8.0, help="scheduled source frames per second")
    parser.add_argument("--device", default=None, help="Ultralytics device, e.g. 0 or cpu")
    parser.add_argument("--warm-repetitions", type=int, default=3)
    parser.add_argument("--telemetry-interval", type=float, default=1.0)
    return parser


def validate_options(args):
    model_path = args.model or DEFAULT_MODELS[args.model_key]
    if args.backend == "tensorrt" and model_path.suffix.lower() != ".engine":
        raise ValueError("TensorRT backend requires an explicit .engine model path")
    if args.conf < 0 or args.conf > 1:
        raise ValueError("conf must be in [0, 1]")
    if args.imgsz <= 0 or args.fps <= 0 or args.telemetry_interval <= 0:
        raise ValueError("imgsz, fps, and telemetry interval must be positive")
    if args.warm_repetitions < 0:
        raise ValueError("warm repetitions must be non-negative")
    for video in args.video:
        if video.suffix.lower() != ".ts" or not video.is_file():
            raise ValueError(f"video input must be an existing local .ts regular file: {video}")
    return model_path


def _default_model_factory(path, backend):
    from ultralytics import YOLO

    return YOLO(str(path), task="detect")


def main(argv=None, benchmark_runner=None, model_factory=None, cv2_module=None):
    args = build_parser().parse_args(argv)
    model_path = validate_options(args)
    if cv2_module is None:
        import cv2 as cv2_module
    device = args.device
    if isinstance(device, str) and device.isdigit():
        device = int(device)
    config = ReplayConfig(
        videos=args.video, camera=args.camera, model_key=args.model_key,
        mapping_path=args.mapping, timing=TimingPlan.load(args.timing_config),
        output_dir=args.output_dir, target_fps=args.fps, conf=args.conf,
        imgsz=args.imgsz, fp16=args.fp16, backend=args.backend, device=device,
        crossing_config_path=args.crossing_config,
    )
    resource_factory = lambda path: ResourceTelemetry(path, interval_seconds=args.telemetry_interval)
    summary = (benchmark_runner or run_benchmark)(
        config, model_path=model_path,
        model_factory=model_factory or _default_model_factory, cv2_module=cv2_module,
        warm_repetitions=args.warm_repetitions, resource_factory=resource_factory,
    )
    print(json.dumps({
        "status": summary["status"], "output_dir": str(args.output_dir),
        "cold_runs": summary["protocol"]["cold_runs"], "warm_runs": summary["protocol"]["warm_runs"],
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
