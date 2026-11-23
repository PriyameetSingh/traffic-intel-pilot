#!/usr/bin/env python3
"""Auto-solve ground-plane homographies from semantic correspondences.

  python tools/auto_homography.py

Inputs : census/profiles/*.json (VLM GCP pixels), geo/site_features.json (OSM
         crossing/signal nodes), geo/geocode_results.jsonl (pole GPS, site)
Method : per camera, enumerate injective class-compatible pixel<->ground
         assignments (signal pole bases <-> OSM traffic_signals nodes,
         crosswalk corners <-> OSM crossing nodes), solve each with DLT,
         keep the physically sane, lowest-RMS solution.
Output : geo/auto_homography.json + printed feasibility summary.
Constraints: >=4 pairs, >=1 signal-pole pair, RMS<=12 px, no depth flip.
"""
import csv, itertools, json, math, os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from homography import solve_dlt, reproject  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEO = os.path.join(ROOT, "geo")
PROFILES = os.path.join(ROOT, "census", "profiles")
OUT = os.path.join(GEO, "auto_homography.json")

RMS_ACCEPT_PX = 12.0
MAX_PAIR_PX = 3          # pixel candidates per class
MAX_PAIR_GND = 4         # ground candidates per class
M_PER_DEG_LAT = 110540.0

def to_local(lat, lng, jlat, jlng):
    return ((lng - jlng) * M_PER_DEG_LAT * math.cos(math.radians(jlat)),
            (lat - jlat) * M_PER_DEG_LAT)

def depth_ok(H, grounds):
    return all((H @ np.array([g[0], g[1], 1.0]))[2] > 1e-9 for g in grounds)

def candidates_for_camera(d):
    """Extract class-tagged pixel candidates from a camera profile."""
    sig_px, xw_px = [], []
    for g in d.get("gcp_candidates", []):
        if g.get("confidence") not in ("high", "medium"):
            continue
        desc = (g.get("desc") or "").lower()
        if g["kind"] == "pole_base" and ("signal" in desc or "traffic" in desc):
            sig_px.append((g["x"], g["y"]))
        elif g["kind"] == "crosswalk_corner":
            xw_px.append((g["x"], g["y"]))
    return sig_px[:MAX_PAIR_PX], xw_px[:MAX_PAIR_PX]

def solve_camera(cam, site, sig_px, xw_px, sig_gnd, xw_gnd, jlat, jlng):
    if not sig_px or not sig_gnd:
        return None, "no signal pole-base pair available"
    combos = []
    s_r = range(1, min(len(sig_px), len(sig_gnd), 2) + 1)
    x_r = range(0, min(len(xw_px), len(xw_gnd), 3) + 1)
    for ks in s_r:
        for kx in x_r:
            if ks + kx < 4:
                continue
            for sp in itertools.permutations(sig_px, ks):
                for sg in itertools.permutations(sig_gnd, ks):
                    for xp in ([()] if kx == 0 else itertools.permutations(xw_px, kx)):
                        for xg in ([()] if kx == 0 else itertools.permutations(xw_gnd, kx)):
                            combos.append((sp, sg, xp, xg))
    if not combos:
        return None, "cannot reach 4 pairs"
    best = None
    for sp, sg, xp, xg in combos[:4000]:
        pairs = ([(g[0], g[1], p[0], p[1]) for p, g in zip(sp, sg)]
                 + [(g[0], g[1], p[0], p[1]) for p, g in zip(xp, xg)])
        grounds = [p[:2] for p in pairs]
        try:
            H = solve_dlt(pairs)
        except np.linalg.LinAlgError:
            continue
        if not depth_ok(H, grounds):
            continue
        res = [float(np.hypot(*(np.array(reproject(H, [g[:2]])[0]) - g[2:])))
               for g in pairs]
        rms = math.sqrt(np.mean([r * r for r in res]))
        jx, jy = reproject(H, [(0.0, 0.0)])[0]
        sane = -400 <= jx <= 2320 and -400 <= jy <= 1480  # junction in/near frame
        score = rms - 1.5 * len(pairs) - (3 if sane else 0)
        if best is None or score < best[0]:
            best = (score, rms, pairs, res, H, (round(jx, 1), round(jy, 1)))
    if not best:
        return None, "no physically sane solution"
    _, rms, pairs, res, H, jpx = best
    if rms > RMS_ACCEPT_PX or len(pairs) < 4:
        return None, f"best rms {rms:.1f}px over {len(pairs)} pairs"
    return {"camera": cam, "site": site, "H": [round(v, 6) for v in H.flatten()],
            "rms_px": round(rms, 2), "n_pairs": len(pairs),
            "junction_pixel": jpx,
            "pairs": [{"pixel": [p[2], p[3]], "ground_m": [round(p[0], 1), round(p[1], 1)],
                       "res_px": round(r, 2)} for p, r in zip(pairs, res)]}, None

def main():
    feats = json.load(open(os.path.join(GEO, "site_features.json"), encoding="utf-8"))
    geo_rows = {r["camera"]: r for r in
                (json.loads(l) for l in open(os.path.join(GEO, "geocode_results.jsonl"),
                                             encoding="utf-8"))}
    results, fails = {}, []
    n_try = 0
    for fn in sorted(os.listdir(PROFILES)):
        if not fn.endswith(".json"):
            continue
        d = json.load(open(os.path.join(PROFILES, fn), encoding="utf-8"))
        cam = d["_camera_name"]
        if cam not in geo_rows:          # no From-label orientation -> skip
            continue
        site = geo_rows[cam]["site"]
        f = feats.get(site)
        if not f:
            continue
        sig_px, xw_px = candidates_for_camera(d)
        if not sig_px and len(xw_px) < 4:
            continue                     # not even theoretically solvable
        n_try += 1
        sig_gnd = [to_local(g["lat"], g["lng"], f["junction_lat"], f["junction_lng"])
                   for g in f["signals"] if g["from_junction_m"] <= 130][:MAX_PAIR_GND]
        xw_gnd = [to_local(g["lat"], g["lng"], f["junction_lat"], f["junction_lng"])
                  for g in f["crossings"] if g["from_junction_m"] <= 130][:MAX_PAIR_GND]
        sol, why = solve_camera(cam, site, sig_px, xw_px, sig_gnd, xw_gnd,
                                f["junction_lat"], f["junction_lng"])
        if sol:
            results[cam] = sol
        else:
            fails.append((cam, why))
    json.dump(results, open(OUT, "w", encoding="utf-8"), indent=1)
    print(f"[auto-H] attempted {n_try} -> solved {len(results)} "
          f"(<= {RMS_ACCEPT_PX:.0f}px RMS, >=4 pairs) -> {OUT}")
    for cam, s in list(results.items())[:8]:
        print(f"   OK  {cam:32s} pairs={s['n_pairs']} rms={s['rms_px']}px jpx={s['junction_pixel']}")
    whys = {}
    for _, w in fails:
        whys[w] = whys.get(w, 0) + 1
    for w, c in sorted(whys.items(), key=lambda x: -x[1]):
        print(f"   fail[{c:2d}] {w}")

if __name__ == "__main__":
    main()
