import json
import tempfile
import unittest
from pathlib import Path

from experiments.junction_eval import cli


class CLITests(unittest.TestCase):
    def test_coverage_command_filters_camera_and_writes_explicit_output(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as tmp:
            root = Path(tmp)
            manifest = root / "manifest.jsonl"
            records = [
                {"kind": "window_open", "wall": "2026-10-30T10:00:00+05:30", "window": "e0_capture/W", "minutes": 1, "cams": ["a", "b"]},
                {"kind": "stream_start", "camera_id": "a", "name": "IIT GATE TIRAHA _BOX2", "wall": "2026-10-30T10:00:01+05:30", "dir": "e0_capture/W/box2"},
                {"kind": "stream_start", "camera_id": "b", "name": "Other", "wall": "2026-10-30T10:00:01+05:30", "dir": "e0_capture/W/other"},
                {"kind": "segment_open", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:05+05:30"},
                {"kind": "segment_close", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:15+05:30"},
            ]
            manifest.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
            output = root / "audit.json"
            self.assertIsNotNone(getattr(cli, "main", None))
            status = cli.main([
                "coverage", "--manifest", str(manifest), "--camera", "box2",
                "--output", str(output),
            ])
            self.assertEqual(status, 0)
            cameras = [cam for window in json.loads(output.read_text())["windows"] for cam in window["cameras"]]
            self.assertEqual([cam["camera_id"] for cam in cameras], ["a"])
            self.assertEqual(cameras[0]["closed_segment_union_seconds"], 10.0)


if __name__ == "__main__":
    unittest.main()
