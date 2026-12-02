# PR2 offline video + full-pipeline benchmark

Offline replay of one or more local `.ts` files through COCO YOLO11n or UVH-26 YOLO11-S and ByteTrack, followed by the PR1 signed-gate crossing analyzer. It does not open live streams, access the network, or write any database. Tests use synthetic OpenCV/Ultralytics boundaries and perform no inference.

## Run

Run from the repository root with the GPU project venv:

```bash
# COCO; default weights: models/coco/yolo11n.pt
.venv/bin/python -m experiments.video_benchmark.cli \
  --video e0_capture/WINDOW/CAM/seg_0000.ts \
  --video e0_capture/WINDOW/CAM/seg_0001.ts \
  --camera IIT_GATE_TIRAHA__BOX2__wzyld3 \
  --model-key coco \
  --timing-config experiments/video_benchmark/timing.example.json \
  --crossing-config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --output-dir /path/to/scratch/pr2-coco \
  --fps 8 --conf 0.25 --imgsz 640 --device 0 --warm-repetitions 3

# The identical UVH runner; default weights: models/uvh26/UVH-26-MV-YOLOv11-S.pt
.venv/bin/python -m experiments.video_benchmark.cli \
  --video e0_capture/WINDOW/CAM/seg_0000.ts \
  --video e0_capture/WINDOW/CAM/seg_0001.ts \
  --camera IIT_GATE_TIRAHA__BOX2__wzyld3 \
  --model-key uvh26 \
  --timing-config experiments/video_benchmark/timing.example.json \
  --crossing-config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --output-dir /path/to/scratch/pr2-uvh \
  --fps 8 --conf 0.25 --imgsz 640 --device 0 --warm-repetitions 3
```

Every `--video` must be an existing local `.ts` regular file. Argument order is replay order. The mandatory model mapping defaults to `experiments/indian_vehicle_zero_shot/model_mappings.json`; mapping and model names are checked before decoding. Every frame calls exactly:

```python
model.track(frame, persist=True, tracker="bytetrack.yaml", verbose=False,
            conf=CONF, imgsz=IMGSZ, half=FP16[, device=DEVICE])
```

There is deliberately no `classes=` filter. `tracks.jsonl` keeps E1 fields `ts,cam,tid,cls,conf,bbox,px,g,arm`, with `g=arm=null`, full float confidence, exact model label (for example `Three-wheeler`), and additional zero-based `model_class_id`. Mapped labels come from the model-specific map; unmapped labels retain `model.names`, falling back to the numeric class ID string. Nothing is relabelled as person or cycle-rickshaw.

### TensorRT and FP16

A prebuilt local engine is required; this runner does not export weights:

```bash
.venv/bin/python -m experiments.video_benchmark.cli \
  --video /path/video.ts --camera CAM --model-key uvh26 \
  --model /path/UVH.engine --backend tensorrt --fp16 \
  --timing-config /path/timing.json --crossing-config /path/gates.json \
  --output-dir /path/to/scratch/pr2-uvh-trt
```

TensorRT requires `--model ...engine`. `--fp16`, `--imgsz`, `--conf`, `--fps`, and `--device` work identically for both model keys. These are new benchmark configurations: accuracy and event outputs must be revalidated after changing them.

## Timestamps are explicit, never mtime

Copy the timing example and replace every segment entry. A key may be the exact CLI path or its basename; use exact paths when different directories repeat `seg_0000.ts`.

- `mode=frame_index`: `ts = start_ts + source_frame_index / fps`. Per-segment `fps` is preferred; otherwise OpenCV's positive FPS is used. `assumption` must describe this constant-FPS/wall-anchor relationship.
- `mode=source_pts`: `ts = start_ts + CAP_PROP_POS_MSEC / 1000`, using each decoded frame's real media PTS. The declared `start_ts` supplies wall-clock alignment because media PTS is not an epoch timestamp.
- Invalid PTS fails closed by default. To allow it, set `pts_fallback=frame_index` and a required `fallback_assumption`. Each affected raw frame is labelled `timestamp_source=frame_index_fallback`.
- Optional `expected_frames` distinguishes clean EOF from early EOF and records missing decode frames.
- Every `start_ts` must include a UTC offset. Missing segment entries are errors. File mtime is never read.

Validate PTS behavior, `timestamp_gaps`, and `timestamp_regressions` before interpreting event bins. Source-frame/median-wall alignment is only as sound as the supplied recorder anchor and stated FPS/PTS assumptions.

For multi-segment input, `timestamp_regressions` records every backward wall-clock jump beyond 1 ms with the source video and timestamps. This is an audit field, not automatic correction or silent media stitching. Recorder `segment_open` commonly reflects coarse file-discovery time, not an exact first-frame epoch; do not manufacture continuity across reconnects or overwrite uncertain wall times just because each file's internal PTS is clean.

Cold/warm replay reproducibility does not by itself certify wall-clock alignment or flow accuracy.

## Artifacts

The default protocol is one cold load/replay plus three warm replays. The same model instance is reused; before each warm repetition, `model.predictor=None` resets Ultralytics/ByteTrack state while retaining loaded weights.

```text
OUTPUT/
  run_manifest.json                 code/environment/arguments, timing assumptions, git commit,
                                    model/mapping/timing/gate/video SHA-256
  run_metrics.json                  cold/warm protocol, per-phase full metrics, resource sample count
  resource_telemetry.jsonl          timestamped process/system CPU+RSS and per-GPU raw samples
  cold/
    tracks.jsonl                    E1-compatible observations
    frame_metrics.jsonl             every decoded frame: scheduling, timestamp source, decode/detect+track/
                                    track-storage/full-observation latency and inference errors
    benchmark_metrics.json          counts, gaps, wall time, first/percentile latency, crossing timing
    analysis_metrics.json           PR1 analyzer metrics when a gate config is supplied
    crossing_events.jsonl           confirmed events and raw track-life class votes
    arm_flow_5min.csv               raw class/rollup crossing counts
    turn_flow_15min.csv             completed ordered entry->exit turns
    incomplete_tracks.jsonl          retained exclusions/coverage gaps; no ID stitching
  warm/01/ ... warm/03/             same artifact set, excluding cold-load block
```

Latency percentiles use nearest rank (`ceil(p*N)`). `source` is successfully decoded frames; `scheduled` is frames attempted after FPS selection; `processed` is successful model calls; `dropped = source - processed`, split into scheduling and processing drops. Early-EOF missing frames are separate decode metrics, not silently added to decoded-frame denominators. There is no offline queue, so live queue depth/age is not applicable.

Cold metrics separately report model construction (including lazy Ultralytics import), first inference, and load-to-first-completed-observation. Warm analyses exclude model construction and retain all raw repetitions. Replay wall time separately includes decode→detect+track→track storage; `full_pipeline_wall_time_seconds` adds PR1 analysis. Detection and tracking cannot be split inside one Ultralytics `model.track` call and are honestly reported as `detect_track_ms`. PR1 exposes overall analysis time rather than separate gate/event/storage internals. Top-level wall time excludes its own final report write and subsequent provenance hashing/manifest writing; phase wall times remain the primary full-pipeline measurements.

GPU utilization, VRAM, clocks, temperature and power are best-effort NVML samples; unavailable fields are null with error text. GPU power is device-only and is never presented as system energy. No monetary cost or accuracy claim is generated.

## Real-run prerequisites and limits

- Use the repository `.venv` with compatible OpenCV, Ultralytics, PyTorch/CUDA, and model weights. `psutil` and `pynvml` are optional; telemetry records their absence.
- Supply real local `.ts` footage, correct timestamp anchors, readable weights/engine, and a PR1 gate config validated for the exact view. If `input_cameras` exists, `--camera` must match it exactly.
- Crossing `class_rollups` use exact model labels: add `Three-wheeler`, `Two-wheeler`, UVH car subtypes, etc. as required; otherwise classes remain `unmapped`, never guessed.
- The checked-in IIT_GATE BOX2 gate config is still a review-pending proposal. A successful replay is a mechanics/compute smoke run, not approved traffic accuracy.
- Segments are decoded offline as fast as the pipeline allows; this is not a paced live simulation or proof of live-readiness. OpenCV backend/codec behavior and the warm predictor reset need a real-model smoke check.
- The optional 1/2/4/8-stream concurrency sweep, BoT-SORT, homography projection, speed, PCU, accuracy ground truth, energy-normalization, and monetary cost are not implemented here.

## Tests

```bash
.venv/bin/python -m unittest discover -s experiments/video_benchmark -p 'test_*.py' -v
.venv/bin/python -m unittest discover -s experiments/crossing_flow -p 'test_*.py' -v
.venv/bin/python -m experiments.video_benchmark.cli --help
```

See `TDD_LOG.md` for 15 behavioral RED/GREEN slices and final counts.
