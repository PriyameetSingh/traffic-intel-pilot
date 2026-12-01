"""Tests for deterministic flow bins and explicit class rollups."""

import unittest
from pathlib import Path

from experiments.crossing_flow.config import load_config
from experiments.crossing_flow.flows import build_flow_rows


CONFIG = load_config(Path(__file__).with_name("config.example.json"))


class FlowTests(unittest.TestCase):
    def test_bin_boundaries_and_class_rollups(self):
        events = [
            {"event_id": "e1", "ts": "2026-10-30T12:29:59.999+05:30", "cam": "SYNTHETIC", "arm_id": "North", "movement": "entry", "class": "car"},
            {"event_id": "e2", "ts": "2026-10-30T12:30:00+05:30", "cam": "SYNTHETIC", "arm_id": "North", "movement": "entry", "class": "car"},
        ]
        turns = [
            {"turn_id": "t1", "exit_ts": "2026-10-30T12:44:59.999+05:30", "cam": "SYNTHETIC", "entry_arm": "North", "exit_arm": "South", "class": "truck"},
            {"turn_id": "t2", "exit_ts": "2026-10-30T12:45:00+05:30", "cam": "SYNTHETIC", "entry_arm": "North", "exit_arm": "South", "class": "unknown"},
        ]
        result = build_flow_rows(events, turns, CONFIG)
        arm_rows = result["arm_flow_5min"]
        self.assertEqual(["2026-10-30T12:25:00+05:30", "2026-10-30T12:30:00+05:30"], [row["bin_start"] for row in arm_rows])
        self.assertEqual([1, 1], [row["event_count"] for row in arm_rows])
        self.assertTrue(all(row["rollup"] == "personal" for row in arm_rows))
        turn_rows = result["turn_flow_15min"]
        self.assertEqual(["2026-10-30T12:30:00+05:30", "2026-10-30T12:45:00+05:30"], [row["bin_start"] for row in turn_rows])
        self.assertEqual(["goods", "unknown"], [row["rollup"] for row in turn_rows])
        self.assertEqual(["truck", "unknown"], [row["vehicle_class"] for row in turn_rows])


if __name__ == "__main__":
    unittest.main()
