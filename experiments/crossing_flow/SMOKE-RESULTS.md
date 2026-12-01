# IIT GATE BOX2 offline smoke result — proposal only

_Executed 2026-12-01 using `crossing-flow-pr1.0.0`. This is an engineering smoke result, not a count-accuracy result or an operational traffic report._

## What was run

- Input: `e1_results/20261030T123154+0530/IIT_GATE_TIRAHA__BOX2__wzyld3/tracks.jsonl`
- Input SHA-256: `889ea7c228900f8589e06e78fab8059519b0b9be14be21b9187733981eb77df3`
- Gate config: `configs/IIT_GATE_TIRAHA__BOX2.proposal.json`
- Config SHA-256: `bd94ebb7b87e6062b6dd06c404afa1ae252fcbfce065e3edbf4ebe47ec79bf01`
- 24,324 observations and 1,034 track IDs, spanning 408.378 seconds by observation timestamps.
- The timestamp sequence contains a 191.178-second maximum gap. This input is unsuitable for a clean capture-window accuracy gate.

Command, from repository root:

```bash
.venv/bin/python -m experiments.crossing_flow.cli \
  --tracks e1_results/20261030T123154+0530/IIT_GATE_TIRAHA__BOX2__wzyld3/tracks.jsonl \
  --config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --output-dir <output-directory>
```

## Observed pipeline outputs

- **101** confirmed proposal crossing events: **61 entry**, **40 exit**.
- IIT Kanpur Main Road: **52 entry**, **11 exit**.
- NH34@318: **9 entry**, **29 exit**.
- **1** completed ordered turn: IIT Kanpur Main Road → NH34@318, class voted `motorcycle`.
- **1,033** tracks without a completed turn; the one completed track is not listed as incomplete.
- Raw class totals over crossing events: 34 person, 30 car, 25 motorcycle, 7 truck, 3 bus, 1 bicycle, 1 unknown.

Incomplete-track reasons:

- 617 `no_crossing`
- 212 `insufficient_observed_span`
- 99 `coverage_gap`
- 56 `entry_without_exit`
- 35 `exit_without_entry`
- 10 `out_of_roi`
- 3 `exit_before_entry`
- 1 `u_turn_not_permitted`

The arm-flow CSV total was independently reconciled to the 101 JSONL events. Analyzer wall time was 0.468357 seconds for this run; this is offline postprocessing time only and is **not** an end-to-end video/compute benchmark.

## Gate and evidence status

The proposal uses calibration-derived radial guides projected into image space:

- IIT Kanpur Main Road: radius 40 m, half-width 25 m.
- NH34@318: radius 25 m, half-width 12 m.

The PNG/SVG overlay is supplied for human review. Automated vision review was attempted repeatedly but timed out. Therefore `reviewer=PENDING_HUMAN_REVIEW` and `validation_status=PROPOSAL_SMOKE_ONLY_NOT_COUNT_ACCURACY` are intentional and must not be removed without visual review.

## Verification completed

- 25/25 crossing-flow unit/integration tests pass independently.
- 47/47 existing Indian-vehicle zero-shot tests pass independently.
- Strict per-behavior RED/GREEN history is recorded in `TDD_LOG.md`.
- Synthetic golden outputs cover directions, jitter, loitering, reversal, duplicate events, fragmentation, timestamp gaps, bin boundaries, class votes/ties/unknowns, malformed input, and overlay generation.
- Wrong-camera input is rejected before analysis when `input_cameras` is declared.
- Real input executed successfully and produced schema-readable, internally reconciled artifacts.
- A second identical real-input run produced byte-identical `crossing_events.jsonl`, `arm_flow_5min.csv`, `turn_flow_15min.csv`, and `incomplete_tracks.jsonl`; only timing metrics vary.

## Not established

- Gate placement correctness.
- Crossing-event, arm-flow, turn, or class accuracy.
- Upstream detector/tracker correctness.
- Clean E0 capture coverage or the ±10% arm/movement acceptance gates.
- UVH performance in this video path; this run uses existing COCO E1 tracks.
- Full-pipeline compute, power, concurrency, or monetary viability.
- Night-IR or other-camera transfer.

Any human correction to the gate overlay should create a new config version, followed by a fresh run. Do not tune against the final held-out evaluation set.
