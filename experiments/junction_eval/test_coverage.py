import json
import tempfile
import unittest
from pathlib import Path

from experiments.junction_eval import coverage


class ManifestFixture(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def write_manifest(self, records):
        path = self.root / "manifest.jsonl"
        path.write_text("".join(json.dumps(row) + "\n" for row in records), encoding="utf-8")
        return path


class CoverageAuditTests(ManifestFixture):
    def test_segments_inherit_full_stream_directory_across_overlapping_windows(self):
        records = [
            {"kind": "window_open", "wall": "2026-10-30T10:00:00+05:30", "window": "e0_capture/A", "minutes": 1, "cams": ["a"]},
            {"kind": "stream_start", "camera_id": "a", "name": "Cam A", "wall": "2026-10-30T10:00:02+05:30", "dir": "e0_capture/A/cam-a"},
            {"kind": "segment_open", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:10+05:30"},
            {"kind": "segment_close", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:20+05:30", "size_bytes": 10},
            {"kind": "window_open", "wall": "2026-10-30T10:00:30+05:30", "window": "e0_capture/B", "minutes": 1, "cams": ["b"]},
            {"kind": "stream_start", "camera_id": "b", "name": "Cam B", "wall": "2026-10-30T10:00:31+05:30", "dir": "e0_capture/B/cam-b"},
            {"kind": "segment_open", "camera_id": "b", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:35+05:30"},
            {"kind": "segment_close", "camera_id": "b", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:45+05:30", "size_bytes": 20},
            {"kind": "segment_open", "camera_id": "a", "file": "seg_9999.ts", "wall": "2026-10-30T10:00:50+05:30"},
            {"kind": "window_close", "wall": "2026-10-30T10:00:55+05:30"},
            {"kind": "window_close", "wall": "2026-10-30T10:01:00+05:30"},
        ]
        result = coverage.audit_manifest(self.write_manifest(records))
        self.assertEqual([w["window"] for w in result.get("windows", [])], ["e0_capture/A", "e0_capture/B"])
        a = result["windows"][0]["cameras"][0]
        b = result["windows"][1]["cameras"][0]
        self.assertEqual(a["closed_segments"][0]["path"], "e0_capture/A/cam-a/seg_0000.ts")
        self.assertEqual(b["closed_segments"][0]["path"], "e0_capture/B/cam-b/seg_0000.ts")
        self.assertEqual(a["closed_segment_union_seconds"], 10.0)
        self.assertEqual(b["closed_segment_union_seconds"], 10.0)
        self.assertEqual([s["path"] for s in a["unclosed_segments"]], ["e0_capture/A/cam-a/seg_9999.ts"])

    def test_planned_coverage_clips_segment_union_and_preserves_gaps_and_reconnects(self):
        records = [
            {"kind": "window_open", "wall": "2026-10-30T10:00:00+05:30", "window": "e0_capture/A", "minutes": 1, "cams": ["a"]},
            {"kind": "stream_start", "camera_id": "a", "name": "Cam A", "wall": "2026-10-30T09:59:59+05:30", "dir": "e0_capture/A/cam-a"},
            {"kind": "segment_open", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T09:59:50+05:30"},
            {"kind": "segment_close", "camera_id": "a", "file": "seg_0000.ts", "wall": "2026-10-30T10:00:20+05:30"},
            {"kind": "segment_open", "camera_id": "a", "file": "seg_0001.ts", "wall": "2026-10-30T10:00:20+05:30"},
            {"kind": "segment_close", "camera_id": "a", "file": "seg_0001.ts", "wall": "2026-10-30T10:00:35+05:30"},
            {"kind": "stream_died", "camera_id": "a", "wall": "2026-10-30T10:00:36+05:30", "rc": 255, "attempt": 1},
            {"kind": "stream_reconnect", "camera_id": "a", "wall": "2026-10-30T10:00:37+05:30", "attempt": 2},
            {"kind": "segment_open", "camera_id": "a", "file": "seg_0002.ts", "wall": "2026-10-30T10:00:50+05:30"},
        ]
        result = coverage.audit_manifest(self.write_manifest(records))
        camera = result["windows"][0]["cameras"][0]
        self.assertEqual(camera.get("planned_duration_seconds"), 60.0)
        self.assertEqual(camera.get("closed_segment_union_seconds"), 35.0)
        self.assertEqual(camera.get("coverage_ratio"), 35.0 / 60.0)
        self.assertEqual(camera.get("gaps"), [{
            "start": "2026-10-30T10:00:35+05:30",
            "end": "2026-10-30T10:01:00+05:30",
            "duration_seconds": 25.0,
        }])
        self.assertEqual(len(camera.get("stream_deaths", [])), 1)
        self.assertEqual(len(camera.get("stream_reconnects", [])), 1)


if __name__ == "__main__":
    unittest.main()
