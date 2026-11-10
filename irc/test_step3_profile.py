import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("AIRAWAT_API_KEY", "unit-test-only")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import step3_profile
from profile_validation import validate_profile
from test_profile_validation import valid_profile


class Step3ProfileTest(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        root = Path(self.tempdir.name)
        self.frame = root / "CAMERA.jpg"
        from PIL import Image
        Image.new("RGB", (1920, 1080)).save(self.frame)
        self.output = root / "CAMERA.json"
        self.profile = valid_profile()
        self.raw = json.dumps(self.profile)
        self.calls = []

        def fake_call(*args, **kwargs):
            self.calls.append((args, kwargs))
            return "kimi-k2.6", self.profile, self.raw

        self.fake_call = fake_call
        self.out_patch = patch.multiple(step3_profile, BASE=root, OUT_DIR=root)
        self.stats_patch = patch.object(step3_profile, "stats",
                                        dict.fromkeys(step3_profile.stats, 0))
        self.out_patch.start()
        self.stats_patch.start()
        self.call_patch = patch.object(step3_profile.step2_vlm, "call_vlm", fake_call)
        self.call_patch.start()

    def tearDown(self):
        self.call_patch.stop()
        self.stats_patch.stop()
        self.out_patch.stop()
        self.tempdir.cleanup()

    def test_valid_result_includes_pending_review_and_skips_only_same_contract(self):
        self.assertEqual(step3_profile.one(self.frame)[1], "ok")
        row = json.loads(self.output.read_text())
        self.assertEqual(row["review_status"], "pending")
        self.assertEqual(row["frame"], {"path": str(self.frame.relative_to(step3_profile.BASE)),
                                        "width": 1920, "height": 1080})
        self.assertIn("width=1920, height=1080", self.calls[0][0][0])
        self.assertEqual(self.calls[0][1]["response_format"], {"type": "json_object"})
        self.assertTrue(self.calls[0][1]["strict_json"])
        self.assertEqual(step3_profile.one(self.frame)[1], "skipped")
        self.assertEqual(len(self.calls), 1)

    def test_legacy_success_is_reprofiled_instead_of_skipped(self):
        self.output.write_text(json.dumps({"status": "ok", "profile": self.profile}))
        self.assertEqual(step3_profile.one(self.frame)[1], "ok")
        self.assertEqual(len(self.calls), 1)

    def test_invalid_response_retains_partial_json_and_full_raw_text(self):
        self.profile.pop("arm_items")
        self.raw = "UNTRUNCATED-RAW\n" + json.dumps(self.profile)
        self.assertEqual(step3_profile.one(self.frame)[1], "invalid")
        row = json.loads(self.output.read_text())
        self.assertEqual(row["profile"], self.profile)
        self.assertEqual(row["raw_response"], self.raw)
        self.assertEqual(row["review_status"], "not_eligible")
        self.assertTrue(row["validation_errors"])

    def test_empty_gcp_list_is_valid_when_no_reliable_landmarks_are_visible(self):
        self.profile["gcp_candidates"] = []
        self.assertEqual(step3_profile.one(self.frame)[1], "ok")
        row = json.loads(self.output.read_text())
        self.assertEqual(validate_profile(row["profile"], (1920, 1080)), [])


if __name__ == "__main__":
    unittest.main()
