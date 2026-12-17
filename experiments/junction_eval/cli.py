"""Offline junction coverage, review, evaluation, and evidence CLI."""

import argparse
import json
from pathlib import Path

from .coverage import audit_manifest
from .evaluate import evaluate_events
from .evidence import make_review_queue, map_timestamps, probe_media_duration
from .extract import build_clip_command, build_contact_sheet_command, run_extraction
from .review_window import audit_allenganj


def _json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _jsonl(path):
    with Path(path).open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def _write_text(text, output):
    if output:
        destination = Path(output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(text, encoding="utf-8")
    else:
        print(text, end="")


def _emit_json(data, output):
    _write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", output)


def _emit_jsonl(rows, output):
    _write_text("".join(json.dumps(row, sort_keys=True) + "\n" for row in rows), output)


def _filter_audit(audit, camera=None, window=None):
    windows = []
    for original in audit["windows"]:
        cameras = original["cameras"]
        if camera:
            needle = camera.casefold()
            cameras = [cam for cam in cameras if any(
                needle in str(cam.get(field, "")).casefold()
                for field in ("camera_id", "camera_name", "camera_view")
            )]
        copied = dict(original)
        copied["cameras"] = cameras
        windows.append(copied)
    if window:
        needle = window.casefold()
        windows = [row for row in windows if needle in row["window"].casefold()]
    if camera:
        windows = [row for row in windows if row["cameras"]]
    filtered = dict(audit)
    filtered["windows"] = windows
    return filtered


def _duration_provider(repo_root, enabled):
    if not enabled:
        return None
    root = Path(repo_root)
    return lambda segment: probe_media_duration(root / segment["path"])


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    coverage = commands.add_parser("coverage", help="audit closed segment wall coverage")
    coverage.add_argument("--manifest", required=True)
    coverage.add_argument("--camera", help="case-insensitive camera id/name/view substring")
    coverage.add_argument("--window", help="capture-window path substring")
    coverage.add_argument("--output", help="JSON output (default: stdout)")

    review = commands.add_parser("review-window", help="audit Allenganj fixed-camera review windows")
    review.add_argument("--capture", type=Path, required=True, help="daylight capture directory with MANIFEST.json")
    review.add_argument("--configs", type=Path, required=True, help="timing and provenance directory")
    review.add_argument("--metrics", type=Path, required=True, help="root containing each view's UVH26 cold metrics")
    review.add_argument("--output", help="JSON output (default: stdout)")

    mapping = commands.add_parser("map", help="map track/event timestamps to review segments")
    mapping.add_argument("--manifest", required=True)
    mapping.add_argument("--input", required=True, help="tracks or candidate events JSONL")
    mapping.add_argument("--repo-root", default=".")
    mapping.add_argument("--camera")
    mapping.add_argument("--window")
    mapping.add_argument("--tolerance", type=float, default=2.0)
    mapping.add_argument("--no-ffprobe", action="store_true")
    mapping.add_argument("--output", help="JSONL output (default: stdout)")

    queue = commands.add_parser("review-queue", help="create blank video/gate review tasks")
    queue.add_argument("--manifest", required=True)
    queue.add_argument("--gate-config", action="append", required=True)
    queue.add_argument("--repo-root", default=".")
    queue.add_argument("--camera")
    queue.add_argument("--window")
    queue.add_argument("--no-ffprobe", action="store_true")
    queue.add_argument("--output", help="JSONL output (default: stdout)")

    evaluate = commands.add_parser("evaluate", help="compare reviewed GT and candidate events")
    evaluate.add_argument("--ground-truth", required=True)
    evaluate.add_argument("--candidates", required=True)
    evaluate.add_argument("--coverage-audit", required=True)
    evaluate.add_argument("--tolerance", type=float, default=2.0)
    evaluate.add_argument("--relative-gate", type=float, default=0.1)
    evaluate.add_argument("--min-coverage", type=float, default=0.9)
    evaluate.add_argument("--review-complete", action="store_true")
    evaluate.add_argument("--output", help="JSON output (default: stdout)")

    extract = commands.add_parser("extract", help="extract local clip/contact-sheet evidence")
    extract.add_argument("--segment", required=True)
    extract.add_argument("--media-time", required=True, type=float)
    extract.add_argument("--output-dir", required=True)
    extract.add_argument("--before", type=float, default=5.0)
    extract.add_argument("--after", type=float, default=5.0)
    extract.add_argument("--columns", type=int, default=3)
    extract.add_argument("--clip", action="store_true")
    extract.add_argument("--contact-sheet", action="store_true")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "review-window":
        _emit_json(audit_allenganj(args.capture, args.configs, args.metrics), args.output)
        return 0
    if args.command == "coverage":
        audit = _filter_audit(audit_manifest(args.manifest), args.camera, args.window)
        _emit_json(audit, args.output)
        return 0
    if args.command == "map":
        audit = _filter_audit(audit_manifest(args.manifest), args.camera, args.window)
        rows = map_timestamps(
            _jsonl(args.input), audit, tolerance_seconds=args.tolerance,
            duration_provider=_duration_provider(args.repo_root, not args.no_ffprobe),
        )
        _emit_jsonl(rows, args.output)
        return 0
    if args.command == "review-queue":
        audit = _filter_audit(audit_manifest(args.manifest), args.camera, args.window)
        rows = make_review_queue(
            audit, [_json(path) for path in args.gate_config],
            duration_provider=_duration_provider(args.repo_root, not args.no_ffprobe),
        )
        _emit_jsonl(rows, args.output)
        return 0
    if args.command == "evaluate":
        result = evaluate_events(
            _jsonl(args.ground_truth), _jsonl(args.candidates), _json(args.coverage_audit),
            tolerance_seconds=args.tolerance, relative_gate=args.relative_gate,
            minimum_coverage=args.min_coverage, review_complete=args.review_complete,
        )
        _emit_json(result, args.output)
        return 0
    if args.command == "extract":
        output_dir = Path(args.output_dir)
        output_dir.mkdir(parents=True, exist_ok=True)
        outputs = []
        if args.clip:
            output = output_dir / f"evidence-{args.media_time:.3f}.mp4"
            outputs.append(run_extraction(build_clip_command(
                args.segment, args.media_time, output, before=args.before, after=args.after,
            ), output))
        if args.contact_sheet or not args.clip:
            output = output_dir / f"evidence-{args.media_time:.3f}.jpg"
            outputs.append(run_extraction(build_contact_sheet_command(
                args.segment, args.media_time, output, before=args.before,
                after=args.after, columns=args.columns,
            ), output))
        _emit_json({"results": outputs}, None)
        return 0
    raise AssertionError(f"unhandled command {args.command}")


if __name__ == "__main__":
    raise SystemExit(main())
