#!/usr/bin/env python3
"""Generate resumable, human-review-pending annotations with an AIRAWAT VLM."""

import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import tempfile
import threading
import urllib.error
import urllib.request


class AuthenticationError(RuntimeError):
    """An authorization failure that must abort all outstanding batch work."""

    def __init__(self, status):
        super().__init__(f"AIRAWAT authorization failed with HTTP {status}")
        self.status = status


def post_chat_completion(payload, timeout=300):
    """POST to AIRAWAT using only the environment-provided credential."""
    api_key = os.environ.get("AIRAWAT_API_KEY")
    if not api_key:
        raise RuntimeError("AIRAWAT_API_KEY is required for live annotation generation")
    request = urllib.request.Request(
        "https://llm.airawat.org/v1/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=max(300, timeout)) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            raise AuthenticationError(exc.code) from None
        raise


ANNOTATION_CLASSES = {
    "two_wheeler",
    "auto_rickshaw",
    "cycle_rickshaw",
    "bicycle",
    "car",
    "bus",
    "truck",
    "lcv",
    "other_vehicle",
    "person",
}


def extract_last_valid_json_object(text, validator=None):
    """Return the last valid balanced top-level JSON object in *text*."""
    last_valid = None
    index = 0
    while index < len(text):
        if text[index] != "{":
            index += 1
            continue
        depth = 1
        cursor = index + 1
        in_string = False
        escaped = False
        while cursor < len(text) and depth:
            char = text[cursor]
            if in_string:
                if escaped:
                    escaped = False
                elif char == "\\":
                    escaped = True
                elif char == '"':
                    in_string = False
            elif char == '"':
                in_string = True
            elif char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
            cursor += 1
        if depth:
            index += 1
            continue
        candidate_text = text[index:cursor]
        try:
            candidate = json.loads(candidate_text)
            valid = isinstance(candidate, dict)
            if valid and validator is not None:
                valid = bool(validator(candidate))
            if valid:
                last_valid = candidate
        except (ValueError, TypeError, KeyError):
            pass
        index = cursor
    return last_valid


def validate_annotation_payload(payload, width, height):
    """Validate the VLM-owned portion of an annotation record."""
    if not isinstance(payload, dict) or not isinstance(payload.get("objects"), list):
        raise ValueError("annotation payload must contain an objects list")
    if payload.get("image_usability") not in {"usable", "unusable"}:
        raise ValueError(f"invalid image_usability: {payload.get('image_usability')!r}")
    for item in payload["objects"]:
        if not isinstance(item, dict):
            raise ValueError("each object must be a JSON object")
        if item.get("class") not in ANNOTATION_CLASSES:
            raise ValueError(f"unsupported object class: {item.get('class')!r}")
        if item.get("occlusion") not in {"none", "partial", "heavy"}:
            raise ValueError(f"invalid occlusion: {item.get('occlusion')!r}")
        for flag in ("truncated", "difficult"):
            if not isinstance(item.get(flag), bool):
                raise ValueError(f"{flag} must be boolean")
        box = item.get("bbox_xyxy")
        if (
            not isinstance(box, list)
            or len(box) != 4
            or any(isinstance(value, bool) or not isinstance(value, int) for value in box)
        ):
            raise ValueError("bbox_xyxy must contain four integers")
        x1, y1, x2, y2 = box
        if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
            raise ValueError(f"bbox_xyxy outside image bounds: {box}")
    return payload


def build_annotation_record(payload, queue_row, model):
    """Attach immutable frame metadata and explicit silver-label provenance."""
    validate_annotation_payload(payload, queue_row["width"], queue_row["height"])
    return {
        "annotation_id": queue_row["annotation_id"],
        "frame_id": queue_row["frame_id"],
        "width": queue_row["width"],
        "height": queue_row["height"],
        "image_sha256": queue_row["sha256"],
        "annotation_status": "silver_pending_human",
        "promotion_evidence": False,
        "image_usability": payload["image_usability"],
        "objects": payload["objects"],
        "review_notes": payload.get("review_notes", ""),
        "model": model,
    }


PROMPT = """Return a single JSON object FIRST, with no prose before it. You may add brief notes after it.
Label clearly visible objects in this traffic-camera image using absolute pixels.
Schema: {"image_usability":"usable|unusable","objects":[{"class":"two_wheeler|auto_rickshaw|cycle_rickshaw|bicycle|car|bus|truck|lcv|other_vehicle|person","bbox_xyxy":[x1,y1,x2,y2],"occlusion":"none|partial|heavy","truncated":false,"difficult":false,"note":"optional"}],"review_notes":""}
Use integer in-bounds boxes (x2>x1,y2>y1); mark border boxes truncated. Include only clearly visible objects. Do not infer hidden objects."""


def _load_jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _atomic_write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as handle:
            temporary_name = handle.name
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    finally:
        if temporary_name and os.path.exists(temporary_name):
            os.unlink(temporary_name)


_APPEND_LOCK = threading.Lock()


def _append_jsonl(path, value):
    with _APPEND_LOCK:
        with Path(path).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
            handle.flush()


def _image_data_url(path):
    suffix = Path(path).suffix.lower()
    media_type = "image/png" if suffix == ".png" else "image/jpeg"
    encoded = base64.b64encode(Path(path).read_bytes()).decode("ascii")
    return f"data:{media_type};base64,{encoded}"


def generate_annotations(
    queue_path,
    manifest_path,
    output_dir,
    repo_root,
    transport=None,
    retries=2,
    only=(),
    concurrency=1,
    timeout=300,
    max_tokens=40000,
    reasoning_effort="low",
):
    """Generate annotation JSON files; transport is injectable for offline tests."""
    if transport is None:
        transport = post_chat_completion
    selected_ids = set(only)
    abort_event = threading.Event()
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    attempts_path = output_dir / "attempts.jsonl"
    frames = {row["frame_id"]: row for row in _load_jsonl(manifest_path)}
    counts = {"generated": 0, "skipped": 0, "failed": 0}
    def process_queue_row(queue_row):
        if abort_event.is_set():
            return
        if selected_ids and queue_row["annotation_id"] not in selected_ids:
            return
        frame = dict(frames[queue_row["frame_id"]])
        frame["annotation_id"] = queue_row["annotation_id"]
        destination = output_dir / f"{frame['annotation_id']}.json"
        if destination.is_file():
            expected = None
            try:
                existing = json.loads(destination.read_text(encoding="utf-8"))
                expected = build_annotation_record(existing, frame, model=existing["model"])
            except (OSError, ValueError, TypeError, KeyError, json.JSONDecodeError):
                existing = None
            if existing == expected:
                return "skipped"
        image_path = Path(repo_root) / frame["source_path"]
        request = {
            "model": "kimi-k2.6",
            "max_tokens": max_tokens,
            "reasoning_effort": reasoning_effort,
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": PROMPT},
                        {"type": "image_url", "image_url": {"url": _image_data_url(image_path)}},
                    ],
                }
            ],
        }
        generated = False
        for model in ("kimi-k2.6", "kimi-k3"):
            request["model"] = model
            for _ in range(retries):
                try:
                    response = transport(request, max(300, timeout))
                    choice = response["choices"][0]
                    content = choice["message"]["content"]
                    if not isinstance(content, str):
                        raise ValueError("response message content must be a string")
                except AuthenticationError:
                    abort_event.set()
                    _append_jsonl(
                        attempts_path,
                        {"annotation_id": frame["annotation_id"], "model": model, "status": "blocked"},
                    )
                    raise
                except OSError as exc:
                    _append_jsonl(
                        attempts_path,
                        {"annotation_id": frame["annotation_id"], "model": model, "status": "error", "error": str(exc)},
                    )
                    continue
                except (KeyError, IndexError, TypeError, ValueError) as exc:
                    _append_jsonl(
                        attempts_path,
                        {
                            "annotation_id": frame["annotation_id"],
                            "model": model,
                            "status": "parse_error",
                            "error": f"invalid response: {exc}",
                        },
                    )
                    continue
                finish_reason = choice.get("finish_reason")
                attempt_metadata = {
                    "finish_reason": finish_reason if isinstance(finish_reason, str) else None,
                    "content_chars": len(content),
                }
                usage = response.get("usage") if isinstance(response, dict) else None
                if isinstance(usage, dict):
                    completion_tokens = usage.get("completion_tokens")
                    if isinstance(completion_tokens, int) and not isinstance(completion_tokens, bool):
                        attempt_metadata["completion_tokens"] = completion_tokens

                def valid_payload(candidate):
                    validate_annotation_payload(candidate, frame["width"], frame["height"])
                    return True

                payload = extract_last_valid_json_object(content, valid_payload)
                try:
                    record = build_annotation_record(payload, frame, model=model)
                except (TypeError, ValueError, KeyError) as exc:
                    truncated = attempt_metadata["finish_reason"] == "length"
                    _append_jsonl(
                        attempts_path,
                        {
                            "annotation_id": frame["annotation_id"],
                            "model": model,
                            "status": "parse_error",
                            "error_type": (
                                "output_truncated" if truncated else "invalid_annotation_json"
                            ),
                            "error": (
                                "output ended before a valid annotation JSON object"
                                if truncated
                                else str(exc)
                            ),
                            **attempt_metadata,
                        },
                    )
                    continue
                _atomic_write_json(destination, record)
                _append_jsonl(
                    attempts_path,
                    {"annotation_id": frame["annotation_id"], "model": model, "status": "success", **attempt_metadata},
                )
                generated = True
                break
            if generated:
                break
        return "generated" if generated else "failed"

    with ThreadPoolExecutor(max_workers=min(5, max(1, concurrency))) as executor:
        outcomes = executor.map(process_queue_row, _load_jsonl(queue_path))
        for outcome in outcomes:
            if outcome is not None:
                counts[outcome] += 1
    return counts


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--queue", type=Path, required=True, help="annotation_queue.jsonl")
    parser.add_argument("--manifest", type=Path, required=True, help="original frame manifest.jsonl")
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--only", action="append", default=[], metavar="ANNOTATION_ID")
    parser.add_argument("--concurrency", type=int, default=3, help="worker count, globally capped at 5")
    parser.add_argument("--retries", type=int, default=2, help="attempts per model before fallback")
    parser.add_argument("--timeout", type=int, default=300, help="HTTP timeout; values below 300 are raised")
    parser.add_argument("--max-tokens", type=int, default=40000, help="completion and reasoning token budget")
    parser.add_argument(
        "--reasoning-effort", choices=("low", "medium", "high"), default="low"
    )
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    counts = generate_annotations(
        queue_path=args.queue,
        manifest_path=args.manifest,
        output_dir=args.output_dir,
        repo_root=args.repo_root,
        only=args.only,
        concurrency=args.concurrency,
        retries=args.retries,
        timeout=args.timeout,
        max_tokens=args.max_tokens,
        reasoning_effort=args.reasoning_effort,
    )
    print(json.dumps(counts, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
