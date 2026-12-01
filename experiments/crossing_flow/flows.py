"""Deterministic arm and turning-flow aggregation."""

from collections import Counter
from datetime import datetime, timedelta, timezone


def _output_timezone(offset):
    sign = 1 if offset[0] == "+" else -1
    hours, minutes = (int(part) for part in offset[1:].split(":"))
    return timezone(sign * timedelta(hours=hours, minutes=minutes))


def _bin(timestamp, seconds, zone):
    instant = datetime.fromisoformat(timestamp)
    start = int(instant.timestamp() // seconds) * seconds
    start_dt = datetime.fromtimestamp(start, zone)
    end_dt = datetime.fromtimestamp(start + seconds, zone)
    return start_dt.isoformat(timespec="seconds"), end_dt.isoformat(timespec="seconds")


def build_flow_rows(events, turns, config):
    zone = _output_timezone(config["bin_timezone"])
    rollups = config["class_rollups"]
    arm_groups = Counter()
    for event in events:
        bin_start, bin_end = _bin(event["ts"], 300, zone)
        vehicle_class = event["class"]
        key = {
            "bin_start": bin_start,
            "bin_end": bin_end,
            "camera_view": config["camera_view"],
            "cam": event["cam"],
            "arm_id": event["arm_id"],
            "movement": event["movement"],
            "vehicle_class": vehicle_class,
            "rollup": rollups.get(vehicle_class, "unmapped"),
            "config_version": config["config_version"],
        }
        arm_groups[tuple(key.items())] += 1

    turn_groups = Counter()
    for turn in turns:
        bin_start, bin_end = _bin(turn["exit_ts"], 900, zone)
        vehicle_class = turn["class"]
        key = {
            "bin_start": bin_start,
            "bin_end": bin_end,
            "camera_view": config["camera_view"],
            "cam": turn["cam"],
            "entry_arm": turn["entry_arm"],
            "exit_arm": turn["exit_arm"],
            "vehicle_class": vehicle_class,
            "rollup": rollups.get(vehicle_class, "unmapped"),
            "config_version": config["config_version"],
        }
        turn_groups[tuple(key.items())] += 1

    arm_rows = [dict(key, event_count=count) for key, count in sorted(arm_groups.items())]
    turn_rows = [dict(key, turn_count=count) for key, count in sorted(turn_groups.items())]
    return {"arm_flow_5min": arm_rows, "turn_flow_15min": turn_rows}
