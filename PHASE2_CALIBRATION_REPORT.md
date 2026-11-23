# Phase 2 — Semi-Automatic Camera Calibration: Run Report

Date of run: 2026-10-21/22 · Fleet: 524 enabled cameras (Kanpur) · Tooling: `tools/` + `tools/geocode_pipeline.py` (requires `GOOGLE_MAPS_API_KEY`, `VLM_*` for verification)

## Outcome

**39 of 152 profiled cameras now have a solved ground-plane homography** (pixel → real-world metres), byte-level verified by a VLM auditor against rendered evidence. Zero field visits. Everything else is bucketed with a named reason and a prescribed action.

## Funnel

| Stage | Count | Loss reason |
|---|---|---|
| Enabled cameras | 524 | — |
| Reachable (TCP/RTSP probe) | 149 | 375 unreachable, 100% TimeoutError |
| VLM-profiled | 152 | 4 VLM parse failures |
| Overlay `From X` label extracted | 90 | 62 cams: bare timestamps / "Camera 01" / PTZ |
| Arm matched vs OSM junction (Δ≤35°) | 66 (41 high, 25 med) | 22 unmatched (label↔geometry disagreement) |
| Overlay-fit converged | 61 of 66 attempted | 5 unusable GCP sets |
| Verified calibration | **39 total** — 3 auto_fit_ok, 23 nudge-grade, 13 warm-start | 9 VLM-bad, 6 converge-fail |

## Method (all steps rerun-safe; caches mean re-runs touch network/billing only for new entities)

1. **Overlay extraction** (`geocode_pipeline.py extract`): Phase-1 VLM captured OSD text (`scene_context.overlay_text_visible`); convention is `timestamp; From <place>` — 90/152 cameras.
2. **Geocoding** (same tool, `places:searchText` → Geocoding API → Nominatim fallback): 86/86 labels hit; median pole→landmark 0.99 km; 67 flag=ok / 21 bearing-only / 2 missing-pole-GPS. Nominatim alone: ~17% — kept as free fallback only.
3. **Arm matching** (`osm_arms.py`, Overpass, batched, mirrored w/ backoff): junction node within 300 m of pole (39 sites), arm bearings from 75 m way-walks. 41 high / 25 medium matches.
4. **Projection solve** (`overlay_fit.py`): pinhole pose (pole GPS + mount-height class + yaw toward junction anchor), Nelder-Mead on yaw/pitch/FOV minimizing VLM ground-points → OSM centerline distance (capped robust loss). **Dual-yaw solve (θ, θ+180°) with forward-arm visibility selection** — opposite arms at a junction are collinear, so line-snapping alone cannot see a 180° flip.
5. **VLM verification** (`vlm_verify.py` → kimi-k2.6 via airawat gateway): rendered preview per camera (matched arm, OSM ways, JCT marker, 10–60 m rings, Phase-1 GCP pins) judged against a fixed JSON rubric; bad → `needs_operator`, marginal → `auto_fit_low_conf`. Reasoning model needs `max_tokens ≥ 20000`.

`homography.py` solver self-test: recovers synthetic H from noisy correspondences, rms 4.04 px at noise σ=1.5 px + 4 planted outliers — PASS.

## Verified failure taxonomy (operator queue drivers)

- **180° yaw flips** — pole≈junction sites where the pole→junction anchor is degenerate; 4 persisters (HARVANSH RAI, VANDE MATRAM_BOX2, KHOYA MANDI, IMA) still invert the range ladder.
- **Pole-GPS ≠ OSM junction** — six sites at 80–112 m; range ticks draw from the recorded pole, so ladder ordering inverts even on correct fits (ASHOK NAGAR_BOX1 marginal under both hypotheses).
- **OSM Kanpur micro-gap**: 0 crossings, 4 traffic-signal nodes across all 39 sites; semantic pairing (crosswalk↔crossing, signal-pole↔signal-node) is impossible here — the centerline fit replaced it.
- **VLM judging noiseband**: marginal↔bad flips on identical poses (BANNS MANDI, KHOYA MANDI). Treat single marginal as suggestive, action only persistent bads.

## Maintenance findings embedded in the data (independent of calibration)

- 13 wrong clocks: 7 frozen at `01-01-1970`, one at 2020, one at 2025 — OSD timestamps untrustworthy there.
- 90+ profiles flag cable occlusion; ~30 overgrown foliage. 19 views grade "poor" (fix-camera-first tickets).
- 6 recorders report STALLED while RTSP is live (recorder config, not cameras).

## Artifacts

| Path | Contents |
|---|---|
| `geo/site_arms.json` | per-site OSM arm inventory (bearing, way id, junction node) |
| `geo/arm_assignment.csv` | camera → arm bearing match, Δ°, grade |
| `geo/overlay_fit.json` | per-camera pose, H (metres-relative-to-junction → px), fit metrics, grade |
| `geo/vlm_verify.json` | per-camera VLM audit verdict + one-line evidence |
| `geo/previews_fit/*.png` | evidence renders (35) |
| `geo/geocode_cache.json` | label → geocode (billing-free re-runs) |
| `geo/overpass_cache/`, `geo/overpass_feat_cache/` | OSM snapshots per site (network-free re-runs) |
| `export/` | operator-ready package; mirrored to OneDrive `Camera census/phase2_calibration_export/` |
| `export/operator_queue.csv` | 149 cameras: reason + suggested action |
| `export/worklist_offline.csv` | 375 unreachable |
| `export/worklist_maintenance.csv` | 127 defects (clocks, occlusion, stalled recorders) |

## Next-session runbook (night pass + re-probe)

1. Re-run Phase-1 probe against all 524; archive today's `probe_report.json` as dated copy first (offline churn = maintenance-efficacy signal).
2. Night frames → `frames_night/`, VLM profiles → `profiles_night/` (~19:30 IST; optional 05:30). Keep day set intact — night usability is a separate axis.
3. For new/changed cameras: `geocode_pipeline.py extract|geocode` (cached) → `osm_arms.py` (cached) → `overlay_fit.py` → re-render previews → `vlm_verify.py --only <NAME>` (filter added; no re-billing of verified cams).
4. Wrong-clock cameras (13, named in `worklist_maintenance.csv`): ignore OSD timestamps in any night-pass automation.

## Known limits (stated, not hidden)

- Calibration is congestion/arm-grade (median 7.3 px fit residual ≈ 0.3–1 m at the road patch). Not enforcement-grade speed: needs known-size in-frame references (zebra pitch, 3.5 m lane) or surveyed points.
- 37 PTZ cameras: H valid per preset only; movement invalidates; drift-check = rerun `overlay_fit.py` after PTZ duty-cycle and diff yaw/pitch.
- Qwen VL on gateway blocked for the census key → all VLM work ran kimi-k2.6 via airawat (`tools/geocode_pipeline.py` and `vlm_verify.py` read `VLM_BASE_URL`/`VLM_API_KEY`/`VLM_MODEL`).
- Harness note: `modelRoles.vision` write accepted but not honored by `read ?q=` (reported); verification used the direct endpoint instead.
