"""Directed image-space gate event engine."""

import copy
import json
from datetime import datetime


def _signed_distance(point, gate):
    ax, ay = gate["start"]
    bx, by = gate["end"]
    dx, dy = bx - ax, by - ay
    length = (dx * dx + dy * dy) ** 0.5
    return (dx * (point[1] - ay) - dy * (point[0] - ax)) / length


def _intersection(start, end, gate):
    da = _signed_distance(start["px"], gate)
    db = _signed_distance(end["px"], gate)
    denominator = da - db
    if denominator == 0:
        return None
    fraction = da / denominator
    x = start["px"][0] + fraction * (end["px"][0] - start["px"][0])
    y = start["px"][1] + fraction * (end["px"][1] - start["px"][1])
    ax, ay = gate["start"]
    bx, by = gate["end"]
    dx, dy = bx - ax, by - ay
    along = ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)
    if not 0 <= along <= 1:
        return None
    return [x, y]


def _inside_roi(point, polygon):
    if polygon is None:
        return True
    x, y = point
    inside = False
    for index, first in enumerate(polygon):
        second = polygon[(index + 1) % len(polygon)]
        ax, ay = first
        bx, by = second
        cross = (bx - ax) * (y - ay) - (by - ay) * (x - ax)
        if (abs(cross) < 1e-9 and min(ax, bx) - 1e-9 <= x <= max(ax, bx) + 1e-9 and
                min(ay, by) - 1e-9 <= y <= max(ay, by) + 1e-9):
            return True
        if (ay > y) != (by > y):
            intersection_x = ax + (y - ay) * (bx - ax) / (by - ay)
            if x < intersection_x:
                inside = not inside
    return inside


def _class_vote(track_rows, config):
    minimum_confidence = config["class_vote"]["min_confidence"]
    observations = []
    votes = {}
    for row in track_rows:
        included = row["conf"] >= minimum_confidence
        observations.append({"ts": row["ts"], "cls": row["cls"], "conf": row["conf"], "included": included})
        if included:
            vote = votes.setdefault(row["cls"], {"class": row["cls"], "frames": 0, "weight": 0.0})
            vote["frames"] += 1
            vote["weight"] += row["conf"]
    ordered_votes = [votes[key] for key in sorted(votes)]
    for vote in ordered_votes:
        vote["weight"] = round(vote["weight"], 6)
    winner = max(ordered_votes, key=lambda vote: vote["weight"]) if ordered_votes else None
    total_weight = round(sum(vote["weight"] for vote in ordered_votes), 6)
    winner_weight = winner["weight"] if winner else 0.0
    tied = bool(winner) and sum(vote["weight"] == winner_weight for vote in ordered_votes) > 1
    winner_fraction = round(winner_weight / total_weight, 6) if total_weight else 0.0
    if not winner:
        decision_reason = "no_eligible_support"
    elif total_weight < config["class_vote"]["min_total_weight"]:
        decision_reason = "insufficient_total_weight"
    elif tied:
        decision_reason = "weight_tie"
    elif winner_fraction < config["class_vote"]["min_winner_fraction"]:
        decision_reason = "insufficient_winner_fraction"
    else:
        decision_reason = "unique_weight_winner"
    selected_class = winner["class"] if winner is not None and decision_reason == "unique_weight_winner" else "unknown"
    return {
        "selected_class": selected_class,
        "decision_reason": decision_reason,
        "observed_frames": len(track_rows),
        "eligible_frames": sum(1 for observation in observations if observation["included"]),
        "total_weight": total_weight,
        "winner_weight": winner_weight,
        "winner_fraction": winner_fraction,
        "votes": ordered_votes,
        "observations": observations,
    }


def analyze_tracks(rows, config):
    grouped = {}
    for row in rows:
        key = (row["cam"], str(row["tid"]))
        grouped.setdefault(key, []).append(row)

    events = []
    turns = []
    incomplete = []
    for (cam, tid), track_rows in grouped.items():
        track_rows.sort(key=lambda row: (
            datetime.fromisoformat(row["ts"]),
            json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False),
        ))
        track_key = f"{cam}:{tid}"
        track_times = [datetime.fromisoformat(row["ts"]) for row in track_rows]
        coverage_gaps = [
            {
                "from_ts": track_rows[index - 1]["ts"],
                "to_ts": track_rows[index]["ts"],
                "gap_seconds": round((track_times[index] - track_times[index - 1]).total_seconds(), 6),
            }
            for index in range(1, len(track_rows))
            if (track_times[index] - track_times[index - 1]).total_seconds() > config["max_observation_gap_seconds"]
        ]
        xs = [row["px"][0] for row in track_rows]
        ys = [row["px"][1] for row in track_rows]
        observed_span = ((max(xs) - min(xs)) ** 2 + (max(ys) - min(ys)) ** 2) ** 0.5
        movement_roi = config.get("movement_roi")
        roi_membership = [_inside_roi(row["px"], movement_roi) for row in track_rows]
        out_of_roi_observations = roi_membership.count(False)
        class_vote = _class_vote(track_rows, config)
        event_start = len(events)
        if observed_span < config.get("min_observed_span_px", 0.0) or not any(roi_membership):
            track_gates = []
        else:
            track_gates = config["gates"]
        for gate in track_gates:
            expected_side = gate["inward_sign"] if gate["movement"] == "entry" else -gate["inward_sign"]
            stable_side = None
            anchor = None
            emitted = False
            previous_time = None
            for current in track_rows:
                current_time = datetime.fromisoformat(current["ts"])
                if (previous_time is not None and
                        (current_time - previous_time).total_seconds() > config["max_observation_gap_seconds"]):
                    stable_side = None
                    anchor = None
                previous_time = current_time
                distance = _signed_distance(current["px"], gate)
                hysteresis = gate["hysteresis_px"]
                definite_side = -1 if distance < -hysteresis else 1 if distance > hysteresis else 0
                if definite_side == 0:
                    continue
                if stable_side is None:
                    stable_side = definite_side
                    anchor = current
                    continue
                if definite_side == stable_side:
                    anchor = current
                    continue
                previous = anchor
                previous_side = stable_side
                stable_side = definite_side
                anchor = current
                if emitted or previous_side != -expected_side or definite_side != expected_side:
                    continue
                crossing_px = _intersection(previous, current, gate)
                if crossing_px is None or not _inside_roi(crossing_px, movement_roi):
                    continue
                emitted = True
                track_key = f"{cam}:{tid}"
                events.append({
                    "event_id": f"{track_key}:{gate['gate_id']}:{gate['movement']}",
                    "track_key": track_key,
                    "cam": cam,
                    "tid": current["tid"],
                    "ts": current["ts"],
                    "from_ts": previous["ts"],
                    "gate_id": gate["gate_id"],
                    "arm_id": gate["arm_id"],
                    "movement": gate["movement"],
                    "direction": "inward" if gate["movement"] == "entry" else "outward",
                    "status": "confirmed",
                    "turn_status": None,
                    "class": class_vote["selected_class"],
                    "class_vote": copy.deepcopy(class_vote),
                    "from_px": previous["px"],
                    "to_px": current["px"],
                    "crossing_px": crossing_px,
                    "source_frame_reference": config["source_frame_reference"],
                    "gate_geometry": {"start": copy.deepcopy(gate["start"]), "end": copy.deepcopy(gate["end"])},
                    "config_version": config["config_version"],
                    "camera_view": config["camera_view"],
                    "provenance": copy.deepcopy(config["provenance"]),
                })
        track_events = events[event_start:]
        entries = [event for event in track_events if event["movement"] == "entry"]
        exits = [event for event in track_events if event["movement"] == "exit"]
        if len(entries) == 1 and len(exits) == 1:
            entry, exit_record = entries[0], exits[0]
            elapsed = (datetime.fromisoformat(exit_record["ts"]) - datetime.fromisoformat(entry["ts"])).total_seconds()
            if (0 <= elapsed <= config["max_turn_seconds"] and
                    (entry["arm_id"] != exit_record["arm_id"] or config.get("allow_u_turn", False))):
                turn_id = f"turn:{entry['track_key']}:{entry['gate_id']}:{exit_record['gate_id']}"
                entry.update(turn_status="entered", turn_id=turn_id, paired_event_id=exit_record["event_id"])
                exit_record.update(turn_status="completed", turn_id=turn_id, paired_event_id=entry["event_id"])
                turns.append({
                    "turn_id": turn_id,
                    "track_key": entry["track_key"],
                    "cam": cam,
                    "tid": entry["tid"],
                    "entry_event_id": entry["event_id"],
                    "exit_event_id": exit_record["event_id"],
                    "entry_gate_id": entry["gate_id"],
                    "exit_gate_id": exit_record["gate_id"],
                    "entry_arm": entry["arm_id"],
                    "exit_arm": exit_record["arm_id"],
                    "entry_ts": entry["ts"],
                    "exit_ts": exit_record["ts"],
                    "class": class_vote["selected_class"],
                    "class_vote": copy.deepcopy(class_vote),
                    "config_version": config["config_version"],
                    "camera_view": config["camera_view"],
                    "provenance": copy.deepcopy(config["provenance"]),
                })
        if not any(event.get("turn_status") == "completed" for event in track_events):
            if observed_span < config.get("min_observed_span_px", 0.0):
                reason = "insufficient_observed_span"
            elif not any(roi_membership):
                reason = "out_of_roi"
            elif len(entries) > 1 or len(exits) > 1:
                reason = "ambiguous_multiple_gate_events"
            elif entries and not exits:
                reason = "entry_without_exit"
            elif exits and not entries:
                reason = "exit_without_entry"
            elif entries and exits:
                elapsed = (datetime.fromisoformat(exits[0]["ts"]) - datetime.fromisoformat(entries[0]["ts"])).total_seconds()
                if elapsed < 0:
                    reason = "exit_before_entry"
                elif elapsed > config["max_turn_seconds"]:
                    reason = "turn_timeout"
                else:
                    reason = "u_turn_not_permitted"
            else:
                reason = "coverage_gap" if coverage_gaps else "no_crossing"
            for event in track_events:
                event["turn_status"] = reason
                event["exclusion_reason"] = reason
            incomplete.append({
                "incomplete_id": f"incomplete:{track_key}",
                "track_key": track_key,
                "cam": cam,
                "tid": track_rows[-1]["tid"],
                "status": "incomplete",
                "reason": reason,
                "exclusion_reason": reason,
                "association": "not_stitched",
                "event_ids": [event["event_id"] for event in track_events],
                "first_ts": track_rows[0]["ts"],
                "last_ts": track_rows[-1]["ts"],
                "observation_count": len(track_rows),
                "observed_span_px": round(observed_span, 6),
                "out_of_roi_observations": out_of_roi_observations,
                "coverage_gaps": coverage_gaps,
                "class": class_vote["selected_class"],
                "class_vote": copy.deepcopy(class_vote),
                "source_frame_reference": config["source_frame_reference"],
                "config_version": config["config_version"],
                "camera_view": config["camera_view"],
                "provenance": copy.deepcopy(config["provenance"]),
            })
            if reason == "ambiguous_multiple_gate_events":
                candidates = entries if len(entries) > 1 else exits
                incomplete[-1]["ambiguity"] = {
                    "kind": "multiple_entries" if len(entries) > 1 else "multiple_exits",
                    "event_ids": [event["event_id"] for event in candidates],
                }
    events.sort(key=lambda event: (datetime.fromisoformat(event["ts"]), event["track_key"], event["gate_id"]))
    turns.sort(key=lambda turn: (datetime.fromisoformat(turn["exit_ts"]), turn["track_key"], turn["turn_id"]))
    incomplete.sort(key=lambda record: record["track_key"])
    return {"events": events, "turns": turns, "incomplete_tracks": incomplete}
