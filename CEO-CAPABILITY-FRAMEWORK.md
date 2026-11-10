# CEO Capability Framework — reference notes

_Captured 2026-11-03 from CEO message + linked strategy doc. For future planning/reference._

Source doc: https://docs.google.com/document/d/12DwhFFOCZXG4kIksCfIg02DAEPRe7Um1N1CmJ1qYZn8/edit?usp=sharing
("VMS | AI SAFETY INTELLIGENCE — From CCTV Video Management to AI-Powered Safety Intelligence", 3 Nov 2026)

## The vision statement
Evolve: Video Management System → Scene Intelligence → Mobility Intelligence → Safety Intelligence → Predictive Urban Operations.

## Capability layers (A–I)

| Layer | What we can identify | Examples |
|---|---|---|
| A. Scene understanding | Road type, junction, sidewalks, buildings, vegetation, flyovers, metro structures | Residential street, major junction, commercial corridor |
| B. Infrastructure inventory | Lanes, dividers, crosswalks, signals, signs, streetlights, drains, barricades | Zebra crossing, median, U-turn opening, construction barrier |
| C. Object detection | Cars, buses, trucks, two-wheelers, bicycles, people, animals, debris | 12 cars, 8 pedestrians, one obstruction |
| D. Object tracking | Moving vs stationary, direction, path, stops, turns | Vehicle northbound, person crossing road |
| E. Behaviour understanding | Parking, illegal turns, lane changes, pedestrian conflicts | Vehicle stopping on crosswalk, wrong-way two-wheeler |
| F. Geospatial measurements | Speed, distance, occupancy, queue length, congestion | 45 km/h vehicle, 80 m queue |
| G. Environmental changes | Road damage, flooding, new barriers, blocked visibility | New pothole, waterlogging, fallen tree |
| H. Safety intelligence | Collisions, near misses, unsafe interactions, emerging risks | Pedestrian & vehicle on collision paths |
| I. Urban intelligence | Land use, road utilization, infrastructure condition, area-level risk | High-risk school zone, recurrent junction congestion |

## Prioritized capability list (CEO)

| Capability | Prerequisite | Complexity | Priority |
|---|---|---|---|
| Vehicle/person counts | Detection + tracking | Low | P1 |
| Moving vs stationary | Tracking | Low | P1 |
| Image-relative movement direction | Tracking | Low | P1 |
| Turns and trajectories | Tracking + road-arm mapping | Medium | P1 |
| Traffic density & queue formation | Tracking + road regions | Medium | P1 |
| Roadside building/infrastructure inventory | VLM + segmentation | Medium | P1 |
| Persistent obstructions | Scene segmentation + temporal comparison | Medium | P1 |
| Wrong-way movement | Tracking + permitted road direction | Medium | P2 |
| Crosswalk obstruction | Tracking + crosswalk polygon | Medium | P2 |
| Road closure detection | Scene-change detection + road topology | Medium | P2 |
| Vehicle speed in km/h | Metric calibration + tracking | High | P2 |
| Illegal parking | Tracking + parking rules | Medium | P2 |
| Road surface deterioration | High-quality imagery + specialist model | High | P3 |
| Near-miss detection | Accurate trajectories + calibration | High | P3 |
| Collision-risk prediction | Validated models + historical observations | High | P3 |

## Model mapping (CEO + strategy doc)

Scene description → Qwen-VL family / VLMs on sampled frames · Roads/sidewalks/buildings/vegetation → SegFormer, Mask2Former · Crosswalks/lane markings/dividers → SegFormer variants, lane-detection nets, SAM 2 · Bridges/metro pillars/signboards → Grounding DINO, SAM 2, VLM · Building type → VLM, CLIP/SigLIP + GIS verification · Vehicle/pedestrian detection → YOLO11/YOLO26, RT-DETR · Vehicle type → fine-tuned detector · Tracking → ByteTrack, BoT-SORT, OC-SORT · Parked vs moving → tracker + temporal FSM · Movement direction → vectors + road geometry · Turning movement → trajectories + road-arm zones · Wrong-way → trajectory + permitted direction (rule engine) · Speed → homography/camera calibration + tracking · Congestion/queues → tracks + road polygons analytics

Strategy doc also recommends: Depth Anything V2 / Metric3D as supplementary depth cues; NVIDIA DeepStream for deployment; hybrid division (VLMs for semantics, detectors/trackers for per-frame, classical geometry for speed/rules, temporal models only once histories are trustworthy).

## Mapping onto our experiment ladder

- A–D ≈ our Phase 1 census + E0–E3 (already producing counts, arm attribution, directions, turns at IIT GATE).
- E–F ≈ E4/E5 + rule engine additions (P2).
- G–H = P3 specialist work (needs specialist models + monsoon/close-view data).
- I = Phase 4 longitudinal products.

## Our flagged caveats (reply guidance, keep attached)

1. **Speed in km/h**: current H fits are congestion-grade (median 0.3–1 m ground error); defensible speed needs priority-camera refits + ongoing drift checks (PTZ moves invalidate instantly). Calibration *maintenance* is a recurring cost, not one-time.
2. **Vehicle type**: stock COCO cannot label Kanpur's mix (autos misread as car/truck; two-wheelers lumped as motorcycle). E1 audit measures the auto-vs-car confusion rate = the fine-tune trigger.
3. **Road damage P3 geometry caveat**: RDD2022 is dashcam POV; pole-mounted ~13 m oblique junction cams make potholes ~10 px and occluded — restrict to steep down-looking cams or accept "severe damage only."
4. **Waterlogging**: right approach (segmentation + temporal persistence), but needs monsoon-season footage banked first; oblique views underestimate extent.
5. **Unusual behaviour**: split into explainable rules (wrong-way via arm topology — cheap, do early) vs anomaly/action-recognition research tail (defer; high false-alarm literature). Route candidates through VLM-verify-before-operator.
6. **Fleet reliability missing from all layers**: 50–60% of cameras offline at any time. Camera health/uptime is a first-class metric; repair worklists + gap analysis are the cheapest capital-planning byproducts.
7. **Expectation management**: doc figures (scene graph, architecture) are conceptual, not deployed reality — keep that framing in executive settings.
8. **Audit-before-present**: per strategy doc §10 — complete E1 detection audit + E2 count validation (±10%) before presenting counts as accurate; include night/adverse-weather gates.

## Standing next-evidence items
- E1 detection audit (running) → gate ≥90/85 P/R + auto-confusion number.
- E2 per-arm counts vs VLM-assisted ground truth, ±10%.
- Then demo-ready: turning movement counts + queue length at IIT GATE TIRAHA (P1 showcase).
