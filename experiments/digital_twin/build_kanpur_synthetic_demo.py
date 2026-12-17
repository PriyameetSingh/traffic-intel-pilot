"""Build the clearly labeled, ideal-camera Kanpur synthetic traffic demo.

From the repository root, reproduce the checked-in output with:
    python experiments/digital_twin/build_kanpur_synthetic_demo.py

The four original UVH runs are read-only inputs. This uses only the Python
standard library and derives repository paths from ``__file__`` so it can be
executed from any working directory.
"""

import argparse
import csv
import hashlib
import json
import math
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SITES_PATH = Path("digital-twin/public/data/simulation/kanpur_camera_sites.csv")
OUTPUT_PATH = Path("digital-twin/public/data/simulation/kanpur-ideal-demo.json")
RUN_PATHS = (
    Path("digital-twin/public/data/traffic/iitk-gate/runs/box2-uvh26.json"),
    Path("digital-twin/public/data/traffic/allenganj/runs/allenganj-box1-uvh26.json"),
    Path("digital-twin/public/data/traffic/allenganj/runs/allenganj-box2-uvh26.json"),
    Path("digital-twin/public/data/traffic/allenganj/runs/allenganj-box4-uvh26.json"),
)
CLASS_GROUPS = (
    ("motorcycle", "Motorcycle", ("Two-wheeler",)),
    ("auto", "Auto-rickshaw", ("Three-wheeler",)),
    ("car", "Car", ("Sedan", "Hatchback", "MUV", "SUV", "Van")),
    ("bicycle", "Bicycle", ("bicycle",)),
    ("truck", "Truck", ("LCV", "Truck")),
    ("bus", "Bus", ("Bus", "tempo-traveller")),
)
RAW_TO_GROUP = {raw: group for group, _, raw_labels in CLASS_GROUPS for raw in raw_labels}
CAPACITY = 2400
VOLUME_MIN = 700
VOLUME_MAX = 2300


def clean(value):
    """Strip surrounding spacing and invisible LRM marks, not label content."""
    return value.replace("\u200e", "").strip()


def fnv1a(text):
    value = 2166136261
    for byte in text.encode("utf-8"):
        value ^= byte
        value = value * 16777619 & 0xFFFFFFFF
    return value


def load_sites(path):
    sites = []
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["index", "name", "lat", "lon"]:
            raise ValueError("Registry header must be index,name,lat,lon")
        for expected_index, raw in enumerate(reader, 1):
            name = clean(raw["name"])
            lat_text, lon_text = clean(raw["lat"]), clean(raw["lon"])
            if not name:
                raise ValueError(f"Row {expected_index} has no junction name")
            try:
                index = int(clean(raw["index"]))
            except ValueError as error:
                raise ValueError(f"Row {expected_index} has an invalid index") from error
            if index != expected_index:
                raise ValueError(f"Expected ordinal {expected_index}, found {index}")
            if bool(lat_text) != bool(lon_text):
                raise ValueError(f"Row {index} must supply both coordinates or neither")
            if lat_text:
                lat, lon = float(lat_text), float(lon_text)
                if not math.isfinite(lat) or not math.isfinite(lon):
                    raise ValueError(f"Row {index} has non-finite coordinates")
                if not -90 <= lat <= 90 or not -180 <= lon <= 180:
                    raise ValueError(f"Row {index} has out-of-range coordinates")
            else:
                lat = lon = None
            site_id = f"kanpur-{index:03d}"
            sites.append({
                "id": site_id,
                "index": index,
                "name": name,
                "lat": lat,
                "lon": lon,
                "synthetic_volume_per_hour": VOLUME_MIN + fnv1a(site_id) % (VOLUME_MAX - VOLUME_MIN + 1),
                "assumed_capacity_per_hour": CAPACITY,
                "peak_offset_minutes": fnv1a(site_id + ":peak") % 91 - 45,
                "phase": (fnv1a(site_id + ":phase") & 0xFFFFFF) / 16777216,
                "observed_replay": {"ALLENGANJ": "allenganj", "IIT GATE TIRAHA": "iitk-gate"}.get(name),
            })
    if len(sites) != 131:
        raise ValueError(f"Expected 131 junctions, found {len(sites)}")
    missing = [site["name"] for site in sites if site["lat"] is None]
    if missing != ["BARADEVI", "GAUSHALA PRATHAM"]:
        raise ValueError("Only the final BARADEVI and GAUSHALA PRATHAM rows may be unmapped")
    return sites


def load_sources(root):
    sources, counts = [], Counter()
    for relative_path in RUN_PATHS:
        path = root / relative_path
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
        with path.open(encoding="utf-8") as stream:
            run = json.load(stream)
        duration_ms = run["duration_ms"]
        tracks = run["tracks"]
        if not isinstance(duration_ms, int) or duration_ms <= 0:
            raise ValueError(f"{relative_path} has an invalid duration")
        for track in tracks:
            if not track["samples"]:
                raise ValueError(f"{relative_path} contains a track without samples")
            final_class = run["classes"][track["samples"][-1][6]]
            try:
                counts[RAW_TO_GROUP[final_class]] += 1
            except KeyError as error:
                raise ValueError(f"Unknown final-sample class {final_class!r}") from error
        sources.append({
            "run_id": run["run_id"],
            "path": relative_path.as_posix(),
            "camera": run["camera"],
            "duration_ms": duration_ms,
            "tracks": len(tracks),
            "sha256": digest.hexdigest(),
        })
    total = sum(counts.values())
    if total == 0 or total != sum(source["tracks"] for source in sources):
        raise ValueError("Final classes could not be resolved for every source track")
    class_mix = []
    accumulated = 0.0
    for position, (group, label, _) in enumerate(CLASS_GROUPS):
        share = (1.0 - accumulated) if position == len(CLASS_GROUPS) - 1 else round(counts[group] / total, 12)
        accumulated += share
        class_mix.append({"id": group, "label": label, "share": share})
    # JSON readers using IEEE-754 doubles should also see an exact unit sum.
    while (summed := sum(row["share"] for row in class_mix)) != 1.0:
        class_mix[-1]["share"] = math.nextafter(class_mix[-1]["share"], 1.0 if summed > 1.0 else math.inf)
    return sources, class_mix


def build(root=ROOT):
    sites = load_sites(root / SITES_PATH)
    sources, class_mix = load_sources(root)
    return {
        "schema_version": "kanpur-synthetic-traffic-v1",
        "status": "synthetic_demo_not_observed",
        "notice": "Synthetic demonstration only: no live feed and no validated traffic counts. Do not interpret these values as observed conditions.",
        "assumptions": {
            "camera_availability": 1,
            "capacity_per_hour": CAPACITY,
            "base_volume_min": VOLUME_MIN,
            "base_volume_max": VOLUME_MAX,
            "ideal_camera_conditions": "All cameras are assumed continuously available with ideal capture conditions; no geometry or measurement accuracy is claimed.",
        },
        "sources": sources,
        "class_mix": class_mix,
        "mapped_sites": sum(site["lat"] is not None for site in sites),
        "unmapped_sites": sum(site["lat"] is None for site in sites),
        "sites": sites,
        "method": "Per-junction volumes and capacity are assumed synthetic inputs, deterministically derived where applicable. Vehicle proportions use the final sample class of every track in the four cited full-duration UVH runs. UVH raw tracks/hour is NOT a traffic count. No measured per-junction status, capacity, speed, or physical route trajectory is asserted.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.parse_args()
    payload = build()
    output = ROOT / OUTPUT_PATH
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"Wrote {output.relative_to(ROOT)}: {len(payload['sites'])} sites, {payload['mapped_sites']} mapped")


if __name__ == "__main__":
    main()
