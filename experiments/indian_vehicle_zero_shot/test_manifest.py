import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from experiments.indian_vehicle_zero_shot.build_manifest import sha256_file


EXPERIMENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = EXPERIMENT_DIR.parents[1]
BUILD_MANIFEST = EXPERIMENT_DIR / "build_manifest.py"


class ManifestBuilderTests(unittest.TestCase):
    def test_cli_builds_deterministic_manifest_with_frame_metadata(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            frames = temp / "census" / "frames"
            frames.mkdir(parents=True)
            for filename, value in [("ZEBRA_BOX2.jpg", 20), ("ALPHA__PTZ.jpg", 10)]:
                image = np.full((12, 18, 3), value, dtype=np.uint8)
                self.assertTrue(cv2.imwrite(str(frames / filename), image))

            output = temp / "manifest.jsonl"
            command = [
                sys.executable,
                str(BUILD_MANIFEST),
                "--repo-root",
                str(temp),
                "--frames-dir",
                "census/frames",
                "--output",
                str(output),
            ]
            first = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(first.returncode, 0, first.stderr)
            first_bytes = output.read_bytes()

            rows = [json.loads(line) for line in first_bytes.splitlines()]
            self.assertEqual([row["frame_id"] for row in rows], ["ALPHA__PTZ", "ZEBRA_BOX2"])
            for row, filename in zip(rows, ["ALPHA__PTZ.jpg", "ZEBRA_BOX2.jpg"]):
                self.assertEqual(row["city"], "kanpur")
                self.assertEqual(row["camera_id"], Path(filename).stem)
                self.assertEqual(row["source_path"], f"census/frames/{filename}")
                self.assertEqual((row["width"], row["height"]), (18, 12))
                self.assertEqual(len(row["sha256"]), 64)

            second = subprocess.run(command, capture_output=True, text=True, check=False)
            self.assertEqual(second.returncode, 0, second.stderr)
            self.assertEqual(output.read_bytes(), first_bytes)

    def test_validation_rejects_duplicate_frame_ids(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            image_path = temp / "census" / "frames" / "DUPLICATE.jpg"
            image_path.parent.mkdir(parents=True)
            self.assertTrue(cv2.imwrite(str(image_path), np.zeros((8, 10, 3), dtype=np.uint8)))
            record = {
                "frame_id": "DUPLICATE",
                "city": "kanpur",
                "camera_id": "DUPLICATE",
                "source_path": "census/frames/DUPLICATE.jpg",
                "sha256": sha256_file(image_path),
                "width": 10,
                "height": 8,
            }
            manifest = temp / "duplicates.jsonl"
            manifest.write_text(json.dumps(record) + "\n" + json.dumps(record) + "\n", encoding="utf-8")

            result = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_MANIFEST),
                    "--repo-root",
                    str(temp),
                    "--validate",
                    str(manifest),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("duplicate frame_id", result.stderr.lower())

    def test_validation_rejects_changed_frame_hash(self):
        with tempfile.TemporaryDirectory(dir=REPO_ROOT) as temp_dir:
            temp = Path(temp_dir)
            image_path = temp / "census" / "frames" / "CHANGED.jpg"
            image_path.parent.mkdir(parents=True)
            self.assertTrue(cv2.imwrite(str(image_path), np.zeros((8, 10, 3), dtype=np.uint8)))
            record = {
                "frame_id": "CHANGED",
                "city": "kanpur",
                "camera_id": "CHANGED",
                "source_path": "census/frames/CHANGED.jpg",
                "sha256": sha256_file(image_path),
                "width": 10,
                "height": 8,
            }
            manifest = temp / "changed.jsonl"
            manifest.write_text(json.dumps(record) + "\n", encoding="utf-8")
            self.assertTrue(cv2.imwrite(str(image_path), np.full((8, 10, 3), 255, dtype=np.uint8)))

            result = subprocess.run(
                [
                    sys.executable,
                    str(BUILD_MANIFEST),
                    "--repo-root",
                    str(temp),
                    "--validate",
                    str(manifest),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("hash mismatch", result.stderr.lower())


if __name__ == "__main__":
    unittest.main()
