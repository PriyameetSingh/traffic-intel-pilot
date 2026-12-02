"""Optional local ffmpeg evidence extraction (implemented test-first)."""

import json
import math
import subprocess
from pathlib import Path


def build_clip_command(segment_path, media_time, output_path, before=5.0, after=5.0):
    start = max(0.0, float(media_time) - float(before))
    duration = float(media_time) + float(after) - start
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", str(start), "-i", str(segment_path), "-t", str(duration), "-an",
        "-vf", "setpts=PTS-STARTPTS", "-c:v", "libx264", "-movflags", "+faststart", "-n", str(output_path),
    ]


def build_contact_sheet_command(
    segment_path, media_time, output_path, before=5.0, after=5.0, columns=3,
):
    start = max(0.0, float(media_time) - float(before))
    duration = float(media_time) + float(after) - start
    rows = math.ceil(duration / columns)
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error",
        "-ss", str(start), "-i", str(segment_path), "-t", str(duration), "-an",
        "-vf", f"setpts=PTS-STARTPTS,fps=1,scale=320:-2,tile={columns}x{rows}",
        "-frames:v", "1", "-n", str(output_path),
    ]


def run_extraction(argv, output_path, runner=None):
    run = runner or subprocess.run
    result = run(argv, capture_output=True, text=True, check=False, timeout=120)
    if result.returncode != 0:
        detail = (result.stderr or "unknown ffmpeg error").strip()[-300:]
        raise RuntimeError(f"ffmpeg failed with exit code {result.returncode}: {detail}")
    output = Path(output_path)
    if not output.is_file() or output.stat().st_size == 0:
        raise RuntimeError(f"ffmpeg produced no nonempty artifact: {output}")
    probe = run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "json", str(output)],
        capture_output=True, text=True, check=False, timeout=30,
    )
    try:
        streams = json.loads(probe.stdout).get("streams", []) if probe.returncode == 0 else []
    except (TypeError, ValueError):
        streams = []
    if not any(stream.get("codec_type") == "video" for stream in streams):
        raise RuntimeError(f"ffprobe found no video stream in artifact: {output}")
    return {"output_path": str(output), "size_bytes": output.stat().st_size}
