"""Synthetic behavior tests for the crossing event engine."""

import copy
import unittest
from pathlib import Path

from experiments.crossing_flow.config import load_config
from experiments.crossing_flow.engine import analyze_tracks


CONFIG = load_config(Path(__file__).with_name("config.example.json"))


def row(second, tid, y, x=100, cls="car", conf=0.9, cam="SYNTHETIC"):
    return {
        "ts": f"2026-10-30T12:32:{second:06.3f}+05:30",
        "cam": cam,
        "tid": tid,
        "cls": cls,
        "conf": conf,
        "bbox": [x - 5, y - 5, x + 5, y + 5],
        "px": [x, y],
        "g": None,
        "arm": None,
    }


def track(points, tid=1):
    return [row(index, tid, y, x=x) for index, (x, y) in enumerate(points)]


class CrossingEngineTests(unittest.TestCase):
    def test_non_crossing_tracks_do_not_emit_events(self):
        cases = {
            "exact_on_line": [(100, 90), (100, 100), (100, 100), (100, 90)],
            "jitter_inside_hysteresis": [(100, 90), (100, 99), (100, 101), (100, 98), (100, 90)],
            "loitering_one_side": [(100, 120), (100, 110), (100, 120)],
            "reversal_before_crossing": [(100, 90), (100, 95), (100, 90)],
            "outside_finite_segment": [(300, 90), (300, 110)],
        }
        for name, points in cases.items():
            with self.subTest(name=name):
                result = analyze_tracks(track(points), CONFIG)
                self.assertEqual([], result["events"])

    def test_simultaneous_tracks_emit_only_one_entry_per_gate(self):
        first = track([(100, 90), (100, 110), (100, 90), (100, 110)], tid=1)
        second = track([(120, 90), (120, 110)], tid=7)
        rows = [first[0], second[0], first[1], second[1], first[2], first[3]]
        result = analyze_tracks(rows, CONFIG)
        self.assertEqual(2, len(result["events"]))
        self.assertEqual(
            [("SYNTHETIC:1", "north_in", "entry"), ("SYNTHETIC:7", "north_in", "entry")],
            [(event["track_key"], event["gate_id"], event["movement"]) for event in result["events"]],
        )
        self.assertTrue(all(event["class"] == "car" for event in result["events"]))

    def test_emits_opposite_signed_exit_crossing(self):
        result = analyze_tracks(track([(100, 190), (100, 210)]), CONFIG)
        self.assertEqual(1, len(result["events"]))
        event = result["events"][0]
        self.assertEqual("south_out", event["gate_id"])
        self.assertEqual("exit", event["movement"])
        self.assertEqual("outward", event["direction"])
        self.assertEqual([100.0, 200.0], event["crossing_px"])

    def test_timestamp_gap_does_not_create_interpolated_crossing(self):
        result = analyze_tracks(track([(100, 90), (100, 110)])[:1] + [row(5, 1, 110)], CONFIG)
        self.assertEqual([], result["events"])

    def test_track_life_class_vote_uses_confidence_weight(self):
        rows = [
            row(0, 1, 90, cls="car", conf=0.3),
            row(1, 1, 95, cls="car", conf=0.3),
            row(2, 1, 110, cls="truck", conf=0.9),
        ]
        event = analyze_tracks(rows, CONFIG)["events"][0]
        self.assertEqual("truck", event["class"])
        self.assertEqual(1.5, event["class_vote"]["total_weight"])
        self.assertEqual(0.9, event["class_vote"]["winner_weight"])
        self.assertEqual(3, len(event["class_vote"]["observations"]))

    def test_equal_weight_class_tie_is_unknown(self):
        rows = [
            row(0, 1, 90, cls="truck", conf=0.8),
            row(1, 1, 110, cls="car", conf=0.8),
        ]
        event = analyze_tracks(rows, CONFIG)["events"][0]
        self.assertEqual("unknown", event["class"])
        self.assertEqual("weight_tie", event["class_vote"]["decision_reason"])
        self.assertEqual(2, len(event["class_vote"]["votes"]))

    def test_insufficient_class_support_is_unknown(self):
        cases = {
            "insufficient_total_weight": (
                [row(0, 1, 90, cls="car", conf=0.26), row(1, 1, 110, cls="car", conf=0.1)],
                "insufficient_total_weight",
            ),
            "insufficient_winner_fraction": (
                [
                    row(0, 1, 90, cls="car", conf=0.8),
                    row(1, 1, 95, cls="truck", conf=0.6),
                    row(2, 1, 99, cls="bus", conf=0.6),
                    row(3, 1, 110, cls="car", conf=0.1),
                ],
                "insufficient_winner_fraction",
            ),
        }
        for name, (rows, reason) in cases.items():
            with self.subTest(name=name):
                event = analyze_tracks(rows, CONFIG)["events"][0]
                self.assertEqual("unknown", event["class"])
                self.assertEqual(reason, event["class_vote"]["decision_reason"])

    def test_ordered_entry_then_exit_completes_turn(self):
        rows = track([(100, 90), (100, 110), (100, 190), (100, 210)])
        result = analyze_tracks(rows, CONFIG)
        self.assertEqual("entered", result["events"][0]["turn_status"])
        self.assertEqual("completed", result["events"][1]["turn_status"])
        self.assertEqual(result["events"][0]["turn_id"], result["events"][1]["turn_id"])
        self.assertEqual(result["events"][1]["event_id"], result["events"][0]["paired_event_id"])
        self.assertEqual(1, len(result["turns"]))
        self.assertEqual(("North", "South"), (result["turns"][0]["entry_arm"], result["turns"][0]["exit_arm"]))

    def test_fragmented_tracks_remain_incomplete_without_stitching(self):
        rows = track([(100, 90), (100, 110)], tid=1) + [
            row(2, 2, 190), row(3, 2, 210), row(0, 3, 130), row(1, 3, 140),
        ]
        result = analyze_tracks(rows, CONFIG)
        self.assertEqual([], result["turns"])
        incomplete = {record["track_key"]: record for record in result["incomplete_tracks"]}
        self.assertEqual({"SYNTHETIC:1", "SYNTHETIC:2", "SYNTHETIC:3"}, set(incomplete))
        self.assertEqual("entry_without_exit", incomplete["SYNTHETIC:1"]["reason"])
        self.assertEqual("exit_without_entry", incomplete["SYNTHETIC:2"]["reason"])
        self.assertEqual("no_crossing", incomplete["SYNTHETIC:3"]["reason"])
        self.assertTrue(all(record["status"] == "incomplete" for record in incomplete.values()))
        self.assertTrue(all(record["association"] == "not_stitched" for record in incomplete.values()))

    def test_exit_after_turn_deadline_is_timeout_evidence(self):
        rows = track([(100, 90), (100, 110)], tid=1) + [row(31, 1, 190), row(32, 1, 210)]
        result = analyze_tracks(rows, CONFIG)
        self.assertEqual([], result["turns"])
        exit_event = next(event for event in result["events"] if event["movement"] == "exit")
        self.assertEqual("turn_timeout", exit_event["turn_status"])
        self.assertEqual("turn_timeout", result["incomplete_tracks"][0]["reason"])

    def test_observation_gap_is_retained_as_coverage_gap(self):
        rows = [row(0, 1, 90), row(5, 1, 110)]
        result = analyze_tracks(rows, CONFIG)
        self.assertEqual([], result["events"])
        record = result["incomplete_tracks"][0]
        self.assertEqual("coverage_gap", record["reason"])
        self.assertEqual(5.0, record["coverage_gaps"][0]["gap_seconds"])
        self.assertEqual(rows[0]["ts"], record["coverage_gaps"][0]["from_ts"])
        self.assertEqual(rows[1]["ts"], record["coverage_gaps"][0]["to_ts"])

    def test_multiple_entry_candidates_are_ambiguous_not_a_turn(self):
        config = copy.deepcopy(CONFIG)
        config["gates"].append({
            "gate_id": "east_in", "arm_id": "East", "movement": "entry",
            "start": [150, 0], "end": [150, 300], "inward_sign": 1, "hysteresis_px": 5.0,
        })
        rows = track([(100, 90), (100, 110), (160, 150), (140, 150), (100, 190), (100, 210)])
        result = analyze_tracks(rows, config)
        self.assertEqual([], result["turns"])
        record = result["incomplete_tracks"][0]
        self.assertEqual("ambiguous_multiple_gate_events", record["reason"])
        self.assertEqual("multiple_entries", record["ambiguity"]["kind"])
        self.assertEqual(2, len(record["ambiguity"]["event_ids"]))

    def test_analysis_is_deterministic_for_unordered_duplicate_timestamp_rows(self):
        rows = [
            row(0, 1, 90, cls="car", conf=0.9),
            row(0, 1, 80, cls="car", conf=0.8),
            row(1, 1, 110),
            row(2, 1, 190),
            row(3, 1, 210),
        ]
        forward = analyze_tracks(rows, CONFIG)
        reverse = analyze_tracks(list(reversed(rows)), CONFIG)
        self.assertEqual(forward, reverse)

    def test_event_contains_reviewable_source_and_gate_geometry(self):
        event = analyze_tracks(track([(100, 90), (100, 110)]), CONFIG)["events"][0]
        self.assertEqual("synthetic://golden-frame", event["source_frame_reference"])
        self.assertEqual({"start": [0, 100], "end": [200, 100]}, event["gate_geometry"])

    def test_track_below_minimum_observed_span_is_retained_not_counted(self):
        config = copy.deepcopy(CONFIG)
        config["gates"][0]["hysteresis_px"] = 0.0
        config["min_observed_span_px"] = 10.0
        result = analyze_tracks(track([(100, 99), (100, 101)]), config)
        self.assertEqual([], result["events"])
        self.assertEqual("insufficient_observed_span", result["incomplete_tracks"][0]["reason"])
        self.assertLess(result["incomplete_tracks"][0]["observed_span_px"], 10.0)

    def test_track_outside_movement_roi_is_retained_not_counted(self):
        config = copy.deepcopy(CONFIG)
        config["movement_roi"] = [[90, 80], [110, 80], [110, 220], [90, 220]]
        result = analyze_tracks(track([(200, 90), (200, 110)]), config)
        self.assertEqual([], result["events"])
        self.assertEqual("out_of_roi", result["incomplete_tracks"][0]["reason"])
        self.assertEqual(2, result["incomplete_tracks"][0]["out_of_roi_observations"])


if __name__ == "__main__":
    unittest.main()
