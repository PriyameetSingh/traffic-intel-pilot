"""Replay P1 evidence and produce a separate, reversible count experiment."""
import argparse
from collections import Counter, defaultdict
from itertools import groupby
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from experiments.crossing_flow.allenganj_counts import (
    calendar, continuity_spans, review_flags, scope_tracks, selected_frames,
)
from experiments.crossing_flow.allenganj_review import (
    CONFIGS, VIEWS, digest, millis, read_gates, review_intervals,
)
from experiments.crossing_flow.cli import _write_csv, _write_jsonl
from experiments.crossing_flow.engine import _signed_distance, analyze_tracks
from experiments.crossing_flow.gate_audit import inspect_pairs


def suppress(events, pairs):
    """Only a direct strong match with a retained track can suppress an event."""
    neighbors = defaultdict(set)
    for pair in pairs:
        if pair["strong_overlap"]:
            a, b = pair["first_event"], pair["second_event"]
            neighbors[a].add(b)
            neighbors[b].add(a)

    def rank(event):
        vote = event["class_vote"]
        return (event["class"] == "unknown", -vote["eligible_frames"],
                -vote["winner_weight"], event["event_id"])

    retained, removed = {}, {}
    for event in sorted(events, key=rank):
        key = event["event_id"]
        matches = neighbors[key].intersection(retained)
        if matches:
            removed[key] = min(matches, key=retained.get)
        else:
            retained[key] = len(retained)
    return removed


def direction_check(event, observations, gate):
    sign = gate["inward_sign"] * (1 if event["movement"] == "entry" else -1)
    before, after = [], []
    for row in observations:
        delta = millis(row["ts"]) - millis(event["ts"])
        distance = sign * _signed_distance(row["px"], gate)
        if -750 <= delta < 0:
            before.append(distance)
        elif 0 <= delta <= 750:
            after.append(distance)
    margin = gate["hysteresis_px"]
    if min(len(before), len(after)) < 3:
        return "insufficient_samples"
    if median(before) < -margin and median(after) > margin:
        return "sustained"
    return "weak_direction"


def replay(report, root, view, baseline, source_dir, output):
    cfg = read_gates(view)
    queue = review_intervals(report, view)
    spans = continuity_spans(queue)
    relative = f"{view}__ch101/uvh26/cold"
    hashes = {"gate": digest(CONFIGS / f"{view}.json")}
    frames = selected_frames(root / relative, view, spans, hashes,
                             report["input_sha256"][relative + "/frame_metrics.jsonl"])
    events, pairs, counts = [], [], Counter()
    for index, group in groupby(frames, key=lambda f: f[0]):
        start, _, name = spans[index]
        rows, offsets = scope_tracks(group, f"{Path(name).stem}:{start}",
                                     cfg["max_observation_gap_seconds"] * 1000, counts)
        batch = analyze_tracks(rows, cfg)["events"]
        tracks = defaultdict(list)
        for row in rows:
            tracks[row["tid"]].append(row)
        for e in batch:
            e.update(segment_path=name, media_time_seconds=offsets[millis(e["ts"])],
                     review_state="pending", evidence_status="proposal_only",
                     direction_check=direction_check(e, tracks[e["tid"]], cfg["gates"][0]),
                     rollup=cfg["class_rollups"].get(e["class"], "unknown"))
        pairs.extend(inspect_pairs(batch, rows))
        events.extend(batch)
    if hashes != baseline["input_sha256"] or sum(counts.values()) != baseline["processed_frames"]:
        raise ValueError(f"Input mismatch for {view}")
    with (source_dir / f"{view}-events.jsonl").open(encoding="utf-8") as handle:
        original = list(map(json.loads, handle))
    fields = ("event_id", "ts", "class", "movement", "crossing_px")
    if [[e[k] for k in fields] for e in events] != [[e[k] for k in fields] for e in original]:
        raise ValueError(f"Baseline crossings changed for {view}")
    removed = suppress(events, pairs)
    by_id = {e["event_id"]: e for e in events}
    for pair in review_flags(events):
        if pair["reason"] == "opposite_directions_one_track":
            pair["checks"] = [by_id[pair[k]]["direction_check"] for k in ("first_event", "second_event")]
            pairs.append(pair)
    for e in events:
        e["suppressed_by"] = removed.get(e["event_id"])
    kept = [e for e in events if not e["suppressed_by"]]
    _write_jsonl(output / f"{view}-kept.jsonl", kept)
    _write_jsonl(output / f"{view}-suppressed.jsonl", [e for e in events if e["suppressed_by"]])
    stats = dict(original=Counter(e["movement"] for e in events),
                 retained=Counter(e["movement"] for e in kept),
                 direction_checks=Counter(e["direction_check"] for e in kept))
    return stats, pairs, list(calendar(queue, cfg, kept, counts))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("report", "metrics", "baseline", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    source = json.loads((args.baseline / "summary.json").read_bytes())
    if source["report_sha256"] != digest(args.report) or args.output.exists():
        parser.error("Require the original P0 report and a new output directory")
    report = json.loads(args.report.read_bytes())
    stats, pairs, bins = {}, [], []
    with TemporaryDirectory(dir=args.output.parent) as tmp:
        out = Path(tmp) / "experiment"
        out.mkdir()
        for view in VIEWS:
            stats[view], flags, rows = replay(report, args.metrics, view, source["views"][view],
                                               args.baseline, out)
            pairs.extend(flags)
            bins.extend(rows)
        _write_jsonl(out / "pairs.jsonl", pairs)
        _write_csv(out / "calendar.csv", bins, list(bins[0]))
        summary = dict(status="proposal_only", views=stats, baseline_sha256=digest(args.baseline / "summary.json"))
        (out / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
        out.rename(args.output)
    print(json.dumps(stats))


if __name__ == "__main__":
    main()
