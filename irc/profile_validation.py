"""Validate raw VLM camera profiles; image plausibility remains a separate gate."""
import argparse
import collections
import json
from pathlib import Path

import jsonschema
from PIL import Image

BASE = Path(__file__).resolve().parents[1]
SCHEMA_PATH = Path(__file__).with_name("camera_profile.schema.json")
SCHEMA = json.loads(SCHEMA_PATH.read_text())
VALIDATOR = jsonschema.Draft202012Validator(SCHEMA)
OBSERVATION_GROUPS = ("road_view", "ped_NMT_pt", "markings", "signs_signals",
                      "kerbside_safety", "pavement_visibility")


def observations(profile):
    """Yield (path, observation) without assuming the raw input has valid types."""
    if not isinstance(profile, dict):
        return
    for section in OBSERVATION_GROUPS:
        group = profile.get(section)
        if not isinstance(group, dict):
            continue
        for item_id, observation in group.items():
            yield f"{section}.{item_id}", observation
    arm_items = profile.get("arm_items")
    if isinstance(arm_items, list):
        for index, arm in enumerate(arm_items):
            if not isinstance(arm, dict):
                continue
            for item_id, observation in arm.items():
                if item_id != "arm_label":
                    yield f"arm_items[{index}].{item_id}", observation


def semantic_warnings(profile):
    """Report presence/feature contradictions without claiming image-level truth."""
    warnings = []
    for path, observation in observations(profile):
        if not isinstance(observation, dict) or observation.get("state") != "present":
            continue
        value = observation.get("value")
        if isinstance(value, str) and value.strip().lower() in {"none", "absent", "missing"}:
            warnings.append(f"{path}: state 'present' conflicts with value '{value}'")
    return warnings


def validate_profile(profile, frame_size=None):
    """Return deterministic structural and pixel-coordinate errors, never mutate output."""
    errors = []
    for error in VALIDATOR.iter_errors(profile):
        path = ".".join(str(part) for part in error.absolute_path) or "$"
        errors.append(f"{path}: {error.message}")
    if isinstance(profile, dict):
        road = profile.get("road_view", {})
        arms_visible = road.get("A2_arms_visible", {}) if isinstance(road, dict) else {}
        arm_items = profile.get("arm_items")
        if (isinstance(arms_visible, dict)
                and arms_visible.get("state") == "present"
                and type(arms_visible.get("value")) is int
                and isinstance(arm_items, list)
                and arms_visible["value"] != len(arm_items)):
            errors.append(
                f"road_view.A2_arms_visible: reports {arms_visible['value']} arms "
                f"but arm_items contains {len(arm_items)} records")
    if frame_size is not None and isinstance(profile, dict):
        width, height = frame_size
        candidates = profile.get("gcp_candidates", [])
        if isinstance(candidates, list):
            for index, candidate in enumerate(candidates):
                if not isinstance(candidate, dict):
                    continue
                for axis, value, extent in (("x", candidate.get("x"), width),
                                            ("y", candidate.get("y"), height)):
                    if type(value) is int and value >= extent:
                        errors.append(
                            f"gcp_candidates.{index}.{axis}: {value} is outside "
                            f"the frame extent 0..{extent - 1}")
    return sorted(errors)


def frame_size(path):
    with Image.open(path) as image:
        return image.size


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", type=Path, default=BASE / "irc/profiles")
    parser.add_argument("--frames", type=Path, default=BASE / "census/frames")
    args = parser.parse_args(argv)
    counts = collections.Counter()
    for path in sorted(args.profiles.glob("*.json")):
        row = json.loads(path.read_text())
        profile = row.get("profile")
        image_path = args.frames / f"{row.get('camera', path.stem)}.jpg"
        size = frame_size(image_path) if image_path.is_file() else None
        errors = validate_profile(profile, size)
        warnings = semantic_warnings(profile)
        status = row.get("status", "missing")
        if status == "ok" and errors:
            status = "schema_invalid"
        counts[status] += 1
        counts["semantic_warnings"] += len(warnings)
        print(f"{path.name}\t{status}\terrors={len(errors)}\twarnings={len(warnings)}")
    print(dict(counts))
    return 1 if counts["schema_invalid"] or counts["missing"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
