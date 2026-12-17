#!/usr/bin/env python3
"""Evaluate zero-shot detections against silver, human-review-pending annotations."""

import argparse
import json
from pathlib import Path


CANONICAL_CLASSES = (
    "person",
    "two_wheeler",
    "auto_rickshaw",
    "cycle_rickshaw",
    "bicycle",
    "car",
    "bus",
    "truck",
    "lcv",
    "other_vehicle",
)


_CLASS_MAP = {
    "motorcycle": "two_wheeler",
    "three_wheeler": "auto_rickshaw",
    "hatchback": "car",
    "sedan": "car",
    "suv": "car",
    "muv": "car",
    "van": "car",
    "mini_bus": "bus",
    "tempo_traveller": "bus",
}
_CLASS_MAP.update({name: name for name in CANONICAL_CLASSES})


def canonical_class(label):
    """Return a supported canonical class, or None for an unmapped model label."""
    if not isinstance(label, str):
        return None
    normalized = "_".join(label.strip().lower().replace("-", " ").split())
    return _CLASS_MAP.get(normalized)


def _validate_ground_truth_classes(ground_truth):
    for index, target in enumerate(ground_truth):
        source_label = target.get("class") if isinstance(target, dict) else None
        if canonical_class(source_label) is None:
            raise ValueError(
                f"unsupported ground-truth class at index {index}: {source_label!r}"
            )


def intersection_over_union(first, second):
    ax1, ay1, ax2, ay2 = first
    bx1, by1, bx2, by2 = second
    intersection_width = max(0.0, min(ax2, bx2) - max(ax1, bx1))
    intersection_height = max(0.0, min(ay2, by2) - max(ay1, by1))
    intersection = intersection_width * intersection_height
    first_area = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    second_area = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = first_area + second_area - intersection
    return intersection / union if union > 0 else 0.0


def match_frame(detections, ground_truth, iou_threshold=0.5):
    """Greedily match supported predictions to same-class GT, confidence first."""
    _validate_ground_truth_classes(ground_truth)
    assignments = []
    errors = []
    ignored_predictions = []
    matched_ground_truth = set()
    prepared = []
    for index, detection in enumerate(detections):
        source_label = detection.get("operational_class") or detection.get("model_class_name")
        class_name = canonical_class(source_label)
        if class_name is None:
            ignored_predictions.append(
                {
                    "prediction_index": index,
                    "model_class": source_label,
                    "reason": "unsupported_or_unmapped_model_class",
                }
            )
            continue
        prepared.append((index, detection, class_name))
    prepared.sort(key=lambda row: (-float(row[1].get("confidence", 0.0)), row[0]))

    for prediction_index, detection, class_name in prepared:
        best = None
        for ground_truth_index, target in enumerate(ground_truth):
            if ground_truth_index in matched_ground_truth:
                continue
            target_class = canonical_class(target.get("class"))
            if target_class != class_name:
                continue
            score = intersection_over_union(detection["bbox_xyxy"], target["bbox_xyxy"])
            if score >= iou_threshold and (best is None or score > best[0]):
                best = (score, ground_truth_index)
        if best is None:
            errors.append(
                {
                    "status": "FP",
                    "class": class_name,
                    "prediction_index": prediction_index,
                    "confidence": float(detection.get("confidence", 0.0)),
                }
            )
            continue
        score, ground_truth_index = best
        matched_ground_truth.add(ground_truth_index)
        assignments.append(
            {
                "status": "TP",
                "class": class_name,
                "prediction_index": prediction_index,
                "ground_truth_index": ground_truth_index,
                "confidence": float(detection.get("confidence", 0.0)),
                "iou": score,
            }
        )

    for ground_truth_index, target in enumerate(ground_truth):
        if ground_truth_index not in matched_ground_truth:
            errors.append(
                {
                    "status": "FN",
                    "class": canonical_class(target.get("class")),
                    "ground_truth_index": ground_truth_index,
                }
            )
    return {
        "assignments": assignments,
        "errors": errors,
        "ignored_predictions": ignored_predictions,
    }


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def summarize_metrics(counts):
    """Aggregate fixed-confidence counts without inventing zero-denominator scores."""
    per_class = {}
    totals = {"tp": 0, "fp": 0, "fn": 0}
    for class_name in CANONICAL_CLASSES:
        values = counts.get(class_name, {})
        tp = int(values.get("tp", 0))
        fp = int(values.get("fp", 0))
        fn = int(values.get("fn", 0))
        totals["tp"] += tp
        totals["fp"] += fp
        totals["fn"] += fn
        per_class[class_name] = {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "support": tp + fn,
            "prediction_count": tp + fp,
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
        }
    micro = dict(totals)
    micro.update(
        {
            "precision": _ratio(totals["tp"], totals["tp"] + totals["fp"]),
            "recall": _ratio(totals["tp"], totals["tp"] + totals["fn"]),
        }
    )
    macro = {}
    for metric in ("precision", "recall"):
        defined = [values[metric] for values in per_class.values() if values[metric] is not None]
        macro[metric] = sum(defined) / len(defined) if defined else None
    return {"per_class": per_class, "micro": micro, "macro": macro}


def _load_jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def evaluate_annotations(
    predictions_path, queue_path, annotations_dir, output_dir, predictions_summary_path
):
    """Evaluate only queued frames and write auditable silver-status artifacts."""
    queue_rows = _load_jsonl(queue_path)
    annotations_dir = Path(annotations_dir)
    annotations = {}
    for queue_row in queue_rows:
        annotation_path = annotations_dir / f"{queue_row['annotation_id']}.json"
        annotation = json.loads(annotation_path.read_text(encoding="utf-8"))
        if annotation.get("annotation_id") != queue_row["annotation_id"]:
            raise ValueError(f"annotation id mismatch: {annotation_path}")
        if annotation.get("frame_id") != queue_row["frame_id"]:
            raise ValueError(f"frame id mismatch: {annotation_path}")
        if annotation.get("annotation_status") != "silver_pending_human":
            raise ValueError(f"annotation is not silver_pending_human: {annotation_path}")
        if annotation.get("promotion_evidence") is not False:
            raise ValueError(f"annotation promotion_evidence must be false: {annotation_path}")
        _validate_ground_truth_classes(annotation.get("objects", []))
        annotations[annotation["frame_id"]] = annotation

    prediction_rows = _load_jsonl(predictions_path)
    run_summary = json.loads(Path(predictions_summary_path).read_text(encoding="utf-8"))
    model_names = {model["name"] for model in run_summary["models"]}
    queued_predictions = [row for row in prediction_rows if row["frame_id"] in annotations]
    observed_model_names = {row["model_name"] for row in queued_predictions}
    undeclared_models = sorted(observed_model_names - model_names)
    if undeclared_models:
        raise ValueError(
            "undeclared prediction models (absent from run summary): "
            + ", ".join(undeclared_models)
        )
    expected_pairs = {
        (model_name, frame_id) for model_name in model_names for frame_id in annotations
    }
    observed_pairs = {
        (row["model_name"], row["frame_id"]) for row in queued_predictions
    }
    missing_pairs = sorted(expected_pairs - observed_pairs)
    if missing_pairs:
        missing_ids = ", ".join(
            f"{model_name}/{annotations[frame_id]['annotation_id']}/{frame_id}"
            for model_name, frame_id in missing_pairs
        )
        raise ValueError(f"missing model/frame predictions: {missing_ids}")

    model_states = {}
    seen_prediction_pairs = set()
    match_rows = []
    for prediction in prediction_rows:
        frame_id = prediction["frame_id"]
        annotation = annotations.get(frame_id)
        if annotation is None:
            continue
        model_name = prediction["model_name"]
        pair = (model_name, frame_id)
        if pair in seen_prediction_pairs:
            raise ValueError(f"duplicate predictions for {model_name}/{frame_id}")
        seen_prediction_pairs.add(pair)
        state = model_states.setdefault(
            model_name, {"counts": {}, "frame_count": 0, "excluded_unusable_frame_count": 0}
        )
        if annotation.get("image_usability") == "unusable":
            state["excluded_unusable_frame_count"] += 1
            result = {"assignments": [], "errors": [], "ignored_predictions": []}
            scoring_status = "excluded_unusable_frame"
        else:
            state["frame_count"] += 1
            result = match_frame(
                prediction.get("detections", []), annotation.get("objects", [])
            )
            scoring_status = "scored"
            for assignment in result["assignments"]:
                class_counts = state["counts"].setdefault(
                    assignment["class"], {"tp": 0, "fp": 0, "fn": 0}
                )
                class_counts["tp"] += 1
            for error in result["errors"]:
                class_counts = state["counts"].setdefault(
                    error["class"], {"tp": 0, "fp": 0, "fn": 0}
                )
                class_counts[{"FP": "fp", "FN": "fn"}[error["status"]]] += 1
        match_rows.append(
            {
                "model_name": model_name,
                "annotation_id": annotation["annotation_id"],
                "frame_id": frame_id,
                "evaluation_status": "silver_pending_human",
                "promotion_evidence": False,
                "scoring_status": scoring_status,
                **result,
            }
        )

    models = []
    for model_name, state in model_states.items():
        models.append(
            {
                "model_name": model_name,
                "frame_count": state["frame_count"],
                "excluded_unusable_frame_count": state["excluded_unusable_frame_count"],
                "evaluation_status": "silver_pending_human",
                "promotion_evidence": False,
                **summarize_metrics(state["counts"]),
            }
        )
    summary = {
        "schema_version": 1,
        "evaluation_status": "silver_pending_human",
        "promotion_evidence": False,
        "human_ground_truth": False,
        "interpretation_warning": (
            "Silver VLM labels are pending human review; these metrics are not promotion evidence."
        ),
        "iou_threshold": 0.5,
        "confidence_filter": "none; predictions evaluated at their existing confidence threshold",
        "annotation_count": len(queue_rows),
        "scored_annotation_count": sum(
            annotation.get("image_usability") != "unusable"
            for annotation in annotations.values()
        ),
        "excluded_unusable_annotation_count": sum(
            annotation.get("image_usability") == "unusable"
            for annotation in annotations.values()
        ),
        "models": models,
    }
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    with (output_dir / "matches.jsonl").open("w", encoding="utf-8", newline="\n") as handle:
        for row in match_rows:
            handle.write(json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n")
    return summary


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--predictions", type=Path, required=True)
    parser.add_argument(
        "--predictions-summary", type=Path, required=True, help="run_benchmark summary.json"
    )
    parser.add_argument("--queue", type=Path, required=True, help="annotation_queue.jsonl")
    parser.add_argument("--annotations-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    summary = evaluate_annotations(
        predictions_path=args.predictions,
        predictions_summary_path=args.predictions_summary,
        queue_path=args.queue,
        annotations_dir=args.annotations_dir,
        output_dir=args.output_dir,
    )
    print(
        json.dumps(
            {
                "evaluation_status": summary["evaluation_status"],
                "promotion_evidence": summary["promotion_evidence"],
                "model_count": len(summary["models"]),
            },
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
