"""Load and validate crossing-flow configuration."""

import json
import math
import re
from pathlib import Path


_REQUIRED = (
    "schema_version", "config_version", "camera_view", "author", "reviewer",
    "source_frame_reference", "bin_timezone", "max_observation_gap_seconds",
    "max_turn_seconds", "min_observed_span_px", "movement_roi", "class_vote", "class_rollups", "provenance", "gates",
)


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _point(value):
    return (
        isinstance(value, list) and len(value) == 2
        and all(_number(coordinate) for coordinate in value)
    )


def validate_config(config):
    if not isinstance(config, dict):
        raise ValueError("configuration must be a JSON object")
    missing = [key for key in _REQUIRED if key not in config]
    if missing:
        raise ValueError(f"missing configuration fields: {', '.join(missing)}")
    if config["schema_version"] != "1.0":
        raise ValueError("schema_version must be '1.0'")
    for key in ("config_version", "camera_view", "author", "reviewer", "source_frame_reference"):
        if not isinstance(config[key], str) or not config[key]:
            raise ValueError(f"{key} must be a non-empty string")
    if "input_cameras" in config:
        input_cameras = config["input_cameras"]
        if (not isinstance(input_cameras, list) or not input_cameras or
                any(not isinstance(camera, str) or not camera for camera in input_cameras)):
            raise ValueError("input_cameras must be a non-empty array of non-empty strings")
        if len(set(input_cameras)) != len(input_cameras):
            raise ValueError("input_cameras must contain unique camera names")
    if not re.fullmatch(r"[+-](?:0\d|1[0-4]):[0-5]\d", config["bin_timezone"]):
        raise ValueError("bin_timezone must be a numeric UTC offset")
    for key in ("max_observation_gap_seconds", "max_turn_seconds"):
        if not _number(config[key]) or config[key] <= 0:
            raise ValueError(f"{key} must be positive")
    if "allow_u_turn" in config and not isinstance(config["allow_u_turn"], bool):
        raise ValueError("allow_u_turn must be boolean")
    if not _number(config["min_observed_span_px"]) or config["min_observed_span_px"] < 0:
        raise ValueError("min_observed_span_px must be non-negative")
    roi = config["movement_roi"]
    if not isinstance(roi, list) or len(roi) < 3 or not all(_point(point) for point in roi):
        raise ValueError("movement_roi must contain at least three numeric points")
    twice_area = sum(
        roi[index][0] * roi[(index + 1) % len(roi)][1]
        - roi[(index + 1) % len(roi)][0] * roi[index][1]
        for index in range(len(roi))
    )
    if abs(twice_area) < 1e-9:
        raise ValueError("movement_roi must enclose a non-zero area")

    vote = config["class_vote"]
    if not isinstance(vote, dict):
        raise ValueError("class_vote must be an object")
    for key in ("min_confidence", "min_total_weight", "min_winner_fraction"):
        if key not in vote or not _number(vote[key]):
            raise ValueError(f"class_vote.{key} must be numeric")
    if not 0 <= vote["min_confidence"] <= 1:
        raise ValueError("class_vote.min_confidence must be in [0, 1]")
    if vote["min_total_weight"] <= 0:
        raise ValueError("class_vote.min_total_weight must be positive")
    if not 0 < vote["min_winner_fraction"] <= 1:
        raise ValueError("class_vote.min_winner_fraction must be in (0, 1]")

    rollups = config["class_rollups"]
    if not isinstance(rollups, dict) or rollups.get("unknown") != "unknown":
        raise ValueError("class_rollups must explicitly map unknown to unknown")
    if any(not isinstance(key, str) or not key or not isinstance(value, str) or not value
           for key, value in rollups.items()):
        raise ValueError("class_rollups keys and values must be non-empty strings")
    if not isinstance(config["provenance"], dict):
        raise ValueError("provenance must be an object")

    gates = config["gates"]
    if not isinstance(gates, list) or not gates:
        raise ValueError("gates must be a non-empty array")
    gate_ids = set()
    for index, gate in enumerate(gates):
        if not isinstance(gate, dict):
            raise ValueError(f"gate {index} must be an object")
        for key in ("gate_id", "arm_id", "movement", "start", "end", "inward_sign", "hysteresis_px"):
            if key not in gate:
                raise ValueError(f"gate {index} missing {key}")
        if not isinstance(gate["gate_id"], str) or not gate["gate_id"]:
            raise ValueError("gate_id must be a non-empty string")
        if gate["gate_id"] in gate_ids:
            raise ValueError("duplicate gate_id in crossing configuration")
        gate_ids.add(gate["gate_id"])
        if not isinstance(gate["arm_id"], str) or not gate["arm_id"]:
            raise ValueError("arm_id must be a non-empty string")
        if gate["movement"] not in ("entry", "exit"):
            raise ValueError("gate movement must be entry or exit")
        if not _point(gate["start"]) or not _point(gate["end"]) or gate["start"] == gate["end"]:
            raise ValueError("gate endpoints must be distinct numeric points")
        if gate["inward_sign"] not in (-1, 1) or isinstance(gate["inward_sign"], bool):
            raise ValueError("inward_sign must be -1 or 1")
        if not _number(gate["hysteresis_px"]) or gate["hysteresis_px"] < 0:
            raise ValueError("hysteresis_px must be non-negative")
    return config


def load_config(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        config = json.load(handle)
    return validate_config(config)
