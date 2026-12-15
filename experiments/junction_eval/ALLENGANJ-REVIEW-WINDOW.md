# Allenganj daylight review window

**December 15, 2026 · P0 offline audit · Manual review required**

Review December 9 from **13:00 to 13:30 IST** on BOX1 (Rave 3), BOX2 (Chunni Ganj) and Box4 (Rajeev Petrol Pump). The interval intersects segments `seg_000002.ts` through `seg_000008.ts` on each camera. Trim by each camera's timing configuration. Segment 16 in the browser replay covers a different interval.

## Audit result

| IST, end exclusive | Shared usable seconds | BOX1 processed / scheduled | BOX2 processed / scheduled | Box4 processed / scheduled |
| --- | ---: | ---: | ---: | ---: |
| 13:00–13:15 | 898.949 / 900 | 5,396 / 5,396 | 7,198 / 7,198 | 7,196 / 7,196 |
| 13:15–13:30 | 898.747 / 900 | 5,396 / 5,396 | 7,197 / 7,197 | 7,195 / 7,195 |

The shared usable time was 1,797.696 of 1,800 seconds (99.872%). Within each view's eligible time, all 39,578 scheduled frames have successful processing records. BOX1's lower frame count reflects its nominal 6 fps source. The target schedule was 8 fps. This is a source and inference availability check. It establishes neither exact cross-camera timing nor count accuracy.

Six of ten candidate windows qualified. Start times were 13:00, 13:15, 14:30, 14:45, 15:00 and 15:15 IST. Adjacent candidates overlap and must stay together in any training/evaluation split. Four candidates starting from 13:30 through 14:15 failed. Box4 segment 14 has decode diagnostics. The capture logged a gap on all three views from approximately 14:00:34 until 14:24, with view-specific edges. Eight within-view overlap intervals were excluded from the chosen half hour. Preserve their exact boundaries in the review queue.

## Reproduce the audit

Run from the repository root with Python 3.10 or newer. The local source bundle is required. The CLI reads only local files and writes JSON to stdout unless an output path is supplied.

1. Use the original capture directory with `MANIFEST.json` and its `segments/day/` tree. Use `configs/provenance.json` and all three `ALLENGANJ__<view>__ch101.timing.json` files from the matching results package.
2. In the ignored local cache, preserve the archive paths for `ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ/<view>__ch101/uvh26/cold/frame_metrics.jsonl` for BOX1, BOX2 and Box4. The local archive is `local-captures/ALLENGANJ_CURRENT_RESULTS_20261210.tar.gz`. This step needs no track or model extraction.
3. Run the command below. The report includes SHA-256 hashes of the manifest, provenance, timing files, frame metrics and the 21 selected source segments. Compare the parsed JSON and input hashes across machines, since output line endings can differ.

```powershell
python -m experiments.junction_eval.cli review-window --capture local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE --configs local-captures/result-summaries/ALLENGANJ_CURRENT_RESULTS/configs --metrics local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ --output local-captures/allenganj-review-window.json
python -m unittest discover -s experiments/junction_eval -p "test_*.py"
```

## How to interpret the report

- `source_audit` reconciles every source path and size against the recorded decode manifest, then checks frame sequence, source PTS, timestamps and the benchmark scheduler in file order. The CLI uses the previously recorded decode audit and reads the metric logs. It does not decode the recordings again. Per-file elapsed PTS span locates the end. Summed frame durations can finish before the final frame on variable-rate video.
- A segment with decode diagnostics, missing media, a frame-count discrepancy, an unverified clock, a source jump over 500 ms or an unexpected schedule is excluded. An offset discrepancy beyond 1.1 ms exceeds the recorder's millisecond truncation allowance. An inference error or missing track-row count at a due frame reduces completion. A valid zero-row inference counts as processed.
- `bins` partitions complete IST quarter hours at every segment and recorded gap boundary. It excludes missing, overlapping, damaged and explicitly interrupted time. Coverage is elapsed usable time divided by 900 seconds. Completion is successful processed frames divided by scheduled frames in that view's usable intervals. The shared duration intersects the three views. The local host anchors are approximate.
- `candidates` pairs adjacent bins. Each view's coverage, each view's completion and shared coverage must each reach 99% in both bins. Rank by the lowest individual view/bin coverage, then fewer overlap intervals, then earlier start. With no eligible pair, the result is `insufficient_coverage` and the recommendation is null. Inspect failures before scheduling more capture.
- For the selected pair, verify clock offsets and drift from independent cues at joins. Review every approach's line, direction, visibility and overlap ownership. Label both intervals independently of candidate output. Keep cases with insufficient timing evidence unresolved. Continue with [P1 in the build plan](../../docs/municipal/BUILD-PLAN.md).
