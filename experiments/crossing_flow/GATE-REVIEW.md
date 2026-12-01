# IIT GATE BOX2 proposal-gate review log

_Status: calibration-derived proposal; no human approval and no traffic-count accuracy established. VLM output is review assistance, not ground truth._

## What the human needs to verify

1. Each physical gate crosses the carriageway/lane paths whose vehicles should be counted, not buildings, parking, or footpath.
2. The gate spans the intended measurement area; clipped/off-screen endpoints are not silently treated as covering unseen lanes.
3. Green entry arrows point toward the actual junction and orange exit arrows point away from it.
4. Paired lines are separated by 8 px only for display. `data-source-*` in the SVG preserves the unchanged physical geometry used by the analyzer.

Dashed lines are hysteresis guides. They are not extra gates or traffic movements.

## Review 1 — original overlapping overlay

- Model: `kimi-k2.6`; transport: Airawat OpenAI-compatible gateway.
- Result: successful response in 17.8 s; finish=`stop`; 2,636 total tokens.
- Artifact: `iit_gate_gate_review_vlm_response_original.json` in the local research scratch package.
- Main Road: **PARTIAL**. The solid line appeared to cross asphalt near parked motorcycles. Entry label/direction was hidden/illegible. Endpoints needed review.
- NH34@318: **PARTIAL**. The line crossed lower-right asphalt but might not cover the full intended lanes and ran beyond the image. Entry direction was not resolvable.
- Display finding: entry/exit lines had identical coordinates and orange obscured green; arrows were too small.

## Review 2 — separated directions and larger labels

- Model: `kimi-k2.6`; result in 10.1 s; finish=`stop`; 2,159 total tokens.
- Artifact: `iit_gate_gate_review_vlm_response_clear.json` in the local research scratch package.
- Main Road: **ALIGNED** according to the VLM. Lines crossed asphalt; green entry looked toward the foreground junction and orange exit away up the road. Human must still confirm the right roadside endpoints and real junction direction.
- NH34@318: **PARTIAL**. Lines crossed visible asphalt but extended beyond the right image edge. The VLM could not resolve the labels/arrows, which were placed at an off-screen full-segment midpoint.
- Display finding: placement must use the visible portion of the segment, not the off-screen full-segment midpoint. This does not require changing physical gate coordinates.

## Review 3 — visible-placement final overlay

- Model: `kimi-k2.6`; result in 12.2 s; finish=`stop`; 2,218 total tokens.
- Artifact: `iit_gate_gate_review_vlm_response_final.json` in the local research scratch package.
- Main Road: **ALIGNED** according to the VLM. Lines crossed asphalt; green entered toward the foreground junction and orange exited up-road. Human caution remained for the right roadside endpoint.
- NH34@318: **ALIGNED** according to the VLM. Lines crossed visible asphalt; green entered down-left toward the junction and orange exited up-right.
- The final placement uses the visible segment only for annotation placement. Full line geometry and analyzer behavior are unchanged.

## Current decision and next evidence

Both VLM reviews of the final overlay are `ALIGNED`, supporting use of the proposal in engineering experiments. This is not an independent geometry-certification result: NH34 extends off-screen, so coverage of unseen lanes must remain unknown rather than assumed. The proposal remains unsuitable for operational counts until the underlying video events are reviewed.

The next evidence is a clean, frozen evaluation window and VLM-assisted, human-reviewed crossing/turn ground truth. Any physical endpoint change requires a new config version and a fresh deterministic smoke run; counts from previous versions are not interchangeable.

## Box4 NH34 coverage and matched-time gate

A four-view VLM comparison found Box4 was the only useful candidate for the NH34/Mandhana continuation off-screen in BOX2. BOX1 faced the campus side; the sampled PTZ view was too tight. Exact spatial overlap was marked unproven from old census stills, so matched-time evaluation frames were required.

On the matched Box4 evaluation frame, two calibration-derived radial candidates were both judged **WRONG**: they crossed shoulder/parked-motorcycle areas instead of moving-lane asphalt. This is a direct example of why Box4's marginal homography must not place production gates automatically.

An image-space VLM proposal at scaled coordinates `[661,399] → [1018,503]` was scaled to `[991.5,598.5] → [1527.0,754.5]` in the original 1920×1080 frame. A separate rendering/review of that exact line returned **ALIGNED**: finite visible moving-lane asphalt, approximately perpendicular to traffic, green down-left entry and orange up-right exit. Coverage is limited to that finite segment; unseen lanes remain unknown.

Box4 is therefore usable as an independent NH34 engineering view, not as permission to add BOX2 and Box4 counts. Turns spanning cameras remain `cross_camera_incomplete` unless a separately reviewed association exists.

## Capture-quality caution for the first matched candidate

FFprobe duration alone was insufficient to validate the matched candidate. Existing E1/OpenCV decoded only 1,587 frames from the BOX2 source segment and 1,285 from Box4, despite nominal durations of about five minutes each and numerous H.264 decode warnings. Wall-open plus decoded-frame-index timestamps therefore cannot establish matched observation times. Normalized clips were retained for engineering comparison with actual decoded frame counts and warnings, but capture completeness and count-accuracy acceptance remain failed.
