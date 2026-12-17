"""Prepare a private static review desk from frozen P1 evidence."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

from experiments.crossing_flow.allenganj_review import VIEWS, digest


def clip_bounds(pair):
    start = max(0, pair["first_media_s"] - 2)
    return start, pair["second_media_s"] + 2 - start


def make_clip(job):
    source, target, start, duration = job
    seek = ["-ss", str(start)]
    media = ["-i", str(source)]
    # Fast transport-stream seeking can skip the last crossing near a segment end.
    # Decode from an earlier keyframe, then trim in decoded time. Seeking straight
    # to the cut can silently discard up to a GOP at the beginning of a TS clip.
    preroll = min(start, 5)
    fast = ["-ss", str(start - preroll)] + media + ["-ss", str(preroll)]
    for inputs in (fast, media + seek):
        subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-xerror", "-y",
                        *inputs, "-t", str(duration), "-fps_mode", "vfr",
                        "-an", "-vf", "scale=960:-2", "-c:v", "libx264", "-threads", "3",
                        "-preset", "veryfast", "-crf", "21", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", str(target)], check=True)
        length = float(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "csv=p=0", str(target)]))
        if length > duration - 2:
            return
    raise ValueError(f"Second event beyond clip duration for {target}")


def prepare(run, capture, output):
    proposals = run / "proposals"
    summary = json.loads((proposals / "summary.json").read_bytes())
    configs, events = {}, {}
    for view in VIEWS:
        config = run / "blind-review" / f"{view}.json"
        if digest(config) != summary["views"][view]["input_sha256"]["gate"]:
            raise ValueError(f"Gate mismatch for {view}")
        configs[view] = json.loads(config.read_bytes())
        with (proposals / f"{view}-events.jsonl").open(encoding="utf-8") as handle:
            for row in map(json.loads, handle):
                events[row["event_id"]] = row
    with (proposals / "review-pairs.jsonl").open(encoding="utf-8") as handle:
        pairs = list(map(json.loads, handle))
    jobs = []
    for i, pair in enumerate(pairs):
        source = (capture / pair["segment_path"]).resolve()
        if not source.is_relative_to(capture.resolve()) or not source.is_file():
            raise ValueError("Invalid source clip")
        start, duration = clip_bounds(pair)
        pair.update(file=f"pair-{i:03}.mp4", start=start, points=[])
        for key in ("first_event", "second_event"):
            event = events[pair[key]]
            if event["segment_path"] != pair["segment_path"] or event["camera_view"] != pair["view"]:
                raise ValueError("Pair evidence mismatch")
            pair["points"].append({k: event[k] for k in
                                   ("crossing_px", "class", "movement", "raw_tid", "ts")})
        jobs.append((source, output / pair["file"], start, duration))
    output.mkdir(parents=True)
    payload = json.dumps(dict(configs=configs, pairs=pairs, run=summary["report_sha256"]))
    (output / "data.js").write_text("const evidence = " + payload, encoding="utf-8")
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(make_clip, jobs))
    (output / "index.html").write_bytes(Path(__file__).with_name("review_desk.html").read_bytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.run, args.capture, args.output)
