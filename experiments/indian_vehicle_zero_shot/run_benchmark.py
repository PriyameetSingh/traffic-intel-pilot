#!/usr/bin/env python3
"""Run sequential zero-shot detector smoke tests over a verified frame manifest."""

import argparse
import importlib.metadata
import json
import platform
import sys
import time
from pathlib import Path

import cv2

try:
    from .build_manifest import sha256_file, validate_manifest
except ImportError:  # Direct script execution.
    from build_manifest import sha256_file, validate_manifest


REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_MAPPING_CONFIG = Path(__file__).resolve().parent / "model_mappings.json"


def _load_model(name, weights_path):
    from ultralytics import YOLO

    return YOLO(weights_path)


def _parse_model_specs(model_specs, mapping_config):
    config = json.loads(Path(mapping_config).read_text(encoding="utf-8"))
    plans = []
    seen_names = set()
    for spec in model_specs:
        name, separator, weights = spec.partition("=")
        if not separator or not name or not weights:
            raise ValueError(f"invalid model spec {spec!r}; expected NAME=WEIGHTS")
        if name in seen_names:
            raise ValueError(f"duplicate model name: {name}")
        seen_names.add(name)
        if name not in config["models"]:
            raise ValueError(f"no class mapping configured for model {name!r}")
        weights_path = Path(weights).expanduser().resolve()
        if not weights_path.is_file():
            raise ValueError(f"weights not found for model {name!r}: {weights_path}")
        plans.append(
            {
                "name": name,
                "weights_path": weights_path,
                "weights_sha256": sha256_file(weights_path),
                "classes": config["models"][name]["classes"],
            }
        )
    return plans


def _as_list(value):
    if hasattr(value, "detach"):
        value = value.detach()
    if hasattr(value, "cpu"):
        value = value.cpu()
    if hasattr(value, "tolist"):
        return value.tolist()
    return list(value)


def _extract_detections(result, class_mapping):
    boxes = result.boxes
    coordinates = _as_list(boxes.xyxy)
    confidences = _as_list(boxes.conf)
    class_ids = _as_list(boxes.cls)
    detections = []
    for bbox, confidence, class_id_value in zip(coordinates, confidences, class_ids):
        class_id = int(class_id_value)
        if isinstance(result.names, dict):
            class_name = str(result.names.get(class_id, class_id))
        else:
            class_name = str(result.names[class_id])
        mapping = class_mapping.get(str(class_id), {})
        detections.append(
            {
                "model_class_id": class_id,
                "model_class_name": class_name,
                "bbox_xyxy": [float(value) for value in bbox],
                "confidence": float(confidence),
                "operational_class": mapping.get("operational_class"),
                "rollup": mapping.get("rollup"),
            }
        )
    return detections


def _package_version(distribution):
    try:
        return importlib.metadata.version(distribution)
    except importlib.metadata.PackageNotFoundError:
        return None


def _environment():
    try:
        import torch

        available = bool(torch.cuda.is_available())
        cuda = {
            "available": available,
            "device_count": int(torch.cuda.device_count()),
            "devices": [torch.cuda.get_device_name(index) for index in range(torch.cuda.device_count())],
        }
    except (ImportError, RuntimeError) as exc:
        cuda = {"available": False, "device_count": 0, "devices": [], "error": str(exc)}
    return {
        "python": sys.version,
        "platform": platform.platform(),
        "ultralytics": _package_version("ultralytics"),
        "torch": _package_version("torch"),
        "opencv": _package_version("opencv-python"),
        "cuda": cuda,
    }


def _save_preview(source_path, detections, destination):
    image = cv2.imread(str(source_path))
    if image is None:
        raise ValueError(f"unable to read preview source: {source_path}")
    for detection in detections:
        x1, y1, x2, y2 = (round(value) for value in detection["bbox_xyxy"])
        cv2.rectangle(image, (x1, y1), (x2, y2), (37, 205, 80), 2)
        label = (
            f"{detection['model_class_id']}:{detection['model_class_name']} "
            f"{detection['confidence']:.2f}"
        )
        cv2.putText(
            image,
            label,
            (x1, max(12, y1 - 4)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.45,
            (37, 205, 80),
            1,
            cv2.LINE_AA,
        )
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not cv2.imwrite(str(destination), image):
        raise OSError(f"unable to write preview: {destination}")


def run_benchmark(
    manifest_path,
    output_dir,
    model_specs,
    mapping_config=DEFAULT_MAPPING_CONFIG,
    repo_root=REPO_ROOT,
    conf=0.25,
    imgsz=640,
    device="cpu",
    limit=None,
    save_previews=False,
    model_factory=_load_model,
):
    manifest_path = Path(manifest_path)
    if not manifest_path.is_file():
        raise ValueError(f"manifest not found: {manifest_path}")
    if not 0.0 <= conf <= 1.0:
        raise ValueError("conf must be between 0 and 1")
    if imgsz <= 0:
        raise ValueError("imgsz must be positive")
    if limit is not None and limit <= 0:
        raise ValueError("limit must be positive")

    frames = validate_manifest(manifest_path, repo_root)
    plans = _parse_model_specs(model_specs, mapping_config)
    selected_frames = frames[:limit] if limit is not None else frames
    source_paths = [str(Path(repo_root).resolve() / frame["source_path"]) for frame in selected_frames]
    prediction_rows = []
    model_summaries = []

    for plan in plans:
        model = model_factory(plan["name"], str(plan["weights_path"]))
        class_summaries = {}
        latency_values = []
        image_count_with_detections = 0
        for frame, source_path in zip(selected_frames, source_paths):
            started = time.perf_counter()
            results = model.predict(source=source_path, conf=conf, imgsz=imgsz, device=device, verbose=False)
            latency_ms = (time.perf_counter() - started) * 1000.0
            if len(results) != 1:
                raise ValueError(f"expected one result for frame {frame['frame_id']!r}, got {len(results)}")
            detections = _extract_detections(results[0], plan["classes"])
            if save_previews:
                _save_preview(
                    source_path,
                    detections,
                    Path(output_dir) / "previews" / plan["name"] / f"{frame['frame_id']}.jpg",
                )
            latency_values.append(latency_ms)
            if detections:
                image_count_with_detections += 1
            present_class_ids = set()
            for detection in detections:
                class_id = str(detection["model_class_id"])
                class_summary = class_summaries.setdefault(
                    class_id,
                    {
                        "model_class_name": detection["model_class_name"],
                        "operational_class": detection["operational_class"],
                        "rollup": detection["rollup"],
                        "detection_count": 0,
                        "image_count": 0,
                    },
                )
                class_summary["detection_count"] += 1
                present_class_ids.add(class_id)
            for class_id in present_class_ids:
                class_summaries[class_id]["image_count"] += 1
            prediction_rows.append(
                {
                    "model_name": plan["name"],
                    "frame_id": frame["frame_id"],
                    "city": frame["city"],
                    "camera_id": frame["camera_id"],
                    "source_path": frame["source_path"],
                    "frame_sha256": frame["sha256"],
                    "detections": detections,
                    "inference_latency_ms": float(latency_ms),
                }
            )
        total_latency = float(sum(latency_values))
        model_summaries.append(
            {
                "name": plan["name"],
                "weights_path": str(plan["weights_path"]),
                "weights_sha256": plan["weights_sha256"],
                "frame_count": len(selected_frames),
                "image_count_with_detections": image_count_with_detections,
                "image_count_without_detections": len(selected_frames) - image_count_with_detections,
                "detection_count": sum(item["detection_count"] for item in class_summaries.values()),
                "classes": class_summaries,
                "latency_ms": {
                    "total": total_latency,
                    "mean_per_frame": total_latency / len(selected_frames) if selected_frames else None,
                },
            }
        )

    summary = {
        "schema_version": 1,
        "evaluation_status": "unlabelled_smoke",
        "ground_truth": False,
        "precision": None,
        "recall": None,
        "mAP": None,
        "interpretation_warning": (
            "Unlabelled smoke outputs only: detection counts and inter-model agreement are not accuracy "
            "measures; precision, recall, and mAP require ground truth."
        ),
        "manifest_path": str(manifest_path.resolve()),
        "manifest_sha256": sha256_file(manifest_path),
        "config": {"conf": conf, "imgsz": imgsz, "device": device, "limit": limit},
        "environment": _environment(),
        "models": model_summaries,
    }
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with (output_dir / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in prediction_rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    return summary


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT, help=argparse.SUPPRESS)
    parser.add_argument("--manifest", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--model-spec", action="append", required=True, metavar="NAME=WEIGHTS")
    parser.add_argument("--mapping-config", type=Path, default=DEFAULT_MAPPING_CONFIG)
    parser.add_argument("--conf", type=float, default=0.25)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--device", default="cpu")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--save-previews", action="store_true")
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        run_benchmark(
            manifest_path=args.manifest,
            output_dir=args.output_dir,
            model_specs=args.model_spec,
            mapping_config=args.mapping_config,
            repo_root=args.repo_root,
            conf=args.conf,
            imgsz=args.imgsz,
            device=args.device,
            limit=args.limit,
            save_previews=args.save_previews,
        )
    except (OSError, ValueError) as exc:
        parser.exit(1, f"error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
