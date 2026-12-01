"""End-to-end golden test for the offline CLI."""

import csv
import hashlib
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from experiments.crossing_flow import CODE_VERSION
from experiments.crossing_flow.cli import main


ROOT = Path(__file__).parent


def read_jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class CliTests(unittest.TestCase):
    def test_golden_fixture_writes_exact_events_counts_and_provenance(self):
        with TemporaryDirectory() as directory:
            output = Path(directory)
            status = main([
                "--tracks", str(ROOT / "fixtures" / "golden_tracks.jsonl"),
                "--config", str(ROOT / "config.example.json"),
                "--output-dir", str(output),
            ])
            self.assertEqual(0, status)
            self.assertEqual(
                {"crossing_events.jsonl", "arm_flow_5min.csv", "turn_flow_15min.csv", "incomplete_tracks.jsonl", "run_metrics.json"},
                {path.name for path in output.iterdir()},
            )
            events = read_jsonl(output / "crossing_events.jsonl")
            self.assertEqual([
                ("SYNTHETIC:1:north_in:entry", "North", "entry", "car", "entered"),
                ("SYNTHETIC:2:north_in:entry", "North", "entry", "truck", "entry_without_exit"),
                ("SYNTHETIC:4:north_in:entry", "North", "entry", "unknown", "entered"),
                ("SYNTHETIC:1:south_out:exit", "South", "exit", "car", "completed"),
                ("SYNTHETIC:3:south_out:exit", "South", "exit", "motorcycle", "exit_without_entry"),
                ("SYNTHETIC:4:south_out:exit", "South", "exit", "unknown", "completed"),
            ], [(row["event_id"], row["arm_id"], row["movement"], row["class"], row["turn_status"]) for row in events])
            self.assertEqual(6, len({row["event_id"] for row in events}))
            for event in events:
                self.assertIn("observations", event["class_vote"])
                self.assertEqual("synthetic-v1", event["config_version"])

            with (output / "arm_flow_5min.csv").open(newline="", encoding="utf-8") as handle:
                arm_rows = list(csv.DictReader(handle))
            self.assertEqual(6, len(arm_rows))
            self.assertEqual(6, sum(int(row["event_count"]) for row in arm_rows))
            self.assertEqual({"goods", "personal", "unknown"}, {row["rollup"] for row in arm_rows})
            with (output / "turn_flow_15min.csv").open(newline="", encoding="utf-8") as handle:
                turn_rows = list(csv.DictReader(handle))
            self.assertEqual([("car", "personal"), ("unknown", "unknown")], [(row["vehicle_class"], row["rollup"]) for row in turn_rows])
            self.assertTrue(all(row["bin_start"] == "2026-10-30T12:30:00+05:30" for row in turn_rows))

            incomplete = read_jsonl(output / "incomplete_tracks.jsonl")
            self.assertEqual({
                "SYNTHETIC:2": "entry_without_exit",
                "SYNTHETIC:3": "exit_without_entry",
                "SYNTHETIC:5": "no_crossing",
                "SYNTHETIC:6": "coverage_gap",
            }, {row["track_key"]: row["reason"] for row in incomplete})
            self.assertTrue(all(row["source_frame_reference"] == "synthetic://golden-frame" for row in incomplete))

            metrics = json.loads((output / "run_metrics.json").read_text(encoding="utf-8"))
            self.assertEqual(CODE_VERSION, metrics["code_version"])
            self.assertEqual(18, metrics["input_rows"])
            self.assertEqual(6, metrics["track_count"])
            self.assertEqual(6, metrics["crossing_event_count"])
            self.assertEqual(2, metrics["completed_turn_count"])
            self.assertEqual(4, metrics["incomplete_track_count"])
            self.assertGreaterEqual(metrics["wall_time_seconds"], 0)
            self.assertEqual(hashlib.sha256((ROOT / "fixtures" / "golden_tracks.jsonl").read_bytes()).hexdigest(), metrics["input_sha256"])
            self.assertEqual(hashlib.sha256((ROOT / "config.example.json").read_bytes()).hexdigest(), metrics["config_sha256"])
            self.assertIn("engine.py", metrics["code_sha256"])

    def test_cli_rejects_tracks_from_cameras_not_in_config(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "out"
            config = json.loads((ROOT / "config.example.json").read_text(encoding="utf-8"))
            config["input_cameras"] = ["EXPECTED_CAMERA"]
            config_path = Path(directory) / "config.json"
            config_path.write_text(json.dumps(config), encoding="utf-8")

            with self.assertRaisesRegex(ValueError, "camera mismatch:.*SYNTHETIC.*EXPECTED_CAMERA"):
                main([
                    "--tracks", str(ROOT / "fixtures" / "golden_tracks.jsonl"),
                    "--config", str(config_path),
                    "--output-dir", str(output),
                ])
            self.assertEqual([], list(output.iterdir()))

    def test_cli_rejects_invalid_track_observations(self):
        valid = {"ts": "2026-10-30T12:32:00+05:30", "cam": "SYNTHETIC", "tid": 1, "cls": "car", "conf": 0.9, "px": [100, 90]}
        mutations = {
            "missing point": {"px": None},
            "non-numeric point": {"px": ["bad", 90]},
            "confidence out of range": {"conf": 1.2},
            "naive timestamp": {"ts": "2026-10-30T12:32:00"},
        }
        for name, changes in mutations.items():
            with self.subTest(name=name), TemporaryDirectory() as directory:
                row = dict(valid)
                row.update(changes)
                if name == "missing point":
                    del row["px"]
                tracks = Path(directory) / "tracks.jsonl"
                tracks.write_text(json.dumps(row) + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "track line 1"):
                    main(["--tracks", str(tracks), "--config", str(ROOT / "config.example.json"), "--output-dir", str(Path(directory) / "out")])


if __name__ == "__main__":
    unittest.main()
