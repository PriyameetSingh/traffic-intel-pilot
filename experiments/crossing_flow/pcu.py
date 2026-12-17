"""Offline PCU scenarios from the refined directional calendar."""
import argparse
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from itertools import groupby
import json
from pathlib import Path

from experiments.crossing_flow.allenganj_review import digest

IST = timezone(timedelta(hours=5, minutes=30))
SCOPE = ("camera_view", "arm", "movement", "gate_id", "config_version")


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError(f"Duplicate key {key}")
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def validate(policy, mapping):
    for field in ("id", "version", "publication", "edition", "page_table", "facility",
                  "control", "effective_from", "effective_until"):
        if not isinstance(policy.get(field), str) or not policy[field].strip():
            raise ValueError(f"Missing policy field {field}")
    if policy["status"] not in ("illustrative", "approved") or (
            policy["status"] == "approved" and not str(policy.get("reviewer") or "").strip()):
        raise ValueError("Invalid review status or reviewer")
    if policy["units"] != "PCU/vehicle" or not mapping["version"]:
        raise ValueError("Invalid units or mapping version")
    if not policy["movements"] or not set(policy["movements"]) <= {"entry", "exit"}:
        raise ValueError("Invalid movement scope")
    if date.fromisoformat(policy["effective_from"]) >= date.fromisoformat(policy["effective_until"]):
        raise ValueError("Invalid effective period")
    for name, value in policy["factors"].items():
        if not isinstance(value, str) or not policy["definitions"].get(name):
            raise ValueError(f"Require a decimal string and definition for {name}")
        factor = Decimal(value)
        if not factor.is_finite() or factor <= 0:
            raise ValueError(f"Invalid factor for {name}")
    if any(mapping["labels"].get(label) is not None for label in ("unknown", "Others")):
        raise ValueError("Unknown classes cannot be converted")


def stamp(value):
    t = datetime.fromisoformat(value)
    if t.utcoffset() is None:
        raise ValueError("Timestamp requires offset")
    return t.astimezone(IST)


def convert(row, policy, mapping):
    start, end = stamp(row["bin_start"]), stamp(row["bin_end"])
    minutes = int(row["minutes"])
    if (minutes not in (5, 15) or end - start != timedelta(minutes=minutes)
            or start.minute % minutes or start.second or start.microsecond):
        raise ValueError("Invalid survey interval")
    if (row["movement"] not in policy["movements"] or
            not date.fromisoformat(policy["effective_from"]) <= start.date()
            < date.fromisoformat(policy["effective_until"])):
        raise ValueError("Factor set outside scope")
    usable, lost = int(row["usable_ms"]), int(row["excluded_ms"])
    if min(usable, lost) < 0 or usable + lost != minutes * 60000:
        raise ValueError("Inconsistent coverage")
    out = {k: row[k] for k in SCOPE}
    out.update(start=start.isoformat(), end=end.isoformat(), minutes=minutes,
               usable_ms=usable, excluded_ms=lost, coverage=row["coverage"],
               vehicles=None, excluded=None, components=[], subtotal=None, interval_pcu=None,
               equivalent_hourly_rate=None, reasons=[])
    if row["coverage"] == "unavailable":
        if row["proposal_count"] or row["raw_classes"]:
            raise ValueError("Unavailable interval has counts")
        out["reasons"].append("unavailable")
        return out
    if row["coverage"] != ("partial" if lost else "complete") or not usable:
        raise ValueError("Invalid coverage state")
    counts = json.loads(row["raw_classes"], object_pairs_hook=unique)
    if (not isinstance(counts, dict) or any(type(n) is not int or n < 0 for n in counts.values())
            or sum(counts.values()) != int(row["proposal_count"])):
        raise ValueError("Class counts do not reconcile")
    total, excluded = Decimal(0), 0
    for label, count in sorted(counts.items()):
        category = mapping["labels"].get(label)
        value = policy["factors"].get(category)
        contribution = None
        if value is None:
            excluded += count
        else:
            contribution = Decimal(value) * count
            total += contribution
        out["components"].append(dict(label=label, category=category, count=count,
                                      factor=value, pcu=contribution))
    out.update(vehicles=sum(counts.values()), excluded=excluded, subtotal=total)
    if excluded:
        out["reasons"].append("unconverted_vehicles")
    if lost:
        out["reasons"].append("partial_coverage")
    if not out["reasons"]:
        out["interval_pcu"] = total
        if minutes == 15:
            out["equivalent_hourly_rate"] = total * 4
    return out


def hours(rows):
    result, peaks = [], []
    key = lambda r: tuple(r[k] for k in SCOPE)
    quarters = sorted((r for r in rows if r["minutes"] == 15), key=lambda r: (key(r), r["start"]))
    for _, group in groupby(quarters, key):
        series = list(group)
        windows = []
        for i in range(len(series) - 3):
            window = series[i:i + 4]
            if any(r["interval_pcu"] is None for r in window) or any(
                    a["end"] != b["start"] for a, b in zip(window, window[1:])):
                continue
            item = {k: window[0][k] for k in SCOPE}
            item.update(start=window[0]["start"], end=window[-1]["end"],
                        pcu=sum(r["interval_pcu"] for r in window))
            windows.append(item)
        if windows:
            result.extend(windows)
            peaks.append(max(windows, key=lambda r: r["pcu"]))
    return result, peaks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("calendar", "policy", "mapping", "output"):
        parser.add_argument("--" + arg, type=Path, required=True)
    args = parser.parse_args()
    policy, mapping = load(args.policy), load(args.mapping)
    validate(policy, mapping)
    with args.calendar.open(encoding="utf-8", newline="") as source:
        rows = [convert(r, policy, mapping) for r in csv.DictReader(source)]
    keys = {(r["camera_view"], r["arm"], r["movement"], r["minutes"], r["start"]) for r in rows}
    if not rows or len(keys) != len(rows):
        raise ValueError("Empty or duplicated calendar")
    rolling, peak = hours(rows)
    report = dict(status="proposal_only", policy=policy, mapping=mapping,
                  input_sha256={k: digest(getattr(args, k)) for k in ("calendar", "policy", "mapping")},
                  intervals=rows, rolling_hours=rolling, peak_hours=peak)
    with args.output.open("x", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2, default=str)


if __name__ == "__main__":
    main()
