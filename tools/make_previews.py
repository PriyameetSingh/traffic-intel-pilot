#!/usr/bin/env python3
"""Render evidence previews (previews_fit/) for all fitted cameras.

  python tools/make_previews.py [--only FRAGMENT]

Re-renders only cameras with grades auto_fit_ok/auto_fit_low_conf unless
--only narrows further. Reads overlay_fit.json + site_arms.json +
arm_assignment.csv + census/profiles/.
"""
import csv, glob, importlib, json, math, os, sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pose_prior as pp  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")

def main():
    only = sys.argv[sys.argv.index("--only") + 1].upper() if "--only" in sys.argv else ""
    pp = importlib.import_module("pose_prior")
    importlib.reload(pp)
    pp.PREVIEWS = os.path.join(GEO, "previews_fit")
    os.makedirs(pp.PREVIEWS, exist_ok=True)
    fit = json.load(open(os.path.join(GEO, "overlay_fit.json"), encoding="utf-8"))
    site_arms = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    profs = {}
    for p in glob.glob(os.path.join(ROOT, "census", "profiles", "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        profs[d["_camera_name"]] = d
    arms_rows = {r["camera"]: r for r in
                 csv.DictReader(open(os.path.join(GEO, "arm_assignment.csv"), encoding="utf-8"))}
    n = 0
    for cam, v in fit.items():
        if only and only not in cam.upper():
            continue
        if v.get("grade") == "needs_operator" or "pose" not in v:
            continue
        pose = {k: float(x) for k, x in v["pose"].items()}
        if abs(pose["yaw"]) > 2 * math.pi:
            pose["yaw"] = math.radians(pose["yaw"])
        if abs(pose["pitch"]) > 2 * math.pi:
            pose["pitch"] = math.radians(pose["pitch"])
        sa = site_arms.get(v["site"])
        jpx = None
        if sa and sa.get("junction_lat"):
            je, jn = pp.to_local_eastnorth(sa["junction_lat"], sa["junction_lng"],
                                           pose["pole_lat"], pose["pole_lng"])
            jpx = pp.project(pose, je, jn)
        gcp = profs.get(cam, {}).get("gcp_candidates", [])
        w, h = v["frame_wh"]
        row = dict(arms_rows.get(cam, {"arm_bearing": v["arm_bearing"],
                                       "match": v["match"], "arm_way_id": ""}))
        pp.render_preview(cam, row, pose, os.path.join(ROOT, "frames", v["frame"]), w, h,
                          gcp_pts=gcp, jpx=jpx)
        n += 1
    print(f"[previews] rendered {n} -> {pp.PREVIEWS}")

if __name__ == "__main__":
    main()
