#!/usr/bin/env python3
"""Homography solver: ground plane (local meters) <-> image pixels.

  python tools/homography.py selftest

solve_dlt(pairs)      - normalized DLT, pairs = [(gx, gy, px, py), ...] >= 4
solve_ransac(pairs)   - RANSAC wrapper: robust to outlier correspondences
reproject(H, ground)  - ground point -> pixel
Selftest builds a synthetic oblique camera H, recovers it from noisy points,
and checks angular/positional residuals against injected noise.
"""
import math, sys
import numpy as np

def _norm(pts):
    mu = pts.mean(axis=0)
    s = math.sqrt(2) / np.abs(pts - mu).mean()
    T = np.array([[s, 0, -s*mu[0]], [0, s, -s*mu[1]], [0, 0, 1.0]])
    P = np.hstack([pts, np.ones((len(pts), 1))]) @ T.T
    return T, P[:, :2]

def solve_dlt(pairs):
    """pairs: iterable of (gx, gy, px, py). Returns 3x3 H mapping ground->pixel."""
    G = np.array([[g[0], g[1]] for g in pairs], float)
    P = np.array([[p[2], p[3]] for p in pairs], float)
    if len(G) < 4:
        raise ValueError("need >=4 pairs")
    Tg, Gn = _norm(G)
    Tp, Pn = _norm(P)
    A = []
    for (gx, gy), (px, py) in zip(Gn, Pn):
        A.append([-gx, -gy, -1, 0, 0, 0, px*gx, px*gy, px])
        A.append([0, 0, 0, -gx, -gy, -1, py*gx, py*gy, py])
    _, _, Vt = np.linalg.svd(np.array(A))
    Hn = Vt[-1].reshape(3, 3)
    H = np.linalg.inv(Tp) @ Hn @ Tg
    return H / H[2, 2]

def reproject(H, ground):
    out = []
    for gx, gy in ground:
        v = H @ np.array([gx, gy, 1.0])
        out.append((v[0]/v[2], v[1]/v[2]))
    return out

def solve_ransac(pairs, thresh_px=3.0, iters=500, seed=7):
    rng = np.random.default_rng(seed)
    pairs = list(pairs)
    best, best_inliers = None, []
    for _ in range(iters):
        idx = rng.choice(len(pairs), 4, replace=False)
        try:
            H = solve_dlt([pairs[i] for i in idx])
        except np.linalg.LinAlgError:
            continue
        errs = [np.hypot(*(np.array(reproject(H, [(p[0], p[1])])[0]) - (p[2], p[3])))
                for p in pairs]
        inliers = [i for i, e in enumerate(errs) if e <= thresh_px]
        if len(inliers) > len(best_inliers):
            best, best_inliers = H, inliers
    if best is None:
        raise ValueError("ransac found no model")
    H = solve_dlt([pairs[i] for i in best_inliers])  # refit on inliers
    errs = [float(np.hypot(*(np.array(reproject(H, [(p[0], p[1])])[0]) - (p[2], p[3]))))
            for p in pairs]
    return H, best_inliers, errs

# ------------------------------------------------------------- selftest ----

def selftest():
    # synthetic oblique camera: ground grid meters -> 1920x1080 pixels
    H_true = np.array([[18.0, -3.0, 960.0], [2.5, 2.0, 420.0],
                       [0.0004, -0.0022, 1.0]])
    H_true /= H_true[2, 2]
    rng = np.random.default_rng(42)
    grounds = [(x, y) for x in np.linspace(0, 60, 5) for y in np.linspace(5, 45, 4)]
    pairs = []
    for g in grounds:
        px, py = reproject(H_true, [g])[0]
        px += rng.normal(0, 1.5); py += rng.normal(0, 1.5)   # VLM-ish pixel noise
        gx = g[0] + rng.normal(0, 0.4); gy = g[1] + rng.normal(0, 0.4)  # OSM meter noise
        pairs.append((gx, gy, px, py))
    # 4 gross outliers (mis-assigned correspondences)
    for _ in range(4):
        pairs.append((rng.uniform(0, 60), rng.uniform(5, 45),
                      rng.uniform(0, 1920), rng.uniform(0, 1080)))
    H, inl, errs = solve_ransac(pairs, thresh_px=8.0, iters=2000)
    rms = math.sqrt(np.mean([errs[i] ** 2 for i in inl])) if inl else 999
    # worst-case corner error vs true H across the observed ground patch
    corner = max(np.hypot(*(np.array(reproject(H, [(x, y)])[0])
                            - reproject(H_true, [(x, y)])[0]))
                 for x in (0, 60) for y in (5, 45))
    print(f"[selftest] pairs={len(pairs)} inliers={len(inl)} "
          f"rms={rms:.2f}px corner_err={corner:.2f}px")
    ok = len(inl) >= 18 and corner < 12.0 and rms < 8.0
    print("[selftest]", "PASS" if ok else "FAIL",
          f"(expected >=18/{len(grounds)} inliers, corner err < 12px)")
    return ok

if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "selftest":
        sys.exit(0 if selftest() else 1)
    print(__doc__)
