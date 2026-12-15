import json
import tempfile
import unittest
from pathlib import Path

from experiments.junction_eval import cli
from experiments.junction_eval.review_window import (
    QUARTER, VIEWS, Segment, audit_bin, capture_gaps, local_time, millis, review_windows,
)
from experiments.video_benchmark.timing import FrameScheduler


def span(name, start, end):
    segment = Segment(name, start, end, 1, FrameScheduler(8))
    segment.scheduled = list(range(start, end, 1000))
    return segment


class ReviewWindowTests(unittest.TestCase):
    def test_excludes_overlaps_once_and_intersects_coverage_across_views(self):
        views = {
            "one": ([span("a", 0, 8000), span("b", 6000, 10000)], []),
            "two": ([span("c", 0, 10000)], [(5000, 7000)]),
        }
        report = audit_bin(views, 0, 10000)
        self.assertEqual(report["shared_ms"], 7000)
        self.assertEqual(report["views"]["one"]["scheduled"], 8)
        self.assertEqual(report["views"]["one"]["exceptions"], [
            {"start": local_time(6000), "end": local_time(8000),
             "duration_ms": 2000, "reason": "ambiguous_overlap"}])

    def test_half_open_bins_and_rejected_windows(self):
        segment = span("file", 0, 3 * QUARTER)
        segment.failed = [QUARTER + i * 1000 for i in range(10)]
        report = review_windows({"one": ([segment], [])}, 0, 3 * QUARTER)
        self.assertEqual([b["views"]["one"]["failed"] for b in report["bins"]], [0, 10, 0])
        self.assertEqual(report["status"], "insufficient_coverage")
        self.assertIsNone(report["recommended_window"])
        self.assertEqual(len(report["candidates"]), 2)

    def test_tie_break_and_clock_alignment(self):
        segment = span("file", 0, 4 * QUARTER)
        report = review_windows({"one": ([segment], [])}, 1, 4 * QUARTER)
        self.assertEqual(report["recommended_window"]["start"], local_time(QUARTER))
        self.assertEqual(report["status"], "manual_review_required")
        self.assertEqual(len(report["candidates"]), 2)
        self.assertIsNone(review_windows({"one": ([segment], [])}, 1, 2 * QUARTER)["recommended_window"])

    def test_open_outage_and_ambiguous_clock(self):
        feed = {"gap_events": [{"kind": "capture_gap_start", "wall_utc": local_time(123)}]}
        self.assertEqual(capture_gaps(feed, 500), [(123, 500)])
        with self.assertRaises(ValueError):
            millis("2026-12-09T13:00:00")

    def test_failed_inference_and_empty_detection_are_distinct(self):
        segment = Segment("clip", 0, 250, 2, FrameScheduler(8))
        for i, result in enumerate(({"track_rows": 0}, {"error": "inference failed"})):
            segment.observe({"frame_index": i, "ts": local_time(125 * i), "source_seconds": i / 8,
                             "timestamp_source": "source_pts", "scheduled": True, **result})
        row = audit_bin({"camera": ([segment], [])}, 0, 250)["views"]["camera"]
        self.assertEqual((row["processed"], row["scheduled"], row["completion"]), (1, 2, 0.5))

    def test_cli_reconciles_frames_and_rejects_wrong_sources(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            root = Path(directory)
            manifest = {"junction": "ALLENGANJ", "window": "day", "feeds": [],
                        "actual_start_wall_utc": local_time(0), "actual_end_wall_utc": local_time(2 * QUARTER)}
            (root / "provenance.json").write_text(json.dumps({"protocol": {"fps": 8}}))
            for camera in VIEWS:
                key = camera + "__ch101"
                name = f"segments/day/{camera}/ch101/seg_000000.ts"
                media = root / name
                media.parent.mkdir(parents=True)
                media.write_bytes(b"fixture")
                item = {"file": name, "decoded_duration_seconds": 0.1, "decoded_span_seconds": 0.25,
                        "decoded_frames": 2, "size_bytes": 7, "decode_status": "decodable",
                        "diagnostic_counts": {}, "timestamp_gap_count": 0, "timestamp_regression_count": 0,
                        "returncode": 0, "timed_out": False, "full_decode_attempted": True}
                manifest["feeds"].append({"camera_key": camera, "feed_key": key,
                                          "camera_name": "ALLENGANJ_" + camera, "segments": [item],
                                          "gap_events": [], "reconnect_events": []})
                source = "/capture/" + name
                plan = {"mode": "source_pts", "schema_version": "1.0", "assumption": "fixture",
                        "segments": {source: {"start_ts": local_time(0), "expected_frames": 2}}}
                (root / f"ALLENGANJ__{key}.timing.json").write_text(json.dumps(plan))
                path = root / key / "uvh26/cold/frame_metrics.jsonl"
                path.parent.mkdir(parents=True)
                rows = [{"video": source, "frame_index": i, "source_seconds": i / 8,
                         "ts": local_time(i * 125), "scheduled": True, "track_rows": 0,
                         "timestamp_source": "source_pts"} for i in range(2)]
                path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            (root / "MANIFEST.json").write_text(json.dumps(manifest))
            output = root / "audit.json"
            args = ["review-window", "--capture", directory, "--configs", directory,
                    "--metrics", directory, "--output", str(output)]
            self.assertEqual(cli.main(args), 0)
            report = json.loads(output.read_text())
            self.assertEqual(report["bins"][0]["shared_ms"], 250)
            self.assertEqual(report["status"], "insufficient_coverage")
            self.assertEqual(report["bins"][0]["views"]["BOX1"]["processed"], 2)
            rows[1]["frame_index"] = 0
            path.write_text("".join(json.dumps(row) + "\n" for row in rows))
            cli.main(args)
            report = json.loads(output.read_text())
            self.assertEqual(report["bins"][0]["shared_ms"], 0)
            self.assertIn("frame_sequence", report["source_audit"]["Box4"]["segments"][0]["issues"])
            path.write_text(json.dumps({"video": "wrong_camera.ts"}))
            with self.assertRaisesRegex(ValueError, "another source"):
                cli.main(args)
