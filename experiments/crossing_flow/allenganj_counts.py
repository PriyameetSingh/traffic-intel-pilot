"""Run the frozen Allenganj P1 directional proposal offline, without detector inference."""

import argparse
import hashlib
import json
import math
import tempfile
from bisect import bisect_right
from collections import Counter
from itertools import groupby
from pathlib import Path

from experiments.crossing_flow.allenganj_review import (
    CONFIGS, END, START, STEP, digest, prepare_review, read_gates,
)
from experiments.crossing_flow.cli import _write_csv, _write_jsonl, parse_track
from experiments.crossing_flow.engine import analyze_tracks
from experiments.junction_eval.review_window import QUARTER, VIEWS, local_time, millis

NEAR_MS = 150
NEAR_PX = 40


def review_flags(events):
    """Surface possible duplicates and reversals without mutating or merging evidence."""
    previous = {}
    recent = []
    for event in events:
        stamp = millis(event["ts"])
        recent = [other for other in recent if stamp - millis(other["ts"]) <= NEAR_MS]
        same_track = previous.get(event["track_key"])
        if same_track and same_track["movement"] != event["movement"]:
            yield flag_pair("opposite_directions_one_track", same_track, event)
        for other in recent:
            if (other["movement"] == event["movement"]
                    and other["segment_path"] == event["segment_path"]
                    and math.dist(other["crossing_px"], event["crossing_px"]) <= NEAR_PX):
                yield flag_pair("nearby_same_direction", other, event)
        recent.append(event)
        previous[event["track_key"]] = event


def flag_pair(reason, a, b):
    return dict(reason=reason, view=a["camera_view"], segment_path=a["segment_path"],
                first_event=a["event_id"], second_event=b["event_id"],
                first_media_s=a["media_time_seconds"], second_media_s=b["media_time_seconds"],
                delta_ms=millis(b["ts"]) - millis(a["ts"]),
                distance_px=round(math.dist(a["crossing_px"], b["crossing_px"]), 2),
                review_state="pending")


def continuity_spans(queue):
    """A survey bin edge does not reset tracker identity. A segment join or exclusion does."""
    spans = []
    for row in queue:
        name = row["segment_path"]
        if not name:
            continue
        left, right = millis(row["start"]), millis(row["end"])
        if spans and spans[-1][1] == left and spans[-1][2] == name:
            spans[-1] = (spans[-1][0], right, name)
        else:
            spans.append((left, right, name))
    return spans


def selected_frames(root, view, spans, hashes, expected_metrics):
    """Consume the original frame and track logs in writer order, including skipped frames."""
    metrics_path, tracks_path = root / "frame_metrics.jsonl", root / "tracks.jsonl"
    metrics_hash, tracks_hash = hashlib.sha256(), hashlib.sha256()
    starts = [s[0] for s in spans]
    line_number = 0
    last_stamp = None
    with metrics_path.open("rb") as metrics, tracks_path.open("rb") as tracks:
        for raw in metrics:
            metrics_hash.update(raw)
            frame = json.loads(raw)
            stamp = millis(frame["ts"])
            index = bisect_right(starts, stamp) - 1
            selected = index >= 0 and stamp < spans[index][1] and frame["scheduled"]
            count = frame.get("track_rows", 0)
            if type(count) is not int or count < 0 or (count and not frame["scheduled"]):
                raise ValueError(f"Bad track count for {view}")
            if selected:
                if (frame.get("error") or "track_rows" not in frame or
                        not frame["video"].endswith("/" + spans[index][2]) or
                        (last_stamp is not None and stamp <= last_stamp)):
                    raise ValueError(f"Frame mismatch for {view} at {stamp}")
                last_stamp = stamp
            rows = []
            seen = set()
            for _ in range(count):
                line_number += 1
                line = tracks.readline()
                if not line:
                    raise ValueError(f"Truncated {view} track log at row {line_number}")
                tracks_hash.update(line)
                if selected:
                    row = parse_track(line, line_number)
                    tid = str(row["tid"])
                    if (row["ts"] != frame["ts"] or row["cam"] != f"ALLENGANJ_{view}"
                            or not tid or tid in seen):
                        raise ValueError(f"Misaligned or duplicate {view} track at row {line_number}")
                    seen.add(tid)
                    rows.append(row)
            if selected:
                yield index, stamp, frame["source_seconds"], rows
        if tracks.read(1):
            raise ValueError(f"Unexpected extra {view} track rows")
    if metrics_hash.hexdigest() != expected_metrics:
        raise ValueError(f"Frame metrics differ from P0 for {view}")
    hashes["tracks"] = tracks_hash.hexdigest()
    hashes["frame_metrics"] = expected_metrics


def scope_tracks(frames, span_id, max_gap_ms, frame_counts):
    last = {}
    offsets = {}
    observations = []
    for _, stamp, seconds, rows in frames:
        frame_counts[(stamp - START) // STEP] += 1
        offsets[stamp] = seconds
        for row in rows:
            tid = str(row["tid"])
            previous, first = last.get(tid, (stamp, stamp))
            if stamp - previous > max_gap_ms:
                first = stamp
            last[tid] = stamp, first
            row["tid"] = f"uvh26:cold:{span_id}:{first}:{tid}"
            observations.append(row)
    return observations, offsets


def analyze_view(root, report, view, queue, output):
    config = read_gates(view)
    relative = f"{view}__ch101/uvh26/cold"
    spans = continuity_spans(queue)
    hashes = {"gate": digest(CONFIGS / f"{view}.json")}
    frames = selected_frames(root / relative, view, spans, hashes,
                             report["input_sha256"][f"{relative}/frame_metrics.jsonl"])
    events, exclusions, frame_counts = [], Counter(), Counter()
    with (output / f"{view}-diagnostics.jsonl").open("w", encoding="utf-8", newline="\n") as log:
        for index, group in groupby(frames, key=lambda item: item[0]):
            start, _, name = spans[index]
            span_id = f"{Path(name).stem}:{start}"
            rows, offsets = scope_tracks(group, span_id, config["max_observation_gap_seconds"] * 1000,
                                         frame_counts)
            result = analyze_tracks(rows, config)
            for track in result["incomplete_tracks"]:
                # Single-line entry/exit events normally have no associated turn.
                if not track["event_ids"]:
                    exclusions[track["reason"]] += 1
                track["class_vote"].pop("observations")
                track["segment_path"] = name
                log.write(json.dumps(track, sort_keys=True) + "\n")
            for event in result["events"]:
                event.update(review_state="pending", evidence_status="proposal_only",
                             segment_path=name, media_time_seconds=offsets[millis(event["ts"])],
                             raw_tid=event["tid"].split(":", 5)[-1],
                             rollup=config["class_rollups"].get(event["class"], "unknown"))
                events.append(event)
    for quarter in report["bins"]:
        index = (millis(quarter["start"]) - START) // STEP
        if index in (0, 3):
            if sum(frame_counts[i] for i in range(index, index + 3)) != quarter["views"][view]["processed"]:
                raise ValueError(f"Processed frame count differs from P0 for {view}")
    if len({e["event_id"] for e in events}) != len(events):
        raise ValueError(f"Duplicate event identity for {view}")
    _write_jsonl(output / f"{view}-events.jsonl", events)
    return events, frame_counts, dict(input_sha256=hashes, processed_frames=sum(frame_counts.values()),
                                      tracks_without_crossings=dict(exclusions))


def calendar(queue, config, events, frames):
    by_bin = {}
    for event in events:
        key = ((millis(event["ts"]) - START) // STEP, event["movement"])
        by_bin.setdefault(key, Counter())[event["class"]] += 1
    for gate in config["gates"]:
        for length in (1, 3):
            for index in range(0, (END - START) // STEP, length):
                left = START + index * STEP
                right = left + length * STEP
                usable = sum(millis(r["end"]) - millis(r["start"]) for r in queue
                             if r["segment_path"] and left <= millis(r["start"]) < right)
                counts = Counter()
                valid = True
                for i in range(index, index + length):
                    counts.update(by_bin.get((i, gate["movement"]), {}))
                    valid &= frames[i] > 0
                yield dict(bin_start=local_time(left), bin_end=local_time(right),
                           minutes=5 * length, camera_view=config["camera_view"], arm=gate["arm_id"],
                           movement=gate["movement"], gate_id=gate["gate_id"],
                           config_version=config["config_version"], usable_ms=usable,
                           excluded_ms=right - left - usable,
                           processed_frames=sum(frames[i] for i in range(index, index + length)),
                           coverage=("unavailable" if not valid else
                                     "complete" if usable == right - left else "partial"),
                           proposal_count=sum(counts.values()) if valid else None,
                           raw_classes=json.dumps(counts, sort_keys=True) if valid else None,
                           review_state="pending", measured_count=None)


def build(args, output):
    report = json.loads(args.report.read_bytes())
    queues = prepare_review(report, args.capture, output / "blind-review", args.previews)
    if args.review_only:
        return
    proposals = output / "proposals"
    proposals.mkdir()
    summary = dict(status="proposal_only", start=local_time(START), end=local_time(END),
                   clock="approximate_host_time", measured_arrivals=None, accuracy=None,
                   report_sha256=digest(args.report), views={})
    bins, flags = [], []
    for view in VIEWS:
        events, frames, stats = analyze_view(args.metrics, report, view, queues[view], proposals)
        stats["directions"] = {m: sum(e["movement"] == m for e in events) for m in ("entry", "exit")}
        stats["unknown_rollup"] = sum(e["rollup"] == "unknown" for e in events)
        pairs = list(review_flags(events))
        stats["review_pairs"] = dict(Counter(p["reason"] for p in pairs))
        flags.extend(pairs)
        summary["views"][view] = stats
        bins.extend(calendar(queues[view], read_gates(view), events, frames))
    summary["proposed_entries"] = sum(v["directions"]["entry"] for v in summary["views"].values())
    summary["proposed_exits"] = sum(v["directions"]["exit"] for v in summary["views"].values())
    summary["nearby_thresholds"] = dict(max_ms=NEAR_MS, max_px=NEAR_PX)
    _write_jsonl(proposals / "review-pairs.jsonl", flags)
    for minutes in (5, 15):
        rows = [r for r in bins if r["minutes"] == minutes]
        _write_csv(proposals / f"directions-{minutes}min.csv", rows, list(rows[0]))
    (proposals / "summary.json").write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n",
                                             encoding="utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--capture", type=Path, required=True)
    parser.add_argument("--metrics", type=Path, help="Allenganj root containing metrics and track pairs")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--previews", action="store_true", help="Requires FFmpeg and Pillow")
    parser.add_argument("--review-only", action="store_true", help="Do not read prediction logs")
    args = parser.parse_args(argv)
    if not args.review_only and not args.metrics:
        parser.error("--metrics is required for counting")
    if args.output.exists():
        parser.error("Choose a new output directory to preserve existing review work")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=args.output.parent) as staging:
        folder = Path(staging) / "run"
        folder.mkdir()
        build(args, folder)
        folder.rename(args.output)


if __name__ == "__main__":
    main()
