# IRC-based junction inventory framework

_Adopted 2026-11-05 as the governing parameter set for all traffic-intel work
(camera profiles, census, calibration QA, junction rollups). Source: owner's
framework message 2026-11-05._

## ⚠ Verification caveat

Clause numbers are **unverified** — the owner explicitly said so. Governing-code
groupings below are the owner's mapping. Before any parameter is used in a
formal audit document, check the clause against the actual gazette text.
IRC:92 covers interchanges only; the at-grade junction list draws on the code
family below.

**Governing codes:** SP:41 (at-grade junctions) · IRC:92 and SP:90 (interchanges,
grade separators) · IRC:86 and SP:118 (urban geometry, streets) · IRC:103 and
SP:117 (pedestrians, universal access) · IRC:35 (markings) · IRC:67 (signs) ·
IRC:93 (signals) · IRC:SP:12 (parking) · IRC:SP:43 (low-cost traffic management) ·
IRC:99 (speed breakers) · IRC:SP:55 (work zones) · IRC:98 (utilities) ·
IRC:106 (capacity).

## Extraction key — every parameter carries a source class

| Key | Needs | How we get it |
|---|---|---|
| F | single frame | VLM pass (census re-profile) or segmentation |
| C | calibrated geometry | homography pass (pilot: `calibration/`), C-items unlock per camera only after its H is verified |
| V | video / tracking | E1+ pipeline outputs (tracks, dwell, motion) |
| S | survey / drawings | field survey or municipal drawings — outside camera scope, flag as operator work |
| L | lookup / policy | signal timings, posted limits registry, enforcement inventory — desk/operator lookup |

Any F item that is occluded or low-res gets `"partial"` appended to the value
confidence (recorded as `state: "present"` with `confidence: "low"` per the
field envelope, see schema).

## Data model — four levels

```
junction ── arm ── camera_view ── element (crossing, island, bay, sign, ...)
```

- `camera_view` is what a VLM/detector can report. `junction` and `arm` values
  are **merged** across views; a camera NEVER emits "absent" for the junction —
  only `not_visible` for what it cannot see.
- **State vocabulary (per field):** `present | absent | not_visible | unknown`
  - Merge rule: **present beats not_visible**. `absent` is allowed only when at
    least one camera that covers that spot reports it empty — tracked via
    arm/camera coverage mapping, not assumed.
  - The old prompt bug this kills: `crosswalk_visible: false` meant "this camera
    can't see a crosswalk", not "the junction has none". `not_visible` exists
    precisely for this.
- **Field envelope** (every normalized inventory observation):
  `{value, state, source_camera, confidence, capture_time, evidence_frame}`.
  `source` records the extraction class. Normalization adds the camera/frame provenance
  to each observation; the raw VLM response does not invent it separately for every field.
  Machine-readable inventory schema: `irc/junction_inventory.schema.json`.
- **Raw camera-profile contract:** `irc/camera_profile.schema.json`, enforced by
  `profile_validation.py` before `step3_profile.py` records `status: ok`. This is structural
  validity, not visual approval. Confidence is always `high|med|low`; present observations
  require a non-null value; absent/not_visible observations omit value. Unknown items are
  omitted. GCPs use integer pixels in the source frame, never normalized fractions.
  Frame dimensions are recorded with the raw result; fewer than six GCPs is valid when
  the image lacks reliable fixed landmarks. Contract-valid profiles remain review-pending.

## Parameter groups A–N

Full parameter list with units and source classes lives in
`irc/junction_inventory.schema.json` (groups as keys, item IDs A1…M5). Summary
of what the **existing** census prompt already covered (~20 items, coarse):
kind (A1), arm count (A2), lanes / divided / median_type (B1, B2, B8),
service lane (B11), footpath + crosswalk presence/condition (D1, D3, D7, D11),
signal presence (G6), marking quality (F20), parking flag (H5), fixed objects
(M2, H7). Everything else in F, G, I, K and the metric items in B, C, D is NEW.

## Derived indicators (group N) — computed in the rollup, never asked of a VLM

- Effective carriageway width = B3 − H6 − I5/H7 lane loss
- Effective footpath width = D2 − H7 − D19
- Crosswalk compliance score ← D7, D11, D12, D13
- Marking condition index ← F1–F20
- Sight-distance risk flag ← K1, K2
- Conflict-point count ← A1, B6, B9
- Inventory completeness = share of fields at present/absent vs unknown, per junction

## How this lands across the pilot phases

| Phase | Touch point |
|---|---|
| 1 census | `irc/irc_profile_prompt.txt` replaces `census_prompt.txt`; re-profile pass extracts **F items only**, one observation set per camera view. Frames already on disk in `census/frames/` — no re-capture needed. |
| 1 rollup | New `irc_rollup.py` (to build): merge camera observations → arm → junction per the merge rule; emits junction inventory JSON + completeness metric. Junction grouping from `analytics.sqlite` (`sites`, `site_arms`, `cameras.vms_id`). |
| 2 calibration | C-item unlock gate: per camera, when its H is verified, that camera's C-items become measurable. Pole/corner/slip-lane metrics (B3, C1, C2, C7…) come off homography, not the VLM. |
| E1+ tracking | V-items (D12, D18, H3, H5 historically, E4 intrusion, C10 weaving) = aggregates over track outputs. Wire as post-hoc indicators, not gates. |
| Ops | S and L items = an operator worklist (`calibration/operator_queue.csv` pattern). Never block pipeline work on them. |

## Standing rules

- The audit verdicts, summaries and planning numbers all cite item IDs (e.g.
  "D11 = faded"); the full IRC text lookup is the operator's job.
- Night frames use the same prompt/state vocabulary but are a **separate pass
  and gate** (per owner call 2026-10-30; F21 and I6 only make sense at night anyway).
- Marking condition (F-group) flickers frame to frame — a junction's F-items
  should be median-of-N-frames, not single-frame verdicts. Target: reuse the
  existing day/night + census frames for N≥3 per camera where available.
