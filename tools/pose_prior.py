#!/usr/bin/env python3
"""Pose-prior projection initializer + overlay previews.

  python tools/auto_homography.py ...   (tagged features - mostly unusable in Kanpur)
  python tools/pose_prior.py --preview N   render previews to geo/previews/
  python tools/pose_prior.py --write       write geo/pose_prior_h.json for all
                                             oriented cameras

Model: pinhole camera at pole GPS + mount-height class, yaw = matched arm
bearing (arm_assignment.csv), pitch so principal ray lands D m ahead,
assume zero roll and a typical box-camera horizontal FOV. The restriction of
that projection to z=0 is exactly a homography H, recovered via DLT from
synthetic point correspondences (tools/homography.solve_dlt).

This is an INITIALIZATION for verification/refinement, not a final calibration:
pole GPS (+-3-10 m), yaw (arm-match delta), and assumed FOV dominate its error.
"""
import csv, json, math, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from homography import solve_dlt  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
FRAMES = os.path.join(ROOT, "frames")
OCACHE = os.path.join(GEO, "overpass_cache")
PREVIEWS = os.path.join(GEO, "previews")
OUT_H = os.path.join(GEO, "pose_prior_h.json")

HFOV_DEG = 62.0          # typical 4mm box camera
LOOK_DIST_M = 30.0       # principal-ray ground intercept
M_PER_DEG_LAT = 110540.0
HEIGHT_M = {"high_mast": 18.0, "medium_pole": 9.0, "low_pole": 6.0, "building": 13.0}

def jpeg_size(path):
    with open(path, "rb") as f:
        d = f.read()
    i = 2
    while i < len(d) - 9:
        if d[i] != 0xFF:
            i += 1
            continue
        m = d[i + 1]
        if m in (0xC0, 0xC1, 0xC2):
            h, w = int.from_bytes(d[i+5:i+7], "big"), int.from_bytes(d[i+7:i+9], "big")
            return w, h
        if m in (0xD8, 0xD9) or 0xD0 <= m <= 0xD7:
            i += 2
            continue
        i += 2 + int.from_bytes(d[i+2:i+4], "big")
    return 1920, 1080

def project(pose, pt_e_m, pt_n_m):
    """Project ground-local (east_m, north_m) -> pixel via pinhole pose."""
    yaw, pitch, h, fx, fy, cx, cy = (pose[k] for k in
                                     ("yaw", "pitch", "h", "fx", "fy", "cx", "cy"))
    f = np.array([math.sin(yaw), math.cos(yaw)])          # forward (east,north)
    r = np.array([math.cos(yaw), -math.sin(yaw)])         # camera right
    rel = np.array([pt_e_m, pt_n_m])
    d_fwd, u_lat, v_dn = rel @ f, rel @ r, -h
    d = d_fwd * math.cos(pitch) - v_dn * math.sin(pitch)  # depth along optical axis
    vv = v_dn * math.cos(pitch) + d_fwd * math.sin(pitch)  # world-up component
    if d <= 0.5:                                          # behind/too near
        return None
    return (cx + fx * u_lat / d, cy - fy * vv / d)

def pose_H(pose):
    """Recover homography ground-meters(rel pole) -> pixel by DLT fitting."""
    rng, grounds = np.random.default_rng(0), []
    for _ in range(60):
        grounds.append((rng.uniform(-80, 80), rng.uniform(-80, 80)))
    pairs = []
    for g in grounds:
        p = project(pose, *g)
        if p:
            pairs.append((g[0], g[1], p[0], p[1]))
    return solve_dlt(pairs)

def camera_pose(cam_row, mount_hint, frame_wh):
    pole_lat, pole_lng = float(cam_row["pole_lat"]), float(cam_row["pole_lng"])
    yaw = math.radians(float(cam_row["arm_bearing"]))
    h = HEIGHT_M.get(mount_hint, 9.0)
    w, hh = frame_wh
    fx = (w / 2) / math.tan(math.radians(HFOV_DEG / 2))
    return {"yaw": yaw, "pitch": math.atan2(h, LOOK_DIST_M), "h": h,
            "fx": fx, "fy": fx, "cx": w / 2, "cy": hh / 2,
            "pole_lat": pole_lat, "pole_lng": pole_lng}

def to_local_eastnorth(lat, lng, p_lat, p_lng):
    return ((lng - p_lng) * M_PER_DEG_LAT * math.cos(math.radians(p_lat)),
            (lat - p_lat) * M_PER_DEG_LAT)

def re_site(site):
    return "".join(c if c.isalnum() else "_" for c in site)[:80]

def frame_for(cam):
    import re as _re
    want = _re.sub(r"[\s_]+", "", cam).upper()
    for f in os.listdir(FRAMES):
        if _re.sub(r"[\s_]+", "", os.path.splitext(f)[0]).upper() == want:
            return os.path.join(FRAMES, f)
    return None

def load_inputs():
    arms = {r["camera"]: r for r in csv.DictReader(
        open(os.path.join(GEO, "arm_assignment.csv"), encoding="utf-8"))
        if r["match"] in ("high", "medium")}
    gres = {}
    for l in open(os.path.join(GEO, "geocode_results.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        gres[r["camera"]] = r
    hints = {}
    for fn in os.listdir(os.path.join(ROOT, "census", "profiles")):
        if fn.endswith(".json"):
            d = json.load(open(os.path.join(ROOT, "census", "profiles", fn), encoding="utf-8"))
            hints[d["_camera_name"]] = d.get("camera_view", {}).get("mount_height_hint", "")
    return arms, gres, hints

def main():
    args = sys.argv[1:]
    preview_n, write_all = 0, "--write" in args
    if "--preview" in args:
        preview_n = int(args[args.index("--preview") + 1])
    arms, gres, hints = load_inputs()
    os.makedirs(PREVIEWS, exist_ok=True)
    out, rendered = {}, 0
    for cam, row in sorted(arms.items()):
        if cam not in gres:
            continue
        fr = frame_for(cam)
        if not fr:
            continue
        w, h = jpeg_size(fr)
        row = dict(row); row.update(pole_lat=gres[cam]["pole_lat"], pole_lng=gres[cam]["pole_lng"])
        pose = camera_pose(row, hints.get(cam, ""), (w, h))
        H = pose_H(pose)
        out[cam] = {"site": row["site"], "arm_bearing": float(row["arm_bearing"]),
                    "match": row["match"], "mount_hint": hints.get(cam, ""),
                    "frame": os.path.basename(fr), "frame_wh": [w, h],
                    "H_ground_to_px": [round(float(v), 6) for v in H.flatten()],
                    "prior_only": True}
        if rendered < preview_n:
            render_preview(cam, row, pose, fr, w, h)
            rendered += 1
    if write_all or not preview_n:
        json.dump(out, open(OUT_H, "w", encoding="utf-8"), indent=1)
        print(f"[pose] {len(out)} oriented cameras -> {OUT_H}")
    if preview_n:
        print(f"[pose] rendered {rendered} previews -> {PREVIEWS}")

KIND_STYLE = {"lane_marking_corner": ("LM", (255, 255, 0, 255)),
              "kerb": ("KB", (255, 165, 0, 255)),
              "road_edge": ("RE", (255, 0, 255, 255)),
              "crosswalk_corner": ("XW", (255, 255, 255, 255)),
              "manhole": ("MH", (148, 0, 211, 255)),
              "pole_base": ("PB", (255, 60, 60, 255)),
              "building_corner": ("BC", (160, 160, 160, 255))}

def render_preview(cam, row, pose, frame_path, w, h, gcp_pts=None, jpx=None):
    from PIL import Image, ImageDraw
    img = Image.open(frame_path).convert("RGB")
    dr = ImageDraw.Draw(img, "RGBA")
    site_fn = os.path.join(OCACHE, re_site(row["site"]) + ".json")
    if os.path.exists(site_fn):
        ways = json.load(open(site_fn, encoding="utf-8")).get("elements", [])
        for we in ways:
            if we.get("type") != "way" or "geometry" not in we:
                continue
            match = str(we["id"]) == str(row["arm_way_id"])
            col = (0, 255, 0, 230) if match else (0, 255, 255, 110)
            width = 6 if match else 2
            pts = []
            for g in we["geometry"]:
                e, n = to_local_eastnorth(g["lat"], g["lon"],
                                          pose["pole_lat"], pose["pole_lng"])
                p = project(pose, e, n)
                if p and 0 <= p[0] < w and 0 <= p[1] < h:
                    pts.append(p)
                else:
                    if len(pts) > 1:
                        dr.line(pts, fill=col, width=width)
                    pts = []
            if len(pts) > 1:
                dr.line(pts, fill=col, width=width)
    for R in (10, 20, 40, 60):
        e, n = R * math.sin(pose["yaw"]), R * math.cos(pose["yaw"])
        p = project(pose, e, n)
        if p and 0 <= p[0] < w and 0 <= p[1] < h:
            dr.ellipse([p[0]-6, p[1]-6, p[0]+6, p[1]+6], outline=(255, 0, 0, 255), width=3)
            dr.text((p[0]+9, p[1]-8), f"{R}m", fill=(255, 255, 0, 255))
    # VLM ground-control pins (kind color, confidence: thick=high, thin=medium)
    for g in gcp_pts or []:
        tag, col = KIND_STYLE.get(g.get("kind", ""), ("??", (200, 200, 200, 255)))
        x, y = g["x"], g["y"]
        wd = 3 if g.get("confidence") == "high" else 1
        dr.ellipse([x-8, y-8, x+8, y+8], outline=col, width=wd)
        dr.text((x+10, y-9), tag, fill=col)
    # OSM junction node projected to pixels
    if jpx:
        dr.rectangle([jpx[0]-9, jpx[1]-9, jpx[0]+9, jpx[1]+9],
                     outline=(255, 0, 0, 255), width=3)
        dr.text((jpx[0]+12, jpx[1]-6), "JCT", fill=(255, 80, 80, 255))
    dr.text((12, 8), f"{cam}  arm {float(row['arm_bearing']):.0f}deg [{row['match']}] "
                     f"h={pose['h']:.0f}m  green=matched arm, cyan=OSM ways",
            fill=(255, 255, 0, 255))
    img.save(os.path.join(PREVIEWS, re_site(cam) + ".png"))

if __name__ == "__main__":
    main()
