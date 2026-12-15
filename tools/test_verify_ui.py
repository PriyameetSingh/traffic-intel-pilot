import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from tools import verify_ui


CAMERA = "IIT GATE TIRAHA _BOX2"
KALYANPUR_WAY = 1105715128
OLD_CAMPUS_WAY = 1273060492


class CameraArmOverrideTests(unittest.TestCase):
    def test_override_seeds_candidate_without_changing_old_matrix(self):
        fit = {CAMERA: {
            "grade": "auto_fit_ok", "arm_bearing": 262.7,
            "params": {"yaw": 280.89, "pitch": 16.8, "fov": 75.78},
            "H_ground_to_px": [1, 2, 3],
        }}
        original_matrix = copy.deepcopy(fit[CAMERA]["H_ground_to_px"])
        rows = {CAMERA: {"arm_way_id": str(OLD_CAMPUS_WAY)}}

        verify_ui.apply_camera_override(
            fit, rows, CAMERA, arm_way_id=KALYANPUR_WAY,
            arm_bearing=141, yaw=141,
        )

        record = fit[CAMERA]
        self.assertEqual(record["grade"], "operator_candidate")
        self.assertEqual(record["arm_bearing"], 141.0)
        self.assertEqual(record["arm_way_id"], str(KALYANPUR_WAY))
        self.assertEqual(record["params"], {"yaw": 141.0, "pitch": 16.8, "fov": 75.78})
        self.assertEqual(record["med_px"], "pending")
        self.assertEqual(record["vlm_verdict"], "pending_operator")
        self.assertEqual(record["H_ground_to_px"], original_matrix,
                         "Seed changes must not silently produce a new calibration")
        self.assertEqual(rows[CAMERA]["arm_way_id"], str(KALYANPUR_WAY))

    def test_camera_without_override_is_unchanged(self):
        fit = {CAMERA: {"grade": "auto_fit_ok"}}
        verify_ui.apply_camera_override(fit, {}, CAMERA)
        self.assertEqual(fit[CAMERA], {"grade": "auto_fit_ok"})

    def test_payload_uses_operator_way_instead_of_legacy_assignment(self):
        with tempfile.TemporaryDirectory() as directory:
            previous = verify_ui.OCACHE
            verify_ui.OCACHE = directory
            try:
                Path(directory, "TEST.json").write_text(json.dumps({"elements": [
                    {"type": "way", "id": KALYANPUR_WAY, "geometry": [
                        {"lat": 26.5, "lon": 80.3}, {"lat": 26.5001, "lon": 80.3001},
                    ]},
                    {"type": "way", "id": OLD_CAMPUS_WAY, "geometry": [
                        {"lat": 26.5, "lon": 80.3}, {"lat": 26.5001, "lon": 80.2999},
                    ]},
                ]}), encoding="utf-8")
                record = {
                    "site": "TEST", "grade": "operator_candidate",
                    "arm_way_id": str(KALYANPUR_WAY), "arm_bearing": 141.0,
                    "frame_wh": [1920, 1080],
                    "params": {"yaw": 141.0, "pitch": 16.8, "fov": 75.78},
                    "pose": {"pole_lat": 26.5, "pole_lng": 80.3, "h": 13.0},
                }
                handler = object.__new__(verify_ui.H)
                handler.server = SimpleNamespace(data={
                    "operator": {CAMERA: {"grade": "operator_verified", "arm_way_id": str(OLD_CAMPUS_WAY)}},
                    "fit": {CAMERA: record},
                    "arms_rows": {CAMERA: {"arm_way_id": str(OLD_CAMPUS_WAY)}},
                    "site_arms": {}, "profs": {},
                })
                payload = handler.cam_payload(CAMERA)
                self.assertEqual(payload["grade"], "operator_candidate")
                self.assertEqual(payload["pose"]["yaw"], 141.0)
                self.assertEqual(len(payload["ways_match"]), 1)
                self.assertEqual(len(payload["ways_other"]), 1)
                self.assertIn("arm_bearing=141.0°", payload["meta"])
            finally:
                verify_ui.OCACHE = previous


if __name__ == "__main__":
    unittest.main()
