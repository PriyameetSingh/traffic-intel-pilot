import unittest

from experiments.junction_eval import evaluate


class EvaluationFixture(unittest.TestCase):
    def gt_event(self, event_id="gt-1", timestamp="2026-10-30T10:00:10+05:30", **updates):
        event = {
            "schema_version": "junction-ground-truth-event-v1",
            "event_id": event_id, "camera_view": "view-a", "gate_id": "north-in",
            "arm_id": "North", "direction": "entry", "class": "car",
            "observed_crossing": {"timestamp": timestamp},
            "review": {"state": "reviewed", "reviewer": "human-1"},
            "provenance": {
                "method": "independent_video_review",
                "evidence": [{"segment_path": "e0_capture/W/view-a/seg_0000.ts"}],
            },
        }
        event.update(updates)
        return event

    def candidate(self, event_id, timestamp, **updates):
        event = {
            "event_id": event_id, "camera_view": "view-a", "cam": "Cam A",
            "gate_id": "north-in", "arm_id": "North", "movement": "entry",
            "direction": "inward", "class": "car", "status": "confirmed", "ts": timestamp,
        }
        event.update(updates)
        return event

    def audit(self, ratio=1.0, gaps=None):
        return {
            "windows": [{
                "window": "e0_capture/W",
                "cameras": [{
                    "camera_id": "cam-a", "camera_name": "Cam A", "camera_view": "view-a",
                    "coverage_ratio": ratio, "gaps": gaps or [], "unclosed_segments": [],
                }],
            }],
        }


class TurnEvaluationTests(EvaluationFixture):
    def test_same_camera_ordered_pair_is_scored_as_a_turn(self):
        truth = [self.gt_event(origin_arm="North", exit_arm="South")]
        entry = self.candidate(
            "c-in", "2026-10-30T10:00:10.5+05:30",
            paired_event_id="c-out", turn_id="turn-1", turn_status="entered",
        )
        exit_event = self.candidate(
            "c-out", "2026-10-30T10:00:20+05:30",
            arm_id="South", gate_id="south-out", movement="exit", direction="outward",
            paired_event_id="c-in", turn_id="turn-1", turn_status="completed",
        )
        result = evaluate.evaluate_events(
            truth, [exit_event, entry], self.audit(), tolerance_seconds=2.0,
            review_complete=True,
        )
        turns = [row for row in result["buckets"] if row["category"] == "turn"]
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["movement"], "North->South")
        self.assertEqual((turns[0]["tp"], turns[0]["fp"], turns[0]["fn"]), (1, 0, 0))

    def test_cross_camera_turn_stays_incomplete_without_association_review(self):
        truth = [self.gt_event(
            origin_arm="North", exit_arm="South",
            origin_camera_view="view-a", exit_camera_view="view-b",
        )]
        entry = self.candidate(
            "c-in", "2026-10-30T10:00:10.5+05:30",
            paired_event_id="c-out", turn_id="turn-cross", turn_status="entered",
        )
        exit_event = self.candidate(
            "c-out", "2026-10-30T10:00:20+05:30",
            camera_view="view-b", arm_id="South", gate_id="south-out",
            movement="exit", direction="outward", paired_event_id="c-in",
            turn_id="turn-cross", turn_status="completed",
        )
        result = evaluate.evaluate_events(
            truth, [entry, exit_event], self.audit(), review_complete=True,
        )
        self.assertEqual([row for row in result["buckets"] if row["category"] == "turn"], [])
        reasons = [row["reason"] for row in result["exclusions"]]
        self.assertEqual(reasons.count("cross_camera_incomplete"), 2)
        self.assertTrue(any(row["category"] == "crossing" for row in result["buckets"]))


class CrossingEvaluationTests(EvaluationFixture):
    def test_counts_true_positive_false_positive_errors_and_failed_count_gate(self):
        truth = [self.gt_event()]
        candidates = [
            self.candidate("c1", "2026-10-30T10:00:11+05:30"),
            self.candidate("c2", "2026-10-30T10:00:30+05:30"),
        ]
        self.assertIsNotNone(getattr(evaluate, "evaluate_events", None))
        result = evaluate.evaluate_events(
            truth, candidates, self.audit(), tolerance_seconds=2.0, review_complete=True,
        )
        self.assertEqual(len(result.get("buckets", [])), 1)
        row = result["buckets"][0]
        self.assertEqual((row["tp"], row["fp"], row["fn"]), (1, 1, 0))
        self.assertEqual((row["ground_truth_count"], row["candidate_count"]), (1, 2))
        self.assertEqual((row["signed_error"], row["absolute_error"]), (1, 1))
        self.assertEqual(row["relative_error"], 1.0)
        self.assertEqual(row["count_gate"], "fail")
        self.assertEqual(result["matches"][0]["ground_truth_event_id"], "gt-1")
        self.assertEqual(result["matches"][0]["candidate_event_id"], "c1")

    def test_exact_match_does_not_hide_insufficient_coverage_or_review(self):
        pending = self.gt_event(event_id="gt-pending")
        pending["review"] = {"state": "pending", "reviewer": None}
        gap = {
            "start": "2026-10-30T10:00:30+05:30", "end": "2026-10-30T10:01:00+05:30",
            "duration_seconds": 30.0,
        }
        result = evaluate.evaluate_events(
            [self.gt_event(), pending],
            [self.candidate("c1", "2026-10-30T10:00:10+05:30")],
            self.audit(ratio=0.5, gaps=[gap]), review_complete=True,
        )
        row = result["buckets"][0]
        self.assertEqual(row["count_gate"], "insufficient_evidence")
        self.assertEqual(row["coverage_gaps"], [gap])
        self.assertEqual(row.get("evidence_limitations"), [
            "coverage_below_minimum", "review_exclusions",
        ])
        self.assertTrue(result["evidence"]["insufficient_evidence"])
        self.assertEqual(result["exclusions"][0]["reason"], "pending")

    def test_coverage_is_selected_by_event_time_not_last_duplicate_view(self):
        audit = self.audit()
        first = audit["windows"][0]
        first["cameras"][0].update({
            "planned_open": "2026-10-30T10:00:00+05:30",
            "planned_close": "2026-10-30T10:01:00+05:30",
            "coverage_ratio": 0.0,
        })
        second = {
            "window": "e0_capture/LATER",
            "cameras": [{
                "camera_id": "cam-a", "camera_name": "Cam A", "camera_view": "view-a",
                "planned_open": "2026-10-30T11:00:00+05:30",
                "planned_close": "2026-10-30T11:01:00+05:30",
                "coverage_ratio": 1.0, "gaps": [], "unclosed_segments": [],
            }],
        }
        audit["windows"].append(second)
        result = evaluate.evaluate_events(
            [self.gt_event()], [self.candidate("c1", "2026-10-30T10:00:10+05:30")],
            audit, review_complete=True,
        )
        self.assertEqual(result["buckets"][0]["coverage_ratio"], 0.0)
        self.assertEqual(result["buckets"][0]["count_gate"], "insufficient_evidence")

    def test_duplicate_ground_truth_event_ids_are_rejected(self):
        with self.assertRaises(ValueError):
            evaluate.evaluate_events(
                [self.gt_event(), self.gt_event()], [], self.audit(), review_complete=True,
            )

    def test_low_coverage_sets_top_level_insufficient_evidence(self):
        result = evaluate.evaluate_events(
            [self.gt_event()], [self.candidate("c1", "2026-10-30T10:00:10+05:30")],
            self.audit(ratio=0.5), review_complete=True,
        )
        self.assertTrue(result["evidence"]["insufficient_evidence"])


    def test_unconfirmed_candidate_pair_cannot_create_a_turn(self):
        entry = self.candidate(
            "c-in", "2026-10-30T10:00:10+05:30", status="rejected",
            paired_event_id="c-out", turn_id="turn-rejected", turn_status="entered",
        )
        exit_event = self.candidate(
            "c-out", "2026-10-30T10:00:20+05:30",
            arm_id="South", gate_id="south-out", movement="exit", direction="outward",
            paired_event_id="c-in", turn_id="turn-rejected", turn_status="completed",
        )
        result = evaluate.evaluate_events([], [entry, exit_event], self.audit())
        self.assertEqual([row for row in result["buckets"] if row["category"] == "turn"], [])


    def test_cross_camera_turn_gate_requires_coverage_on_both_views(self):
        association = {"state": "reviewed", "reviewer": "human-association"}
        truth = [self.gt_event(
            origin_arm="North", exit_arm="South", origin_camera_view="view-a",
            exit_camera_view="view-b", association_review=association,
        )]
        entry = self.candidate(
            "c-in", "2026-10-30T10:00:10.5+05:30",
            paired_event_id="c-out", turn_id="turn-cross", turn_status="entered",
            association_review=association,
        )
        exit_event = self.candidate(
            "c-out", "2026-10-30T10:00:20+05:30",
            camera_view="view-b", arm_id="South", gate_id="south-out",
            movement="exit", direction="outward", paired_event_id="c-in",
            turn_id="turn-cross", turn_status="completed", association_review=association,
        )
        audit = self.audit(ratio=1.0)
        audit["windows"][0]["cameras"].append({
            "camera_id": "cam-b", "camera_name": "Cam B", "camera_view": "view-b",
            "coverage_ratio": 0.0, "gaps": [{"duration_seconds": 60.0}],
            "unclosed_segments": [],
        })
        result = evaluate.evaluate_events(
            truth, [entry, exit_event], audit, review_complete=True,
        )
        turn = next(row for row in result["buckets"] if row["category"] == "turn")
        self.assertEqual(turn["count_gate"], "insufficient_evidence")
        self.assertIn("view-b", turn["coverage_by_view"])


if __name__ == "__main__":
    unittest.main()
