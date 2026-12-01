"""Tests for crossing configuration loading."""

import copy
import json
import tempfile
import unittest
from pathlib import Path

from experiments.crossing_flow.config import load_config


EXAMPLE_PATH = Path(__file__).with_name("config.example.json")


class ConfigTests(unittest.TestCase):
    def test_loads_synthetic_example(self):
        config = load_config(EXAMPLE_PATH)
        self.assertEqual("synthetic-v1", config["config_version"])
        self.assertEqual("north_in", config["gates"][0]["gate_id"])

    def test_rejects_duplicate_gate_ids(self):
        config = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        config["gates"].append(copy.deepcopy(config["gates"][0]))
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate gate_id"):
                load_config(path)

    def test_rejects_invalid_geometry_and_thresholds(self):
        mutations = (
            ("zero-length gate", lambda c: c["gates"][0].update(end=c["gates"][0]["start"])),
            ("invalid inward sign", lambda c: c["gates"][0].update(inward_sign=0)),
            ("negative hysteresis", lambda c: c["gates"][0].update(hysteresis_px=-1)),
            ("invalid confidence", lambda c: c["class_vote"].update(min_confidence=1.1)),
            ("invalid winner fraction", lambda c: c["class_vote"].update(min_winner_fraction=0)),
            ("invalid timezone", lambda c: c.update(bin_timezone="IST")),
            ("empty gates", lambda c: c.update(gates=[])),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for name, mutate in mutations:
                with self.subTest(name=name):
                    config = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
                    mutate(config)
                    path.write_text(json.dumps(config), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_config(path)

    def test_rejects_invalid_roi_and_minimum_span(self):
        mutations = (
            ("negative minimum span", lambda c: c.update(min_observed_span_px=-1)),
            ("too few ROI points", lambda c: c.update(movement_roi=[[0, 0], [100, 100]])),
            ("degenerate ROI", lambda c: c.update(movement_roi=[[0, 0], [100, 0], [200, 0]])),
            ("non-numeric ROI", lambda c: c.update(movement_roi=[[0, 0], ["bad", 0], [100, 100]])),
        )
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "config.json"
            for name, mutate in mutations:
                with self.subTest(name=name):
                    config = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
                    mutate(config)
                    path.write_text(json.dumps(config), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        load_config(path)


if __name__ == "__main__":
    unittest.main()
