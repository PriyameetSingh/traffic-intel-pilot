import copy
import unittest

from profile_validation import SCHEMA, semantic_warnings, validate_profile
from jsonschema import Draft202012Validator


def valid_profile():
    return {
        "view_meta": {
            "time_of_day": "day", "visibility": "clear", "overlay_text": "CAM1",
            "usability_for_analytics": "good", "issues": [],
        },
        "road_view": {
            "A1_junction_type": {"state": "not_visible", "confidence": "low"},
            "A2_arms_visible": {"state": "present", "value": 1, "confidence": "high"},
        },
        "arm_items": [{
            "arm_label": "nearest",
            "B2_lanes_per_direction": {"state": "present", "value": 2, "confidence": "low"},
        }],
        "ped_NMT_pt": {},
        "markings": {},
        "signs_signals": {},
        "kerbside_safety": {},
        "pavement_visibility": {},
        "gcp_candidates": [
            {"x": 100 + 20 * i, "y": 200, "kind": "pole_base",
             "desc": f"Fixed pole {i}", "confidence": "med"}
            for i in range(6)
        ],
        "traffic_snapshot": {
            "vehicles_visible": {"car": 0, "bus_or_truck": 0, "auto_rickshaw": 0,
                                 "two_wheeler": 0, "cycle": 0, "pedestrians": 0},
            "current_density": "free_flow",
        },
        "notes": "Synthetic validation fixture, not a camera observation.",
    }


class ProfileValidationTest(unittest.TestCase):
    def setUp(self):
        self.profile = valid_profile()

    def assert_invalid(self, path_fragment):
        errors = validate_profile(self.profile, (1920, 1080))
        self.assertTrue(any(path_fragment in error for error in errors), errors)

    def test_schema_is_valid_and_accepts_unobservable_groups(self):
        Draft202012Validator.check_schema(SCHEMA)
        self.assertEqual(validate_profile(self.profile, (1920, 1080)), [])

    def test_does_not_rescale_or_mutate_candidate_coordinates(self):
        original = copy.deepcopy(self.profile)
        self.assertEqual(validate_profile(self.profile, (1920, 1080)), [])
        self.assertEqual(self.profile, original)

    def test_rejects_unknown_state_instead_of_accepting_parse_as_valid(self):
        self.profile["markings"]["F1_centre_line"] = {
            "state": "unknown", "confidence": "low",
        }
        self.assert_invalid("markings.F1_centre_line")

    def test_requires_confidence_and_rejects_medium_alias(self):
        self.profile["markings"]["F1_centre_line"] = {"state": "absent"}
        self.assert_invalid("markings.F1_centre_line")
        self.profile["gcp_candidates"][0]["confidence"] = "medium"
        self.assert_invalid("gcp_candidates.0.confidence")

    def test_forbids_evidence_value_attached_to_unseen_or_absent_item(self):
        self.profile["ped_NMT_pt"]["D15_ped_signal"] = {
            "state": "absent", "value": "present, countdown no", "confidence": "low",
        }
        self.assert_invalid("ped_NMT_pt.D15_ped_signal")

    def test_requires_value_for_present_item(self):
        self.profile["ped_NMT_pt"]["E3_bus_shelter"] = {
            "state": "present", "confidence": "med",
        }
        self.assert_invalid("ped_NMT_pt.E3_bus_shelter")

    def test_arms_visible_matches_explicit_arm_records(self):
        self.profile["road_view"]["A2_arms_visible"]["value"] = 2
        self.assert_invalid("road_view.A2_arms_visible")

    def test_rejects_string_lane_count(self):
        self.profile["arm_items"][0]["B2_lanes_per_direction"]["value"] = "2"
        self.assert_invalid("arm_items.0.B2_lanes_per_direction")

    def test_pixel_bounds_include_last_pixel_not_dimension(self):
        self.profile["gcp_candidates"][0].update(x=1919, y=1079)
        self.assertEqual(validate_profile(self.profile, (1920, 1080)), [])
        self.profile["gcp_candidates"][0]["x"] = 1920
        self.assert_invalid("gcp_candidates.0.x")

    def test_rejects_normalized_gcp_without_silently_rescaling(self):
        original = copy.deepcopy(self.profile)
        self.profile["gcp_candidates"][0].update(x=0.25, y=0.5)
        self.assert_invalid("gcp_candidates.0.x")
        self.assertEqual(self.profile["gcp_candidates"][0]["x"], 0.25)
        self.assertNotEqual(self.profile, original)

    def test_flags_present_absence_contradiction_separately_from_schema(self):
        self.profile["pavement_visibility"]["M4_boundary_walls"] = {
            "state": "present", "value": "none", "confidence": "low",
        }
        self.assertEqual(validate_profile(self.profile), [])
        warnings = semantic_warnings(self.profile)
        self.assertTrue(any("M4_boundary_walls" in warning for warning in warnings))

    def test_invalid_top_level_type_cannot_crash_semantic_scan(self):
        self.assertTrue(validate_profile(None))
        self.assertEqual(semantic_warnings(None), [])


if __name__ == "__main__":
    unittest.main()
