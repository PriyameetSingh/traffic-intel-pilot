import hashlib
import json
import struct
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from export_traffic_replay import ExportConfig, GroundProjector, export_traffic_replay, main


CAMERA = "test camera"
H = [-10.0, 0.0, 0.0, 0.0, -10.0, 0.0, 0.0, 0.0, 1.0]


def mp4_box(box_type, payload):
    return struct.pack(">I4s", 8 + len(payload), box_type) + payload


class ReplayFixture:
    def __init__(self, root: Path):
        self.root = root
        self.calibration = root / "calibration.json"
        self.calibration.write_text(
            json.dumps({CAMERA: {"H_ground_to_px": H, "pose": {"pole_lat": 26.5, "pole_lng": 80.2}}}),
            encoding="utf-8",
        )
        self.metrics = root / "frame_metrics.jsonl"
        rows = [
            {"video": "capture/seg_0001.ts", "scheduled": True, "source_seconds": 0.0, "ts": "2026-01-01T00:00:00+00:00"},
            {"video": "capture/seg_0000.ts", "scheduled": True, "source_seconds": 0.0, "ts": "2026-01-01T01:00:00+00:00"},
            {"video": "capture/seg_0000.ts", "scheduled": False, "source_seconds": 0.04, "ts": "2026-01-01T01:00:01+00:00"},
            {"video": "capture/seg_0000.ts", "scheduled": True, "source_seconds": 0.32, "ts": "2026-01-01T01:00:10+00:00"},
            {"video": "capture/seg_0000.ts", "scheduled": False, "source_seconds": 0.64, "ts": "2026-01-01T01:00:20+00:00"},
        ]
        self.write_jsonl(self.metrics, rows)
        self.tracks = root / "tracks.jsonl"
        self.write_jsonl(
            self.tracks,
            [
                {"cam": CAMERA, "tid": 7, "ts": "2026-01-01T01:00:00+00:00", "px": [-20, -30], "conf": 0.9, "cls": "car"},
                {"cam": CAMERA, "tid": 99, "ts": "2026-01-01T01:00:01+00:00", "px": [-30, -40], "conf": 0.8, "cls": "ignored"},
                {"cam": CAMERA, "tid": 7, "ts": "2026-01-01T01:00:10+00:00", "px": [-40, -50], "conf": 0.7, "cls": "bus"},
                {"cam": CAMERA, "tid": 8, "ts": "2026-01-01T00:00:00+00:00", "px": [-10, -10], "conf": 0.6, "cls": "other-segment"},
            ],
        )
        self.events = root / "events.jsonl"
        self.write_jsonl(
            self.events,
            [
                {
                    "cam": CAMERA,
                    "event_id": "event-1",
                    "ts": "2026-01-01T01:00:10+00:00",
                    "tid": 7,
                    "class": "bus",
                    "arm_id": "arm-a",
                    "movement": "entry",
                    "gate_id": "gate-a",
                    "turn_status": "confirmed",
                    "class_vote": {"large": "not exported"},
                }
            ],
        )
        self.media = root / "seg_0000.mp4"
        # Version-0 mvhd: full-box flags, creation, modification, timescale, duration.
        mvhd = mp4_box(b"mvhd", b"\0" * 4 + struct.pack(">IIII", 0, 0, 1000, 2000))
        self.media.write_bytes(mp4_box(b"moov", mvhd))

    @staticmethod
    def write_jsonl(path, rows):
        path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")

    def config(self, run_id="one", preserve_default=False):
        return ExportConfig(
            tracks=self.tracks,
            events=self.events,
            frame_metrics=self.metrics,
            calibration=self.calibration,
            camera_key=CAMERA,
            segment_id="seg_0000",
            run_id=run_id,
            label=run_id.upper(),
            model="test-model",
            media=self.media,
            source_resolution=(704, 576),
            calibration_resolution=(704, 576),
            title="Proposal test",
            default_view={"lat": 26.5, "lon": 80.2, "distance": 240.0, "heading": 280.0, "tilt": 55.0},
            output_dir=self.root / "out",
            preserve_default=preserve_default,
        )


class GroundProjectorTests(unittest.TestCase):
    def test_known_h_round_trip_with_source_scaling(self):
        projector = GroundProjector(H, (352, 288), (704, 576), 300)
        source_x, source_y, k = projector.project_ground(12, -8)
        self.assertGreater(k, 0)
        ground, reason = projector.project_source_pixel(source_x / 2, source_y / 2)
        self.assertIsNone(reason)
        self.assertAlmostEqual(ground[0], 12)
        self.assertAlmostEqual(ground[1], -8)

    def test_horizon_non_forward_and_ground_radius_rejection(self):
        # Its inverse is itself: forward rays give q = (-x, -1, -y), so y=0 is the horizon.
        horizon_h = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 1.0, 0.0]
        projector = GroundProjector(horizon_h, (100, 100), (100, 100), 5)
        self.assertEqual(projector.project_source_pixel(2, 0), (None, "horizon"))
        self.assertEqual(projector.project_source_pixel(2, -1), (None, "non_forward"))
        ground, reason = projector.project_source_pixel(2, 1)
        self.assertIsNone(reason)
        self.assertEqual(ground, (2.0, 1.0))

        limited = GroundProjector(H, (100, 100), (100, 100), 5)
        pixel_x, pixel_y, _ = limited.project_ground(4, 4)
        self.assertEqual(
            limited.project_source_pixel(pixel_x, pixel_y),
            (None, "outside_ground_radius"),
        )


class ExportIntegrationTests(unittest.TestCase):
    def test_segment_media_mapping_gaps_classes_and_essential_events(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = ReplayFixture(Path(directory))
            result = export_traffic_replay(fixture.config())
            run = json.loads((fixture.root / "out" / "runs" / "one.json").read_text(encoding="utf-8"))

            self.assertEqual(run["start_ms"], 0)
            self.assertEqual(run["end_ms"], 640)
            self.assertEqual(run["source_start_iso"], "2026-01-01T01:00:00+00:00")
            self.assertEqual(result["observations"], 2)
            self.assertEqual(result["accepted_observations"], 2)
            self.assertEqual(run["classes"], ["car", "bus"])
            samples = run["tracks"][0]["samples"]
            self.assertEqual([sample[0] for sample in samples], [0, 320])
            self.assertEqual(len(samples), 2, "export must not interpolate media gaps")
            self.assertEqual([sample[6] for sample in samples], [0, 1])
            self.assertEqual(samples[1][1:3], [4.0, 5.0])
            self.assertEqual(samples[1][3:5], [-40.0, -50.0])

            self.assertEqual(len(run["events"]), 1)
            event = run["events"][0]
            self.assertEqual(event["t_ms"], 320, "events use scheduled source_seconds, not wall elapsed time")
            self.assertEqual(
                set(event),
                {"event_id", "t_ms", "tid", "class_name", "arm_id", "movement", "gate_id", "turn_status"},
            )
            self.assertEqual(event["class_name"], "bus")
            self.assertEqual(run["media"]["duration_s"], 2.0)
            self.assertEqual(len(run["media"]["source_sha256"]), 64)
            self.assertNotIn(str(fixture.root), json.dumps(run))

    def test_manifest_merge_replacement_and_explicit_default(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = ReplayFixture(Path(directory))
            export_traffic_replay(fixture.config("one"))
            export_traffic_replay(fixture.config("two", preserve_default=True))
            manifest_path = fixture.root / "out" / "manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual([run["id"] for run in manifest["runs"]], ["one", "two"])
            self.assertEqual(manifest["default_run_id"], "one")
            self.assertEqual(manifest["status"], "proposal_analytics")

            export_traffic_replay(fixture.config("one"))
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual([run["id"] for run in manifest["runs"]], ["one", "two"])
            self.assertEqual(manifest["default_run_id"], "one")
            self.assertEqual(manifest["runs"][0]["observations"], 2)

    def test_explicit_event_free_export_and_source_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = ReplayFixture(Path(directory))
            config = replace(
                fixture.config(),
                events=None,
                source_status="partial_short_failed_source",
                source_note="Engineering preview only; no accepted counts.",
                event_status="not_run_no_compatible_reviewed_gate_config",
                crossing_allowed=False,
            )
            export_traffic_replay(config)
            run = json.loads((fixture.root / "out" / "runs" / "one.json").read_text(encoding="utf-8"))
            manifest = json.loads((fixture.root / "out" / "manifest.json").read_text(encoding="utf-8"))
            summary = manifest["runs"][0]

            self.assertEqual(run["events"], [])
            self.assertEqual(run["quality"]["original_events"], 0)
            self.assertEqual(
                run["quality"]["source_sha256"]["crossing_events"],
                hashlib.sha256(b"").hexdigest(),
            )
            self.assertEqual(run["source_status"], "partial_short_failed_source")
            self.assertFalse(run["crossing_allowed"])
            for key in ("source_status", "source_note", "event_status", "crossing_allowed"):
                self.assertEqual(summary[key], run[key])

    def test_event_free_export_requires_status_and_legacy_omits_optional_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            fixture = ReplayFixture(Path(directory))
            with self.assertRaisesRegex(ValueError, "event_status"):
                export_traffic_replay(replace(fixture.config(), events=None))
            export_traffic_replay(fixture.config())
            run = json.loads((fixture.root / "out" / "runs" / "one.json").read_text(encoding="utf-8"))
            self.assertTrue(run["crossing_allowed"])
            for key in ("source_status", "source_note", "event_status"):
                self.assertNotIn(key, run)

    def test_cli_requires_an_explicit_event_mode(self):
        with patch.object(sys, "argv", ["export_traffic_replay.py"]), self.assertRaises(SystemExit) as raised:
            main()
        self.assertEqual(raised.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
