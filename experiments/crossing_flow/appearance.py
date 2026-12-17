"""Offline appearance ranking on association review sheets."""
import argparse
from collections import defaultdict
from datetime import datetime
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


def boxes(root, pairs):
    return event_boxes(root, (((i, j), pair[side]) for i, pair in enumerate(pairs)
                              for j, side in enumerate(("entry", "exit"))))


def event_boxes(root, keyed_events):
    targets = defaultdict(dict)
    count = 0
    for key, e in keyed_events:
        count += 1
        tid = int(e["event_id"].split(":")[-3])
        targets[e["cam"]].setdefault(tid, []).append((key, datetime.fromisoformat(e["ts"])))
    best = {}
    for cam, wanted in targets.items():
        view = cam.split("_")[-1]
        with (root / (view + "__ch101") / "uvh26/cold/tracks.jsonl").open("rb") as f:
            for line in f:
                row = json.loads(line)
                if row["cam"] != cam or row["tid"] not in wanted:
                    continue
                for key, t in wanted[row["tid"]]:
                    delta = abs((datetime.fromisoformat(row["ts"]) - t).total_seconds())
                    if delta < best.get(key, (0.5,))[0]:
                        best[key] = (delta, row["bbox"])
    if len(best) != count:
        raise ValueError("Missing nearby track boxes")
    return best


def crop(sheet, key, event, box):
    i, j = key
    scale = 480 / (2048 if event["cam"].endswith("BOX1") else 1920)
    x, y = (int(v * scale * 2)//2 for v in event["crossing_px"])
    x = x - max(0, min(x-90, 300))
    limit = 210 if event["cam"].endswith("BOX1") else 120
    y = y - max(0, min(y-110, limit))
    u, v = 264 + 544*j, i % 10 * 152
    w = round((box[2]-box[0])*scale)
    h = round((box[3]-box[1])*scale)
    region = (u+max(0,x-w//2), v+max(0,y-h), u+min(180,x+w//2), v+y-6)
    if w < 8 or h < 12 or not 12 <= y <= 150:
        raise ValueError("Invalid crop")
    return sheet.crop(region)


def run(folder, root):
    pairs = list(map(json.loads, (folder/"leads.jsonl").read_text().splitlines()))
    found = boxes(root, pairs)
    crops = {}
    for i, pair in enumerate(pairs):
        if i % 10 == 0:
            sheet = Image.open(folder/f"sheet-{i//10}.jpg")
        for j, side in enumerate(("entry", "exit")):
            crops[i,j] = crop(sheet, (i,j), pair[side], found[i,j][1])
    rank(folder, pairs, crops)


def descriptor(im):
    """Spatial colour distributions with soft bins for shade and hue."""
    hsv = np.asarray(im.resize((40, 60)).convert("HSV"), dtype=float)/255
    h, s, v = hsv[:, 5:-5].transpose(2, 0, 1)
    chroma = np.clip((s-.16)*4, 0, 1)*np.clip(v*4, 0, 1)
    shade = [np.maximum(0, 1-abs(4*v-k))*(1-chroma) for k in range(5)]
    hue = [np.maximum(0, 1-abs((12*h-k+6)%12-6))*chroma for k in range(12)]
    bins = np.stack(shade+hue, axis=-1)
    return np.sqrt(np.array([b.mean(axis=(0, 1)) for b in
                             (bins, bins[:20], bins[20:40], bins[40:])])), im.width/im.height


def similarity(a, b):
    colour = (a[0]*b[0]).sum(axis=1)
    shape = min(a[1], b[1])/max(a[1], b[1])
    return float(.45*colour[0] + .4*colour[1:].mean() + .15*shape)


def rank(folder, pairs, crops):
    features = {key: descriptor(im) for key, im in crops.items()}
    rows = []
    for i, pair in enumerate(pairs):
        scores = {k: similarity(features[i,0], features[k,1])
                  for k, other in enumerate(pairs)
                  if other["exit"]["cam"] == pair["exit"]["cam"]
                  and other["exit"]["rollup"] == pair["entry"]["rollup"]}
        score = scores.pop(i)
        rival = max(scores, key=scores.get) if scores else None
        rows.append(dict(case=i+1, score=round(score, 4), alternatives=len(scores),
                         rival=None if rival is None else rival+1,
                         margin=None if rival is None else round(score-scores[rival], 4),
                         status="unverified", entry=pair["entry"]["event_id"],
                         exit=pair["exit"]["event_id"]))
    rows.sort(key=lambda r: -r["score"])
    (folder/"appearance.json").write_text(json.dumps(rows, indent=2))
    board = Image.new("RGB", (900, 124*((len(rows)+2)//3)), "#132334")
    draw = ImageDraw.Draw(board)
    for n, row in enumerate(rows):
        x, y = n%3*300, n//3*124
        draw.text((x+4,y), f"#{row['case']}   {row['score']:.3f}    alternative #{row['rival'] or '-'}")
        for j, key in enumerate(((row["case"]-1,0), (row["case"]-1,1), ((row["rival"] or 0)-1,1))):
            if key in crops:
                im = crops[key]
                scale = 92/max(im.size)
                board.paste(im.resize(tuple(round(s*scale) for s in im.size)), (x+j*98,y+18))
    board.save(folder/"appearance.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--tracks", type=Path, required=True)
    args = parser.parse_args()
    run(args.folder, args.tracks)
