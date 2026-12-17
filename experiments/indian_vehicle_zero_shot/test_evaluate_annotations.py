import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock


class CanonicalMappingTests(unittest.TestCase):
    def test_model_labels_map_without_collapsing_truck_lcv_or_inventing_cycle_rickshaw(self):
        from evaluate_annotations import canonical_class

        cases = {
            "motorcycle": "two_wheeler",
            "Two-wheeler": "two_wheeler",
            "Three-wheeler": "auto_rickshaw",
            "Hatchback": "car",
            "Sedan": "car",
            "SUV": "car",
            "MUV": "car",
            "Van": "car",
            "Mini-bus": "bus",
            "Tempo-traveller": "bus",
            "Truck": "truck",
            "LCV": "lcv",
            "Bicycle": "bicycle",
            "person": "person",
            "Others": None,
        }
        for source, expected in cases.items():
            with self.subTest(source=source):
                self.assertEqual(canonical_class(source), expected)


class FrameMatchingTests(unittest.TestCase):
    def test_unsupported_ground_truth_class_is_rejected(self):
        from evaluate_annotations import match_frame

        with self.assertRaisesRegex(ValueError, "ground.truth.*Others"):
            match_frame(
                [],
                [{"class": "Others", "bbox_xyxy": [0, 0, 10, 10]}],
            )

    def test_iou_threshold_confidence_order_and_one_to_one_matching(self):
        from evaluate_annotations import match_frame

        detections = [
            {
                "bbox_xyxy": [6, 0, 16, 10],
                "confidence": 0.4,
                "operational_class": "car",
            },
            {
                "bbox_xyxy": [0, 0, 10, 10],
                "confidence": 0.8,
                "operational_class": "car",
            },
            {
                "bbox_xyxy": [0, 0, 10, 10],
                "confidence": 0.9,
                "operational_class": "car",
            },
        ]
        ground_truth = [
            {
                "class": "car",
                "bbox_xyxy": [0, 0, 10, 10],
                "occlusion": "none",
                "truncated": False,
                "difficult": False,
            }
        ]
        result = match_frame(detections, ground_truth)
        self.assertEqual(len(result["assignments"]), 1)
        self.assertEqual(result["assignments"][0]["prediction_index"], 2)
        self.assertAlmostEqual(result["assignments"][0]["iou"], 1.0)
        self.assertEqual(
            [(error["status"], error["prediction_index"]) for error in result["errors"]],
            [("FP", 1), ("FP", 0)],
        )


class MetricAggregationTests(unittest.TestCase):
    def test_zero_denominators_produce_null_not_division_errors(self):
        from evaluate_annotations import summarize_metrics

        result = summarize_metrics(
            {
                "car": {"tp": 0, "fp": 1, "fn": 0},
                "person": {"tp": 0, "fp": 0, "fn": 0},
            }
        )
        self.assertEqual(result["per_class"]["car"]["precision"], 0.0)
        self.assertIsNone(result["per_class"]["car"]["recall"])
        self.assertIsNone(result["per_class"]["person"]["precision"])
        self.assertIsNone(result["per_class"]["person"]["recall"])
        self.assertEqual(result["micro"]["precision"], 0.0)
        self.assertIsNone(result["micro"]["recall"])
        self.assertEqual(result["macro"]["precision"], 0.0)
        self.assertIsNone(result["macro"]["recall"])
        empty = summarize_metrics({})
        self.assertIsNone(empty["micro"]["precision"])
        self.assertIsNone(empty["macro"]["recall"])


class EvaluationArtifactTests(unittest.TestCase):
    def _write_case(self, root, annotations, predictions, model_names=None):
        root = Path(root)
        annotations_dir = root / "annotations"
        annotations_dir.mkdir()
        queue_rows = []
        for annotation in annotations:
            annotation = {
                "annotation_status": "silver_pending_human",
                "promotion_evidence": False,
                "image_usability": "usable",
                "objects": [],
                **annotation,
            }
            (annotations_dir / f"{annotation['annotation_id']}.json").write_text(
                json.dumps(annotation), encoding="utf-8"
            )
            queue_rows.append(
                {
                    "annotation_id": annotation["annotation_id"],
                    "frame_id": annotation["frame_id"],
                }
            )
        queue = root / "queue.jsonl"
        queue.write_text(
            "".join(json.dumps(row) + "\n" for row in queue_rows), encoding="utf-8"
        )
        prediction_file = root / "predictions.jsonl"
        prediction_file.write_text(
            "".join(json.dumps(row) + "\n" for row in predictions), encoding="utf-8"
        )
        if model_names is None:
            model_names = list(dict.fromkeys(row["model_name"] for row in predictions))
        (root / "summary.json").write_text(
            json.dumps({"models": [{"name": name} for name in model_names]}),
            encoding="utf-8",
        )
        return prediction_file, queue, annotations_dir, root / "summary.json"

    def test_annotation_promotion_evidence_must_remain_false(self):
        from evaluate_annotations import evaluate_annotations

        annotations = [
            {
                "annotation_id": "eval-1",
                "frame_id": "frame-1",
                "promotion_evidence": True,
            }
        ]
        predictions = [
            {"model_name": "coco", "frame_id": "frame-1", "detections": []}
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, predictions
            )
            output = Path(temporary) / "evaluation"
            with self.assertRaisesRegex(ValueError, "promotion_evidence.*false"):
                evaluate_annotations(
                    prediction_file, queue, annotations_dir, output, predictions_summary
                )
            self.assertFalse((output / "summary.json").exists())

    def test_prediction_model_not_declared_in_run_summary_fails_coverage(self):
        from evaluate_annotations import evaluate_annotations

        annotations = [
            {"annotation_id": "eval-1", "frame_id": "frame-1"},
            {"annotation_id": "eval-2", "frame_id": "frame-2"},
        ]
        predictions = [
            {"model_name": model, "frame_id": frame_id, "detections": []}
            for model in ("coco", "rogue")
            for frame_id in ("frame-1", "frame-2")
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, predictions, model_names=["coco"]
            )
            output = Path(temporary) / "evaluation"
            with self.assertRaisesRegex(ValueError, "undeclared.*rogue"):
                evaluate_annotations(
                    prediction_file, queue, annotations_dir, output, predictions_summary
                )
            self.assertFalse((output / "summary.json").exists())

    def test_declared_model_with_no_prediction_rows_fails_coverage(self):
        from evaluate_annotations import evaluate_annotations

        annotations = [
            {"annotation_id": "eval-1", "frame_id": "frame-1"},
            {"annotation_id": "eval-2", "frame_id": "frame-2"},
        ]
        predictions = [
            {"model_name": "coco", "frame_id": frame_id, "detections": []}
            for frame_id in ("frame-1", "frame-2")
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, predictions, model_names=["coco", "uvh26"]
            )
            output = Path(temporary) / "evaluation"
            with self.assertRaises(ValueError) as caught:
                evaluate_annotations(
                    prediction_file, queue, annotations_dir, output, predictions_summary
                )
            message = str(caught.exception)
            self.assertIn("uvh26/eval-1/frame-1", message)
            self.assertIn("uvh26/eval-2/frame-2", message)
            self.assertFalse((output / "summary.json").exists())

    def test_missing_model_frame_predictions_fail_before_writing_metrics(self):
        from evaluate_annotations import evaluate_annotations

        annotations = [
            {"annotation_id": "eval-1", "frame_id": "frame-1"},
            {"annotation_id": "eval-2", "frame_id": "frame-2"},
        ]
        predictions = [
            {"model_name": "coco", "frame_id": "frame-1", "detections": []},
            {"model_name": "uvh26", "frame_id": "frame-2", "detections": []},
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, predictions
            )
            output = Path(temporary) / "evaluation"
            with self.assertRaises(ValueError) as caught:
                evaluate_annotations(
                    prediction_file, queue, annotations_dir, output, predictions_summary
                )
            message = str(caught.exception)
            self.assertIn("coco/eval-2/frame-2", message)
            self.assertIn("uvh26/eval-1/frame-1", message)
            self.assertFalse((output / "summary.json").exists())
            self.assertFalse((output / "matches.jsonl").exists())

    def test_unusable_frames_are_explicitly_excluded_from_scoring(self):
        from evaluate_annotations import evaluate_annotations

        car = {"class": "car", "bbox_xyxy": [0, 0, 10, 10]}
        annotations = [
            {
                "annotation_id": "eval-1",
                "frame_id": "frame-1",
                "objects": [car],
            },
            {
                "annotation_id": "eval-2",
                "frame_id": "frame-2",
                "image_usability": "unusable",
                "objects": [car],
            },
        ]
        predictions = [
            {
                "model_name": "coco",
                "frame_id": "frame-1",
                "detections": [
                    {
                        "operational_class": "car",
                        "bbox_xyxy": [0, 0, 10, 10],
                        "confidence": 0.9,
                    }
                ],
            },
            {
                "model_name": "coco",
                "frame_id": "frame-2",
                "detections": [
                    {
                        "operational_class": "person",
                        "bbox_xyxy": [20, 20, 30, 30],
                        "confidence": 0.8,
                    }
                ],
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, predictions
            )
            output = Path(temporary) / "evaluation"
            summary = evaluate_annotations(
                prediction_file, queue, annotations_dir, output, predictions_summary
            )
            self.assertEqual(summary["annotation_count"], 2)
            self.assertEqual(summary["scored_annotation_count"], 1)
            self.assertEqual(summary["excluded_unusable_annotation_count"], 1)
            model = summary["models"][0]
            self.assertEqual(model["frame_count"], 1)
            self.assertEqual(model["excluded_unusable_frame_count"], 1)
            self.assertEqual(model["micro"]["tp"], 1)
            self.assertEqual(model["micro"]["fp"], 0)
            self.assertEqual(model["micro"]["fn"], 0)
            self.assertEqual(model["micro"]["precision"], 1.0)
            self.assertEqual(model["micro"]["recall"], 1.0)
            matches = [
                json.loads(line)
                for line in (output / "matches.jsonl").read_text().splitlines()
            ]
            self.assertEqual(matches[0]["scoring_status"], "scored")
            self.assertEqual(matches[1]["scoring_status"], "excluded_unusable_frame")
            self.assertEqual(matches[1]["assignments"], [])
            self.assertEqual(matches[1]["errors"], [])
            self.assertEqual(matches[1]["ignored_predictions"], [])
            self.assertEqual(matches[1]["evaluation_status"], "silver_pending_human")
            self.assertFalse(matches[1]["promotion_evidence"])

    def test_invalid_gt_fails_before_writing_metrics_even_without_models(self):
        from evaluate_annotations import evaluate_annotations

        annotations = [
            {
                "annotation_id": "eval-1",
                "frame_id": "frame-1",
                "objects": [{"class": "Others", "bbox_xyxy": [0, 0, 10, 10]}],
            }
        ]
        with tempfile.TemporaryDirectory() as temporary:
            prediction_file, queue, annotations_dir, predictions_summary = self._write_case(
                temporary, annotations, []
            )
            output = Path(temporary) / "evaluation"
            with self.assertRaisesRegex(ValueError, "ground.truth.*Others"):
                evaluate_annotations(
                    prediction_file, queue, annotations_dir, output, predictions_summary
                )
            self.assertFalse((output / "summary.json").exists())

    def test_unsupported_gt_becomes_fn_while_unmapped_predictions_are_ignored(self):
        from evaluate_annotations import evaluate_annotations

        annotation = {
            "annotation_id": "eval-1",
            "frame_id": "frame-1",
            "width": 100,
            "height": 80,
            "image_sha256": "abc123",
            "annotation_status": "silver_pending_human",
            "promotion_evidence": False,
            "image_usability": "usable",
            "objects": [
                {
                    "class": "auto_rickshaw",
                    "bbox_xyxy": [0, 0, 20, 20],
                    "occlusion": "none",
                    "truncated": False,
                    "difficult": False,
                },
                {
                    "class": "person",
                    "bbox_xyxy": [30, 0, 40, 30],
                    "occlusion": "none",
                    "truncated": False,
                    "difficult": False,
                },
            ],
            "review_notes": "pending review",
            "model": "kimi-k2.6",
        }
        predictions = [
            {"model_name": "coco", "frame_id": "frame-1", "detections": []},
            {
                "model_name": "uvh26",
                "frame_id": "frame-1",
                "detections": [
                    {
                        "bbox_xyxy": [0, 0, 10, 10],
                        "confidence": 0.9,
                        "operational_class": None,
                        "model_class_name": "Others",
                    }
                ],
            },
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            annotations = root / "annotations"
            annotations.mkdir()
            (annotations / "eval-1.json").write_text(json.dumps(annotation), encoding="utf-8")
            queue = root / "queue.jsonl"
            queue.write_text(json.dumps({"annotation_id": "eval-1", "frame_id": "frame-1"}) + "\n")
            prediction_file = root / "predictions.jsonl"
            prediction_file.write_text("\n".join(json.dumps(row) for row in predictions) + "\n")
            (root / "summary.json").write_text(
                json.dumps({"models": [{"name": "coco"}, {"name": "uvh26"}]}),
                encoding="utf-8",
            )
            output = root / "evaluation"
            summary = evaluate_annotations(
                prediction_file, queue, annotations, output, root / "summary.json"
            )

            self.assertEqual(summary["evaluation_status"], "silver_pending_human")
            self.assertFalse(summary["promotion_evidence"])
            self.assertFalse(summary["human_ground_truth"])
            self.assertEqual(len(summary["models"]), 2)
            for model in summary["models"]:
                self.assertEqual(model["evaluation_status"], "silver_pending_human")
                self.assertFalse(model["promotion_evidence"])
                self.assertEqual(model["per_class"]["auto_rickshaw"]["fn"], 1)
                self.assertEqual(model["per_class"]["person"]["fn"], 1)
                self.assertEqual(model["micro"]["fp"], 0)
                self.assertIsNone(model["micro"]["precision"])
                self.assertEqual(model["micro"]["recall"], 0.0)
            disk_summary = json.loads((output / "summary.json").read_text())
            self.assertEqual(disk_summary["evaluation_status"], "silver_pending_human")
            matches = [json.loads(line) for line in (output / "matches.jsonl").read_text().splitlines()]
            self.assertEqual(len(matches), 2)
            uvh = next(row for row in matches if row["model_name"] == "uvh26")
            self.assertEqual(uvh["ignored_predictions"][0]["reason"], "unsupported_or_unmapped_model_class")
            self.assertEqual(
                sorted(error["class"] for error in uvh["errors"]),
                ["auto_rickshaw", "person"],
            )

    def test_cli_forwards_all_evaluation_paths(self):
        from evaluate_annotations import main

        argv = [
            "--predictions", "predictions.jsonl",
            "--predictions-summary", "run-summary.json",
            "--queue", "queue.jsonl",
            "--annotations-dir", "annotations",
            "--output-dir", "evaluation",
        ]
        with mock.patch(
            "evaluate_annotations.evaluate_annotations",
            return_value={
                "evaluation_status": "silver_pending_human",
                "promotion_evidence": False,
                "models": [],
            },
        ) as evaluate:
            self.assertEqual(main(argv), 0)
        kwargs = evaluate.call_args.kwargs
        self.assertEqual(str(kwargs["predictions_path"]), "predictions.jsonl")
        self.assertEqual(str(kwargs["predictions_summary_path"]), "run-summary.json")
        self.assertEqual(str(kwargs["queue_path"]), "queue.jsonl")
        self.assertEqual(str(kwargs["annotations_dir"]), "annotations")
        self.assertEqual(str(kwargs["output_dir"]), "evaluation")


if __name__ == "__main__":
    unittest.main()
