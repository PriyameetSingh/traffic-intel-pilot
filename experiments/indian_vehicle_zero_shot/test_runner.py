import json
import inspect
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from experiments.indian_vehicle_zero_shot import run_benchmark as runner
from experiments.indian_vehicle_zero_shot.build_manifest import build_manifest, sha256_file, write_manifest


EXPERIMENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXPERIMENT_DIR.parents[1]
MAPPING_CONFIG = EXPERIMENT_DIR / "model_mappings.json"


class FakeBoxes:
    def __init__(self, xyxy, confidence, class_ids):
        self.xyxy = np.asarray(xyxy, dtype=np.float32)
        self.conf = np.asarray(confidence, dtype=np.float32)
        self.cls = np.asarray(class_ids, dtype=np.float32)


class FakeResult:
    def __init__(self, boxes, names):
        self.boxes = boxes
        self.names = names


class FakeModel:
    def __init__(self, name, results):
        self.name = name
        self.results = results
        self.predict_calls = []

    def predict(self, source, **kwargs):
        self.predict_calls.append({"source": source, **kwargs})
        return [self.results[Path(source).stem]]


def empty_result(names):
    return FakeResult(FakeBoxes([], [], []), names)


class BenchmarkRunnerTests(unittest.TestCase):
    def test_unlabelled_smoke_preserves_raw_detections_provenance_and_null_accuracy(self):
        self.assertTrue(hasattr(runner, "run_benchmark"), "benchmark runner API is missing")
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            frames = temp / "census" / "frames"
            frames.mkdir(parents=True)
            for filename, value in [("B_BOX2.jpg", 30), ("A_BOX1.jpg", 10)]:
                self.assertTrue(cv2.imwrite(str(frames / filename), np.full((12, 16, 3), value, dtype=np.uint8)))
            manifest = temp / "manifest.jsonl"
            write_manifest(build_manifest(temp), manifest)
            uvh_weights = temp / "uvh.pt"
            coco_weights = temp / "coco.pt"
            uvh_weights.write_bytes(b"fake UVH weights")
            coco_weights.write_bytes(b"fake COCO weights")

            uvh_names = {6: "Three-wheeler", 99: "Unsupported"}
            uvh = FakeModel(
                "uvh26",
                {
                    "A_BOX1": FakeResult(
                        FakeBoxes([[1, 2, 11, 12], [3, 4, 13, 14]], [0.9, 0.8], [6, 99]),
                        uvh_names,
                    ),
                    "B_BOX2": empty_result(uvh_names),
                },
            )
            coco_names = {0: "person"}
            coco = FakeModel(
                "coco",
                {
                    "A_BOX1": FakeResult(FakeBoxes([[5, 6, 15, 16]], [0.7], [0]), coco_names),
                    "B_BOX2": empty_result(coco_names),
                },
            )
            models = {"uvh26": uvh, "coco": coco}
            load_order = []

            def model_factory(name, weights_path):
                load_order.append((name, weights_path))
                return models[name]

            summary = runner.run_benchmark(
                manifest_path=manifest,
                repo_root=temp,
                output_dir=temp / "output",
                model_specs=[f"uvh26={uvh_weights}", f"coco={coco_weights}"],
                mapping_config=MAPPING_CONFIG,
                conf=0.4,
                imgsz=320,
                device="cpu",
                model_factory=model_factory,
            )

            self.assertEqual([name for name, _ in load_order], ["uvh26", "coco"])
            expected_sources = [str(frames / "A_BOX1.jpg"), str(frames / "B_BOX2.jpg")]
            self.assertEqual([call["source"] for call in uvh.predict_calls], expected_sources)
            self.assertEqual([call["source"] for call in coco.predict_calls], expected_sources)
            for model in (uvh, coco):
                for call in model.predict_calls:
                    self.assertEqual(call["conf"], 0.4)
                    self.assertEqual(call["imgsz"], 320)
                    self.assertEqual(call["device"], "cpu")
                    self.assertNotIn("classes", call)

            prediction_rows = [
                json.loads(line)
                for line in (temp / "output" / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
            ]
            self.assertEqual([row["model_name"] for row in prediction_rows], ["uvh26", "uvh26", "coco", "coco"])
            self.assertEqual([row["frame_id"] for row in prediction_rows], ["A_BOX1", "B_BOX2", "A_BOX1", "B_BOX2"])
            detections = prediction_rows[0]["detections"]
            self.assertEqual([det["model_class_id"] for det in detections], [6, 99])
            self.assertEqual(detections[0]["model_class_name"], "Three-wheeler")
            self.assertEqual(detections[0]["bbox_xyxy"], [1.0, 2.0, 11.0, 12.0])
            self.assertAlmostEqual(detections[0]["confidence"], 0.9)
            self.assertEqual(detections[0]["operational_class"], "three_wheeler")
            self.assertEqual(detections[0]["rollup"], "passenger")
            self.assertIsNone(detections[1]["operational_class"])
            self.assertIsNone(detections[1]["rollup"])
            self.assertIsInstance(prediction_rows[0]["inference_latency_ms"], float)
            self.assertGreaterEqual(prediction_rows[0]["inference_latency_ms"], 0.0)
            self.assertEqual(prediction_rows[2]["detections"][0]["operational_class"], "person")

            self.assertEqual(summary["evaluation_status"], "unlabelled_smoke")
            self.assertIsNone(summary["precision"])
            self.assertIsNone(summary["recall"])
            self.assertIsNone(summary["mAP"])
            self.assertIn("not accuracy", summary["interpretation_warning"])
            self.assertEqual(summary["config"], {"conf": 0.4, "imgsz": 320, "device": "cpu", "limit": None})
            for key in ("python", "ultralytics", "torch", "opencv", "cuda"):
                self.assertIn(key, summary["environment"])
            saved_summary = json.loads((temp / "output" / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(saved_summary, summary)

            uvh_summary = summary["models"][0]
            self.assertEqual(uvh_summary["weights_sha256"], sha256_file(uvh_weights))
            self.assertEqual(uvh_summary["frame_count"], 2)
            self.assertEqual(uvh_summary["image_count_with_detections"], 1)
            self.assertEqual(uvh_summary["image_count_without_detections"], 1)
            self.assertEqual(uvh_summary["detection_count"], 2)
            self.assertEqual(uvh_summary["classes"]["6"]["detection_count"], 1)
            self.assertEqual(uvh_summary["classes"]["6"]["image_count"], 1)
            self.assertEqual(uvh_summary["classes"]["99"]["operational_class"], None)
            self.assertEqual(summary["models"][1]["classes"]["0"]["model_class_name"], "person")

    def test_limit_runs_only_requested_manifest_prefix(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            frames = temp / "census" / "frames"
            frames.mkdir(parents=True)
            for filename in ("A_BOX1.jpg", "B_BOX2.jpg"):
                self.assertTrue(cv2.imwrite(str(frames / filename), np.zeros((8, 10, 3), dtype=np.uint8)))
            manifest = temp / "manifest.jsonl"
            write_manifest(build_manifest(temp), manifest)
            weights = temp / "uvh.pt"
            weights.write_bytes(b"fake weights")
            names = {6: "Three-wheeler"}
            model = FakeModel(
                "uvh26",
                {
                    "A_BOX1": FakeResult(FakeBoxes([[1, 2, 3, 4]], [0.9], [6]), names),
                    "B_BOX2": FakeResult(FakeBoxes([[1, 2, 3, 4]], [0.9], [6]), names),
                },
            )

            summary = runner.run_benchmark(
                manifest_path=manifest,
                repo_root=temp,
                output_dir=temp / "output",
                model_specs=[f"uvh26={weights}"],
                mapping_config=MAPPING_CONFIG,
                limit=1,
                model_factory=lambda name, path: model,
            )

            self.assertEqual([call["source"] for call in model.predict_calls], [str(frames / "A_BOX1.jpg")])
            self.assertEqual(summary["models"][0]["frame_count"], 1)
            self.assertEqual(summary["config"]["limit"], 1)
            rows = (temp / "output" / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(rows), 1)
            self.assertEqual(json.loads(rows[0])["frame_id"], "A_BOX1")

    def test_optional_previews_render_labels_and_boxes(self):
        self.assertIn("save_previews", inspect.signature(runner.run_benchmark).parameters)
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            image_path = temp / "census" / "frames" / "A_BOX1.jpg"
            image_path.parent.mkdir(parents=True)
            original = np.zeros((40, 60, 3), dtype=np.uint8)
            self.assertTrue(cv2.imwrite(str(image_path), original))
            manifest = temp / "manifest.jsonl"
            write_manifest(build_manifest(temp), manifest)
            weights = temp / "uvh.pt"
            weights.write_bytes(b"fake weights")
            model = FakeModel(
                "uvh26",
                {"A_BOX1": FakeResult(FakeBoxes([[5, 8, 35, 30]], [0.9], [6]), {6: "Three-wheeler"})},
            )

            runner.run_benchmark(
                manifest_path=manifest,
                repo_root=temp,
                output_dir=temp / "output",
                model_specs=[f"uvh26={weights}"],
                mapping_config=MAPPING_CONFIG,
                save_previews=True,
                model_factory=lambda name, path: model,
            )

            preview_path = temp / "output" / "previews" / "uvh26" / "A_BOX1.jpg"
            self.assertTrue(preview_path.is_file())
            preview = cv2.imread(str(preview_path))
            self.assertIsNotNone(preview)
            self.assertGreater(int(np.count_nonzero(preview)), 0)


if __name__ == "__main__":
    unittest.main()
