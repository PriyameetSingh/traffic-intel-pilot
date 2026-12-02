import json
import tempfile
import unittest
from pathlib import Path


class TimingTests(unittest.TestCase):
    def write_plan(self, document):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "timing.json"
        path.write_text(json.dumps(document), encoding="utf-8")
        return path

    def test_explicit_segment_wall_clock_maps_frame_indices(self):
        try:
            from experiments.video_benchmark.timing import TimingPlan
        except ModuleNotFoundError as error:
            self.fail(f"PR2 timing plan is missing: {error}")
        path = self.write_plan({
            "schema_version": "1.0",
            "mode": "frame_index",
            "assumption": "Recorder segment_open precedes constant-FPS frame zero.",
            "segments": {"seg_0000.ts": {"start_ts": "2026-10-30T12:00:00+05:30", "fps": 20.0}},
        })
        plan = TimingPlan.load(path)
        clock = plan.for_segment("seg_0000.ts")
        self.assertEqual("2026-10-30T12:00:00.000+05:30", clock.timestamp(0, 25.0, None).isoformat(timespec="milliseconds"))
        self.assertEqual("2026-10-30T12:00:00.100+05:30", clock.timestamp(2, 25.0, None).isoformat(timespec="milliseconds"))
        self.assertEqual(20.0, clock.fps(25.0))
        with self.assertRaisesRegex(ValueError, "no explicit timing entry.*missing.ts"):
            plan.for_segment("missing.ts")

    def test_scheduler_selects_source_frames_without_processing_every_frame(self):
        from experiments.video_benchmark.timing import FrameScheduler

        scheduler = FrameScheduler(8.0)
        self.assertEqual([True, False, True, False, True], [
            scheduler.due(seconds) for seconds in (0.0, 0.04, 0.125, 0.126, 0.25)
        ])

    def test_source_pts_is_used_and_fallback_is_explicitly_counted(self):
        from experiments.video_benchmark.timing import TimingPlan

        path = self.write_plan({
            "schema_version": "1.0",
            "mode": "source_pts",
            "assumption": "OpenCV POS_MSEC is elapsed from the declared recorder segment_open.",
            "pts_fallback": "frame_index",
            "fallback_assumption": "Only invalid PTS uses the decoder FPS and source-frame index.",
            "segments": {"seg.ts": {"start_ts": "2026-10-30T12:00:00+05:30", "fps": 20.0}},
        })
        clock = TimingPlan.load(path).for_segment("seg.ts")
        self.assertEqual("2026-10-30T12:00:00.250+05:30", clock.timestamp(99, 25.0, 250.0).isoformat(timespec="milliseconds"))
        self.assertEqual((0.1, "frame_index_fallback"), clock.relative_seconds(2, 25.0, None))
        self.assertEqual(1, clock.pts_fallback_frames)


if __name__ == "__main__":
    unittest.main()
