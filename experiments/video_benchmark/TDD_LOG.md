# PR2 TDD evidence

Strict vertical-slice `unittest` development was used. Each numbered slice had an executed failing behavioral test before the implementation that made it pass. No real inference, live video, network, or database calls were used.

| Slice | Behavior | RED evidence | GREEN evidence |
| --- | --- | --- | --- |
| 1 | Exact UVH/unmapped labels | `discover -s experiments/video_benchmark -p test_mapping.py`: 1 failure, module missing | same command: 1 pass |
| 2 | Reject mapping/model-name disagreement | mapping discovery: 1 error (`validate_names` absent), 1 existing pass | 2 passes |
| 3 | Explicit segment wall/frame-index mapping and no mtime fallback | timing discovery: 1 failure, module missing | 1 pass |
| 4 | Real source PTS and declared/countable fallback | `...TimingTests.test_source_pts_is_used_and_fallback_is_explicitly_counted`: PTS assertion failed | 1 pass |
| 5 | FPS scheduler | scheduler test: `ImportError: FrameScheduler` | 1 pass |
| 6 | E1 rows and exact unfiltered ByteTrack invocation | runner discovery: 1 failure, module missing | focused test: 1 pass |
| 7 | Drops, inference/open-decode failures, observation gaps | drop test raised the synthetic inference exception | focused drop + original replay: 2 passes; old schema assertion updated for added counters |
| 8 | Raw per-stage and p50/p95/p99 telemetry | raw test: `frame_metrics.jsonl` missing | all 3 replay tests pass |
| 9 | Raw CPU/GPU resource samples | telemetry test: `ImportError: ResourceTelemetry` | 1 pass |
| 10 | Separate cold load/warm replays and hashed provenance | cold/warm test: `ImportError: run_benchmark` | 1 pass |
| 11 | Invoke real PR1 analyzer after replay | crossing integration: `crossing_events.jsonl` absent | 1 pass; actual 2 events/1 completed turn from synthetic detections |
| 12 | Multi-video/model/backend CLI and TensorRT path validation | CLI discovery: 2 import errors | 2 tests pass after correcting the stub to the real protocol DTO |
| 13 | First inference and cold-to-first-observation | cold/warm test: `KeyError: first_inference_seconds` | 1 pass |
| 14 | Reject remote/missing/non-TS inputs | local-input test: 3 subtests failed, no `ValueError` | all 3 CLI tests pass after migrating old fixture to local files |
| 15 | Early EOF versus declared `expected_frames` | early-EOF test: `KeyError: decode_early_eof` | all 6 replay tests pass |
| 16 | Multi-segment backward wall-clock audit | `KeyError: timestamp_regressions` on a second segment whose media PTS reset makes its coarse wall anchor precede the prior timestamp | corrected-clock fixture: 1 pass; full PR2 suite: 17/17 pass; no detector, tracker, or timestamp repair |

Common command prefix above: `.venv/bin/python -m unittest`, from the repository root. Fully qualified focused tests used `experiments.video_benchmark.<module>.<TestCase>.<test>`.

## Refactor and final verification

After GREEN, raw frame telemetry was changed from an in-memory list to streaming JSONL writes. Resource sampling is closed before its count is serialized so the declared count and raw file cannot race.

Final verification:

```text
.venv/bin/python -m unittest discover -s experiments/video_benchmark -p 'test_*.py' -v
Ran 15 tests — OK

.venv/bin/python -m unittest discover -s experiments/crossing_flow -p 'test_*.py' -v
Ran 27 tests — OK
```

Totals: **15 RED/GREEN behavioral slices, 15 final PR2 tests passing, 27 existing PR1 regression tests passing**. These are engineering tests only; they make no latency, accuracy, hardware-viability, monetary-cost, or live-readiness claim about real footage.

## Real UVH fail-close follow-up

The first real UVH run exposed two follow-up contracts. The checkpoint check loads the official weights and reads `model.names` only; it performs no inference.

| Slice | Behavior | RED evidence | GREEN evidence |
| --- | --- | --- | --- |
| 16 | Official UVH checkpoint names exactly match all 14 configured labels | `discover -s experiments/indian_vehicle_zero_shot -p 'test_model_mappings.py'`: 3 tests, 1 failure showing class 10 `Tempo-traveller` vs `tempo-traveller` and class 11 `Bicycle` vs `bicycle` | same command: 3 passes; direct actual-checkpoint validation: 14/14 exact names, class 10 `tempo-traveller`, class 11 `bicycle`, zero inference calls |
| 17 | Default tracking omits `half`; explicit fp16 retains `half=True` | `discover -s experiments/video_benchmark -p 'test_runner.py'`: 7 tests, 1 behavioral failure because default kwargs contained `half=False`; the new fp16 preservation assertion passed on the unchanged pre-fix behavior | same command: 7 passes. An earlier run's 7 setup errors were stale fake labels, not behavioral RED; the fake fixture was aligned to the validated mapping before recording this RED |

Follow-up final verification:

```text
.venv/bin/python -m unittest discover -s experiments/video_benchmark -p 'test_*.py' -v
Ran 16 tests — OK

.venv/bin/python -m unittest discover -s experiments/indian_vehicle_zero_shot -p 'test_*.py' -v
Ran 48 tests — OK
```

The official `models/uvh26/UVH-26-MV-YOLOv11-S.pt` names-only check returned `Hatchback`, `Sedan`, `SUV`, `MUV`, `Bus`, `Truck`, `Three-wheeler`, `Two-wheeler`, `LCV`, `Mini-bus`, `tempo-traveller`, `bicycle`, `Van`, `Others`, exactly matching the mapping. No video inference was run.
