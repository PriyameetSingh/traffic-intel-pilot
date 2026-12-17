#!/usr/bin/env python3
"""Build a deterministic JSONL manifest for banked census JPEG frames."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2


REPO_ROOT = Path(__file__).resolve().parents[2]


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_manifest(repo_root=REPO_ROOT, frames_dir="census/frames"):
    repo_root = Path(repo_root).resolve()
    frames_path = Path(frames_dir)
    if not frames_path.is_absolute():
        frames_path = repo_root / frames_path

    records = []
    for image_path in sorted(frames_path.glob("*.jpg"), key=lambda path: path.name):
        image = cv2.imread(str(image_path))
        if image is None:
            raise ValueError(f"Unreadable image: {image_path}")
        relative_path = image_path.relative_to(repo_root).as_posix()
        height, width = image.shape[:2]
        records.append(
            {
                "frame_id": image_path.stem,
                "city": "kanpur",
                "camera_id": image_path.stem,
                "source_path": relative_path,
                "sha256": sha256_file(image_path),
                "width": width,
                "height": height,
            }
        )
    return records


def validate_manifest(manifest_path, repo_root=REPO_ROOT):
    repo_root = Path(repo_root).resolve()
    records = []
    seen_ids = set()
    with Path(manifest_path).open(encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, start=1):
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"invalid JSON at line {line_number}: {exc.msg}") from exc
            frame_id = record["frame_id"]
            if frame_id in seen_ids:
                raise ValueError(f"duplicate frame_id {frame_id!r} at line {line_number}")
            seen_ids.add(frame_id)
            image_path = repo_root / record["source_path"]
            actual_hash = sha256_file(image_path)
            if actual_hash != record["sha256"]:
                raise ValueError(
                    f"hash mismatch for frame_id {frame_id!r}: "
                    f"manifest={record['sha256']} actual={actual_hash}"
                )
            records.append(record)
    return records


def write_manifest(records, output_path):
    with Path(output_path).open("w", encoding="utf-8", newline="\n") as handle:
        for record in records:
            handle.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo-root", type=Path, default=REPO_ROOT)
    parser.add_argument("--frames-dir", default="census/frames")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--validate", type=Path, metavar="MANIFEST")
    args = parser.parse_args(argv)
    if not args.validate and not args.output:
        parser.error("--output is required unless --validate is used")
    try:
        if args.validate:
            validate_manifest(args.validate, args.repo_root)
        else:
            records = build_manifest(args.repo_root, args.frames_dir)
            write_manifest(records, args.output)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"error: {exc}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
