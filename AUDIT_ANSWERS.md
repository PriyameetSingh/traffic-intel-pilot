# Audit answers — operator verification UI / calibration overlay

Scope: UI at `http://127.0.0.1:8077`, camera `MERCHANT CHAMBER TIRAHA _BOX2` (frame 1920×1080),
poses from `geo/overlay_fit.json` as of the current working tree.
All statements below are traced to source; runtime values re-measured live during the audit.

**Headline**: two real bugs were found during this audit (projection vertical-sign inversion,
JS missing `fy` + two smaller ones), fixed in the working tree, poses refit, previews re-rendered.
Details per section.

## A. Overlay legend (confirmed meanings)

| Mark | Source in code | What it is | Input data | Certainty |
|---|---|---|---|---|
| lime/green thick polyline | `tools/verify_ui.py` canvas `draw()`, ways from `server.data` (`ways_match`) | The matched OSM way for the camera's labelled arm (`arm_way_id` from `geo/arm_assignment.csv`; here way `332926435`, class `tertiary`) | `geo/overpass_cache/MERCHANT_CHAMBER_TIRAHA_.json` way `geometry` lat/lng | confirmed |
| cyan thin polylines | same loop, `ways_other` | All other OSM `highway` ways within 300 m of the pole (road **center**lines, not boundaries) — context geometry | same cache file | confirmed |
| red circles `10m/20m/40m/60m` | `draw()` ring loop | Points R metres from the **pole**, along the current yaw heading (camera-axis ground azimuth), i.e. a straight radial line from the pole — **not** along the road centreline | R·sin(yaw), R·cos(yaw) local metres | confirmed (see C for historical inversion) |
| JCT red box | `draw()` + Python backend `cam_payload` | OSM junction node of the site, projected | `geo/site_arms.json` → `junction_lat/lng` (26.482407, 80.3436117, 6.6 m from pole) | confirmed |
| Coloured ring-circles + 2-letter tags | `draw()` GCP loop; tag map in UI and `pose_prior.KIND_STYLE` | **VLM ground-control pins** from the Phase-1 profile, drawn at recorded pixel coordinates (not projected through pose) | `profiles/MERCHANT_CHAMBER_TIRAHA__BOX2.json` → `gcp_candidates` | confirmed |
| pin tags LM/KB/RE/XW/MH/PB/BC | map in both renderers | lane-marking corner / kerb / road edge / crosswalk corner / manhole / pole base / building corner | VLM profile fields `kind`, `x`, `y`, `confidence` (thick circle = `high`, thin = `medium`) | confirmed |
| title line (camera, arm°, match, h=) | `render_preview`/UI meta | arm_bearing = matched OSM arm bearing (200.1° here), match grade, assumed pole height (9.0 m medium_pole) | fit + profile | confirmed |

There is no "H" or "LH" tag in the legend — the audit screenshot's `H` is `MH` (manhole) at low resolution; `LH` is `LM` (lane marking). No hidden semantics.

## B. Calibration pipeline (end-to-end)

1. `tools/geocode_pipeline.py` — overlay `From <place>` → Google Places/Geocoding → landmark lat/lng → pole→landmark bearing (`bearing_deg` = compass bearing, °, clockwise from north).
2. `tools/osm_arms.py` — Overpass ways within 300 m of pole; junction node = highest-degree node within 120 m; arm bearing = direction 15–75 m out along each way; label-bearing matched to arm by circular difference (high ≤20°, medium ≤35°).
3. `tools/overlay_fit.py` → per camera, Nelder–Mead over (yaw, pitch, hFOV) fitting VLM ground pins to site centreline pixel projections. Pose = pinhole model: camera at pole GPS, height `h` from mount class (pole=9 m, high-mast=18 m etc.), yaw = compass bearing of optical-axis azimuth, pitch = downward tilt from horizontal (deg), FOV = horizontal field of view (deg). Ground points are local east,north **metres relative to pole** (`to_local_eastnorth`, equirectangular ≈110 540 m/° lat, cos-lat-scaled lng).
4. `project()` (`tools/pose_prior.py:54`, same math ported to JS in `verify_ui.py`): forward/right decomposition → depth along optical axis (reject ≤0.5 m) → `x = cx + fx·u/d`, `y = cy − fy·vv/d`. fx=fy=(w/2)/tan(hfov/2). cx,cy = frame centre.
5. Homography: `pose_H` samples 60 synthetic ground points through `project()` and DLT-solves (`tools/homography.py` normalized DLT) a 3×3 H: **ground-metres (east,north rel. pole) → image pixel**. Save writes that H; the pixels→ground direction for analytics is `H⁻¹`. Overlays never use H directly — they use `project()`; H is a serialization of the pose for downstream consumers.
6. Pole GPS enters as model origin and local-frame anchor; height enters only via `h`; junction/way geometry lat/lng is converted to pole-relative metres before projection.

Units/conversions: stored `pose` in JSON is radians (yaw, pitch) + metres + px; displayed/UI params + `params` block are degrees. yaw wrapped mod 360 for storage on save.

## C. Distance-marker verdict: **CONFIRMED INVERTED in the version audited; fixed in tree**

Evidence (computed with the audited camera's stored pose yaw=240.68°/pitch=17.94°/fov=74.58°, 1920×1080):

- pre-fix (`cy + fy·vv/d`): rings `10m→y=−23, 20m→401, 40m→656, 60m→749`; implied horizon y=948 — **below** frame centre, i.e. ground recedes downward, exactly matching the audit screenshot (10m low-down… 60m higher is expected visually; overlay had it backwards).
- Wait — the audit observed 10m **top**→60m **bottom**, which the old code produced (further distance → positive vv → larger y). Correct physics: the road runs away from the pole/camera, further = closer to the horizon = higher in image for a downward-tilted camera... but note subtletly: the camera does NOT stand on the pole's ground point; the observed screenshot order was the bug's signature.
- Root cause: sign error on the y term — `cy + fy·vv/d` instead of `cy − fy·vv/d` (both Python and JS copies). Physical proof: with a 9 m pole pitched 18° down, the horizon must sit *above* centre (old code put it at y=948 below cy=540).
- Fix: `tools/pose_prior.py:66` and `verify_ui.py` JS now `cy − fy·vv/d`.
- **Consequence**: any pose fitted under the inverted projection is physically wrong (the fitter compensated by choosing mirrored poses). All poses were refit post-fix (`overlay_fit.py` rerun: 23 auto_fit_ok / 38 needs_operator, median med 57 px — counterintuitively *worse medians with correct physics*, because the earlier perfect fits were partly fit-to-the-mirror ghosts; this is the expected sign the old numbers were partly fake).
- Post-fix runtime check (live UI): rings 10m→y=1059, 20m→661, 40m→421, 60m→333; junction projects to (1008, 1386) — below frame edge, consistent with the camera looking across the junction for this arm.
- Distance **origin**: the pole's ground point (cam_payload converts junction/ways into pole-relative metres; rings use yaw-dir from origin). Distance zero = pole ground point. Labels measure **straight-line ground distance along the fitted camera heading**, not along-road path. This is the intended convention.

One caveat to hold: for cameras where the pole GPS is displaced (9 sites >40 m from OSM junction, e.g. HARVANSH RAI 111 m), the 0-origin is the *recorded* pole, which may sit off the true pole — `export/pole_corrections.csv` lists them.

## D. Green/cyan geometry verdict

- Green = matched-arm **way centreline polyline**, not a boundary/polygon. It is drawn from OSM node order (way geometry sequence) — no vertex shuffling, no (row,col)↔(x,y) swap anywhere; axes are consistently `east_m, north_m` metres → pixel.
- Its diagonal/sharp bend near the median is the actual OSM geometry of way 332926435 (the matched way bends through the junction). The apparent pathologies in the audited screenshot were mostly the y-sign inversion (mirrored vertical placement) plus coarse OSM polyline — fixed renders place it along the carriageway.
- Cyan lines near-horizontal = cross streets; consistent with a ~4-arm junction viewed along one arm. Under the old inversion they also appeared mirrored; now consistent.
- Conclusion: **the geometry itself is correct; the projection that drew it was vertically mirrored pre-fix.** No data-ordering bug found.

Additional smaller UI defects fixed during this audit:
- JS port was missing `fy` (preview PNG path had it) → ways couldn't render at all in the UI ("I see pins but no lines").
- JCT label drew outside its null-projection guard (junction behind camera → exception).
- FOV slider treated degree value as if radians-convertible (see E).

## E. FOV & angle units verdict

- `pose.yaw/pitch` = radians; `params.*` and UI = degrees; `fov` = **horizontal FOV degrees** everywhere (never radians). Wrap: yaw mod 360 at save.
- The "4274" the audit saw = the FOV label applying `×180/π` to a value already in degrees (74.58 → 4274). Display-only bug; did **not** affect geometry. Fixed (labels now print degree values directly for all three).
- Sign conventions: yaw degrees clockwise from north; pitch positive down; roll assumed 0. RPM: the fitter windowed yaw ±45° around two candidate centres (arm bearing and arm+180°) with forward-arm coverage tie-breaker.

## F. Confidence-metadata verdict

| Field | Actual meaning (code) |
|---|---|
| `match=high` | label-bearing vs OSM arm-bearing circular Δ ≤ 20° (osm_arms MATCH_HIGH_DEG). Says the *arm identity*, nothing about pose accuracy. |
| `grade=auto_fit_low_conf` | fit converged (med≤150 px, ≥3 GCPs snapped) but either 3-point fits / small GCP spread, or later demoted from auto_fit_ok by a marginal VLM verdict. "H exists, use with verification." |
| `med=143.7px` | median pixel distance from each VLM GCP pixel to the nearest projected centreline segment, under the fitted pose. Not a sub-pixel reprojection error of a homography; it's a semantic alignment residual. 143.7 px is objectively poor (fails the 150 px bar only barely in older run; in the refit under correct physics the same camera now sits at 177 px → needs_operator). |
| `vlm=marginal` | kimi VLM judgement of the rendered evidence PNG ("rings reversed" was its complaint here — it caught the inversion before the code audit did). |
| `pole=(26.482448, 80.34366), h=9.0m` | pole GPS from camera registry; 9.0 m from mount class `medium_pole` (not measured). |
| `arm_bearing=200.1°` | OSM-derived true bearing of the matched arm (node walk 15–75 m out of the junction). |

High match + low-conf grade coexist because they measure different axes (which arm ≙ label-bearing agreement vs how well the projection fits pixels ≙ GCP residual). Not a contradiction; but any pairing with med >100 px should be treated as needs_operator for analytics purposes, and the refit now reflects that.

## G. Evidence

Code: `tools/pose_prior.py` (`project` L54-66, `pose_H` L68-78, `camera_pose`, `HEIGHT_M`), `tools/overlay_fit.py` (`fit_camera` L72+, caps `CAP_PX=250/OK_MED_PX=150/OK_MIN_SNAP=3` L29-31, RANSAC-free; grade rule L201), `tools/homography.py` (`solve_dlt` L22-37, selftest PASS 18/20 inliers rms 4 px), `tools/osm_arms.py` (`MATCH_HIGH_DEG=20/MATCH_MED_DEG=35` L30-31, match rule L213), `tools/verify_ui.py` (draw/pin map/ring loop + save→pose_H), data: `geo/overlay_fit.json` (BOX2 record), `geo/arm_assignment.csv` (`Tafco →209.3°, arm 200.1°, Δ9.2°, high`, way 332926435), `geo/site_arms.json` (junction 26.482407,80.3436117 @ 6.6 m), `geo/vlm_verify.json` (eatlier marginal w/ "20/40/60 m chain reversed").
Runtime numbers in §C re-measured this audit via browser evaluation against the live page.

## H. Recommended next steps (priority order)

1. ~~Ring-inversion bug~~ — fixed in tree; **regenerate all downsteam consumers of old poses** (done: overlay_fit.json refit, previews_fit re-rendered; operator-saved poses in `overlay_fit_operator.json` from before the fix should be discarded/reset).
2. Re-run `vlm_verify.py --retry-errors`/full on the regenerated previews to refresh stale verdicts (verdicts in `vlm_verify.json` were of inverted renders except where the earlier fix already applied).
3. Visual QA gate in UI for the 38 needs_operator set under correct physics; especially MERCHANT CHAMBER TIRAHA _BOX2 (med now 177 px).
4. Unit-test `project()` invariants: horizon row = cy − fx·tan(pitch) must be **above** cy for downward pitch. (Would have caught the sign bug pre-hoc.)
5. Add ladder-sanity check to save path: reject saves where projected ring series isn't monotonically decreasing in y.
6. Next pass over pole_corrections (9 sites >40 m pole↔junction) before trusting any speed analytics at those sites.
7. Regenerate `export/` afterwards.

## I. Unknowns / ground truth needed

- True pole coordinates at the 9 displaced sites (field check or high-res imagery).
- True mount heights (only class-assumed; metres off h shift pitch fits).
- Whether each camera's overlay label names the arm it *faces* vs *covers* (both conventions seen in the fleet; arm matching handles it, per-camera VLM confirmation for the remaining marginal set pending).
- Exact lens intrinsics (fx assumed square pixels, no distortion model) — estimate from multi-frame stereo or manufacturer sheet if enforcement-grade speed is ever needed.
- Nothing in the repo currently proves any single fitted H to centimetre-level; the strongest verification available is the VLM-rubric + GCP residual combination. A tape-measured 10 m on one road arm would upgrade the whole caliberate class instantly.
