import json
import unittest
from pathlib import Path

from experiments.junction_eval import ground_truth


class GroundTruthValidationTests(unittest.TestCase):
    def valid_event(self):
        return {
            "schema_version": "junction-ground-truth-event-v1",
            "event_id": "gt-1",
            "camera_view": "view-a",
            "gate_id": "north-in",
            "arm_id": "North",
            "direction": "entry",
            "class": "car",
            "observed_crossing": {"timestamp": "2026-10-30T10:00:12+05:30"},
            "review": {
                "state": "reviewed", "reviewer": "human-1",
                "reviewed_at": "2026-12-02T12:00:00+05:30",
            },
            "provenance": {
                "method": "independent_video_review",
                "evidence": [{
                    "segment_path": "e0_capture/W/view-a/seg_0000.ts",
                    "media_time_seconds": 12.0, "tolerance_seconds": 1.0,
                }],
            },
        }

    def test_valid_independent_timestamp_observation_is_accepted(self):
        self.assertIsNotNone(getattr(ground_truth, "validate_event", None))
        self.assertEqual(ground_truth.validate_event(self.valid_event()), [])

    def test_candidate_model_provenance_is_not_accepted_as_ground_truth(self):
        event = self.valid_event()
        event["provenance"]["method"] = "candidate_model_output"
        errors = ground_truth.validate_event(event)
        self.assertTrue(any("independent_video_review" in error for error in errors), errors)

    def test_reviewed_event_names_reviewer_and_video_evidence(self):
        event = self.valid_event()
        del event["review"]["reviewer"]
        event["provenance"]["evidence"] = []
        errors = ground_truth.validate_event(event)
        self.assertTrue(any("review.reviewer" in error for error in errors), errors)
        self.assertTrue(any("provenance.evidence" in error for error in errors), errors)

    def test_observation_may_be_an_ordered_interval_but_not_point_plus_interval(self):
        event = self.valid_event()
        event["observed_crossing"] = {
            "start": "2026-10-30T10:00:11+05:30",
            "end": "2026-10-30T10:00:13+05:30",
        }
        self.assertEqual(ground_truth.validate_event(event), [])
        event["observed_crossing"]["start"] = "2026-10-30T10:00:14+05:30"
        self.assertTrue(any("start before end" in error for error in ground_truth.validate_event(event)))
        event["observed_crossing"]["timestamp"] = "2026-10-30T10:00:12+05:30"
        self.assertTrue(any("exactly one" in error for error in ground_truth.validate_event(event)))

    def test_json_schema_exposes_the_independent_event_contract(self):
        path = Path(__file__).with_name("ground_truth.schema.json")
        self.assertTrue(path.is_file(), "ground_truth.schema.json must exist")
        schema = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(schema["properties"]["schema_version"]["const"], "junction-ground-truth-event-v1")
        self.assertEqual(schema["properties"]["direction"]["enum"], ["entry", "exit"])
        self.assertIn("oneOf", schema["properties"]["observed_crossing"])
        for field in ("event_id", "camera_view", "gate_id", "arm_id", "class", "review", "provenance"):
            self.assertIn(field, schema["required"])
        self.assertNotIn("origin_arm", schema["required"])
        self.assertNotIn("exit_arm", schema["required"])
        self.assertIn("association_review", schema["properties"])


    def test_validator_enforces_schema_version_and_direction(self):
        event = self.valid_event()
        event["schema_version"] = "wrong-version"
        event["direction"] = "inward"
        errors = ground_truth.validate_event(event)
        self.assertTrue(any("schema_version" in error for error in errors), errors)
        self.assertTrue(any("direction" in error for error in errors), errors)


if __name__ == "__main__":
    unittest.main()
