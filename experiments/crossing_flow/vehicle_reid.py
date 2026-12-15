"""Extract offline OSNet features from the frozen Allenganj gate events."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np

from .appearance import event_boxes
from .associate import VIEWS

CHECKSUM = "0515ce72f653c39780d5b87dfed7255d396dd2b1e8b6e91fbaacdfad1da189166343157273c02f3b0fede3050ef7abb7"


def events(folder):
    return [json.loads(line) for view in sorted(VIEWS)
            for line in (folder/f"{view}-kept.jsonl").read_text().splitlines()]


def extract(args):
    import cv2
    import openvino as ov

    data = events(args.source)
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    if hashlib.sha384(args.model.read_bytes()).hexdigest() != CHECKSUM:
        raise ValueError("Unexpected OSNet model")
    cache = out/"allboxes.json"
    if not cache.exists():
        found = event_boxes(args.tracks, ((e["event_id"], e) for e in data))
        cache.write_text(json.dumps(found))
    sizes = json.loads(cache.read_text())
    groups = defaultdict(list)
    for e in data:
        groups[e["segment_path"]].append(e)
    core = ov.Core()
    model = core.read_model(str(args.model))
    model.reshape([1, 3, 208, 208])
    net = core.compile_model(model, "CPU", {"INFERENCE_NUM_THREADS": 4})
    features = {}
    timings = {}
    for path, group in sorted(groups.items()):
        source = (args.capture/path).resolve()
        if not source.is_relative_to(args.capture.resolve()) or source.suffix != ".ts":
            raise ValueError("Invalid path")
        video = cv2.VideoCapture(str(source))
        t = -1
        frame = None
        for e in sorted(group, key=lambda x: x["media_time_seconds"]):
            target = e["media_time_seconds"]
            while t < target - .001 and video.grab():
                t = video.get(cv2.CAP_PROP_POS_MSEC)/1000
                frame = None
            if abs(t-target) > .25:
                continue
            if frame is None:
                ok, frame = video.retrieve()
                if not ok:
                    raise ValueError(path)
            key = e["event_id"]
            _, (l, u, r, b) = sizes[key]
            x, y = e["crossing_px"]
            crop = frame[max(0,round(y-b+u)):round(y), max(0,round(x-(r-l)/2)):round(x+(r-l)/2)]
            if min(crop.shape[:2]) < 8:
                continue
            im = cv2.resize(crop, (208, 208))
            tensor = im[:, :, ::-1].transpose(2, 0, 1)[None].astype(np.float32)
            f = net([tensor])[0].flatten()
            if not np.isfinite(f).all() or np.linalg.norm(f) == 0:
                raise ValueError(key)
            features[key] = f / np.linalg.norm(f)
            timings[key] = t-target
            cv2.imwrite(str(out/(hashlib.sha256(key.encode()).hexdigest()+".jpg")), im)
        video.release()
        print(path, len(features), flush=True)
    np.savez(out/"features.npz", keys=list(features), vectors=list(features.values()))
    (out/"offsets.json").write_text(json.dumps(timings))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "tracks", "capture", "output", "model"):
        parser.add_argument("--"+name, type=Path, required=True)
    extract(parser.parse_args())
