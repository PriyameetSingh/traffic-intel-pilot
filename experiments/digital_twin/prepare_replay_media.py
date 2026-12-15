#!/usr/bin/env python3
"""Create validated, zero-started, frame-copy browser MP4s without changing sources."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def probe(path: Path) -> dict:
    """Read frame count, media clock, duration and dimensions without decoding content."""
    result = subprocess.run([
        "ffprobe", "-v", "error", "-count_packets", "-select_streams", "v:0",
        "-show_entries", "stream=start_time,duration,nb_frames,nb_read_packets,width,height",
        "-of", "json", str(path),
    ], check=True, capture_output=True, text=True)
    stream = json.loads(result.stdout)["streams"][0]
    frame_count = stream.get("nb_frames") or stream.get("nb_read_packets")
    if frame_count is None:
        raise RuntimeError(f"No video frame count available for {path}")
    return {
        "start": float(stream["start_time"]), "duration": float(stream["duration"]),
        "frames": int(frame_count), "width": int(stream["width"]), "height": int(stream["height"]),
    }


def valid_copy(source: dict, candidate: dict, tolerance_s: float = 0.12) -> bool:
    return (
        abs(candidate["start"]) < 0.001
        and abs(candidate["duration"] - source["duration"]) < tolerance_s
        and candidate["frames"] == source["frames"]
        and (candidate["width"], candidate["height"]) == (source["width"], source["height"])
    )


def prepare_file(source_path: Path, output_path: Path, *, tolerance_s: float = 0.12) -> dict:
    """Remux losslessly and reject timing/dimension/frame-count drift atomically."""
    source = probe(source_path)
    if output_path.exists():
        existing = probe(output_path)
        if valid_copy(source, existing, tolerance_s):
            return {"status": "unchanged", **existing}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    temporary = output_path.with_suffix(".rebuild.mp4")
    try:
        subprocess.run([
            "ffmpeg", "-hide_banner", "-loglevel", "warning", "-nostdin", "-y",
            "-copyts", "-start_at_zero", "-i", str(source_path), "-map", "0",
            "-c", "copy", "-movflags", "+faststart", str(temporary),
        ], check=True)
        candidate = probe(temporary)
        if not valid_copy(source, candidate, tolerance_s):
            raise RuntimeError(
                f"Playback copy failed frame/timing validation: {candidate}; source: {source}"
            )
        os.replace(temporary, output_path)
        return {"status": "rebuilt", **candidate}
    finally:
        temporary.unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument(
        "--validated-copyts-start-zero-alternative",
        action="store_true",
        help="validate the same frame copy with a 0.2 s container-duration tolerance",
    )
    args = parser.parse_args()
    tolerance_s = 0.2 if args.validated_copyts_start_zero_alternative else 0.12
    result = prepare_file(args.source, args.output, tolerance_s=tolerance_s)
    if args.validated_copyts_start_zero_alternative:
        result["validation_mode"] = "validated_copyts_start_zero_alternative"
    print(json.dumps({
        **result,
        "source": str(args.source),
        "output": str(args.output),
        "source_bytes": args.source.stat().st_size,
        "output_bytes": args.output.stat().st_size,
        "source_sha256": sha256(args.source),
        "output_sha256": sha256(args.output),
        "container_duration_tolerance_s": tolerance_s,
    }, indent=2))


if __name__ == "__main__":
    main()
