"""Deterministic independent-GT event count evaluation."""

import datetime as dt
from collections import Counter, defaultdict

from .ground_truth import validate_event


def _timestamp(value):
    parsed = dt.datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError("evaluation timestamps must include a timezone")
    return parsed.timestamp()


def _truth_time(event):
    observed = event["observed_crossing"]
    if "timestamp" in observed:
        return _timestamp(observed["timestamp"])
    return (_timestamp(observed["start"]) + _timestamp(observed["end"])) / 2.0


def _crossing_key(item):
    return (item["category"], item["camera_view"], item["arm_id"], item["movement"], item["class"])


def _truth_crossings(events, exclusions):
    items = []
    for event in events:
        state = event.get("review", {}).get("state")
        if state != "reviewed":
            exclusions.append({
                "event_id": event.get("event_id"), "reason": state or "review_state_missing",
                "camera_view": event.get("camera_view"),
            })
            continue
        errors = validate_event(event)
        if errors:
            raise ValueError(f"invalid reviewed ground truth {event.get('event_id')}: {errors}")
        items.append({
            "category": "crossing", "event_id": event["event_id"],
            "camera_view": event["camera_view"], "arm_id": event["arm_id"],
            "movement": event["direction"], "class": event["class"],
            "timestamp": _truth_time(event), "source": event,
        })
    return items


def _candidate_crossings(events):
    return [{
        "category": "crossing", "event_id": event["event_id"],
        "camera_view": event["camera_view"], "arm_id": event["arm_id"],
        "movement": event.get("movement") or event["direction"], "class": event["class"],
        "timestamp": _timestamp(event["ts"]), "source": event,
    } for event in events if event.get("status", "confirmed") == "confirmed"]


def _association_reviewed(record):
    review = record.get("association_review", {})
    return review.get("state") == "reviewed" and bool(review.get("reviewer"))


def _truth_turns(events, exclusions):
    items = []
    for event in events:
        if event.get("review", {}).get("state") != "reviewed":
            continue
        if not event.get("origin_arm") or not event.get("exit_arm"):
            continue
        origin_view = event.get("origin_camera_view", event["camera_view"])
        exit_view = event.get("exit_camera_view", event["camera_view"])
        if origin_view != exit_view and not _association_reviewed(event):
            exclusions.append({
                "event_id": event["event_id"] + "|turn", "category": "turn",
                "reason": "cross_camera_incomplete", "source": "ground_truth",
            })
            continue
        items.append({
            "category": "turn", "event_id": event["event_id"] + "|turn",
            "camera_view": origin_view, "arm_id": event["origin_arm"],
            "movement": event["origin_arm"] + "->" + event["exit_arm"],
            "class": event["class"], "timestamp": _truth_time(event), "source": event,
            "camera_views": sorted({origin_view, exit_view}),
        })
    return items


def _candidate_turns(events, exclusions):
    by_id = {event.get("event_id"): event for event in events}
    items = []
    for entry in events:
        if (entry.get("movement") != "entry" or entry.get("status", "confirmed") != "confirmed"
                or not entry.get("paired_event_id")):
            continue
        exit_event = by_id.get(entry["paired_event_id"])
        if (not exit_event or exit_event.get("status", "confirmed") != "confirmed"
                or exit_event.get("turn_status") != "completed"):
            continue
        if exit_event.get("movement") != "exit" or exit_event.get("paired_event_id") != entry["event_id"]:
            continue
        entry_time = _timestamp(entry["ts"])
        exit_time = _timestamp(exit_event["ts"])
        if exit_time < entry_time:
            continue
        turn_event_id = entry.get("turn_id") or "turn:" + entry["event_id"] + ":" + exit_event["event_id"]
        if entry["camera_view"] != exit_event["camera_view"] and not (
            _association_reviewed(entry) or _association_reviewed(exit_event)
        ):
            exclusions.append({
                "event_id": turn_event_id, "category": "turn",
                "reason": "cross_camera_incomplete", "source": "candidate",
            })
            continue
        items.append({
            "category": "turn",
            "event_id": turn_event_id,
            "camera_view": entry["camera_view"], "arm_id": entry["arm_id"],
            "movement": entry["arm_id"] + "->" + exit_event["arm_id"],
            "class": entry["class"], "timestamp": entry_time, "source": entry,
            "camera_views": sorted({entry["camera_view"], exit_event["camera_view"]}),
        })
    return items


def _coverage_by_view(audit):
    coverage = defaultdict(list)
    for window in audit.get("windows", []):
        for camera in window.get("cameras", []):
            coverage[camera["camera_view"]].append(camera)
    return coverage


def _select_coverage(records, items):
    if len(records) == 1:
        return records[0], False
    selected = set()
    for index, record in enumerate(records):
        if not record.get("planned_open") or not record.get("planned_close"):
            continue
        open_time = _timestamp(record["planned_open"])
        close_time = _timestamp(record["planned_close"])
        if any(open_time <= item["timestamp"] <= close_time for item in items):
            selected.add(index)
    if len(selected) == 1:
        return records[selected.pop()], False
    combined = {"coverage_gaps": [gap for record in records for gap in record.get("gaps", [])]}
    return combined, True


def evaluate_events(
    ground_truth, candidates, coverage_audit, tolerance_seconds=2.0,
    relative_gate=0.1, minimum_coverage=0.9, review_complete=False,
):
    """Greedily match reviewed GT to candidates, then report honest evidence gates."""
    for source_name, events in (("ground_truth", ground_truth), ("candidates", candidates)):
        event_ids = [event.get("event_id") for event in events]
        if len(event_ids) != len(set(event_ids)):
            raise ValueError(f"duplicate event_id values in {source_name}")
    exclusions = []
    truths = _truth_crossings(ground_truth, exclusions) + _truth_turns(ground_truth, exclusions)
    guesses = _candidate_crossings(candidates) + _candidate_turns(candidates, exclusions)
    truth_by_key = defaultdict(list)
    guess_by_key = defaultdict(list)
    for item in truths:
        truth_by_key[_crossing_key(item)].append(item)
    for item in guesses:
        guess_by_key[_crossing_key(item)].append(item)

    matches = []
    unmatched_truths = []
    unmatched_guesses = []
    for key in sorted(set(truth_by_key) | set(guess_by_key)):
        ordered_truths = sorted(truth_by_key[key], key=lambda item: (item["timestamp"], item["event_id"]))
        ordered_guesses = sorted(guess_by_key[key], key=lambda item: (item["timestamp"], item["event_id"]))
        used = set()
        for truth in ordered_truths:
            options = [
                (abs(guess["timestamp"] - truth["timestamp"]), guess["timestamp"], guess["event_id"], guess)
                for guess in ordered_guesses
                if guess["event_id"] not in used
                and abs(guess["timestamp"] - truth["timestamp"]) <= tolerance_seconds
            ]
            if not options:
                unmatched_truths.append(truth)
                continue
            delta, _, _, guess = min(options)
            used.add(guess["event_id"])
            matches.append({
                "category": key[0], "camera_view": key[1], "arm_id": key[2],
                "movement": key[3], "class": key[4],
                "ground_truth_event_id": truth["event_id"],
                "candidate_event_id": guess["event_id"],
                "signed_time_delta_seconds": guess["timestamp"] - truth["timestamp"],
                "absolute_time_delta_seconds": delta,
            })
        unmatched_guesses.extend(g for g in ordered_guesses if g["event_id"] not in used)

    tp = Counter(_crossing_key(next(t for t in truths if t["event_id"] == match["ground_truth_event_id"])) for match in matches)
    fp = Counter(_crossing_key(item) for item in unmatched_guesses)
    fn = Counter(_crossing_key(item) for item in unmatched_truths)
    gt_counts = Counter(_crossing_key(item) for item in truths)
    candidate_counts = Counter(_crossing_key(item) for item in guesses)
    coverage = _coverage_by_view(coverage_audit)
    buckets = []
    for key in sorted(set(gt_counts) | set(candidate_counts)):
        category, camera_view, arm_id, movement, class_name = key
        signed_error = candidate_counts[key] - gt_counts[key]
        absolute_error = abs(signed_error)
        relative_error = absolute_error / gt_counts[key] if gt_counts[key] else None
        bucket_items = truth_by_key[key] + guess_by_key[key]
        related_views = {camera_view}
        if category == "turn":
            related_views = {
                view for item in bucket_items
                for view in item.get("camera_views", [camera_view])
            }
        coverage_by_view = {}
        coverage_ambiguous = False
        for related_view in sorted(related_views):
            selected, ambiguous = _select_coverage(coverage.get(related_view, []), bucket_items)
            coverage_ambiguous = coverage_ambiguous or ambiguous
            coverage_by_view[related_view] = {
                "coverage_ratio": selected.get("coverage_ratio"),
                "coverage_gaps": selected.get("gaps", []),
            }
        coverage_ratio = min(
            (details["coverage_ratio"] or 0.0 for details in coverage_by_view.values()),
            default=None,
        )
        coverage_gaps = [
            gap for details in coverage_by_view.values() for gap in details["coverage_gaps"]
        ]
        enough_coverage = not coverage_ambiguous and all(
            details["coverage_ratio"] is not None
            and details["coverage_ratio"] >= minimum_coverage
            for details in coverage_by_view.values()
        )
        enough_evidence = review_complete and enough_coverage and not exclusions
        evidence_limitations = []
        if coverage_ambiguous:
            evidence_limitations.append("ambiguous_multiwindow_coverage")
        if not enough_coverage:
            evidence_limitations.append("coverage_below_minimum")
        if exclusions:
            evidence_limitations.append("review_exclusions")
        if not review_complete:
            evidence_limitations.append("review_incomplete")
        if relative_error is None:
            gate = "not_applicable_zero_ground_truth"
        elif not enough_evidence:
            gate = "insufficient_evidence"
        else:
            gate = "pass" if relative_error <= relative_gate else "fail"
        buckets.append({
            "category": category, "camera_view": camera_view, "arm_id": arm_id,
            "movement": movement, "class": class_name,
            "tp": tp[key], "fp": fp[key], "fn": fn[key],
            "ground_truth_count": gt_counts[key], "candidate_count": candidate_counts[key],
            "signed_error": signed_error, "absolute_error": absolute_error,
            "relative_error": relative_error, "count_gate_tolerance": relative_gate,
            "count_gate": gate, "coverage_ratio": coverage_ratio,
            "coverage_gaps": coverage_gaps,
            "coverage_by_view": coverage_by_view,
            "review_complete": review_complete,
            "evidence_limitations": evidence_limitations,
        })
    return {
        "schema_version": "junction-event-evaluation-v1",
        "matching": {
            "algorithm": "chronological_ground_truth_nearest_unused_candidate_greedy_v1",
            "tolerance_seconds": tolerance_seconds,
        },
        "evidence": {
            "review_complete": review_complete, "minimum_coverage": minimum_coverage,
            "insufficient_evidence": not review_complete or bool(exclusions) or any(
                row["count_gate"] == "insufficient_evidence" for row in buckets
            ),
        },
        "buckets": buckets,
        "matches": sorted(matches, key=lambda row: (row["category"], row["ground_truth_event_id"])),
        "unmatched_ground_truth_event_ids": sorted(item["event_id"] for item in unmatched_truths),
        "unmatched_candidate_event_ids": sorted(item["event_id"] for item in unmatched_guesses),
        "exclusions": exclusions,
    }
