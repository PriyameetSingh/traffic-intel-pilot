import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from experiments.indian_vehicle_zero_shot.build_manifest import build_manifest, write_manifest


EXPERIMENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXPERIMENT_DIR.parents[1]
RUN_BENCHMARK = EXPERIMENT_DIR / "run_benchmark.py"


class BenchmarkCliTests(unittest.TestCase):
    def test_missing_manifest_fails_honestly_before_loading_a_model(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            result = subprocess.run(
                [
                    sys.executable,
                    str(RUN_BENCHMARK),
                    "--repo-root",
                    str(temp),
                    "--manifest",
                    str(temp / "missing-manifest.jsonl"),
                    "--output-dir",
                    str(temp / "output"),
                    "--model-spec",
                    f"uvh26={temp / 'weights.pt'}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("manifest", result.stderr.lower())
            self.assertIn("not found", result.stderr.lower())
            self.assertNotIn("traceback", result.stderr.lower())
            self.assertFalse((temp / "output").exists())

    def test_corrupt_manifest_fails_honestly_before_loading_a_model(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            manifest = temp / "corrupt-manifest.jsonl"
            manifest.write_text('{"frame_id": "BROKEN"\n', encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    str(RUN_BENCHMARK),
                    "--repo-root",
                    str(temp),
                    "--manifest",
                    str(manifest),
                    "--output-dir",
                    str(temp / "output"),
                    "--model-spec",
                    f"uvh26={temp / 'weights.pt'}",
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("invalid json", result.stderr.lower())
            self.assertNotIn("traceback", result.stderr.lower())
            self.assertFalse((temp / "output").exists())

    def test_cli_runs_with_fake_local_ultralytics_and_forwards_options(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            image_path = temp / "census" / "frames" / "A_BOX1.jpg"
            image_path.parent.mkdir(parents=True)
            self.assertTrue(cv2.imwrite(str(image_path), np.zeros((20, 30, 3), dtype=np.uint8)))
            manifest = temp / "manifest.jsonl"
            write_manifest(build_manifest(temp), manifest)
            weights = temp / "uvh.pt"
            weights.write_bytes(b"fake local weights")
            (temp / "ultralytics.py").write_text(
                "import numpy as np\n"
                "class Boxes:\n"
                "    xyxy = np.array([[2, 3, 12, 13]], dtype=np.float32)\n"
                "    conf = np.array([0.75], dtype=np.float32)\n"
                "    cls = np.array([6], dtype=np.float32)\n"
                "class Result:\n"
                "    boxes = Boxes()\n"
                "    names = {6: 'Three-wheeler'}\n"
                "class YOLO:\n"
                "    def __init__(self, weights):\n"
                "        self.weights = weights\n"
                "    def predict(self, source, conf, imgsz, device, verbose):\n"
                "        return [Result()]\n",
                encoding="utf-8",
            )
            environment = os.environ.copy()
            environment["PYTHONPATH"] = str(temp) + os.pathsep + environment.get("PYTHONPATH", "")
            output = temp / "output"
            result = subprocess.run(
                [
                    sys.executable,
                    str(RUN_BENCHMARK),
                    "--repo-root",
                    str(temp),
                    "--manifest",
                    str(manifest),
                    "--output-dir",
                    str(output),
                    "--model-spec",
                    f"uvh26={weights}",
                    "--conf",
                    "0.4",
                    "--imgsz",
                    "320",
                    "--device",
                    "cpu",
                    "--limit",
                    "1",
                    "--save-previews",
                ],
                capture_output=True,
                text=True,
                check=False,
                env=environment,
            )

            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue((output / "predictions.jsonl").is_file(), "predictions.jsonl was not written")
            rows = [json.loads(line) for line in (output / "predictions.jsonl").read_text().splitlines()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["detections"][0]["model_class_id"], 6)
            summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["config"], {"conf": 0.4, "imgsz": 320, "device": "cpu", "limit": 1})
            self.assertEqual(summary["evaluation_status"], "unlabelled_smoke")
            self.assertTrue((output / "previews" / "uvh26" / "A_BOX1.jpg").is_file())


if __name__ == "__main__":
    unittest.main()
