"""Generate unverified cross-arm review leads from the frozen Allenganj survey."""
import argparse
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
import json
from pathlib import Path

from experiments.crossing_flow.allenganj_review import START, END, VIEWS, digest, millis
from experiments.crossing_flow.cli import _write_jsonl

# Exploratory gate-to-gate travel interval, with a relative clock stress margin.
MIN_MS, MAX_MS, SLACK = 2000, 15000, 1000
SHIFTS = (-120, -60, 0, 60, 120)


def candidate_graph(events, shift=0):
    entries = [e for e in events if e["movement"] == "entry"]
    exits = [e for e in events if e["movement"] == "exit"]
    exits.sort(key=lambda e: millis(e["ts"]))
    times = [millis(e["ts"]) + shift * 1000 for e in exits]
    options = defaultdict(list)
    demand = Counter()
    for e in entries:
        t = millis(e["ts"])
        left = bisect_left(times, t + MIN_MS - SLACK)
        right = bisect_right(times, t + MAX_MS + SLACK)
        for k in range(left, right):
            x = exits[k]
            if (e["rollup"] == "unknown" or e["rollup"] != x["rollup"]
                    or e["cam"] == x["cam"] or e["arm_id"] == x["arm_id"]):
                continue
            options[e["event_id"]].append((x, times[k] - t))
            demand[x["event_id"]] += 1
    return entries, options, demand


def screen(events, shift=0):
    entries, options, demand = candidate_graph(events, shift)
    for e in entries:
        choices = options[e["event_id"]]
        t = millis(e["ts"])
        result = dict(entry=e["event_id"], candidates=len(choices), status="unresolved")
        if e["rollup"] == "unknown":
            reason = "unknown_class"
        elif e["direction_check"] != "sustained":
            reason = "weak_entry"
        elif t + MAX_MS + SLACK >= END + shift * 1000 or t + MIN_MS - SLACK < START + shift * 1000:
            reason = "window_edge"
        elif len(choices) != 1:
            reason = "ambiguous" if choices else "no_candidate"
        else:
            x, dt = choices[0]
            if demand[x["event_id"]] != 1:
                reason = "competing_entries"
            elif not MIN_MS + SLACK <= dt <= MAX_MS - SLACK:
                reason = "clock_sensitive"
            elif t + dt - MAX_MS - SLACK < START:
                reason = "window_edge"
            elif x["direction_check"] != "sustained":
                reason = "weak_exit"
            elif e["turn_status"] != "entry_without_exit" or x["turn_status"] != "exit_without_entry":
                reason = "same_view_conflict"
            else:
                reason = "review_lead"
                result.update(exit=x["event_id"], elapsed_ms=dt)
        yield dict(result, reason=reason)


def run(source, output):
    events, hashes = {}, {}
    for view in VIEWS:
        path = source / f"{view}-kept.jsonl"
        hashes[path.name] = digest(path)
        with path.open(encoding="utf-8") as handle:
            for e in map(json.loads, handle):
                if (e["event_id"] in events or e["cam"] != "ALLENGANJ_" + view
                        or e["movement"] not in ("entry", "exit") or e["suppressed_by"]
                        or not START <= millis(e["ts"]) < END):
                    raise ValueError("Unexpected event in retained survey")
                events[e["event_id"]] = e
    rows = list(screen(events.values()))
    leads = []
    for r in rows:
        if r["reason"] == "review_lead":
            pair = {}
            for side in ("entry", "exit"):
                e = events[r[side]]
                pair[side] = {k: e[k] for k in ("event_id", "cam", "arm_id", "ts", "class",
                                               "rollup", "segment_path", "media_time_seconds", "crossing_px")}
            leads.append(dict(**pair, elapsed_ms=r["elapsed_ms"], status="unverified"))
    controls = {}
    margin = max(SHIFTS) * 1000 + MAX_MS + SLACK
    for shift in SHIFTS:
        subset = [r for r in screen(events.values(), shift)
                  if START + margin <= millis(events[r["entry"]]["ts"]) < END - margin]
        controls[shift] = sum(r["reason"] == "review_lead" for r in subset)
    report = dict(status="review_only", verified=0, entries=len(rows), exits=len(events)-len(rows),
                  reasons=Counter(r["reason"] for r in rows), common_entries=len(subset),
                  leads_by_exit_shift_seconds=controls, input_sha256=hashes,
                  travel_ms=[MIN_MS, MAX_MS], relative_clock_margin_ms=SLACK)
    output.mkdir(parents=True)
    _write_jsonl(output / "entry-audit.jsonl", rows)
    _write_jsonl(output / "leads.jsonl", leads)
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    run(args.source, args.output)
