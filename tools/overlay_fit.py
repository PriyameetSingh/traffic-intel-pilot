#!/usr/bin/env python3
"""Auto-fit camera projection by aligning OSM centerlines to VLM ground points.

  python tools/overlay_fit.py [--limit N] [--preview K]

Pass 1 per camera: Nelder-Mead on (yaw, pitch, fov) minimising the robust
capped pixel distance from the profile's GCP pins to the site's OSM way
centreline projections; yaw hypotheses = pole->junction and flip, coverage
tie-break by forward-arm visibility.

Pass 2 (rescue) for cameras still needs_operator:
  a) wide GCP set (adds pole_base/building_corner pins when strict set < 4)
  b) warm start from the best sibling camera on the same site (pitch/fov
     prior), yaw hypotheses = matched arm bearing and flip
  Only kept if strictly better.

Grades:
  auto_fit_ok     med<=150 px and >=3 GCP snapped  (preview full-confidence)
  needs_operator  otherwise (manual queue)
"""
import json, math, os, sys
import numpy as np
from scipy.optimize import minimize

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pose_prior import (load_inputs, to_local_eastnorth, project, pose_H,
                        render_preview, re_site, frame_for, jpeg_size,
                        HEIGHT_M, GEO, OCACHE)  # noqa: E402

OUT = os.path.join(GEO, "overlay_fit.json")
PREV = os.path.join(GEO, "previews_fit")
CAP_PX = 250.0
OK_MED_PX = 150.0
OK_MIN_SNAP = 3
PEN = 1e5

GCP_KINDS = ("lane_marking_corner", "road_edge", "kerb", "crosswalk_corner",
             "manhole")
GCP_KINDS_WIDE = GCP_KINDS + ("pole_base", "building_corner", "other")

def seg_dists(P, lines):
    best = np.full(len(P), 1e18)
    for pts in lines:
        if len(pts) < 2:
            continue
        A = np.asarray(pts[:-1]); B = np.asarray(pts[1:])
        dxy = B - A
        seg2 = (dxy ** 2).sum(1)
        for i in range(len(P)):
            t = ((P[i, 0] - A[:, 0]) * dxy[:, 0] + (P[i, 1] - A[:, 1]) * dxy[:, 1])
            t = np.where(seg2 > 0, np.clip(t / np.where(seg2 == 0, 1, seg2), 0, 1), 0)
            dx = P[i, 0] - (A[:, 0] + t * dxy[:, 0])
            dy = P[i, 1] - (A[:, 1] + t * dxy[:, 1])
            best[i] = min(best[i], math.sqrt((dx * dx + dy * dy).min()))
    return best

def solve_fit(row, gres_row, prof, ways_local, w, h, kinds, warm_pitch=None,
              warm_fov=None, min_pts=4):
    pl, pg = float(gres_row["pole_lat"]), float(gres_row["pole_lng"])
    hh = HEIGHT_M.get(prof.get("cam_hint", ""), 9.0)
    jlat, jlng = row["_jlat"], row["_jlng"]
    je, jn = to_local_eastnorth(jlat, jlng, pl, pg)
    yaw0 = (math.degrees(math.atan2(je, jn)) + 360) % 360
    pitch0 = warm_pitch if warm_pitch is not None else math.degrees(math.atan2(hh, 28.0))
    fov0 = warm_fov if warm_fov is not None else 75.0
    gcps = [g for g in prof.get("gcp_candidates", [])
            if g.get("confidence") in ("high", "medium")
            and g["kind"] in kinds and g["y"] >= h * 0.25]
    if len(gcps) < min_pts:
        return None
    P = np.array([[g["x"], g["y"]] for g in gcps[:14]], float)

    def cost(par, yaw_center):
        yaw, pitch, fov = par
        pen = 0.0
        if abs(((yaw - yaw_center + 180) % 360) - 180) > 45: pen += PEN
        if not (8 <= pitch <= 38): pen += PEN
        if not (40 <= fov <= 115): pen += PEN
        fx = (w / 2) / math.tan(math.radians(fov / 2))
        pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": hh,
                "fx": fx, "fy": fx, "cx": w / 2, "cy": h / 2,
                "pole_lat": pl, "pole_lng": pg}
        lines = []
        for poly in ways_local:
            run = []
            for e, nn in poly:
                q = project(pose, e, nn)
                if q and -400 <= q[0] <= w + 400 and -400 <= q[1] <= h + 400:
                    run.append(q)
                else:
                    if len(run) > 1: lines.append(run)
                    run = []
            if len(run) > 1:
                lines.append(run)
        if not lines:
            return PEN
        d = seg_dists(P, lines)
        return float(np.minimum(d, CAP_PX).sum() + pen)

    arm_deg = float(row["arm_bearing"])
    arm_b = math.radians(arm_deg)
    arm_pts = [(je + R * math.sin(arm_b), jn + R * math.cos(arm_b))
               for R in (15, 30, 45, 60, 75)]

    def coverage(par):
        yaw, pitch, fov = par
        fx = (w / 2) / math.tan(math.radians(fov / 2))
        pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": hh,
                "fx": fx, "fy": fx, "cx": w / 2, "cy": h / 2,
                "pole_lat": pl, "pole_lng": pg}
        y_h = pose["cy"] - fx * math.tan(math.radians(pitch))
        ok_n = 0
        for e, nn in arm_pts:
            q = project(pose, e, nn)
            if q and 0.08 * w < q[0] < 0.92 * w and y_h < q[1] < h:
                ok_n += 1
        return ok_n / len(arm_pts)

    inits = (arm_deg, (arm_deg + 180) % 360) if warm_pitch is not None \
        else (yaw0, (yaw0 + 180) % 360)
    cand = []
    for y_init in inits:
        r = minimize(lambda par: cost(par, y_init), [y_init, pitch0, fov0],
                     method="Nelder-Mead",
                     options={"maxiter": 400, "xatol": 0.05, "fatol": 1.0})
        cand.append(((-coverage(r.x), r.fun), r))
    cand.sort(key=lambda t: t[0])
    yaw, pitch, fov = cand[0][1].x
    fx = (w / 2) / math.tan(math.radians(fov / 2))
    pose = {"yaw": math.radians(yaw), "pitch": math.radians(pitch), "h": hh,
            "fx": fx, "fy": fx, "cx": w / 2, "cy": h / 2, "pole_lat": pl,
            "pole_lng": pg}
    lines = []
    for poly in ways_local:
        run = [project(pose, e, nn) for e, nn in poly]
        run = [q for q in run if q and -400 <= q[0] <= w + 400 and -400 <= q[1] <= h + 400]
        if len(run) > 1:
            lines.append(run)
    d = seg_dists(P, lines) if lines else np.full(len(P), 1e18)
    return {"pose": pose, "params": {"yaw": round(float(yaw), 2),
            "pitch": round(float(pitch), 2), "fov": round(float(fov), 2)},
            "med_px": round(float(np.median(d)), 1),
            "snapped": int((d <= OK_MED_PX).sum()), "n_gcp": len(P),
            "kinds": "+".join(k for k in kinds if k not in GCP_KINDS) or "strict"}

def main():
    args = sys.argv[1:]
    limit = int(args[args.index("--limit") + 1]) if "--limit" in args else 0
    preview_k = int(args[args.index("--preview") + 1]) if "--preview" in args else 0
    arms, gres, hints = load_inputs()
    armsj = json.load(open(os.path.join(GEO, "site_arms.json"), encoding="utf-8"))
    import glob
    profs = {}
    for p in glob.glob(os.path.join(GEO, "..", "census", "profiles", "*.json")):
        dd = json.load(open(p, encoding="utf-8"))
        dd["cam_hint"] = hints.get(dd["_camera_name"], "")
        profs[dd["_camera_name"]] = dd
    os.makedirs(PREV, exist_ok=True)
    out, n_done, n_prev = {}, 0, 0
    items = sorted(arms.items())
    if limit:
        items = items[:limit]
    ways_memo = {}

    def ways_for(site, cam):
        key = (site, cam)
        if key not in ways_memo:
            sfn = os.path.join(OCACHE, re_site(site) + ".json")
            if not os.path.exists(sfn):
                ways_memo[key] = None
            else:
                pl, pg = float(gres[cam]["pole_lat"]), float(gres[cam]["pole_lng"])
                ways_memo[key] = [[to_local_eastnorth(g["lat"], g["lon"], pl, pg)
                                   for g in we["geometry"]]
                                  for we in json.load(open(sfn, encoding="utf-8")).get("elements", [])
                                  if we.get("type") == "way" and "geometry" in we]
        return ways_memo[key]

    def record_for(cam, row, res, fr, w, h, pass_name):
        med, snap = res["med_px"], res["snapped"]
        grade = "auto_fit_ok" if (med <= OK_MED_PX and snap >= OK_MIN_SNAP) else "needs_operator"
        H = pose_H(res["pose"])
        return {"site": row["site"], "grade": grade, "params": res["params"],
                "med_px": med, "snapped": snap, "n_gcp": res["n_gcp"],
                "kinds": res.get("kinds", "strict"), "pass": pass_name,
                "match": row["match"], "arm_bearing": float(row["arm_bearing"]),
                "frame": os.path.basename(fr), "frame_wh": [w, h],
                "H_ground_to_px": [round(float(v), 6) for v in H.flatten()],
                "pose": {kk: (round(float(vv), 6) if isinstance(vv, float) else vv)
                         for kk, vv in res["pose"].items()}}

    # ---- pass 1: cold fit with strict GCPs
    missing = []
    for k, (cam, row) in enumerate(items, 1):
        row = dict(row)
        sa = armsj.get(row["site"])
        if not sa or not sa.get("junction_lat") or cam not in gres or cam not in profs:
            out[cam] = {"site": row["site"], "grade": "needs_operator",
                        "reason": "no site/GPS/profile"}
            continue
        row["_jlat"], row["_jlng"] = sa["junction_lat"], sa["junction_lng"]
        fr = frame_for(cam)
        if not fr:
            out[cam] = {"site": row["site"], "grade": "needs_operator", "reason": "no frame"}
            continue
        w, h = jpeg_size(fr)
        wl = ways_for(row["site"], cam)
        if not wl:
            out[cam] = {"site": row["site"], "grade": "needs_operator", "reason": "no OSM ways"}
            continue
        res = solve_fit(row, gres[cam], profs[cam], wl, w, h, GCP_KINDS)
        n_done += 1
        if not res:
            out[cam] = {"site": row["site"], "grade": "needs_operator",
                        "reason": "too few usable GCPs"}
            missing.append(cam)
            continue
        out[cam] = record_for(cam, row, res, fr, w, h, "pass1")
        if out[cam]["grade"] == "needs_operator":
            missing.append(cam)
        v = out[cam]
        print(f"  [{k}/{len(items)}] {cam:34s} {v['grade']:14s} med={v.get('med_px', 0):7.1f}px "
              f"snap={v.get('snapped', 0)}/{v.get('n_gcp', 0)} yaw={v.get('params', {}).get('yaw', '?')}", flush=True)

    # ---- pass 2: rescue = wide GCPs, then sibling warm start, keep if better
    for cam in list(missing):
        row = dict(arms[cam])
        sa2 = armsj.get(row["site"])
        if not sa2 or not sa2.get("junction_lat"):
            continue
        row["_jlat"], row["_jlng"] = sa2["junction_lat"], sa2["junction_lng"]
        fr = frame_for(cam)
        if not fr:
            continue
        w, h = jpeg_size(fr)
        wl = ways_for(row["site"], cam)
        if not wl:
            continue
        old = out[cam]
        best = None
        # (a) same fit with wide GCP set
        for rkinds, rp in ((GCP_KINDS_WIDE, None), (None, "sibling")):
            if rp is None:
                res = solve_fit(row, gres[cam], profs[cam], wl, w, h, rkinds)
            else:
                sib = [c for c, _r in items if c != cam
                       and out.get(c, {}).get("site") == row["site"]
                       and out[c].get("grade") == "auto_fit_ok"]
                if not sib:
                    continue
                bs = min(sib, key=lambda c: out[c].get("med_px") or 999)
                res = solve_fit(row, gres[cam], profs[cam], wl, w, h, GCP_KINDS,
                                warm_pitch=out[bs]["params"]["pitch"],
                                warm_fov=out[bs]["params"]["fov"])
                if res is None:
                    res = solve_fit(row, gres[cam], profs[cam], wl, w, h,
                                    GCP_KINDS_WIDE,
                                    warm_pitch=out[bs]["params"]["pitch"],
                                    warm_fov=out[bs]["params"]["fov"])
                if res:
                    res["params_note"] = f"sibling={bs}"
            if res and (best is None or res["med_px"] < best["med_px"]):
                best = res
        if best is None:
            continue
        old_med = old.get("med_px", 1e18)
        if isinstance(old_med, float):
            old_med = old_med if old_med == old_med else 1e18
        rec = record_for(cam, row, best, fr, w, h, "rescue")
        if rec["grade"] == "auto_fit_ok" or rec["med_px"] < old_med:
            out[cam] = rec
            print(f"  [rescue] {cam:42s} {rec['grade']:14s} med={rec['med_px']:7.1f}px "
                  f"snap={rec['snapped']}/{rec['n_gcp']}", flush=True)

    json.dump(out, open(OUT, "w", encoding="utf-8"), indent=1)
    ok = sum(1 for v in out.values() if v.get("grade") == "auto_fit_ok")
    resc = sum(1 for v in out.values() if v.get("pass") == "rescue" and v.get("grade") == "auto_fit_ok")
    n_miss = sum(1 for v in out.values() if v.get("grade") == "needs_operator")
    if preview_k:
        import pose_prior as _pp
        _pp.PREVIEWS = PREV
        for cam, v in out.items():
            if v.get("grade") != "auto_fit_ok" or n_prev >= preview_k:
                continue
            _pp.render_preview(cam, arms[cam], {k: v["pose"][k] for k in v["pose"]},
                               os.path.join(GEO, "..", "frames", v["frame"]), *v["frame_wh"])
            n_prev += 1
    print(f"[fit] auto_ok={ok} rescued={resc} needs_op={n_miss} -> {OUT}")

if __name__ == "__main__":
    main()
