"""Build a prediction-free Allenganj review queue and optional gate previews."""

import hashlib
import io
import subprocess
from pathlib import Path

from experiments.crossing_flow.cli import _write_csv
from experiments.crossing_flow.config import load_config
from experiments.junction_eval.review_window import QUARTER, VIEWS, local_time, millis

CONFIGS = Path(__file__).with_name("allenganj")
START = millis("2026-12-09T13:00:00+05:30")
END = START + 2 * QUARTER
STEP = QUARTER // 3


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def read_gates(view):
    config = load_config(CONFIGS / f"{view}.json")
    gates = config["gates"]
    if (config["camera_view"] != f"ALLENGANJ_{view}" or
            config["input_cameras"] != [config["camera_view"]] or
            [g["movement"] for g in gates] != ["entry", "exit"] or
            any(gates[0][k] != gates[1][k] for k in ("arm_id", "start", "end", "inward_sign")) or
            gates[0]["inward_sign"] != 1 or gates[0]["start"][0] >= gates[0]["end"][0]):
        raise ValueError(f"Expected one outward-facing fixed view with two signed gates for {view}")
    return config


def review_intervals(report, view):
    """Partition the entire review clock, including gaps, joins and empty intervals."""
    window = report.get("recommended_window")
    if (report["junction"] != "ALLENGANJ" or report["model"] != "uvh26/cold" or
            not window or not window["eligible_for_review"] or
            (millis(window["start"]), millis(window["end"])) != (START, END)):
        raise ValueError("Expected the frozen Allenganj P0 review window")
    bins = [b for b in report["bins"] if START <= millis(b["start"]) < END]
    result = []
    if len(bins) != 2:
        raise ValueError("Expected two consecutive quarters")
    for i, quarter in enumerate(bins):
        start = START + i * QUARTER
        end = start + QUARTER
        if (millis(quarter["start"]), millis(quarter["end"])) != (start, end):
            raise ValueError("Unexpected quarter boundaries")
        data = quarter["views"][view]
        if data["failed"] or not data["processed"] or data["scheduled"] != data["processed"]:
            raise ValueError(f"Require complete inference over usable time for {view}")
        segments = {}
        cuts = set(range(start, end + 1, STEP))
        for seg in report["source_audit"][view]["segments"]:
            name = seg["file"]
            if name in data["segments"]:
                if (not name.startswith(f"segments/day/{view}/ch101/") or
                        ".." in name or "\\" in name or seg["issues"]):
                    raise ValueError(f"Invalid source segment {name}")
                segments[name] = (millis(seg["start"]), millis(seg["end"]))
                cuts.update(segments[name])
        exceptions = [(millis(ex["start"]), millis(ex["end"]), ex["reason"])
                      for ex in data["exceptions"]]
        for left, right, _ in exceptions:
            cuts.update((left, right))
        boundaries = sorted(t for t in cuts if start <= t <= end)
        usable = 0
        for left, right in zip(boundaries, boundaries[1:]):
            reasons = [r for a, b, r in exceptions if a <= left < b]
            sources = [name for name, (a, b) in segments.items() if a <= left < b]
            if not reasons and len(sources) != 1:
                raise ValueError(f"Unaccounted clock gap or overlap at {local_time(left)}")
            file = "" if reasons else sources[0]
            if file:
                usable += right - left
            result.append(dict(view=view, start=local_time(left), end=local_time(right),
                               segment_path=file, reason="|".join(reasons),
                               media_start_s=(left - segments[file][0]) / 1000 if file else None,
                               media_end_s=(right - segments[file][0]) / 1000 if file else None,
                               review_state="pending" if file else "excluded",
                               reviewer="", entry_count="", exit_count="", notes=""))
        if usable != data["usable_ms"]:
            raise ValueError(f"Coverage mismatch for {view}")
    return result


def draw_frame(capture, interval, stamp, config):
    from PIL import Image, ImageDraw

    offset = interval["media_start_s"] + (stamp - millis(interval["start"])) / 1000
    # Decode in file order so the frame uses the same segment-relative PTS
    # as the audit. Seeking into MPEG-TS can land after the requested frame.
    cmd = ["ffmpeg", "-loglevel", "error", "-i",
           str(capture / interval["segment_path"]), "-map", "0:v:0", "-an",
           "-vf", f"select=gte(t\\,{offset:.3f})", "-frames:v", "1",
           "-f", "image2pipe", "-vcodec", "png", "-"]
    frame = Image.open(io.BytesIO(subprocess.check_output(cmd))).convert("RGB")
    if list(frame.size) != config["frame_wh"]:
        raise ValueError("Camera resolution differs from gate coordinates")
    clock = frame.crop((0, 0, 820, 160))
    clock.thumbnail((640, 125))
    frame.thumbnail((640, 480))
    scale = frame.width / config["frame_wh"][0]

    def point(xy):
        return tuple(round(c * scale) for c in xy)

    draw = ImageDraw.Draw(frame)
    draw.polygon([point(p) for p in config["movement_roi"]], outline="#66e3ff", width=2)
    gate = config["gates"][0]
    a, b = point(gate["start"]), point(gate["end"])
    draw.line([a, b], fill="#ffdf44", width=3)
    for pos, sign, color, name in ((0.65, 1, "#62ffae", "ENTRY"), (0.35, -1, "#ff97f1", "EXIT")):
        x, y = [round(u + pos * (v - u)) for u, v in zip(a, b)]
        tip = y + 30 * sign
        draw.line([(x, y), (x, tip)], fill=color, width=3)
        draw.polygon([(x, tip), (x - 6, tip - 9 * sign), (x + 6, tip - 9 * sign)], fill=color)
        draw.text((x + 7, tip - 6), name, fill=color, stroke_width=2, stroke_fill="black")
    return frame, clock


def prepare_review(report, capture, directory, previews):
    directory.mkdir()
    queues = {}
    for view in VIEWS:
        config = read_gates(view)
        rows = queues[view] = review_intervals(report, view)
        for name in sorted({r["segment_path"] for r in rows if r["segment_path"]}):
            if digest(capture / name) != report["input_sha256"][name]:
                raise ValueError(f"Media differs from P0: {name}")
        _write_csv(directory / f"{view}.csv", rows, list(rows[0]))
        (directory / f"{view}.json").write_bytes((CONFIGS / f"{view}.json").read_bytes())
        if previews:
            from PIL import Image, ImageDraw

            sheet = Image.new("RGB", (3 * 640, 512), "#101923")
            clocks = Image.new("RGB", (3 * 640, 157), "#101923")
            for i, minutes in enumerate((1, 15, 29)):
                stamp = START + minutes * 60_000
                interval = next(r for r in rows if millis(r["start"]) <= stamp < millis(r["end"]))
                if not interval["segment_path"]:
                    raise ValueError("Preview falls in an excluded interval")
                frame, clock = draw_frame(capture, interval, stamp, config)
                x = i * 640
                sheet.paste(frame, (x, 32))
                clocks.paste(clock, (x, 32))
                label = f"{view}   {config['gates'][0]['arm_id']}   {local_time(stamp)[11:19]} IST   |   CANDIDATE"
                ImageDraw.Draw(sheet).text((x + 12, 10), label, fill="white")
                ImageDraw.Draw(clocks).text((x + 12, 10), label, fill="white")
            sheet.crop((0, 0, sheet.width, 32 + frame.height)).save(directory / f"{view}.jpg", quality=92)
            clocks.save(directory / f"{view}-clocks.png")
    return queues
