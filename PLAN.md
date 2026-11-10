# AI Traffic Intelligence Layer for Kanpur VMS — Plan

_Status: proposal, 2026-10-16. Pilot-scoped. No code committed to GovVMS yet._
_Parameter framework: adopted 2026-11-05 — all census/profile/junction work uses the
IRC junction-inventory schema in `irc/` (IRC-FRAMEWORK.md). Clause numbers
unverified — operator checks gazette text before any formal audit output._

## 0. Context

The VMS already provides the hard parts: networked intersection cameras with
lat/lng/ward/zone metadata, RTSP access, recordings, a map UI, an
Event/grievance system, and a working frame-based AI pipeline
(garbage/hoardings/potholes).

Missing for traffic intelligence:

1. **Geometry** — where each camera looks and how pixels map to the ground.
2. **Video-level models** — tracking over time, not single-frame detection.

Reference: `rfonod/geo-trax` (drone/BEV pipeline: detection → tracking →
stabilisation → georeferencing via image registration to an orthophoto). Same
architecture applies, with one substitution: fixed junction cameras replace
image registration with a **per-camera homography calibration**.

Also available: a **Qwen vision-language model** deployed on the airawat
provider (same provider this environment uses). In-house image analysis — use as
second-stage reasoning/assistance, never in the per-frame hot path.

---

## Phase 1 — Surveillance coverage map ("what does each camera see?")

Foundation; everything else depends on it.
Since 2026-11-05 the census output target is the **IRC junction inventory**
(`irc/IRC-FRAMEWORK.md`): 4 levels (junction → arm → camera view → element),
state vocabulary `present|absent|not_visible|unknown`, every field carrying
`{value, state, source_camera, confidence, capture_time, evidence_frame}`.
Item source classes: F=frame (VLM re-profile), C=calibrated geometry (Phase-2 H),
V=video/tracking (E1+ outputs), S=survey, L=lookup. Camera profiles now extract
only F-items (prompt: `irc/irc_profile_prompt.txt`); C/V/S/L items unlock through
their own streams, never guessed by the VLM. Junction-level values are merged
across cameras (present beats not_visible; "absent" requires a covering camera
to see the spot empty).

**Per-camera calibration record** (new fields on the Camera model):

- Position: lat/lng, mounting height (estimate if unknown), pole/junction ID
- Orientation: heading/azimuth (0–360°), tilt, focal length / H+V FOV
- Homography matrix from ≥4–6 ground control points — operator clicks points in
  a camera frame, matches them on the map (road edges, crossings, lane markings)
- PTZ cameras: one calibration **per preset**; invalid when PTZ moves
- Re-validation date (poles get knocked, cameras shift)

**VLM assist:** Qwen auto-suggests GCPs (lane markings, crosswalk corners, road
edges) and a structured scene description ("faces north-east, covers 2 approach
arms + footpath"); operator confirms. Periodic re-description catches camera
drift/obstruction → camera-health Event.

**Products:**

- Coverage polygons (GeoJSON) + direction wedges on the existing map
- Gap analysis: unmonitored arms, blind spots, overlapping coverage
- Queryable "which camera covers approach X of junction Y"

**Cost:** mostly manpower, ~15–30 cameras/day/operator with a good calibration
UI. No GPU.

---

## Phase 2 — Detection, tracking, trajectory extraction

Per stream (5–10 fps is plenty for traffic):

1. Decode RTSP (or replay recordings for backfill)
2. Vehicle detection — YOLO COCO classes (car/bus/truck/motorcycle/bicycle +
   person for crowd use cases)
3. Multi-object tracking — ByteTrack or BoT-SORT → per-vehicle track IDs
4. Project each track's ground point through the homography → trajectory in
   metres / lat-lng
5. Smooth + attribute: speed, direction, class, lane/approach via calibrated
   zone polygons

**Accuracy gates before trusting outputs:** counts within ±10% of manual counts,
speed within ±10%, position error ≤2 m mid-frame. Validate 2–3 h of footage per
pilot camera against hand counts.

---

## Phase 3 — Intelligence products (value/effort order)

1. **Turning movement counts** — per junction/approach/movement/class, in
   5/15-min bins. The most-used city-planning dataset.
2. **Speed + congestion index** per approach; sustained-speed-drop alerts → VMS
   Events.
3. **Signal queue lengths** — stopped vehicles in calibrated queue zones per
   approach per cycle.
4. **Corridor travel time** — trajectory matching across adjacent cameras
   (plate-free: class+appearance+time-window re-id, or flow conservation) →
   segment travel times + corridor congestion map.
5. **Incident/anomaly detection** — stopped vehicle, wrong-way, queue spillback
   → Events with clip + snapshot through the existing review queue.
6. **Crowd detection** — person counts for the metric; density model or VLM
   scene check for ambiguous scenes → crowd-density events.
7. **OD matrices & flow maps** — aggregate origin→destination flows for
   planning studies and signal retiming.
8. **Near-miss / road-safety heatmaps** (later) — trajectory conflict analysis.

**VLM role (Qwen on airawat):** event-triggered only. Verify/classify raised
incidents, generate captions stored on Events, auto-QA a sample of
primary-model detections, natural-language event search
("wrong-way truck at Parmat crossing last Tuesday"). Rate-limit per camera so
one incident can't flood it. Run in shadow mode until throughput/latency are
measured on the real endpoint. Backfill jobs off-peak.

---

## Phase 4 — Data & system architecture (fits current stack)

- **Storage:** PostGIS — `camera_calibration`, track segments, `flow_count_5min`
  partitioned by day (TimescaleDB if volume justifies). Ward/zone rollups reuse
  existing geography.
- **Compute:** reduced FPS + ROI crops. Rough sizing: one mid-range GPU ≈ 8–16
  traffic streams. Central first; edge only if bandwidth forces it.
- **Privacy:** counts/flows retained indefinitely; raw trajectories retained
  30–90 days; no plates/faces by default; access via existing audit trail.
- **UI additions:** coverage wedges + gap overlay; flow/congestion heat layer;
  per-junction dashboards; calibration tool; trajectory replay.
- **Planning outputs:** CSV/GeoJSON exports; optional SUMO simulation later for
  what-if corridor/signal planning.

---

## Phase 5 — Pilot & rollout

- **Pilot:** one busy signalised junction fully covered (3–4 cameras) + one
  corridor pair for travel-time. Backfill from recordings first, then live.
- **Gates to scale:** count ±10%, speed ±10%, calibration survives 2 weeks, ops
  accept alert quality.
- **Then:** ward-by-ward coverage mapping citywide; models scale behind it.

**Known pitfalls (Kanpur context):**

- Low mounting at many junctions limits georeferencing range — fine for
  counts/queues, weaker for long-range speed.
- PTZ movement breaks calibration — lock presets or auto-recalibrate.
- Night IR and monsoon rain need validation, not assumptions.

---

## Directory strategy

Experiments/prototyping live OUTSIDE the GovVMS repo:

- `~/dev/traffic-intel-pilot/` — calibration prototypes, model experiments,
  sample clips, notebooks/scripts, this plan.
- Keep the GovVMS tree clean (an active security-closure agent is committing
  there; no stray files, no big weights/videos in git, different stack —
  Python CV vs Fastify/React).
- Graduate validated results into GovVMS later as `services/analytics` +
  `Camera` calibration schema + web overlays, behind clean commits.

---

## Open decisions for owner

1. Pilot junction + corridor picks (busiest ward?)
2. Trajectory retention window (privacy tradeoff)
3. Central GPU vs edge analytics
4. Crowd analytics in v1 scope or vehicles-first
5. Qwen endpoint URL + measured throughput for the VLM assist layer
6. Whether calibration UI + schema is the first build task queued to the coding
   agent
