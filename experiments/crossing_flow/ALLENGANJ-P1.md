# Allenganj directional crossing pilot

**December 15, 2026 · P1 in review · Offline UVH26 cold run**

See the [two-quarter source-video review](ALLENGANJ-FULL-SOURCE-REVIEW.md) for gate visibility, independent tally samples and the remaining adjudication. The [first-quarter spot review](ALLENGANJ-VIDEO-REVIEW.md) records the initial visual tally.

The [P0 audit](../junction_eval/ALLENGANJ-REVIEW-WINDOW.md) selected December 9, 13:00–13:30 IST. The three fixed views produced **1,514 proposed entries and 1,800 proposed exits**. These are unverified line crossings. A vehicle can appear once on approach and again on departure. Only the entry column contributes to the proposed arrival total. No unique vehicle, turn, accuracy, PCU or citywide estimate is certified.

## Results and interpretation

| Approach | 13:00–13:15 in / out | 13:15–13:30 in / out | Half-hour in / out | Unknown class | Nearby pairs | Reversals to inspect |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [BOX1 · Rave 3](allenganj/BOX1.json) | 224 / 164 | 202 / 187 | 426 / 351 | 25 | 17 | 4 |
| [BOX2 · Chunni Ganj](allenganj/BOX2.json) | 208 / 417 | 191 / 387 | 399 / 804 | 34 | 41 | 6 |
| [Box4 · Rajeev Petrol Pump](allenganj/Box4.json) | 342 / 324 | 347 / 321 | 689 / 645 | 53 | 29 | 17 |

All 39,578 eligible scheduled frames reconciled with P0. Each of the 36 five-minute direction rows and 12 quarter-hour rows reconciled with the underlying event IDs and raw classes. Two local runs produced byte-identical event logs, diagnostics and count calendars. All six camera quarters have some excluded time. No missing time was extrapolated.

**First review priority is Chunni Ganj.** Outbound proposals exceed inbound proposals by 405 in two consistently asymmetric quarters. Foliage obscures part of the inbound lane. More vehicles may be leaving than arriving on this arm, but the available evidence cannot separate true demand from visibility and tracking errors. Do not force inbound and outbound counts to balance.

### Visual checks

The three candidate lines were chosen on the early daylight previews outside the evaluation period. The fixed views look away from the junction. A contact point moving toward the bottom across a left-to-right line counts as an entry. Each arm has a single candidate camera. The moving PTZ is excluded. The 3D replay calibration and the synthetic network supply no measurements.

- At 13:01, 13:15 and 13:29 host time the lines remained over the same road areas. Parked vehicles encroach on Rave 3, leaves mask part of Chunni Ganj, and trees obscure the left margin of Rajeev Petrol Pump. A reviewer must confirm endpoint coverage, road ownership, direction and visible limits.
- Some legible camera clocks appear about one second behind the host labels. The displays have whole-second precision and parts are obscured. Neither clock drift nor segment joins have independent synchronization evidence. No offset correction or cross-camera association was made.
- A six-second visual spot check around 13:15, sampled before reading the predictions, showed two-wheelers moving in both directions on Rave 3, vehicles moving away on Chunni Ganj, and a bicycle and motorcycles moving away on Rajeev Petrol Pump. The output contains these movements. At 13:15:00.291 on BOX2, tracks 14082 and 14091 propose two exits about two native pixels apart where one white car is visible. This is a likely duplicate. The spot check supplies no accuracy score.
- The diagnostics flag 87 same-direction pairs within 150 ms and 40 native pixels in one segment, and 27 tracks with opposite crossings. These exploratory thresholds identify cases for inspection. A pair can involve two real vehicles. No event was suppressed and no reversal was inferred to be a U-turn.

## Chunni Ganj sensitivity check

The same BOX2 input hashes and unchanged region of interest reproduce 399 entries and 804 exits. Moving both endpoints up 100 native pixels yielded 224 entries and 830 exits. Moving them down 100 yielded 410 entries and 729 exits. The region can clip shifted endpoints, and lines at different depths see different portions of the road. These are stress tests of visibility and geometry. They cannot identify the most accurate line without independent counts.

Of 41 nearby pairs, 15 inbound and 10 outbound pairs had at least three shared frames and median bounding-box intersection over union of at least 0.80. This exploratory screen misses the visually suspicious white car at segment 5, second 59.521. Its two tracks shared four frames with median overlap 0.773. Retain all pairs for review. Even removing one exit from every flagged nearby outbound pair (23) would leave 781 exits against 399 entries. Those flags alone cannot account for the imbalance.

Prioritize a manual tally of inbound vehicles near the foliage and at the line endpoints. Compare against an independent view or on-site tally where the lane is hidden. Keep the original gates frozen until a new evaluation period is reserved. The following diagnostic writes a new local file and leaves the P1 outputs unchanged.

```powershell
python -m experiments.crossing_flow.gate_audit --report local-captures/allenganj-review-window.json --metrics local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ --output local-captures/box2-gate-audit.json
```

## Local review desk

After generating the P1 run below, use FFmpeg and ffprobe to build a fresh private directory.

```powershell
python -m experiments.crossing_flow.review_desk --run local-captures/allenganj-p1-v1 --capture local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE --output local-captures/review-desk
```

Open the generated `index.html` in Chrome or Edge. Keep it with its data.js and clips. Use the camera and case selectors, jump to A and B and check the surrounding footage at reduced speed. Seeking is approximate. Inspect the source if timing or visibility is uncertain. Choose an assessment, enter initials and notes, then export the JSON before closing. Browser storage for local files varies. Draft endpoints use native pixels and remain separate from the frozen configurations. Recounting requires a separate run. The flagged queue includes predictions and cannot establish blind accuracy.

## AI review of the 114 flagged pairs

The review sampled footage around both crossings for every pair, compared the UVH26 boxes and checked ambiguous sequences over longer intervals. Clips were regenerated with decoder preroll to reduce keyframe offsets. The HTTP player now buffers each short clip before seeking. In the first Rave 3 case, the buttons reproduced 2.00 and 8.84 seconds in the browser.

| Approach | Likely duplicate pairs | Likely false reversals | Likely ID switches | Unresolved |
| --- | ---: | ---: | ---: | ---: |
| Rave 3 | 16 | 2 | 1 | 2 |
| Chunni Ganj | 41 | 5 | 1 | 0 |
| Rajeev Petrol Pump | 29 | 16 | 0 | 1 |

The 86 duplicate pairs form 84 groups. Chunni Ganj cases 43–45 are the three pairings of three IDs on one white MPV. Collapsing all suspected groups would remove 48 entries and 37 exits if confirmed. Review reversal candidates separately for occlusion and contact-point jitter. A switched ID can still represent two legitimate crossings. Keep both events until adjudication.

The local review desk contains a separate flags.html and flags.json for this run. These AI findings are separate from human decisions. No counts were changed. Reviewing a selected subset cannot reveal all missed vehicles or establish accuracy.

## Conservative replay experiment

The separate replay reproduces the original event IDs, times, classes, movements and crossing positions before applying the existing nearby-pair screen. Suppression requires at least three shared track frames and median box IoU of at least 0.80. Prefer a known class, then more eligible observations, higher winning weight and stable event ID. Only a direct match to a retained event qualifies. Every suppressed event records its retained partner. Neither the original run nor the browser review decisions change.

| Approach | Original in / out | Retained in / out | Suppressed |
| --- | ---: | ---: | ---: |
| Rave 3 | 426 / 351 | 417 / 347 | 13 |
| Chunni Ganj | 399 / 804 | 384 / 794 | 25 |
| Rajeev Petrol Pump | 689 / 645 | 670 / 637 | 27 |
| Total | 1514 / 1800 | 1471 / 1778 | 65 |

All 65 direct suppression links were among the 86 AI-flagged duplicate pairs. The other 21 links were left intact. Pairs can share IDs. This comparison uses the same footage and is not an independent accuracy estimate. The Chunni Ganj imbalance persists.

For each event, compare the median signed contact-point distance in the 750 ms before confirmation with the median from confirmation through 750 ms afterward. Require at least three observations on each side and both medians beyond the gate dead band in the expected direction. Keep all direction warnings for review. Of 3,249 retained proposals, 2,949 passed, 174 had weak motion and 126 lacked samples. At least one event was flagged in 19 of 23 suspected false reversals and one unresolved pair. Four suspected false reversals passed both checks. Inspect occlusions before using this rule to reject any movement.

Run from the repository root with a fresh output path. The calendar contains both five-minute and quarter-hour rows. Filter by minutes before summing. The kept and suppressed logs, pair evidence and summary are local.

```powershell
python -m experiments.crossing_flow.refine_counts --report local-captures/allenganj-review-window.json --metrics local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ --baseline local-captures/allenganj-p1-v1/proposals --output local-captures/allenganj-refined-v1
```

## Reproduce locally

Use the [P0 inputs and audit command](../junction_eval/ALLENGANJ-REVIEW-WINDOW.md#reproduce-the-audit). Extract the matching original `tracks.jsonl` beside each `frame_metrics.jsonl` under `<view>__ch101/uvh26/cold/` in the ignored local cache. Run from the repository root with Python 3.10+. The optional `--previews` switch requires FFmpeg on PATH and Pillow. Leave it out for standard-library counting. Always choose a new output directory.

```powershell
python -m experiments.crossing_flow.allenganj_counts --report local-captures/allenganj-review-window.json --capture local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE --metrics local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ --previews --output local-captures/allenganj-p1-v1
python -m unittest discover -s experiments/crossing_flow -t .
python -m unittest discover -s experiments/junction_eval -t .
```

For an independently prepared packet use `--review-only` and omit `--metrics`. This mode reads the P0 report, source media and gate configurations only. It creates no prediction files. Keep CCTV, contact sheets, track logs and reviewer records in controlled local storage.

### How to review

1. Give an independent reviewer only the source clips and `blind-review/`. The three CSVs divide the whole window at five-minute boundaries, source changes and P0 exclusions. Each camera has 12 pending slices and six excluded intervals. Seek by the supplied segment-relative seconds. The three JSON files hold the native gate coordinates. The optional JPEGs show the cyan region, yellow gate and signed arrows. The PNGs show the camera clocks.
2. Confirm geometry on development footage first. Record the reviewer, gate version and approval separately. If a line moves after inspecting results, version the change and reserve a fresh, disjoint evaluation interval. The present interval has been inspected for defects and should not be reused as a final acceptance test after tuning.
3. Review every usable slice in both directions, including quiet intervals. Record explicit zeros only after full review. Keep unobservable intervals unresolved. Record each observed crossing under the [independent event schema](../junction_eval/ground_truth.schema.json) with evidence, direction, class and reviewer. Use a second reviewer for disagreements. Preserve uncertainty around boundaries and camera clocks.
4. Freeze the reference class policy before scoring. Count a rider with the vehicle once and keep pedestrians separate. Preserve UVH26 raw classes, including bicycle, three-wheeler, LCV, van, Others and unknown. No inferred fuel type, e-rickshaw, cycle-rickshaw or passenger/goods subdivision is assigned to ambiguous detections. Agree the treatment of these cases with the traffic engineer before PCU conversion.
5. After locking the independent labels, inspect `proposals/review-pairs.jsonl` and the diagnostics. Reconcile errors per gate, class, direction and quarter. Use the [evaluation workflow](../junction_eval/README.md) with an Allenganj-specific coverage input matching the reviewed intervals. The P0 window report has a different schema from the IIT Gate coverage example. Do not assert review completion before the queues are closed.

### Counting contract

The adapter verifies the 21 source media hashes and three metric hashes against P0, hashes each track file and gate, and reads tracks in metric writer order. Selected rows must match the expected camera, timestamp and frame cardinality. It rejects duplicate IDs within a frame, trailing or missing rows, and mismatched eligible frame totals. Output is staged locally and published only after a successful run.

Identity is scoped by model run, camera, source segment, continuous usable interval, track start and tracker ID. An exclusion, segment change or observation gap over 500 ms breaks continuity. Five-minute and quarter-hour boundaries preserve it. The crossing engine requires 40 pixels of observed span and a 10-pixel dead band on each side. It timestamps an event at the first stable observation across the line. All intervals are half-open. Confidence-weighted votes retain raw class evidence. The engine's `confirmed` status describes geometric crossing only. Review state stays pending.

The per-camera event logs retain segment offsets, raw track IDs, class votes and coordinates. Diagnostic logs explain tracks with no crossing and single-arm events lacking turn partners. Calendar rows retain usable and excluded milliseconds, frame counts, raw class totals and nullable measured counts. A missing five-minute frame denominator blocks its quarter rollup. Partial rows show observed-time proposals only. Summary accuracy and measured arrivals remain null until independent review.

Next steps are tracked in the [municipal build plan](../../docs/municipal/BUILD-PLAN.md#p1--directed-crossing-counts-e2).
