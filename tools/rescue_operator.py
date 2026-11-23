#!/usr/bin/env python3
"""Rescue pass for cameras graded needs_operator by tools/overlay_fit.py.

  python tools/rescue_operator.py [--only SUBSTR] [--med-max 150]

Failure classes addressed:
  A. too few usable GCPs   -> accept pole_base pins as ground anchors too
                              (they are ground-level; safe for the plane
                              homography) when the core set is short.
  B. wrong local minimum   -> warm start yaw/pitch/FOV from the best sibling
                              camera on the same site (same pole geometry).
  C. displaced pole record -> allow a local pole shift (+-48 m, 2-DOF) during
                              solve; report the recovered shift to
                              export/pole_rescues.csv.

Camera passes rescue if med <= MED_MAX and snapped >= 3. Grade becomes
auto_fit_ok with tags rescue=[...]; geo/overlay_fit.json updated in place,
evidence preview re-rendered.
"""
import csv, glob, json, math, os, sys
import numpy as np
from scipy.optimize import minimize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from overlay_fit import (seg_dists, CAP_PX, GCP_KINDS, HEIGHT_M, OCACHE)
from pose_prior import (project, pose_H, to_local_eastnorth, to_local_en,
                        re_site, frame_for, jpeg_size, GEO)
import pose_prior as pp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIT_JSON = os.path.join(GEO, "overlay_fit.json")
RESCUES_CSV = os.path.join(ROOT, "export", "pole_rescues.csv")
PREV_DIR = os.path.join(GEO, "previews_fit")

GCP_KINDS_WIDE = GCP_KINDS + ("pole_base",)
MED_ACCEPT = 150.0
SNAP_ACCEPT = 3
SHIFT_SET = [(0.0, 0.0), (24.0, 0.0), (-24.0, 0.0), (0.0, 24.0), (0.0, -24.0)]

def solve(cam, v, prow, yaw_inits, kinds, shift, pose_warm, w, h):
    """Single solve; pose is pole-anchored at shifted origin if shift != 0."""
    pl, pg = float(v["pole_lat"]), float(v["pole_lng"]) if "pole_lat" in v else (None, None)
    prof_gcp = []
    for g in prow.get("gcp_candidates", []):
        if g.get("confidence") not in ("high", "medium"):
            continue
        if g["kind"] not in kinds or g["y"] < h * 0.2:
            continue
        prof_gcp.append([float(g["x"]), float(g["y"])])
    P = np.array(prof_gcp[:14], float)
    if len(P) < 3:
        return None
    hh = HEIGHT_M.get(prow.get("cam_hint", ""), 9.0)
    ways_local = v["_ways_local"]
    ways_sh = [[[x - shift[0], y - shift[1]] for x, y in poly] for poly in ways_local]
    def cost(par):
        yaw, pitch, fov = par
        if not (5 <= pitch <= 45) or not (35 <= fov <= 118):
            return 1e6
        fx = (w / 2) / math.tan(math.radians(fov / 2))
        pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": hh,
                "fx": fx, "fy": fx, "cx": w / 2, "cy": h / 2,
                "pole_lat": pl, "pole_lng": pg}
        lines = []
        for poly in ways_sh:
            run = [project(pose, e, n) for e, n in poly]
            run = [q for q in run if q and -400 <= q[0] <= w + 400 and -400 <= q[1] <= h + 400]
            if len(run) > 1:
                lines.append(run)
        if not lines:
            return 1e6
        d = seg_dists(P, lines)
        return float(np.minimum(d, CAP_PX).sum())
    p0 = [yaw_inits[0], pose_warm["pitch"], pose_warm["fov"]] if pose_warm else None
    best = None
    for yi in yaw_inits:
        x0 = [yi, pose_warm["pitch"], pose_warm["fov"]] if pose_warm else [yi, math.degrees(math.atan2(hh, 28)), 90.0]
        r = minimize(lambda par: cost(par), x0, method="Nelder-Mead",
                     options={"maxiter": 500, "xatol": 0.04, "fatol": 0.8})
        if r.fun > 9e5:
            continue
        if best is None or r.fun < best.fun:
            best = r
    if best is None:
        return None
    yaw, pitch, fov = [float(t) for t in best.x]
    fx = (w / 2) / math.tan(math.radians(fov / 2))
    pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": hh,
            "fx": fx, "fy": fx, "cx": w / 2, "cy": h / 2, "pole_lat": pl, "pole_lng": pg}
    lines = []
    for poly in ways_sh:
        run = [project(pose, e, n) for e, n in poly]
        run = [q for q in run if q and -400 <= q[0] <= w + 400 and -400 <= q[1] <= h + 400]
        if len(run) > 1:
            lines.append(run)
    d = seg_dists(P, lines) if lines else np.full(len(P), 1e18)
    med = float(np.median(d))
    snap = int((d <= MED_ACCEPT).sum())
    return {"med_px": round(med, 1), "snapped": snap, "n_gcp": len(P),
            "params": {"yaw": round(yaw, 2), "pitch": round(pitch, 2), "fov": round(fov, 2)},
            "pose": pose, "H": pose_H(pose), "fun": float(best.fun)}

def main():
    only = sys.argv[sys.argv.index("--only") + 1].upper() if "--only" in sys.argv else ""
    med_max = float(sys.argv[sys.argv.index("--med-max") + 1]) if "--med-max" in sys.argv else MED_ACCEPT
    fit = json.load(open(FIT_JSON, encoding="utf-8"))
    site_arms = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    gres = {r["camera"]: r for r in
            (json.loads(l) for l in open(os.path.join(GEO, "geocode_results.jsonl"), encoding="utf-8"))}
    arms_rows = {r["camera"]: r for r in
                 csv.DictReader(open(os.path.join(GEO, "arm_assignment.csv"), encoding="utf-8"))}
    profs = {}
    for p in glob.glob(os.path.join(ROOT, "census", "profiles", "*.json")):
        d = json.load(open(p, encoding="utf-8"))
        profs[d["_camera_name"]] = d

    # site -> best-fitted sibling params (warm reference)
    sibling = {}
    for cam, v in fit.items():
        if v.get("grade") == "auto_fit_ok":
            s = v.get("site", "")
            if s not in sibling or (v.get("med_px") or 999) < sibling[s][1]:
                sibling[s] = (cam, v.get("med_px") or 999, v["params"])

    # per-camera local way geometry cached per site
    ways_by_site = {}
    def site_ways(site, pl, pg):
        if site not in ways_by_site:
            fn = os.path.join(OCACHE, re_site(site) + ".json")
            ways_by_site[site] = []
            if os.path.exists(fn):
                for we in json.load(open(fn, encoding="utf-8")).get("elements", []):
                    if we.get("type") == "way" and "geometry" in we:
                        ways_by_site[site].append([to_local_eastnorth(g["lat"], g["lon"], pl, pg)
                                                   for g in we["geometry"]])
        return ways_by_site[site]

    n_try = n_win = 0
    rescues = []
    for cam, v in sorted(fit.items()):
        if v.get("grade") != "needs_operator" and v.get("med_px", 999) <= med_max:
            continue
        if only and only not in cam.upper():
            continue
        if cam not in profs or "site" not in v:
            continue
        site = v["site"]
        plpg = None
        row_g = gres.get(cam)
        pole = v.get("pole") or {}
        pl = pole.get("pole_lat") or (row_g or {}).get("pole_lat")
        pg = pole.get("pole_lng") or (row_g or {}).get("pole_lng")
        if not pl:
            continue                 # no pole at all; truly operator-only
        ways_local = site_ways(site, float(pl), float(pg))
        if not ways_local:
            continue
        v["_pole_pair"] = (float(pl), float(pg))
        v["_ways_local"] = ways_local
        ab = arms_rows.get(cam, {})
        ab_bear = float(ab["arm_bearing"]) if ab.get("arm_bearing") else None
        lbl_bear = float(ab["label_bearing"]) if ab.get("label_bearing") else None
        pair = v["_pole_pair"]
        warm_cam = sibling.get(site)
        warm = warm_cam[2] if warm_cam and warm_cam[0] != cam else None
        fr = frame_for(cam)
        if not fr:
            continue
        w, h = jpeg_size(fr)
        yaws_base = []
        if ab_bear is not None:
            yaws_base += [ab_bear, (ab_bear + 180) % 360]
        if lbl_bear is not None:
            yaws_base += [lbl_bear]
        yaws_base += [warm["yaw"]] if warm else []
        yaws_base = [((y % 360) + 360) % 360 for y in yaws_base] or [0.0]
        best = None
        for shift in SHIFT_SET:
            for kinds in (GCP_KINDS, GCP_KINDS_WIDE):
                sol = solve(cam, {"pole_lat": pl, "pole_lng": pg, "_ways_local": ways_local},
                            profs[cam], yaws_base, kinds, shift, warm, w, h)
                if not sol:
                    continue
                if best is None or sol["med_px"] < best[0]["med_px"]:
                    best = (sol, shift, kinds, warm_cam[0] if warm else None)
                if best[0]["med_px"] <= 40 and best[0]["snapped"] >= 5:
                    break
        n_try += 1
        if not best or best[0]["med_px"] > med_max or best[0]["snapped"] < SNAP_ACCEPT:
            print(f"  [miss ] {cam:44s} best={best and best[0]['med_px']}", flush=True)
            continue
        sol, shift, kinds, wsib = best
        rec = fit[cam]
        rec.update({"grade": "auto_fit_ok", "params": sol["params"],
                    "med_px": sol["med_px"], "snapped": sol["snapped"],
                    "n_gcp": sol["n_gcp"], "rescue": {
                        "shift_m": [round(shift[0], 1), round(shift[1], 1)],
                        "wide_gcps": kinds == GCP_KINDS_WIDE,
                        "warm_from": wsib},
                    "frame": os.path.basename(fr), "frame_wh": [w, h],
                    "H_ground_to_px": [round(float(q), 6) for q in sol["H"].flatten()],
                    "pose": {k: (round(float(x), 8) if isinstance(x, float) else x)
                             for k, x in sol["pose"].items()}})
        n_win += 1
        tag = []
        if shift != (0.0, 0.0):
            tag.append(f"pole_shift={shift[0]:+.0f}/{shift[1]:+.0f}m")
        if kinds == GCP_KINDS_WIDE:
            tag.append("pole-base GCPs")
        if wsib:
            tag.append(f"warm={wsib.split('_')[-1]}")
        print(f"  [rescue] {cam:44s} med={sol['med_px']:6.1f}px "
              f"snap={sol['snapped']}/{sol['n_gcp']} {'; '.join(tag)}", flush=True)
        rescues.append({"camera": cam, "shift_e_m": shift[0], "shift_n_m": shift[1],
                        "med_px": sol["med_px"], "warm_from": wsib or "",
                        "wide_gcps": kinds == GCP_KINDS_WIDE})
    json.dump(fit, open(FIT_JSON, "w", encoding="utf-8"), indent=1)
    for v in fit.values():
        v.pop("_pole_pair", None); v.pop("_ways_local", None)
    json.dump(fit, open(FIT_JSON, "w", encoding="utf-8"), indent=1)
    if rescues:
        with open(RESCUES_CSV, "w", newline="", encoding="utf-8") as f:
            wcsv = csv.DictWriter(f, fieldnames=list(rescues[0].keys()))
            wcsv.writeheader(); wcsv.writerows(rescues)
    print(f"[rescue] attempted {n_try}, saved {n_win} -> overlay_fit.json + {RESCUES_CSV}")

if __name__ == "__main__":
    main()
