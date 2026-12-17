"""Local review sheets. Left triplet shows entry, right triplet shows exit."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
import json
from pathlib import Path
import subprocess


def frames(task):
    from PIL import Image, ImageDraw

    capture, event = task
    source = (capture / event["segment_path"]).resolve()
    if not source.is_relative_to(capture.resolve()) or source.suffix != ".ts":
        raise ValueError("Invalid source")
    t = event["media_time_seconds"]
    start = max(t - 5, 0)
    scale = 960 / (2048 if event["cam"].endswith("BOX1") else 1920)
    x, y = [int(v * scale) for v in event["crossing_px"]]
    sheet = Image.new("RGB", (540, 150))
    for i, dt in enumerate((-.36, 0, .36)):
        cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-threads", "2",
               "-ss", str(start), "-i", str(source), "-ss", str(max(t + dt - start, 0)),
               "-vf", "scale=960:-2", "-frames:v", "1", "-f", "image2pipe", "-vcodec", "png", "-"]
        raw = subprocess.check_output(cmd)
        if not raw:
            continue
        frame = Image.open(BytesIO(raw))
        left = max(0, min(x - 180, frame.width - 360))
        top = max(0, min(y - 220, frame.height - 300))
        crop = frame.crop((left, top, left + 360, top + 300)).resize((180, 150))
        if i == 1:
            a, b = (x-left)//2, (y-top)//2
            ImageDraw.Draw(crop).ellipse((a-5,b-5,a+5,b+5), outline="yellow", width=2)
        sheet.paste(crop, (180*i, 0))
    return sheet


def prepare(capture, folder):
    from PIL import Image, ImageDraw

    with (folder / "leads.jsonl").open(encoding="utf-8") as handle:
        pairs = list(map(json.loads, handle))
    with ThreadPoolExecutor(4) as pool:
        images = pool.map(frames, ((capture, p[s]) for p in pairs for s in ("entry", "exit")))
        for i, pair in enumerate(pairs):
            if i % 10 == 0:
                sheet = Image.new("RGB", (1170, 1520), "#12202e")
            y = i % 10 * 152
            for j, side in enumerate(("entry", "exit")):
                sheet.paste(next(images), (84 + 544*j, y))
            label = (f"{i+1}\n{pair['entry']['cam'][-4:]}\n{pair['entry']['class']}\n"
                     f"{pair['elapsed_ms']/1000:.2f}s\n{pair['exit']['cam'][-4:]}\n{pair['exit']['class']}")
            ImageDraw.Draw(sheet).text((3,y+12), label, fill="white")
            if i % 10 == 9 or i == len(pairs)-1:
                sheet.crop((0,0,1170,y+152)).save(folder / f"sheet-{i//10}.jpg", quality=94)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--folder", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.capture, args.folder)
