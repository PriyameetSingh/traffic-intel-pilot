# IITK Gate 3D Digital-Twin and Kanpur Expansion Plan

_Status: proposed plan; 2026-12-09._

## Feasibility

**Yes—IITK Gate is a good pilot.** The right target is a **camera-calibrated 2.5D/3D digital-twin replay**:

- Real road, crossing and lane geometry in a 3D scene.
- 3D vehicle/pedestrian avatars driven by actual camera tracks.
- Synchronized video, analytics, charts and CSV downloads.
- Offline HTML replay first; live camera mode later.

This is achievable with our existing cameras and map data. **A complete, metrically accurate 3D reconstruction is not.** Fixed CCTV primarily observes the road plane; occluded areas, object heights and unseen arms cannot be recovered reliably.

The [LinkedIn example](https://www.linkedin.com/posts/mehranmazari_gptastra-openai-anthropic-activity-7535847476126384128-WO0n) is a useful **visualization reference**. The post does not provide evidence of geometric or traffic-count accuracy, so we should not treat “AI-generated 3D reconstruction” as the measurement engine.

## What you already have

The IITK work provides a substantial foundation:

- Thirty minutes of BOX2 and Box4 source video.
- YOLO/UVH detection, ByteTrack tracking and reproducible offline replay.
- Finite entry/exit gates, crossing events, incomplete-track handling and telemetry.
- Five-minute arm-flow and 15-minute turn-flow CSVs.
- A local verification portal with video, detections, zones and review exports.

Important gaps:

- Current tracks and gates are **image-space**, not validated world-coordinate trajectories.
- No 3D junction model currently exists.
- The **4,693 full-window crossing events are proposals**, not accepted traffic counts.
- Only approximately the first 302 seconds have VLM-silver review—207 observed and 25 ambiguous events—and human adjudication remains pending.
- BOX2 has a 23.852-second reconnect interval; both cameras have clock-alignment issues.
- Camera identities are not associated across BOX2/Box4, so their NH34 counts cannot simply be added.
- IITK’s current map extract has no mapped crossings or signals: `geo/site_features.json` contains `crossings: []` and `signals: []`.

Therefore: **build the viewer using the existing tracks, but label its numbers “proposal analytics” until validation passes.**

## Do we need to collect 360° footage?

| Desired result | Field visit? | 360° footage? |
|---|---|---|
| Visually convincing IITK demo | Not initially | No |
| Valid road-plane positions and traffic analytics | Strongly recommended | No |
| Photorealistic surroundings | Optional | Useful, but insufficient alone |
| Complete geometry of occluded/unseen areas | Additional views required | Usually insufficient alone |

For the operational pilot, prioritize a **short ground survey**, not a panoramic-video exercise:

1. Measure crossing widths, lane widths, stop-line positions and a few fixed road features.
2. Record approximately **6–10 visible, non-collinear ground-control points per camera view**.
3. Document blind spots, overlapping views and relevant signal phases.
4. Record camera mounting height if recovering full camera pose rather than just a ground-plane homography.

**360° imagery is not automatically 3D.** A rotating panorama captures appearance, not reliable scale or depth. Photogrammetric reconstruction needs overlapping views taken from different positions plus surveyed scale/ground control; LiDAR is another option but unnecessary for the first twin.

## Proposed architecture

```mermaid
flowchart LR
    A[Existing VMS clips or RTSP] --> B[Detection and ByteTrack]
    B --> C[Finite gates and crossing events]
    C --> D[Pixel-to-ground projection]
    E[OSM plus surveyed corrections] --> F[Metric junction model]
    G[Per-camera calibration] --> D
    D --> H[Versioned tracks and events]
    F --> I[Three.js 3D scene]
    H --> I
    H --> J[Occupancy, flows, directions and CSV]
    I --> K[Offline replay or local live dashboard]
    J --> K
    H --> L[SUMO what-if scenarios]
    L --> M[Clearly separate simulation layer]
```

Key decisions:

- Keep the existing detector/tracker/event pipeline; do not invoke a VLM on every frame.
- Use a **local metre-based coordinate system** for each junction, with geographic references.
- Project each object’s observed ground-contact point through its camera calibration.
- Animate generic class-based 3D models; do not claim exact vehicle makes, heights or shapes.
- Retain synchronized source-video evidence for every track and event.
- Mark states explicitly as **observed**, **inferred**, **simulated**, or **unknown**.
- Never generate vehicles inside camera gaps or invisible areas.

## IITK Gate implementation plan

### Phase 1 — Trustworthy pilot inputs

- Reuse the current thirty-minute package for development.
- Create a fresh, clean evaluation window with accurate timestamps and complete required-arm coverage.
- Identify whether existing cameras cover the third arm sufficiently; otherwise record that arm as unobserved or add a temporary camera.
- Adjudicate the existing 232-row first-five-minute review queue for detector diagnostics.
- Produce human ground truth from continuous video for the selected acceptance window—not only 1 Hz contact sheets.
- Resolve camera calibration exports and validate image-to-ground projection independently.

### Phase 2 — Junction geometry and 3D viewer

Create:

- Road/arm polygons, lane centerlines, crossing polygons, stop lines and directional gates.
- A versioned `junction.geojson` or equivalent scene contract.
- OBJ/glTF scene assets and camera-calibration JSON.
- A Three.js viewer with orbit/top/camera views.
- Playback, scrubbing, speed controls and source-video picture-in-picture.
- Selection linkage: clicking a vehicle, chart point or event reveals its source-video interval.

The first scene can be intentionally schematic. Buildings, trees and textures should not delay the operational geometry.

### Phase 3 — Reference-equivalent analytics

| Reference metric | Deterministic implementation |
|---|---|
| Crossing occupancy | Visible tracked objects inside an approved crossing polygon; include instantaneous count and object-seconds |
| Midpoint passage | One signed crossing of the crossing’s midline per track/direction |
| Cumulative volume | Deduplicated crossing-gate events, aggregated in 5/15-minute bins |
| Directional splits | Confirmed entry versus exit events; not inferred from object presence |
| Turning movements | Ordered entry-arm and exit-arm events with complete coverage |
| Data quality | Camera gaps, stale calibration, occlusion, incomplete tracks and unknown coverage |

Provide offline downloads for tracks, crossing events, occupancy intervals and aggregate CSVs. Offline replay can be packaged as local HTML assets; live mode should use a localhost/read-only API rather than uploading video externally.

### Phase 4 — Acceptance gates

Retain our established project gates:

- **Coverage:** at least 99% usable scheduled-frame coverage for an operational counting window.
- **E2:** per-arm count error within ±10% in declared bins.
- **E3:** per-movement count error within ±10%, with sufficient reviewed support.
- **Geometry:** at most 2 m position error at declared verification points.
- **Live shadow mode:** no unbounded queue or restart, with the proposed p95 observation-lag target of two seconds.
- Separate results for day, night-IR, congestion and supported object classes.
- UVH vehicle output and person output require separate validation; neither current detector supplies the complete required vocabulary alone.

**The 3D visualization does not get its own accuracy exemption:** its trajectories must come from the same validated observations as the dashboard.

### Phase 5 — Actual traffic simulation

After observed counts and turns pass:

- Build a SUMO network from the verified geometry.
- Supply observed demand, turning ratios, signal timings and vehicle-class composition.
- Calibrate on one period and evaluate against a held-out period.
- Display SUMO vehicles in the same viewer, but under a distinct **SIMULATED** mode.
- Only then evaluate signal-timing, lane-allocation or crossing-design changes.

Observed replay and what-if simulation are separate products; neither should overwrite the other.

## Expansion across Kanpur

Use staged qualification rather than immediately building a citywide 3D world:

1. **IITK Gate:** complete the vertical slice.
2. **Two contrasting junctions:** for example, Saket Nagar for geometry transfer and Allenganj for camera/site transfer.
3. **Ten representative junctions:** different camera angles, congestion, night performance, fixed/PTZ views and lane layouts.
4. **Remaining qualified junctions:** prioritize corridors and operational value.

For every junction, automate a repeatable onboarding checklist:

- Fixed-view/PTZ-preset identity and camera-health assessment.
- Arm and crossing coverage map, including blind spots and overlaps.
- Calibration plus rendered residual evidence.
- Versioned gates/zones and reviewer approval.
- Small held-out count/position benchmark.
- Multi-stream compute and storage measurement.
- Recalibration trigger after camera movement or scene changes.

Do not budget citywide compute from the current offline FPS. Measure complete `decode → detect → track → project → events → storage` concurrency on the deployment server. Likewise, derive cost from measured **setup hours per junction, human-review hours per camera-hour and GPU/system resources per stream**, not from the visual demo.

## Recommended first milestone

**Release A:** an offline IITK Gate 3D replay using existing tracks, explicitly labelled **proposal analytics**.  
**Release B:** the same product promoted to an operational twin only after geometry, human-truth, coverage and count gates pass.

The immediate priorities are **third-arm coverage, ground calibration, human-reviewed truth and the 3D viewer**. A 360° capture is optional visual enhancement—not the critical path.
