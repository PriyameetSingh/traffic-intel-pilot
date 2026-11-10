import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault("AIRAWAT_API_KEY", "unit-test-only")
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "audit"))
import step2_vlm


def response(content, model, finish_reason="stop", tokens=100):
    return io.BytesIO(json.dumps({
        "id": "response-id", "model": model,
        "choices": [{"message": {"content": content}, "finish_reason": finish_reason}],
        "usage": {"completion_tokens": tokens, "total_tokens": 2000 + tokens},
    }).encode())


class VLMResponseTest(unittest.TestCase):
    def setUp(self):
        self.tempdir = tempfile.TemporaryDirectory()
        self.image = Path(self.tempdir.name) / "frame.jpg"
        self.image.write_bytes(b"test-image")

    def tearDown(self):
        self.tempdir.cleanup()

    def test_invalid_response_retries_other_model_and_records_diagnostics(self):
        metadata = {}
        opened = []
        payloads = [
            {"choices": [{"message": {"content": '{"view_meta": {}}'}, "finish_reason": "length"}],
             "model": "endpoint-k2", "id": "first", "usage": {"completion_tokens": 24000}},
            {"choices": [{"message": {"content": '{"view_meta": {}, "arm_items": []}'}, "finish_reason": "stop"}],
             "model": "endpoint-k3", "id": "second", "usage": {"completion_tokens": 321}},
        ]

        def urlopen(request, timeout):
            opened.append(json.loads(request.data))
            return io.BytesIO(json.dumps(payloads[len(opened) - 1]).encode())

        def check(profile):
            return [] if isinstance(profile, dict) and "arm_items" in profile else ["arm_items missing"]

        with patch.object(step2_vlm.urllib.request, "urlopen", side_effect=urlopen), \
             patch.object(step2_vlm.time, "monotonic", side_effect=[10, 10.25, 20, 20.5]), \
             patch.object(step2_vlm.time, "sleep"):
            model, parsed, raw = step2_vlm.call_vlm(
                "test prompt", str(self.image), retries=1, response_check=check,
                response_format={"type": "json_object"}, strict_json=True, metadata=metadata)

        self.assertEqual(model, "kimi-k3")
        self.assertEqual(parsed, {"view_meta": {}, "arm_items": []})
        self.assertEqual(len(opened), 2)
        self.assertTrue(all(item["response_format"] == {"type": "json_object"} for item in opened))
        self.assertEqual(metadata["attempts"][0]["finish_reason"], "length")
        self.assertEqual(metadata["attempts"][0]["usage"]["completion_tokens"], 24000)
        self.assertEqual(metadata["attempts"][0]["validation_error_count"], 1)
        self.assertEqual([a["latency_seconds"] for a in metadata["attempts"]], [0.25, 0.5])
        self.assertEqual(metadata["attempts"][1]["response_id"], "second")

    def test_exhausted_validation_retries_return_last_parsed_response_for_persistence(self):
        # Each response is valid JSON even though it is not a valid camera profile.
        broken_json = [json.dumps({"partial": number}) for number in ("first", "second")]
        metadata = {}
        with patch.object(step2_vlm.urllib.request, "urlopen",
                          side_effect=[response(text, model) for text, model in zip(broken_json, ("kimi-k2.6", "kimi-k3"))]), \
             patch.object(step2_vlm.time, "sleep"):
            model, parsed, raw = step2_vlm.call_vlm(
                "test prompt", str(self.image), retries=1, strict_json=True,
                response_check=lambda parsed: ["wrong profile"], metadata=metadata)
        self.assertEqual(model, "kimi-k3")
        self.assertEqual(parsed, {"partial": "second"})
        self.assertEqual(raw, broken_json[-1])
        self.assertEqual(metadata["last_error"], "response validation failed (1 errors)")
        self.assertEqual(len(metadata["attempts"]), 2)

    def test_strict_json_rejects_prose_before_json_instead_of_extracting_inner_object(self):
        observed = []
        raw_success = '{"arm_items": []}'

        def check(parsed):
            observed.append(parsed)
            return [] if isinstance(parsed, dict) else ["not an object"]

        with patch.object(step2_vlm.urllib.request, "urlopen",
                          side_effect=[response('Reasoning first\n' + raw_success, "kimi-k2.6"),
                                       response(raw_success, "kimi-k3")]), \
             patch.object(step2_vlm.time, "sleep"):
            model, parsed, _ = step2_vlm.call_vlm(
                "test prompt", str(self.image), retries=1, strict_json=True, response_check=check)
        self.assertEqual(model, "kimi-k3")
        self.assertEqual(observed, [None, {"arm_items": []}])

    def test_null_response_content_is_invalid_text_not_a_diagnostics_crash(self):
        metadata = {}
        with patch.object(step2_vlm.urllib.request, "urlopen",
                          side_effect=[response(None, "kimi-k2.6", finish_reason="length", tokens=16000),
                                       response('{"arm_items": []}', "kimi-k3")]), \
             patch.object(step2_vlm.time, "sleep"):
            model, parsed, raw = step2_vlm.call_vlm(
                "test prompt", str(self.image), retries=1, strict_json=True,
                response_check=lambda parsed: [] if parsed is not None else ["no text"],
                metadata=metadata)
        self.assertEqual(model, "kimi-k3")
        self.assertEqual(parsed, {"arm_items": []})
        self.assertIsNone(metadata["attempts"][0]["raw_length"])
        self.assertEqual(metadata["attempts"][0]["finish_reason"], "length")
        self.assertEqual(metadata["attempts"][0]["usage"]["completion_tokens"], 16000)

    def test_legacy_call_keeps_permissive_parser_and_does_not_request_json_mode(self):
        opened = []
        raw = 'Model commentary\n{"view_meta": {}, "arm_items": []}'

        def urlopen(request, timeout):
            opened.append(json.loads(request.data))
            return response(raw, "kimi-k2.6")

        with patch.object(step2_vlm.urllib.request, "urlopen", side_effect=urlopen):
            model, parsed, actual_raw = step2_vlm.call_vlm("test prompt", str(self.image))
        self.assertEqual(model, "kimi-k2.6")
        self.assertEqual(parsed, {"view_meta": {}, "arm_items": []})
        self.assertEqual(actual_raw, raw)
        self.assertNotIn("response_format", opened[0])


if __name__ == "__main__":
    unittest.main()
