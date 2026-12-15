"""Build proposal-only replay from the local Allenganj segment 16 inputs."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
import argparse
import json

import numpy as np

from export_traffic_replay import ExportConfig, export_traffic_replay

# Image checkpoints are approximate edges of the usable road in the
# December middle frames, measured in a preview scaled to 800 px wide.
# Ground checkpoints use the centre lines and road edges in the app's
# Kanpur road polygons, in metres outward from OSM node 560769151.
JUNCTION = (3.02, -5.99)
APPROACHES = {
    "BOX1": ("Rave 3", 44135085, (73.99, 71.10), (2048, 1536),
             ((0, 590), (667, 590), (506, 195), (342, 195)),
             ((9, 3.25), (9, -4.5), (50, -5.4), (50, 1.25))),
    "BOX2": ("Chunni Ganj", 44135015, (44.61, -53.14), (1920, 1080),
             ((0, 326), (420, 446), (655, 130), (370, 116)),
             ((11, 3.2), (11, -4.2), (56, -4.2), (56, 4.2))),
    "Box4": ("Rajeev Petrol Pump", 44135015, (-26.64, 21.62), (1920, 1080),
             ((227, 437), (798, 378), (557, 98), (148, 143)),
             ((12, 4.2), (12, -1.5), (58, -0.5), (58, 3.7))),
}
VIEW = {"lat": 26.4852888, "lon": 80.3244183, "distance": 240, "heading": 345, "tilt": 55}
MODELS = ("uvh26", "coco")
TITLE = "Allenganj junction replay"


def calibration():
    result = {}
    for camera, (label, way, target, resolution, preview_points, road_points) in APPROACHES.items():
        forward = np.subtract(target, JUNCTION)
        forward /= np.linalg.norm(forward)
        left = np.array([-forward[1], forward[0]])
        ground = [np.asarray(JUNCTION) + distance * forward + offset * left for distance, offset in road_points]
        pixels = [np.asarray(point) * resolution[0] / 800 for point in preview_points]
        rows, values = [], []
        for (east, north), (x, y) in zip(ground, pixels):
            rows += [[east, north, 1, 0, 0, 0, -x * east, -x * north],
                     [0, 0, 0, east, north, 1, -y * east, -y * north]]
            values += [x, y]
        h = np.append(np.linalg.solve(rows, values), 1)
        if h[6:] @ [*np.mean(ground, axis=0), 1] < 0:
            h = -h
        result[f"ALLENGANJ_{camera}"] = {
            "approach": label,
            "osm_way_id": way,
            "frame_wh": resolution,
            "frame_reference": "2026-12-09 daylight segment 16 middle preview",
            "control_pixels": [p.tolist() for p in pixels],
            "pose": {"pole_lat": 26.485343, "pole_lng": 80.324388},
            "H_ground_to_px": h.tolist(),
            "replay_ground_footprint": [p.tolist() for p in ground],
            "world_status": "road_aligned_proposal_homography",
        }
    return result


def build(args):
    output = args.output / "allenganj"
    output.mkdir(parents=True, exist_ok=True)
    cal = output / "calibration.json"
    cal.write_text(json.dumps(calibration(), indent=2) + "\n", encoding="utf-8")

    def build_camera(camera):
        label, _, _, shape, _, _ = APPROACHES[camera]
        slug = camera.lower()
        media = args.media / f"allenganj-{slug}-seg_000016.mp4"
        bundle = args.output / slug / "allenganj"
        for model in MODELS:
            inputs = args.tracks / f"{camera}__ch101" / model / "cold"
            info = export_traffic_replay(ExportConfig(
                tracks=inputs / "tracks.jsonl", frame_metrics=inputs / "frame_metrics.jsonl",
                events=None, calibration=cal, camera_key=f"ALLENGANJ_{camera}", segment_id="seg_000016",
                run_id=f"allenganj-{slug}-{model}", label=f"{camera} · {label} · {model.upper()}",
                model=model, media=media, source_resolution=shape, calibration_resolution=shape,
                title=TITLE, default_view=VIEW, output_dir=bundle,
                source_status="fixed_view_daylight_capture",
                source_note=f"{label} approach. Road-aligned proposal projection within the calibrated area. Timing uses approximate capture-host timestamps.",
                event_status="not_run_no_compatible_reviewed_gate_config", crossing_allowed=True,
            ))
            print(info, flush=True)
        return bundle

    with ThreadPoolExecutor(max_workers=3) as pool:
        bundles = list(pool.map(build_camera, APPROACHES))
    manifest = json.loads((bundles[0] / "manifest.json").read_text(encoding="utf-8"))
    manifest["runs"] = []
    for bundle in bundles:
        child = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
        manifest["runs"].extend(child["runs"])
        for path in [*bundle.glob("runs/*.json"), *bundle.glob("media/*.mp4")]:
            dest = output / path.parent.name / path.name
            dest.parent.mkdir(exist_ok=True)
            path.replace(dest)
    manifest["default_run_id"] = "allenganj-box1-uvh26"
    manifest["junction_replays"] = []
    for model in MODELS:
        cameras = []
        runs = [run for run in manifest["runs"] if run["model"] == model]
        for run in runs:
            doc = json.loads((output / run["url"]).read_text(encoding="utf-8"))
            cameras.append((run, datetime.fromisoformat(doc["source_start_iso"]),
                            datetime.fromisoformat(doc["source_end_iso"])))
        start = max(c[1] for c in cameras)
        end = min(c[2] for c in cameras)
        manifest["junction_replays"].append({
            "id": f"allenganj-junction-{model}", "label": f"Whole junction · {model.upper()}",
            "duration_ms": round((end - start).total_seconds() * 1000),
            "views": [{"run_id": run["id"],
                       "seek_offset_ms": round((start - anchor).total_seconds() * 1000)}
                      for run, anchor, _ in cameras],
        })
    manifest["default_junction_replay_id"] = manifest["junction_replays"][0]["id"]
    (output / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("output", "tracks", "media"):
        parser.add_argument(f"--{name}", type=Path, required=True)
    build(parser.parse_args())

