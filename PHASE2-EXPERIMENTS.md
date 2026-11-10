# Phase 2 — Pilot Model Experiments: Plan

_Status: proposed 2026-10-30. Pilot = IIT GATE TIRAHA first, ALLENGANJ second. Calibration inputs: OneDrive "Camera census" export (corrected fits + VLM verify + pole_corrections.csv)._
_Parameter framework: merged verified H outputs and pipeline indicators into the
IRC junction inventory (irc/IRC-FRAMEWORK.md) — calibrated-geometry items (B/C/D-metric
groups) unlock per camera as its H verifies; V-class items (D12/D18, E4, H3/H5, C10)
become track-aggregate indicators off E1+ outputs, never pipeline gates._

## 1. Repo strategy — experiment outside, calibrate inside

**Analytics code stays out of GovVMS** until accuracy gates pass. Different stack
(Python CV vs Fastify/React), big frames/clips, no git hosts weights or video —
same reasoning as PLAN.md's directory strategy.

**Calibration data lives in a separate pilot-owned analytics DB** (owner call,
2026-10-30) — NOT in the live VMS DB yet:

1. **`pole_corrections.csv` + tier-1/2 homographies + arm polygons** — DONE
   (2026-10-30): `calibration/` mirrors the OneDrive `phase2_calibration_export`
   (11 files + 46 preview PNGs, byte-verified); `ingest_calibration.py` builds
   **`analytics.sqlite`** (pilot-owned): tables `sites`, `site_arms`, `cameras`
   (52 rows w/ per-camera H_ground_to_px, metres-relative-to-junction → px,
   plus resolved `vms_id` — 51/52 names matched the live VMS DB),
   `arm_assignment`, `pole_corrections`. Live VMS DB untouched.
   Re-fit homography solver self-test: rms 4.04 px synthetic recovery.
   QA spot-check: IIT GATE BOX2 preview visually verified — matched arm tracks
   the carriageway, ring spacing perspective-correct for h=13 m.

   **⚠ Data discrepancy to resolve before relying on tier picks:** the
   owner's tiering message says IIT GATE "_Box4 = verified good, med 45 px",
   but this export (run 2026-10-21/22) has **_BOX2 good @ 12.9 px** and
   **_Box4 marginal @ 77.5 px** (BOX1 needs_operator). Confirm which run is
   newest — if Box4 was re-verified after export, re-pull `calibrated_cameras`
   before building the multi-arm IIT GATE model on it.
2. The pole-GPS fixes (RAVE THREE MALL, GREEN PARK, SALES TAX, KARGIL PARK,
   HARVANSH RAI — 53–168 m offsets) are still the biggest single unlock, but
   they land in pilot DB overrides, applied at geo-derivation time. The
   upstream VMS correction is a one-shot DB job deferred until graduation.
3. Graduation path once gates pass: calibration table Prisma migration +
   corrections applied in `vms`, then `services/analytics` sidecar →
   `analytics_*`/PostGIS tables → web overlays.

## 2. Deployment shape for the pilot

- **Where:** this box (RTX 5090, 32 GB, ~19.7 GB free right now). One junction =
  3 streams at 8–10 fps — trivial for a 5090. Measure per-stream cost now; the
  number feeds fleet sizing later (~150 concurrent streams is the real question,
  don't size from guesses).
- **How:** standalone Python pipeline in this repo: RTSP decode (ffmpeg/GStreamer)
  → detect (YOLO, TensorRT engine on the 5090) → track (ByteTrack first,
  BoT-SORT as comparison — BoT-SORT's camera-motion compensation may help with
  pole-sway jitter) → project bottom-center of each bbox through H → arm
  attribution via arm polygons → 5-min binned counts + trajectories → JSONL +
  Postgres.
- **Backfill from VMS recordings turned out to be unavailable for the pilot**
  (checked 2026-10-30): the rtsp-recorder's IIT GATE TIRAHA rows are
  retention-purged, and only the 8 MOTI JHEEL streams record at all today.
  **E0 = pilot-side capture instead:** `e0_capture.py` records the junction's
  cameras itself — copy-codec .ts segments + wall-clock-open/close manifest
  into `e0_capture/` — a read-only consumer of the public RTSP feeds with zero
  VMS writes. Validated live on Box4 (1080p25 H264, ~1.1 Mbit/s, segments with
  host-clock bounds). E1+ replay the captured window from disk for determinism.

## 3. Model choice — the one non-obvious problem

Kanpur traffic ≠ COCO. The fleet's key classes are **two-wheeler, auto-rickshaw,
car, bus, truck, cycle-rickshaw, person**. COCO has no auto-rickshaw and lumps
two-wheelers into motorcycle — autos are the whole turning-count story at these
junctions.

Ladder:

- **E1a:** stock YOLO (ultralytics, latest stable; TensorRT engine on the 5090).
  Proves the pipeline end-to-end; auto-rickshaws will come back as car — fine
  for geometry/counting mechanics, wrong for class split.
- **E1b:** fine-tune on ~2–5k junction frames — **DEFERRED (owner call
  2026-10-30): revisit after stock-model E1/E2 results are in.** Trigger: run it
  when per-arm counts pass but the vehicle-mix split is blocking the output
  (auto-vs-car confusion is the expected breaker). When triggered: 7-class set
  (two-wheeler, auto, car, bus, truck, cycle-rickshaw, person), auto-label loop
  = stock model + VLM proposals + human spot-check (same "VLM proposes,
  operator confirms" pattern as Phase-1 calibration).
- **E1c:** night-IR domain check using the `daynight/` frames — a **separate
  accuracy gate, not bundled** (owner call 2026-10-30). Day pilot gates first;
  night numbers measured and gated on their own. Never assume daytime numbers
  transfer.

## 4. Experiment ladder (per junction, gates are hard)

Each step produces a measurable number; a failed gate = fix and re-measure, not
proceed anyway.

| # | Experiment | Metric | Gate (from PLAN.md) |
|---|---|---|---|
| E0 | Backfill capture: 2–3 h recorded window per cam, 8–10 fps | frames decoded, track JSONL completeness | ≥99% frames, no gaps |
| E1 | Detection audit on sampled frames (VLM + human spot-check) | per-class precision/recall on ~200 sampled dets | ≥90/85 P/R on person+vehicle; auto-vs-car confusion measured and REPORTED (fine-tune trigger; fix deferred until results) |
| E2 | Per-arm 5-min total counts vs ground truth (30 min × 3 arms; VLM-assisted counts from the same recorded clips with human spot-checks — owner call 2026-10-30) | count error per arm | ±10% |
| E3 | Trajectories → turning movement counts (enter arm → exit arm within window) | per-movement error | ±10% |
| E4 | Speed: track displacement through H spatial scale | speed error vs frame-measured ground truth (lane-line distances + fps) | ±10% |
| E5 | Queue length / congestion index (stopped vehicles in queue zones) | qualitative operator review + 3 sample cycles | operator acceptance |
| E6 | VLM event-verification loop (shadow): sample of detections + incidents | precision of verified events, VLM latency/cost measured | no blocking gate — numbers feed Phase-3 architecture |

`SAKET NAGAR TIRAHA` (1 arm, best fit 9.6 px) is the E1/E4 fast path: cleanest
geometry in the fleet → directional flow + speed proof-of-concept before the
multi-arm work at IIT GATE. Tier-2 junctions join after the calibration UI's
iterate→verify loop exists (EIDGAH first).

## 5. Metrics that survive beyond the experiment

Operational metrics, logged from day one (these are the Phase-4 sizing inputs):

- per-stream sustained fps, decode %, GPU ms/stream, GPU-memory/stream →
  streams-per-5090 → fleet GPU cost estimate
- tracker ID-switch rate, fragmentation (med track len / mean track len)
- H-conditioned position error at 3 reference points mid-frame (target ≤2 m)
- VLM: tokens/event, p95 latency, cost per verified event

## 6. Path to the vision (safer/smarter cities)

What each pilot output buys, in planning-value order:

1. **Turning movement counts + per-arm flows** (E3) — the single most-used plan
   input: signal retiming, junction redesign, before/after studies. CSV/GeoJSON
   export on day one.
2. **Speed/congestion index per approach** (E4/E5) — corridor dashboards, peak
   spreading analysis, enforcement targeting. Sustained drops → VMS Events once
   op-tested.
3. **Multi-junction expansion** — corridor travel time (PAC MOD pair when its
   second arm verifies), then OD matrices from trajectory linking citywide.
4. **Incident detection** (Phase 3.5) — stopped vehicle / wrong-way / spillback
   → Event with clip; VLM verifies before an operator ever sees it.
5. **Safety analytics** — near-miss/conflict heatmaps; needs stable trajectories
   across the fleet, so it inherits everything above.
6. **The fleet itself as an output** — gap analysis (only ~27/152 reachable cams
   have junction-arm coverage) is a capital-planning document: where to add,
   raise, or re-aim cameras. Free byproduct of Phase 1.

## 7. Owner decisions — RESOLVED 2026-10-30

1. **Live DB:** ❌ no live-VMS-DB changes for now. Calibration artifacts (pole
   corrections, homographies, arm polygons) live in a **separate pilot-owned
   analytics DB**. VMS-side migration deferred to graduation.
2. **Ground truth:** **VLM-assisted counts with human spot-checks** (not full
   manual counting).
3. **Fine-tune:** **deferred** — stock-model E1/E2 results first; auto-vs-car
   confusion is measured and reported as the fine-tune trigger.
4. **Night:** **separate accuracy gate** — day gated first, night-IR numbers
   measured and gated on their own.
