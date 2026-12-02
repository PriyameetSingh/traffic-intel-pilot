import subprocess
import unittest
from types import SimpleNamespace

from experiments.junction_eval import evidence


class TimestampMappingTests(unittest.TestCase):
    def audit(self):
        return {
            "manifest_path": "e0_capture/manifest.jsonl",
            "windows": [{
                "window": "e0_capture/W",
                "cameras": [{
                    "camera_id": "cam-a", "camera_name": "Cam A", "camera_view": "view-a",
                    "closed_segments": [{
                        "path": "e0_capture/W/view-a/seg_0000.ts",
                        "wall_open": "2026-10-30T10:00:00+05:30",
                        "wall_close": "2026-10-30T10:00:30+05:30",
                        "wall_duration_seconds": 30.0,
                    }],
                }],
            }],
        }

    def test_mapping_uses_ffprobe_duration_and_emits_review_tolerance(self):
        records = [{"event_id": "e1", "camera_id": "cam-a", "ts": "2026-10-30T10:00:45+05:30"}]
        self.assertIsNotNone(getattr(evidence, "map_timestamps", None))
        mapped = evidence.map_timestamps(
            records, self.audit(), tolerance_seconds=2.0,
            duration_provider=lambda segment: 50.0,
        )
        self.assertEqual(len(mapped), 1)
        evidence_row = mapped[0]
        self.assertEqual(evidence_row.get("status"), "mapped")
        self.assertEqual(evidence_row.get("segment_path"), "e0_capture/W/view-a/seg_0000.ts")
        self.assertEqual(evidence_row.get("media_time_seconds"), 45.0)
        self.assertEqual(evidence_row.get("media_review_interval_seconds"), {"start": 43.0, "end": 47.0})
        self.assertEqual(evidence_row.get("tolerance_seconds"), 2.0)
        self.assertEqual(evidence_row["provenance"]["duration_source"], "ffprobe")
        self.assertEqual(evidence_row["provenance"]["wall_open_source"], "segment_open.wall")
        self.assertEqual(evidence_row["provenance"]["caution"], "estimate_requires_video_review")

    def test_blank_review_queue_comes_only_from_video_and_gate_definitions(self):
        config = {
            "config_version": "proposal-v1", "camera_view": "view-a",
            "gates": [
                {"gate_id": "north-in", "arm_id": "North", "movement": "entry"},
                {"gate_id": "north-out", "arm_id": "North", "movement": "exit"},
            ],
            "provenance": {"model_version": "DO_NOT_COPY_AS_TRUTH"},
        }
        self.assertIsNotNone(getattr(evidence, "make_review_queue", None))
        queue = evidence.make_review_queue(
            self.audit(), [config], duration_provider=lambda segment: 20.0,
        )
        self.assertEqual(len(queue), 2)
        first = queue[0]
        self.assertEqual(first.get("gate_id"), "north-in")
        self.assertEqual(first.get("observed_crossings"), [])
        self.assertEqual(first.get("review"), {"state": "pending", "reviewer": None})
        self.assertEqual(first.get("media_interval_seconds"), {"start": 0.0, "end": 20.0})
        self.assertEqual(first["provenance"], {
            "method": "blank_video_and_gate_review_queue",
            "manifest_path": "e0_capture/manifest.jsonl",
            "config_version": "proposal-v1",
        })
        self.assertNotIn("model_version", str(first))


class FFProbeBoundaryTests(unittest.TestCase):
    def test_probe_duration_uses_checked_text_argv(self):
        calls = []

        def runner(argv, **kwargs):
            calls.append((argv, kwargs))
            return SimpleNamespace(stdout="12.5\n")

        self.assertIsNotNone(getattr(evidence, "probe_media_duration", None))
        self.assertEqual(evidence.probe_media_duration("clip.ts", runner=runner), 12.5)
        self.assertEqual(calls[0][0], [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", "clip.ts",
        ])
        self.assertEqual(calls[0][1], {
            "capture_output": True, "text": True, "check": True, "timeout": 30,
        })

    def test_probe_reads_the_reported_duration(self):
        result = SimpleNamespace(stdout="8.25\n")
        self.assertEqual(
            evidence.probe_media_duration("clip.ts", runner=lambda *a, **k: result),
            8.25,
        )

    def test_probe_returns_none_for_unavailable_or_nonpositive_duration(self):
        def unavailable(*args, **kwargs):
            raise OSError("ffprobe not installed")

        try:
            unavailable_result = evidence.probe_media_duration("clip.ts", runner=unavailable)
        except (OSError, ValueError, subprocess.SubprocessError):
            unavailable_result = "raised"
        self.assertIsNone(unavailable_result)
        negative = SimpleNamespace(stdout="-1\n")
        self.assertIsNone(
            evidence.probe_media_duration("clip.ts", runner=lambda *a, **k: negative)
        )


if __name__ == "__main__":
    unittest.main()
