# Offline crossing-flow foundation (PR1)

For the December 9 three-camera pilot, see the [Allenganj directional run and blind review instructions](ALLENGANJ-P1.md).

Offline, deterministic analysis of existing track JSONL using finite directed gates in image space. The core engine uses only the Python standard library. It does not run inference, open cameras, access the network, or write to the VMS.

## Quick start

Run from the repository root with the project venv:

```bash
# Analyze the included entirely synthetic golden run.
.venv/bin/python -m experiments.crossing_flow.cli \
  --tracks experiments/crossing_flow/fixtures/golden_tracks.jsonl \
  --config experiments/crossing_flow/config.example.json \
  --output-dir experiments/crossing_flow/golden_output

# Render the same gates, hysteresis, direction arrows, and movement ROI.
.venv/bin/python -m experiments.crossing_flow.overlay \
  --config experiments/crossing_flow/config.example.json \
  --output experiments/crossing_flow/gate_overlay.example.svg \
  --width 640 --height 360

# Run this experiment's tests.
.venv/bin/python -m unittest discover -s experiments/crossing_flow -p 'test_*.py' -v
```

`--background` on the overlay CLI accepts an image path/URI to embed as an SVG `<image>` reference. It does not read or modify the image. Gate coordinates in the example are synthetic and must not be used for a real camera.

## Proposal camera smoke run

`configs/IIT_GATE_TIRAHA__BOX2.proposal.json` is a calibration-derived, human-review-pending real-camera configuration. Its SVG/PNG overlay and actual banked-track results are included for review, not operational counting. See `SMOKE-RESULTS.md` for exact input hashes, output counts, known capture gaps, and explicit non-results.

```bash
.venv/bin/python -m experiments.crossing_flow.cli \
  --tracks e1_results/20261030T123154+0530/IIT_GATE_TIRAHA__BOX2__wzyld3/tracks.jsonl \
  --config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --output-dir /path/to/scratch/iit-gate-box2-smoke

.venv/bin/python -m experiments.crossing_flow.overlay \
  --config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --output /path/to/scratch/iit-gate-box2-proposal.svg \
  --background "$PWD/census/frames/IIT_GATE_TIRAHA__BOX2.jpg"
```

## Input contract

The CLI reads one JSON object per nonblank JSONL line. Required fields match the E1 track output:

- `ts`: ISO-8601 timestamp with an explicit UTC offset;
- `cam`: nonempty camera/view label;
- `tid`: integer or string track ID, unique only within `cam` for this analysis;
- `cls`: detailed class label;
- `conf`: finite confidence in `[0, 1]`;
- `px`: two finite image coordinates for the observed contact point.

`bbox`, `g`, and `arm` may be present and are preserved for deterministic ordering, but the engine does not use homography coordinates or upstream arm presence labels. Invalid rows raise a line-numbered `ValueError`; they are not silently discarded.

## Configuration and geometry

`config.schema.json` describes the versioned format. `load_config()` performs equivalent runtime validation for required metadata, thresholds, rollups, finite/nonzero gate lines, and a nondegenerate movement ROI without requiring a JSON-Schema package. A run must provide config/version, camera view, author, reviewer, source-frame reference, provenance, timezone, and all analysis thresholds.

For a gate `A → B`, signed pixel distance is the point's perpendicular cross-product distance divided by line length. Positive distance lies on the `(-dy, dx)` normal side. An entry requires a stable transition from `-inward_sign` to `+inward_sign`; an exit requires the reverse. Both observations must clear `hysteresis_px`. The interpolated crossing point is only event evidence derived from two real observations; it must lie on the finite segment and inside `movement_roi`. Exact-on-line contact and jitter within the buffer do not cross.

Additional rules:

- at most one event per `(cam, tid, gate)` in the gate's declared direction;
- samples separated by more than `max_observation_gap_seconds` never form a crossing pair;
- a track must meet `min_observed_span_px`, measured as its image-bounds diagonal;
- tracks and crossing points outside the ROI are retained, not counted;
- a completed turn requires exactly one entry and one exit, in that order, on different arms unless `allow_u_turn` is true, and within `max_turn_seconds`;
- multiple entry/exit candidates, reversal before a confirmed crossing, and fragmented IDs remain incomplete or ambiguous; no track-ID stitching or explicit re-entry is performed.

## Track-life class vote

Each row with `conf >= class_vote.min_confidence` contributes its confidence to its detailed class. The selected class must have:

1. total eligible confidence at least `min_total_weight`;
2. a unique largest class weight; and
3. largest-class weight / total weight at least `min_winner_fraction`.

Otherwise `class` is `unknown`. Every crossing and incomplete record retains `class_vote`: all raw timestamp/class/confidence observations, eligibility, per-class frames and weights, winner weight/fraction, and the decision reason. Rollups come only from `class_rollups`; an unmapped detailed class gets rollup `unmapped`, not a guessed category.

## Outputs

The analyzer writes:

| File | Meaning |
| --- | --- |
| `crossing_events.jsonl` | Confirmed directed gate events, turn pairing/status, class-vote evidence, positions, gate geometry, source-frame reference, and config/model/tracker/calibration/dataset provenance. |
| `arm_flow_5min.csv` | Counts of all confirmed gate events by exit/entry movement, arm, detailed class, rollup, and exact five-minute bin. Incomplete turn tracks can still have valid arm crossings. |
| `turn_flow_15min.csv` | Completed turns only, binned by exit timestamp in exact 15-minute bins, with entry/exit arms, detailed class, and rollup. |
| `incomplete_tracks.jsonl` | Tracks without a completed turn and the exclusion evidence: `no_crossing`, `coverage_gap`, `out_of_roi`, `insufficient_observed_span`, `entry_without_exit`, `exit_without_entry`, `exit_before_entry`, `turn_timeout`, `u_turn_not_permitted`, or `ambiguous_multiple_gate_events`. |
| `run_metrics.json` | Baseline wall time and throughput, row/track/event/turn/incomplete counts, code version and per-file SHA-256, input/config SHA-256, output SHA-256, Python/platform, and config/view identities. |

JSON object keys and CSV rows are deterministic. Track observations are canonically ordered by timestamp and full row content, including duplicate timestamps. Re-running identical input preserves the four data artifacts; `wall_time_seconds` and `input_rows_per_second` naturally vary, and files containing those metrics are not byte-identical across runs.

The checked-in `golden_output/` is a small synthetic baseline, not an accuracy or hardware benchmark. Empty time bins are omitted. No PCU output is generated because no cited factor table has been approved.

## Limitations

- Real IIT GATE BOX2 gates are calibration-derived proposals awaiting human visual review; the smoke run establishes execution and reproducibility only. See `SMOKE-RESULTS.md`.
- One unambiguous entry→exit turn per track is the MVP. Re-entry and turn-chain reconstruction are intentionally not inferred.
- Coverage gaps invalidate interpolation but are not a capture-window completeness measurement.
- Counts are only as correct as upstream detection/tracking and reviewed gate placement; synthetic tests establish engineering behavior, not camera precision/recall.
- Speed, homography-derived products, PCU, tracker challengers, live shadow mode, and model inference are outside PR1.

See `TDD_LOG.md` for the per-behavior RED/GREEN commands and counts.
