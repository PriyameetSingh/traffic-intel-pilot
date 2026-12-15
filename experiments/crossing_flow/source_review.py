"""Build local, detector-free Allenganj review sheets from original video."""

import argparse
from bisect import bisect_left
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import re
import subprocess
import tempfile

from experiments.crossing_flow.allenganj_review import (
    CONFIGS, END, START, digest, read_gates, review_intervals,
)
from experiments.junction_eval.review_window import VIEWS, local_time, millis

MINUTE = 60_000
FRAME_STEP = {"BOX1": 1, "BOX2": 3, "Box4": 3}
WIDTH = 480
RIBBON_WIDTH = 180
OFFSETS = (-45, 0, 45)
PTS_PATTERN = re.compile(rb"pts_time:\s*(-?[0-9.]+)\s")


def source_schedule(queue):
    """Map source files to eligible half-open spans and a single anchor each."""
    schedule = defaultdict(list)
    for row in queue:
        if row["segment_path"]:
            left, right = millis(row["start"]), millis(row["end"])
            anchor = left - round(row["media_start_s"] * 1000)
            if right - round(row["media_end_s"] * 1000) != anchor:
                raise ValueError(f"Inconsistent media interval: {row}")
            schedule[row["segment_path"]].append((anchor, left, right))
    for name, spans in schedule.items():
        if len({anchor for anchor, _, _ in spans}) != 1:
            raise ValueError(f"Multiple clock anchors for {name}")
    return schedule


def sample_command(path, step, height):
    # Trim by the audited windows after decoding. In particular, avoid input-side
    # MPEG-TS seeking and keep the original cadence and timestamps in showinfo.
    return [
        "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "info", "-xerror",
        "-threads", "2", "-filter_threads", "1", "-i", str(path),
        "-map", "0:v:0", "-an", "-sn",
        "-vf", f"select=not(mod(n\\,{step})),showinfo,scale={WIDTH}:{height}",
        "-fps_mode", "passthrough", "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1",
    ]


def gate_samples(config, height):
    import numpy as np

    gate = config["gates"][0]
    start, end = (np.asarray(gate[key], dtype=float) for key in ("start", "end"))
    step = end - start
    perpendicular = np.array([-step[1], step[0]]) / np.linalg.norm(step)
    along = np.linspace(start, end, RIBBON_WIDTH)
    points = along + np.array(OFFSETS)[:, None, None] * perpendicular
    points *= [WIDTH / config["frame_wh"][0], height / config["frame_wh"][1]]
    pixels = np.rint(points).astype(int)
    return pixels[:, :, 0], pixels[:, :, 1]


def read_samples(path, step, config):
    import numpy as np

    height = round(WIDTH * config["frame_wh"][1] / config["frame_wh"][0])
    x, y = gate_samples(config, height)
    frame_size = WIDTH * height * 3
    ribbons, stills = [], {}
    with tempfile.TemporaryFile() as log:
        with subprocess.Popen(sample_command(path, step, height), stdout=subprocess.PIPE,
                              stderr=log) as process:
            while raw := process.stdout.read(frame_size):
                if len(raw) != frame_size:
                    raise ValueError(f"Partial raw frame in {path.name}")
                frame = np.frombuffer(raw, dtype=np.uint8).reshape(height, WIDTH, 3)
                if len(ribbons) % 18 == 0:
                    stills[len(ribbons)] = frame.copy()
                ribbons.append(frame[y, x])
            code = process.wait()
        log.seek(0)
        diagnostics = log.read()
    if code != 0:
        raise ValueError(f"Decode failed for {path.name}: {diagnostics[-600:]!r}")
    offsets = [round(float(pts) * 1000) for pts in PTS_PATTERN.findall(diagnostics)]
    if len(offsets) != len(ribbons) or not offsets or any(
        right <= left for left, right in zip(offsets, offsets[1:])
    ):
        raise ValueError(f"Frame and PTS sequences differ for {path.name}")
    return offsets, ribbons, stills


def minute_index(offset, spans):
    anchor = spans[0][0]
    stamp = anchor + offset
    if any(left <= stamp < right for _, left, right in spans):
        return (stamp - START) // MINUTE, stamp
    return None


def eligible_millis(queue, left, right):
    return sum(max(0, min(right, millis(row["end"])) - max(left, millis(row["start"])))
               for row in queue if row["segment_path"])


def save_minute(folder, minute, samples, stills, config, queue):
    import numpy as np
    from PIL import Image, ImageDraw

    view = config["camera_view"].split("_", 1)[1]
    start = START + minute * MINUTE
    width = 1200
    # Each column shows the nearest sampled source frame within 110 ms.
    # Keep known exclusions and unsampled stretches dark.
    samples.sort(key=lambda sample: sample[0])
    stamps = [stamp for stamp, _ in samples]
    exclusions = [(millis(row["start"]), millis(row["end"])) for row in queue if row["reason"]]
    columns = np.full((3, RIBBON_WIDTH, width, 3), 25, dtype=np.uint8)
    for column in range(width):
        target = start + column * 50 + 25
        insertion = bisect_left(stamps, target)
        nearest = min(range(max(0, insertion - 1), min(len(stamps), insertion + 1)),
                      key=lambda index: abs(stamps[index] - target))
        left, right = sorted((target, stamps[nearest]))
        if right - left <= 110 and not any(a <= right and left < b for a, b in exclusions):
            columns[:, :, column] = samples[nearest][1]
    row_height = 120
    sheet = Image.new("RGB", (width, 976), "#202020")
    draw = ImageDraw.Draw(sheet)
    draw.text((12, 8), f"{view} | {local_time(start)[11:19]} IST | source video, no detector output", fill="white")
    for i, (label, colors) in enumerate(zip(("Far side", "Frozen gate", "Near side"), columns)):
        y = 37 + i * 142
        sheet.paste(Image.fromarray(colors).resize((width, row_height), Image.Resampling.NEAREST), (0, y))
        draw.text((10, y - 15), f"{label} | gate start at top", fill="white")
        for second in range(0, 60, 5):
            x = second * 20
            draw.line((x, y + row_height, x, y + row_height + 5), fill="white")
            if i == 2:
                draw.text((x + 2, y + row_height + 5), str(second), fill="white")
    for row in queue:
        if row["segment_path"]:
            continue
        left = max(start, millis(row["start"]))
        right = min(start + MINUTE, millis(row["end"]))
        if left < right:
            draw.line(((left - start) // 50, 472, (right - start) // 50, 472), fill="orange", width=4)

    gate = config["gates"][0]
    # Separate road-context frames help interpret busy or obstructed ribbons.
    for index in range(6):
        target = start + (index * 10 + 5) * 1000
        stamp, arr = min(stills, key=lambda item: abs(item[0] - target))
        frame = Image.fromarray(arr)
        frame.thumbnail((400, 224))
        line = [tuple(coord * size / source for coord, size, source in zip(gate[key], frame.size,
                                                                          config["frame_wh"]))
                for key in ("start", "end")]
        ImageDraw.Draw(frame).line(line, fill="#ffff00", width=2)
        x, y = index % 3 * 400, 495 + index // 3 * 234
        sheet.paste(frame, (x, y + 15))
        draw.text((x + 6, y), local_time(stamp)[11:23], fill="white")
    filename = f"{view}-{minute:02d}.webp"
    sheet.save(folder / filename, quality=86)
    return {"start": local_time(start), "end": local_time(start + MINUTE),
            "eligible_source_ms": eligible_millis(queue, start, start + MINUTE),
            "sample_frames": len(samples), "sheet": filename, "event_review": "pending"}


def build_view(view, report, capture, output):
    queue = review_intervals(report, view)
    config = read_gates(view)
    schedule = source_schedule(queue)
    expected = {segment["file"]: segment["expected_frames"]
                for segment in report["source_audit"][view]["segments"]}
    step = FRAME_STEP[view]
    samples, context = defaultdict(list), defaultdict(list)
    files = []
    for name, spans in schedule.items():
        path = capture / name
        checksum = digest(path)
        if checksum != report["input_sha256"][name]:
            raise ValueError(f"Media differs from P0: {name}")
        offsets, bands, stills = read_samples(path, step, config)
        if len(offsets) != (expected[name] + step - 1) // step:
            raise ValueError(f"Sample cardinality differs from the P0 decode for {name}")
        eligible = 0
        for index, (offset, colors) in enumerate(zip(offsets, bands)):
            location = minute_index(offset, spans)
            if location is None:
                continue
            minute, stamp = location
            samples[minute].append((stamp, colors))
            if index in stills:
                context[minute].append((stamp, stills[index]))
            eligible += 1
        files.append({"file": name, "sha256": checksum, "decoded_sample_frames": len(offsets),
                      "eligible_sample_frames": eligible})
        print(f"{view}: decoded {path.name}, {eligible} eligible sample frames", flush=True)
    minutes = []
    for minute in range((END - START) // MINUTE):
        if not samples[minute] or not context[minute]:
            raise ValueError(f"No eligible video in {view}, minute {minute}")
        minutes.append(save_minute(output, minute, samples[minute], context[minute], config, queue))
    return {"gate_sha256": digest(CONFIGS / f"{view}.json"), "frame_stride": step,
            "files": files, "minutes": minutes, "excluded_intervals": [r for r in queue if r["reason"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Choose a new local output directory")
    report = json.loads(args.report.read_bytes())
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
        output = Path(temp) / "sheets"
        output.mkdir()
        with ThreadPoolExecutor(max_workers=len(VIEWS)) as pool:
            jobs = {view: pool.submit(build_view, view, report, args.capture, output) for view in VIEWS}
            results = {view: job.result() for view, job in jobs.items()}
        summary = {"status": "source_review_aids", "report_sha256": digest(args.report), "views": results}
        (output / "index.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
        output.rename(args.output)


if __name__ == "__main__":
    main()
