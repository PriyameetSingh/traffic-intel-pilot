# Phase 1 — Camera Calibration & Coverage Mapping: Detailed Wrap-Up

_Status: completed 2026-10-16. Data + scripts live in this repo (`traffic-intel-pilot`). OneDrive mirror: ai-camera-census-20261016.zip in the "Camera census" shared folder._

## 1. What calibration is

A camera produces pixels. Every traffic-intelligence question — "which arm of
this chauraha is congested", "how fast is traffic moving", "did that truck turn
left" — requires one conversion:

**pixel position (u, v) in the image → ground position (x, y) on the road.**

Without it, cameras show "a car" but you can't measure speed, count per arm of
a junction, or tell whether two cameras saw the same vehicle. Calibration is
the one-time, per-camera process of measuring that conversion and storing it.

## 2. The math (one paragraph)

For a fixed camera, the mapping between the flat ground plane and the image is
a 3x3 matrix **H** (a *homography*): `pixel ≈ H · (ground point)`. H has 8
degrees of freedom, so it needs at least **4 point pairs** — "this pixel" ↔
"this ground location". More pairs (8–10) give a least-squares solution and
better accuracy. Solving H once per camera is the entire core of calibration;
everything else is tooling around it.

## 3. Phase 1 execution (what we actually did)

1. **Fleet probe** — direct TCP check of every enabled camera's RTSP endpoint
   (`probe_cameras.py`). 149/524 reachable at probe time. Cross-tabbed against
   the API's own `streamHealth` field — the dashboard view is largely accurate;
   discrepancies (e.g. 6 STALLED-but-reachable) recorded in
   `census/probe_report.json`. The unreachable list doubles as a maintenance
   worklist (`census/failed.json`).
2. **Live snapshots** — one fresh frame per reachable camera via `ffmpeg`, using
   the API's encrypted-credentials path (`resolveFullRtspUrl` replicated in
   `phase1_census_live.py`; AES-256-GCM key read from container env and never
   written to disk).
3. **VLM profiles** — kimi-k2.6 (airawat gateway; `qwen-vl` exists on the
   gateway but is not enabled for this key — one-env-var switch `VLM_MODEL`
   once enabled). Each frame → structured JSON profile:

   - junction kind / arms visible / lanes / median type / service lane
   - footpath + crosswalk presence and condition, traffic-signal visibility
   - mount height class, tilt, ground-plane share, occlusion/issues list
   - **6–10 candidate calibration points (GCPs)** with pixel coords and
     confidence
   - instant traffic density snapshot
   - `calibration_priority` (high/medium/low) with a reason
4. **152/524 profiles** produced (the 368 others failed at snapshot = offline).
   Cost ≈ 9.1k tokens/camera (~4.8M for a full-fleet refresh).

## 4. Findings from the census

- **Usability for analytics:** 80 good / 53 marginal / 19 poor.
  The 19 poor are mostly cable occlusion, severe tilt, kerb buried in debris —
  camera-fix tickets, not calibration candidates.
- **Geometry mix:** 115 mid-block, 20 four-arm chaurahas, 7 T-junctions,
  1 flyover, 9 other. Junction-arm coverage (needed for turning movement counts
  and queue-length analytics) exists on only ~27 of 152 reachable cameras.
- **Infrastructure read:** 28/152 signalized views; 43/152 show a crosswalk;
  115 medium-pole mounts, 28 building-mounted, 8 high-mast, 1 low-pole.
- **Density snapshot:** 74 moderate / 62 free-flow / 14 congested / 2 jammed at
  capture moment. Single-instant reads only — true baselines need Phase-2
  sustained tracking.
- **Calibration shortlist:** 49 cameras high-priority, 84 medium, 19 low.
  High-priority = rich fixed landmarks with good spatial spread.

## 5. Where the human comes in

VLM proposes, operator confirms. The calibration UI (to be built in GovVMS)
shows the frame with VLM-proposed GCP pins next to a map centered on the
camera's pole GPS. Operator clicks image pin ↔ map spot; at ≥4 pairs we solve
H and store it per camera. High VLM confidence means operators mostly verify.

## 6. Failure modes handled explicitly

- **PTZ cameras**: one H per preset; PTZ movement invalidates H. Stored per
  preset + drift watcher (periodic VLM re-description → camera-health event if
  the scene changes meaningfully).
- **Low mounts**: shallow tilt = fine for counts/queues, weak for long-range
  speed. Marked in the census.
- **Occlusion/tamper**: flagged per camera before it corrupts analytics.

## 7. Phase 1 exit criteria

- [x] Fleet audit (reachable/unreachable + health cross-check)
- [x] Coverage baseline per camera (geometry, usability, quality)
- [x] GCP proposals + calibration priority list
- [ ] Calibration UI in GovVMS + operator pass on 49 high-priority cameras
- [ ] H stored per camera → coverage polygons (GeoJSON) on the map
- [ ] Drift watcher on a schedule
- [ ] Gap analysis → where to add/raise cameras

## 8. Compute

Current box: **RTX 5090 (32 GB)**. Sufficient for the Phase-2 pilot (a handful
of cameras at once, reduced FPS). Not sized for ~150 concurrent detection +
tracking pipelines — the pilot's measured per-camera compute cost feeds the
production sizing. Don't buy before pilot measurements exist.

## 9. Files in this repo

- `PLAN.md` — overall expert plan (Phases 1–5)
- `phase1_census_live.py`, `probe_cameras.py`, `vlm_calib_assist.py` — the tools
- `census_prompt.txt` — the VLM census schema prompt
- `census/` — probe_report.json, failed.json, census_summary.ndjson,
  frames/ (152 jpg), profiles/ (152 json), run logs
