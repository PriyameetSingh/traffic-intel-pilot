import email.message
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock
import urllib.error


class JsonExtractionTests(unittest.TestCase):
    def test_nested_extraction_selects_last_valid_top_level_object(self):
        from generate_silver_annotations import extract_last_valid_json_object

        valid = (
            '{"image_usability":"usable","objects":'
            '[{"class":"car","bbox_xyxy":[1,2,30,40],"occlusion":"none",'
            '"truncated":false,"difficult":false}],"review_notes":"ok"}'
        )
        text = 'analysis {"nested":{"image_usability":"unusable"}} then ' + valid

        self.assertEqual(
            extract_last_valid_json_object(text, lambda value: "objects" in value),
            {
                "image_usability": "usable",
                "objects": [
                    {
                        "class": "car",
                        "bbox_xyxy": [1, 2, 30, 40],
                        "occlusion": "none",
                        "truncated": False,
                        "difficult": False,
                    }
                ],
                "review_notes": "ok",
            },
        )

    def test_unbalanced_prefix_does_not_hide_later_valid_object(self):
        from generate_silver_annotations import extract_last_valid_json_object

        first = '{"valid":1,"nested":{"brace":"} {"}}'
        second = '{"valid":2}'
        text = 'truncated {"never_closed": ' + first + " note " + second
        self.assertEqual(extract_last_valid_json_object(text), {"valid": 2})


class AnnotationValidationTests(unittest.TestCase):
    def test_out_of_bounds_box_is_rejected(self):
        from generate_silver_annotations import validate_annotation_payload

        payload = {
            "image_usability": "usable",
            "objects": [
                {
                    "class": "car",
                    "bbox_xyxy": [0, 0, 101, 20],
                    "occlusion": "none",
                    "truncated": False,
                    "difficult": False,
                }
            ],
            "review_notes": "",
        }
        with self.assertRaisesRegex(ValueError, "bounds"):
            validate_annotation_payload(payload, width=100, height=80)

    def test_unknown_object_class_is_rejected(self):
        from generate_silver_annotations import validate_annotation_payload

        payload = {
            "image_usability": "usable",
            "objects": [
                {
                    "class": "motorcycle",
                    "bbox_xyxy": [0, 0, 10, 20],
                    "occlusion": "none",
                    "truncated": False,
                    "difficult": False,
                }
            ],
            "review_notes": "",
        }
        with self.assertRaisesRegex(ValueError, "class"):
            validate_annotation_payload(payload, width=100, height=80)

    def test_unknown_occlusion_is_rejected(self):
        from generate_silver_annotations import validate_annotation_payload

        payload = {
            "image_usability": "usable",
            "objects": [
                {
                    "class": "car",
                    "bbox_xyxy": [0, 0, 10, 20],
                    "occlusion": "hidden",
                    "truncated": False,
                    "difficult": False,
                }
            ],
            "review_notes": "",
        }
        with self.assertRaisesRegex(ValueError, "occlusion"):
            validate_annotation_payload(payload, width=100, height=80)

    def test_unknown_image_usability_is_rejected(self):
        from generate_silver_annotations import validate_annotation_payload

        with self.assertRaisesRegex(ValueError, "image_usability"):
            validate_annotation_payload(
                {"image_usability": "maybe", "objects": [], "review_notes": ""},
                width=100,
                height=80,
            )

    def test_non_boolean_object_flags_are_rejected(self):
        from generate_silver_annotations import validate_annotation_payload

        for field in ("truncated", "difficult"):
            with self.subTest(field=field):
                item = {
                    "class": "person",
                    "bbox_xyxy": [0, 0, 10, 20],
                    "occlusion": "none",
                    "truncated": False,
                    "difficult": False,
                }
                item[field] = 1
                with self.assertRaisesRegex(ValueError, field):
                    validate_annotation_payload(
                        {"image_usability": "usable", "objects": [item]},
                        width=100,
                        height=80,
                    )


class AnnotationRecordTests(unittest.TestCase):
    def test_record_preserves_metadata_and_marks_silver_pending_human(self):
        from generate_silver_annotations import build_annotation_record

        queue_row = {
            "annotation_id": "eval-1",
            "frame_id": "frame-1",
            "width": 100,
            "height": 80,
            "sha256": "abc123",
        }
        payload = {
            "image_usability": "usable",
            "objects": [
                {
                    "class": "auto_rickshaw",
                    "bbox_xyxy": [1, 2, 30, 40],
                    "occlusion": "partial",
                    "truncated": True,
                    "difficult": False,
                    "note": "rear cropped",
                }
            ],
            "review_notes": "proposal only",
        }
        self.assertEqual(
            build_annotation_record(payload, queue_row, model="kimi-k2.6"),
            {
                "annotation_id": "eval-1",
                "frame_id": "frame-1",
                "width": 100,
                "height": 80,
                "image_sha256": "abc123",
                "annotation_status": "silver_pending_human",
                "promotion_evidence": False,
                "image_usability": "usable",
                "objects": payload["objects"],
                "review_notes": "proposal only",
                "model": "kimi-k2.6",
            },
        )


class AirawatTransportTests(unittest.TestCase):
    def test_posts_bearer_authorized_json_without_live_network(self):
        from generate_silver_annotations import post_chat_completion

        response_body = io.BytesIO(b'{"choices":[]}')
        with mock.patch.dict(os.environ, {"AIRAWAT_API_KEY": "test-only-key"}):
            with mock.patch(
                "generate_silver_annotations.urllib.request.urlopen", return_value=response_body
            ) as urlopen:
                result = post_chat_completion({"model": "kimi-k3"}, timeout=300)
        sent_request = urlopen.call_args.args[0]
        self.assertEqual(result, {"choices": []})
        self.assertEqual(sent_request.full_url, "https://llm.airawat.org/v1/chat/completions")
        self.assertEqual(sent_request.get_header("Authorization"), "Bearer test-only-key")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 300)
        self.assertEqual(json.loads(sent_request.data), {"model": "kimi-k3"})

    def test_http_401_and_403_become_batch_abort_errors(self):
        from generate_silver_annotations import AuthenticationError, post_chat_completion

        for status in (401, 403):
            with self.subTest(status=status):
                error = urllib.error.HTTPError(
                    "https://example.invalid", status, "denied", email.message.Message(), None
                )
                with mock.patch.dict(os.environ, {"AIRAWAT_API_KEY": "test-only-key"}):
                    with mock.patch(
                        "generate_silver_annotations.urllib.request.urlopen", side_effect=error
                    ):
                        with self.assertRaises(AuthenticationError) as caught:
                            post_chat_completion({}, timeout=300)
                self.assertEqual(caught.exception.status, status)


class CliTests(unittest.TestCase):
    def test_cli_forwards_repeated_only_and_generation_limits(self):
        from generate_silver_annotations import main

        argv = [
            "--queue", "queue.jsonl",
            "--manifest", "manifest.jsonl",
            "--output-dir", "annotations",
            "--repo-root", ".",
            "--only", "eval-1",
            "--only", "eval-2",
            "--concurrency", "20",
            "--timeout", "100",
            "--retries", "3",
            "--max-tokens", "54321",
            "--reasoning-effort", "high",
        ]
        with mock.patch(
            "generate_silver_annotations.generate_annotations",
            return_value={"generated": 0, "skipped": 2, "failed": 0},
        ) as generate:
            self.assertEqual(main(argv), 0)
        kwargs = generate.call_args.kwargs
        self.assertEqual(kwargs["only"], ["eval-1", "eval-2"])
        self.assertEqual(kwargs["concurrency"], 20)
        self.assertEqual(kwargs["timeout"], 100)
        self.assertEqual(kwargs["retries"], 3)
        self.assertEqual(kwargs["max_tokens"], 54321)
        self.assertEqual(kwargs["reasoning_effort"], "high")

    def test_cli_reasoning_effort_defaults_low(self):
        from generate_silver_annotations import main

        argv = [
            "--queue", "queue.jsonl",
            "--manifest", "manifest.jsonl",
            "--output-dir", "annotations",
        ]
        with mock.patch(
            "generate_silver_annotations.generate_annotations",
            return_value={"generated": 0, "skipped": 0, "failed": 0},
        ) as generate:
            self.assertEqual(main(argv), 0)
        self.assertEqual(generate.call_args.kwargs["reasoning_effort"], "low")


class GeneratorIntegrationTests(unittest.TestCase):
    def _write_inputs(self, root):
        root = Path(root)
        frame = root / "frames" / "frame-1.jpg"
        frame.parent.mkdir(parents=True)
        frame.write_bytes(b"fake jpeg bytes")
        manifest_row = {
            "frame_id": "frame-1",
            "width": 100,
            "height": 80,
            "sha256": "abc123",
            "source_path": "frames/frame-1.jpg",
        }
        queue_row = {
            "annotation_id": "eval-1",
            "frame_id": "frame-1",
            "width": 100,
            "height": 80,
            "sha256": "abc123",
        }
        manifest = root / "manifest.jsonl"
        queue = root / "queue.jsonl"
        manifest.write_text(json.dumps(manifest_row) + "\n", encoding="utf-8")
        queue.write_text(json.dumps(queue_row) + "\n", encoding="utf-8")
        return queue, manifest

    def test_generates_atomic_silver_record_and_attempt_log_with_mock_http(self):
        from generate_silver_annotations import generate_annotations

        payload = {
            "image_usability": "usable",
            "objects": [],
            "review_notes": "no clear objects",
        }
        calls = []

        def transport(request, timeout):
            calls.append((request, timeout))
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue_path=queue,
                manifest_path=manifest,
                output_dir=output,
                repo_root=temporary,
                transport=transport,
                retries=1,
            )
            record = json.loads((output / "eval-1.json").read_text(encoding="utf-8"))
            attempts = [json.loads(line) for line in (output / "attempts.jsonl").read_text().splitlines()]
            self.assertEqual(result, {"generated": 1, "skipped": 0, "failed": 0})
            self.assertEqual(record["annotation_status"], "silver_pending_human")
            self.assertEqual(record["image_sha256"], "abc123")
            self.assertEqual(record["model"], "kimi-k2.6")
            self.assertEqual(attempts[0]["status"], "success")
            self.assertEqual(len(calls), 1)
            self.assertGreaterEqual(calls[0][1], 300)
            request = calls[0][0]
            self.assertEqual(request["model"], "kimi-k2.6")
            self.assertEqual(request["max_tokens"], 40000)
            self.assertEqual(request["reasoning_effort"], "low")
            content = request["messages"][0]["content"]
            self.assertTrue(content[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))

    def test_custom_generation_options_are_sent_in_api_payload(self):
        from generate_silver_annotations import generate_annotations

        requests = []

        def transport(request, timeout):
            requests.append(request)
            return {
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {"image_usability": "usable", "objects": []}
                            )
                        }
                    }
                ]
            }

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            result = generate_annotations(
                queue,
                manifest,
                Path(temporary) / "annotations",
                temporary,
                transport=transport,
                retries=1,
                max_tokens=12345,
                reasoning_effort="high",
            )
            self.assertEqual(result["generated"], 1)
            self.assertEqual(requests[0]["max_tokens"], 12345)
            self.assertEqual(requests[0]["reasoning_effort"], "high")

    def test_valid_existing_annotation_resumes_without_network(self):
        from generate_silver_annotations import generate_annotations

        payload = {"image_usability": "usable", "objects": [], "review_notes": "ok"}

        def first_transport(request, timeout):
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        def forbidden_transport(request, timeout):
            raise AssertionError("network must not be called for a valid existing annotation")

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            generate_annotations(
                queue, manifest, output, temporary, transport=first_transport, retries=1
            )
            record_path = output / "eval-1.json"
            before = record_path.read_bytes()
            result = generate_annotations(
                queue, manifest, output, temporary, transport=forbidden_transport, retries=1
            )
            self.assertEqual(result, {"generated": 0, "skipped": 1, "failed": 0})
            self.assertEqual(record_path.read_bytes(), before)

    def test_retries_parse_failures_then_falls_back_to_kimi_k3(self):
        from generate_silver_annotations import generate_annotations

        calls = []
        payload = {"image_usability": "usable", "objects": [], "review_notes": "fallback"}

        def transport(request, timeout):
            calls.append(request["model"])
            content = "unbalanced {" if request["model"] == "kimi-k2.6" else json.dumps(payload)
            return {"choices": [{"message": {"content": content}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue, manifest, output, temporary, transport=transport, retries=2
            )
            attempts = [json.loads(line) for line in (output / "attempts.jsonl").read_text().splitlines()]
            self.assertEqual(calls, ["kimi-k2.6", "kimi-k2.6", "kimi-k3"])
            self.assertEqual(result, {"generated": 1, "skipped": 0, "failed": 0})
            self.assertEqual([row["status"] for row in attempts], ["parse_error", "parse_error", "success"])
            record = json.loads((output / "eval-1.json").read_text(encoding="utf-8"))
            self.assertEqual(record["model"], "kimi-k3")

    def test_authentication_failure_aborts_batch_without_fallback(self):
        from generate_silver_annotations import AuthenticationError, generate_annotations

        calls = []

        def transport(request, timeout):
            calls.append(request["model"])
            raise AuthenticationError(401)

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            rows = [json.loads(line) for line in queue.read_text().splitlines()]
            second = dict(rows[0], annotation_id="eval-2")
            queue.write_text("\n".join(json.dumps(row) for row in rows + [second]) + "\n")
            output = Path(temporary) / "annotations"
            with self.assertRaises(AuthenticationError):
                generate_annotations(
                    queue, manifest, output, temporary, transport=transport, retries=2
                )
            attempts = [json.loads(line) for line in (output / "attempts.jsonl").read_text().splitlines()]
            self.assertEqual(calls, ["kimi-k2.6"])
            self.assertEqual(attempts[-1]["status"], "blocked")
            self.assertFalse((output / "eval-2.json").exists())

    def test_only_filter_selects_repeated_annotation_ids(self):
        from generate_silver_annotations import generate_annotations

        payload = {"image_usability": "usable", "objects": [], "review_notes": "selected"}

        def transport(request, timeout):
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            rows = [json.loads(line) for line in queue.read_text().splitlines()]
            second = dict(rows[0], annotation_id="eval-2")
            queue.write_text("\n".join(json.dumps(row) for row in rows + [second]) + "\n")
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue,
                manifest,
                output,
                temporary,
                transport=transport,
                retries=1,
                only=["missing", "eval-2", "eval-2"],
            )
            self.assertEqual(result, {"generated": 1, "skipped": 0, "failed": 0})
            self.assertFalse((output / "eval-1.json").exists())
            self.assertTrue((output / "eval-2.json").is_file())

    def test_concurrency_is_parallel_but_capped_at_five(self):
        from generate_silver_annotations import generate_annotations

        payload = {"image_usability": "usable", "objects": [], "review_notes": "parallel"}
        lock = threading.Lock()
        active = 0
        maximum_active = 0

        def transport(request, timeout):
            nonlocal active, maximum_active
            with lock:
                active += 1
                maximum_active = max(maximum_active, active)
            time.sleep(0.05)
            with lock:
                active -= 1
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            queue_rows = []
            manifest_rows = []
            base_queue = json.loads(queue.read_text())
            base_manifest = json.loads(manifest.read_text())
            for index in range(6):
                queue_rows.append(dict(base_queue, annotation_id=f"eval-{index}", frame_id=f"frame-{index}"))
                manifest_rows.append(dict(base_manifest, frame_id=f"frame-{index}"))
            queue.write_text("\n".join(json.dumps(row) for row in queue_rows) + "\n")
            manifest.write_text("\n".join(json.dumps(row) for row in manifest_rows) + "\n")
            result = generate_annotations(
                queue,
                manifest,
                Path(temporary) / "annotations",
                temporary,
                transport=transport,
                retries=1,
                concurrency=99,
            )
            self.assertEqual(result["generated"], 6)
            self.assertEqual(maximum_active, 5)

    def test_worker_outcomes_are_aggregated_without_lost_updates(self):
        import dis
        import linecache
        import sys
        from generate_silver_annotations import generate_annotations

        worker_count = 5
        increment_loaded = threading.Barrier(worker_count)
        instructions = {}

        def trace_worker(frame, event, argument):
            if frame.f_code.co_name != "process_queue_row":
                return None
            if event == "call":
                frame.f_trace_opcodes = True
                return trace_worker
            if event == "opcode":
                code = frame.f_code
                if code not in instructions:
                    instructions[code] = {
                        instruction.offset: instruction
                        for instruction in dis.get_instructions(code)
                    }
                offsets = sorted(instructions[code])
                position = offsets.index(frame.f_lasti)
                if position:
                    previous = instructions[code][offsets[position - 1]]
                    source = linecache.getline(code.co_filename, previous.positions.lineno)
                    if previous.opname == "BINARY_SUBSCR" and "counts[" in source and "+=" in source:
                        increment_loaded.wait(timeout=5)
            return trace_worker

        payload = {"image_usability": "usable", "objects": []}
        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            base_queue = json.loads(queue.read_text())
            base_manifest = json.loads(manifest.read_text())
            queue.write_text(
                "".join(
                    json.dumps(
                        dict(base_queue, annotation_id=f"eval-{index}", frame_id=f"frame-{index}")
                    )
                    + "\n"
                    for index in range(worker_count)
                )
            )
            manifest.write_text(
                "".join(
                    json.dumps(dict(base_manifest, frame_id=f"frame-{index}")) + "\n"
                    for index in range(worker_count)
                )
            )
            previous_trace = threading.gettrace()
            threading.settrace(trace_worker)
            try:
                result = generate_annotations(
                    queue,
                    manifest,
                    Path(temporary) / "annotations",
                    temporary,
                    transport=lambda request, timeout: {
                        "choices": [{"message": {"content": json.dumps(payload)}}]
                    },
                    retries=1,
                    concurrency=worker_count,
                )
            finally:
                threading.settrace(previous_trace)
                sys.settrace(None)
            self.assertEqual(result["generated"], worker_count)

    def test_transient_transport_error_is_logged_and_retried(self):
        from generate_silver_annotations import generate_annotations

        calls = []
        payload = {"image_usability": "usable", "objects": [], "review_notes": "recovered"}

        def transport(request, timeout):
            calls.append(request["model"])
            if len(calls) == 1:
                raise OSError("temporary gateway failure")
            return {"choices": [{"message": {"content": json.dumps(payload)}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue, manifest, output, temporary, transport=transport, retries=2
            )
            attempts = [json.loads(line) for line in (output / "attempts.jsonl").read_text().splitlines()]
            self.assertEqual(calls, ["kimi-k2.6", "kimi-k2.6"])
            self.assertEqual([row["status"] for row in attempts], ["error", "success"])
            self.assertEqual(result["generated"], 1)

    def test_malformed_response_and_decode_failures_are_retryable(self):
        from generate_silver_annotations import generate_annotations

        valid_payload = {"image_usability": "usable", "objects": []}
        failures = {
            "envelope": {},
            "decode": json.JSONDecodeError("bad gateway JSON", "not-json", 0),
        }
        for name, failure in failures.items():
            with self.subTest(failure=name), tempfile.TemporaryDirectory() as temporary:
                calls = []

                def transport(request, timeout):
                    calls.append(request["model"])
                    if len(calls) == 1:
                        if isinstance(failure, Exception):
                            raise failure
                        return failure
                    return {
                        "choices": [
                            {"message": {"content": json.dumps(valid_payload)}}
                        ]
                    }

                queue, manifest = self._write_inputs(temporary)
                output = Path(temporary) / "annotations"
                result = generate_annotations(
                    queue, manifest, output, temporary, transport=transport, retries=2
                )
                attempts = [
                    json.loads(line)
                    for line in (output / "attempts.jsonl").read_text().splitlines()
                ]
                self.assertEqual(calls, ["kimi-k2.6", "kimi-k2.6"])
                self.assertEqual(
                    [row["status"] for row in attempts], ["parse_error", "success"]
                )
                self.assertEqual(result["generated"], 1)

    def test_attempt_diagnostics_distinguish_truncation_from_parse_errors(self):
        from generate_silver_annotations import generate_annotations

        responses = iter(
            [
                {
                    "choices": [
                        {
                            "message": {"content": '{"objects":['},
                            "finish_reason": "length",
                        }
                    ],
                    "usage": {"completion_tokens": 20000},
                },
                {
                    "choices": [
                        {"message": {"content": "not json"}, "finish_reason": "stop"}
                    ],
                    "usage": {"completion_tokens": 17},
                },
                {
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {"image_usability": "usable", "objects": []}
                                )
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {"completion_tokens": 42},
                },
            ]
        )
        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue,
                manifest,
                output,
                temporary,
                transport=lambda request, timeout: next(responses),
                retries=3,
            )
            attempts = [
                json.loads(line)
                for line in (output / "attempts.jsonl").read_text().splitlines()
            ]
            self.assertEqual(result["generated"], 1)
            self.assertEqual(
                [row["status"] for row in attempts],
                ["parse_error", "parse_error", "success"],
            )
            self.assertEqual(attempts[0]["error_type"], "output_truncated")
            self.assertNotEqual(attempts[1]["error_type"], "output_truncated")
            for row in attempts:
                self.assertIsInstance(row["content_chars"], int)
            self.assertEqual(
                [row["finish_reason"] for row in attempts], ["length", "stop", "stop"]
            )
            self.assertEqual(attempts[0]["content_chars"], len('{"objects":['))
            self.assertEqual(attempts[0]["completion_tokens"], 20000)
            self.assertEqual(attempts[2]["completion_tokens"], 42)

    def test_generation_selects_valid_annotation_before_later_json_note(self):
        from generate_silver_annotations import generate_annotations

        payload = {"image_usability": "usable", "objects": [], "review_notes": "valid"}
        content = json.dumps(payload) + '\n{"note":"unrelated trailing object"}'

        def transport(request, timeout):
            return {"choices": [{"message": {"content": content}}]}

        with tempfile.TemporaryDirectory() as temporary:
            queue, manifest = self._write_inputs(temporary)
            output = Path(temporary) / "annotations"
            result = generate_annotations(
                queue, manifest, output, temporary, transport=transport, retries=1
            )
            self.assertEqual(result["generated"], 1)
            record = json.loads((output / "eval-1.json").read_text())
            self.assertEqual(record["review_notes"], "valid")


if __name__ == "__main__":
    unittest.main()
