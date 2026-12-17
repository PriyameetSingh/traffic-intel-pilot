"""Offline sensitivity and duplicate diagnostics. Never updates published counts."""

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from itertools import groupby
import json
from pathlib import Path
from statistics import median

from experiments.crossing_flow.allenganj_counts import (
    continuity_spans, review_flags, scope_tracks, selected_frames,
)
from experiments.crossing_flow.allenganj_review import read_gates, review_intervals
from experiments.junction_eval.review_window import millis
from experiments.crossing_flow.engine import analyze_tracks


def iou(a, b):
    def area(box):
        return max(0, box[2] - box[0]) * max(0, box[3] - box[1])

    overlap = area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])
    union = area(a) + area(b) - overlap
    return overlap / union if union else 0


def inspect_pairs(events, rows):
    pairs = [p for p in review_flags(events) if p["reason"] == "nearby_same_direction"]
    by_id = {e["event_id"]: e for e in events}
    wanted = {by_id[p[k]]["tid"] for p in pairs for k in ("first_event", "second_event")}
    boxes = defaultdict(dict)
    for row in rows:
        if row["tid"] in wanted:
            boxes[row["tid"]][row["ts"]] = row["bbox"]
    for pair in pairs:
        first, second = [by_id[pair[k]] for k in ("first_event", "second_event")]
        a, b = boxes[first["tid"]], boxes[second["tid"]]
        scores = [iou(a[t], b[t]) for t in a.keys() & b.keys()]
        score = median(scores) if scores else 0
        pair.update(movement=first["movement"], shared_frames=len(scores),
                    median_iou=round(score, 4) if scores else None,
                    strong_overlap=len(scores) >= 3 and score >= 0.8)
        yield pair


def audit(report, root, view):
    config = read_gates(view)
    spans = continuity_spans(review_intervals(report, view))
    relative = f"{view}__ch101/uvh26/cold"
    hashes = {}
    frames = selected_frames(root / relative, view, spans, hashes,
                             report["input_sha256"][relative + "/frame_metrics.jsonl"])
    counts = {dy: Counter() for dy in (-100, 0, 100)}
    pairs = []
    for index, group in groupby(frames, key=lambda f: f[0]):
        start, _, name = spans[index]
        rows, offsets = scope_tracks(group, f"{Path(name).stem}:{start}",
                               config["max_observation_gap_seconds"] * 1000, Counter())
        for dy, totals in counts.items():
            shifted = deepcopy(config)
            for gate in shifted["gates"]:
                gate["start"][1] += dy
                gate["end"][1] += dy
            events = analyze_tracks(rows, shifted)["events"]
            totals.update(e["movement"] for e in events)
            if dy == 0:
                for event in events:
                    event.update(segment_path=name, media_time_seconds=offsets[millis(event["ts"])])
                pairs.extend(inspect_pairs(events, rows))
    return dict(view=view, status="diagnostic_only", input_sha256=hashes,
                vertical_shift_px=counts, nearby_pairs=len(pairs),
                strong_overlap=Counter(p["movement"] for p in pairs if p["strong_overlap"]),
                pairs=pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--view", choices=("BOX1", "BOX2", "Box4"), default="BOX2")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = audit(json.loads(args.report.read_bytes()), args.metrics, args.view)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, indent=2)
    print({k: v for k, v in result.items() if k != "pairs"})


if __name__ == "__main__":
    main()
