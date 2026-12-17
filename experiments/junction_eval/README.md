# Junction coverage and independent evaluation

For the Allenganj multi-feed daylight capture, use the [review-window command and December 9 results](ALLENGANJ-REVIEW-WINDOW.md). The legacy `coverage` command below reads a different recorder JSONL format.

Offline support for IIT GATE TIRAHA BOX2 and Box4 banked E0 video. It audits manifest coverage, maps timestamps to review segments, creates blank review queues, validates independent crossing/turn ground truth, scores candidate events, and extracts local review media.

No live camera, VLM, network, or VMS writes are used. Command output is stdout unless an explicit `--output`/`--output-dir` is supplied.

## Verified status

- `30` junction-eval unit/integration tests pass (`TDD_LOG.md` has RED/GREEN evidence).
- Real BOX2/Box4 manifest audits are in `audits/`; see `COVERAGE-RESULTS.md`.
- Two real BOX2 track timestamps mapped to a segment with ffprobe provenance.
- A real BOX2 blank queue contains 8 pending items and zero observed events.
- Local Box4 ffmpeg smoke produced a valid H.264 MP4 and MJPEG contact sheet in `evidence/local_ffmpeg_verified/`.
- No independent reviewed GT, crossing/turn accuracy result, gate approval, or operational count is established.

Run from the repository root with `.venv/bin/python`.

## Tests

```bash
PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest discover \
  -s experiments/junction_eval -p 'test_*.py' -v
```

## 1. Coverage audit

```bash
.venv/bin/python -m experiments.junction_eval.cli coverage \
  --manifest e0_capture/manifest.jsonl \
  --camera 'IIT GATE TIRAHA _BOX2' \
  --output experiments/junction_eval/audits/iit_gate_box2_coverage.json

.venv/bin/python -m experiments.junction_eval.cli coverage \
  --manifest e0_capture/manifest.jsonl \
  --camera 'IIT GATE TIRAHA _Box4' \
  --output experiments/junction_eval/audits/iit_gate_box4_coverage.json
```

Optional `--window <substring>` restricts capture windows. Omitting both filters audits every stream.

Each camera/window summary includes:

- full relative `stream_dir` and segment paths;
- planned open/close/duration from `window_open + minutes`;
- union of **closed** `segment_open.wall` → `segment_close.wall` intervals, clipped to the planned window;
- `coverage_ratio` and uncovered `gaps`;
- unclosed segments, stream deaths, and reconnects;
- malformed/orphan rows in `warnings` rather than silently dropping them.

Segments inherit the latest `stream_start` for their camera. Their full `stream_start.dir` determines the owning window, so interleaved `window_open` records cannot misassign them. Reconnects do not require a new `stream_start`. Unclosed segments are never counted as complete coverage.

**Coverage meaning:** this is wall-clock segment coverage, not decoded-frame continuity. A closed segment spanning a death/reconnect can conceal dead time inside the union. Use death/reconnect records, media durations, and decode review before choosing an accuracy window.

## 2. Timestamp → segment review evidence

```bash
.venv/bin/python -m experiments.junction_eval.cli map \
  --manifest e0_capture/manifest.jsonl \
  --input experiments/junction_eval/fixtures/iit_gate_box2_tracks_review_sample.jsonl \
  --repo-root . \
  --camera 'IIT GATE TIRAHA _BOX2' \
  --window 20261030T123154+0530 \
  --output experiments/junction_eval/evidence/iit_gate_box2_timestamp_mapping_sample.jsonl
```

Input is tracks or events JSONL with `ts` (or a GT point timestamp), plus `camera_id`, `camera_name`, `camera_view`, or recorder `cam`. Only closed segments are candidates. ffprobe measures media duration when available; otherwise provenance says `wall_close_interval`. `--no-ffprobe` disables probing.

Each result has `mapped`, `ambiguous`, or `unmapped` status, all candidate paths, segment wall open/close, media-time estimate, review interval, tolerance, and duration provenance. Time estimates are **review aids**, not observed truth. Media PTS may differ from recorder wall time; inspect the video interval.

## 3. Blank queue and independent GT schema

```bash
.venv/bin/python -m experiments.junction_eval.cli review-queue \
  --manifest e0_capture/manifest.jsonl \
  --gate-config experiments/crossing_flow/configs/IIT_GATE_TIRAHA__BOX2.proposal.json \
  --repo-root . \
  --camera 'IIT GATE TIRAHA _BOX2' \
  --window 20261030T123154+0530 \
  --output experiments/junction_eval/review_queue/iit_gate_box2_20261030.blank.jsonl
```

Repeat `--gate-config` for multiple views. Tasks are full closed-segment × gate combinations with `review.state=pending` and `observed_crossings=[]`. Candidate detections, classes, or counts are not imported. The checked-in BOX2 gates remain calibration-derived proposals pending visual approval. No Box4 gate config exists here, so no Box4 queue was generated.

`ground_truth.schema.json` defines independent events with:

- unique `event_id`, camera/view, gate/arm, `entry|exit`, detailed class;
- exactly one observed timestamp or start/end interval, with timezone;
- reviewer state and reviewer identity for `reviewed` events;
- `provenance.method=independent_video_review` and video evidence;
- optional `origin_arm`, `exit_arm`, origin/exit views, and `association_review`.

Reviewers should create GT by observing the video, not by copying candidate `crossing_events.jsonl`. Pending and insufficient-evidence records stay in output exclusions. Python `validate_event` provides dependency-free validation; the JSON Schema can be used by external editors/validators.

## 4. Event-count evaluator

```bash
.venv/bin/python -m experiments.junction_eval.cli evaluate \
  --ground-truth /path/to/reviewed_gt.jsonl \
  --candidates /path/to/crossing_events.jsonl \
  --coverage-audit experiments/junction_eval/audits/iit_gate_box2_coverage.json \
  --tolerance 2.0 \
  --relative-gate 0.10 \
  --min-coverage 0.90 \
  --review-complete \
  --output /path/to/evaluation.json
```

Do **not** pass `--review-complete` until the selected video/gate queue is independently and completely reviewed. Without it, count gates remain `insufficient_evidence`.

Matching is deterministic and one-to-one: chronological GT chooses its nearest unused same-key candidate within tolerance. Match keys are category/camera/arm/movement/class; observed intervals use their midpoint. Inputs remain separate into `crossing` and derived ordered `turn` categories.

Candidate turns require reciprocal entry/exit pairing with completed exit status, and both pair members must be confirmed. GT turns declare origin and exit arms. A turn spanning different views stays `cross_camera_incomplete` and is excluded unless its explicit `association_review` is `reviewed` and names a reviewer. The same restriction applies to candidate cross-camera pairs, preventing a track ID alone from becoming reviewed association evidence. Duplicate event IDs on either input are rejected before scoring.

Buckets report TP/FP/FN, GT/candidate counts, signed error (`candidate - GT`), absolute error (`abs(signed)`), relative error, coverage gaps, and evidence limitations. Coverage is selected by event time when the same view occurs in multiple windows; ambiguous multiwindow buckets fail closed. Turn gates require sufficient coverage on every involved camera view and retain `coverage_by_view`. Zero-GT buckets have no relative percentage or ±10% decision.

A ±10% pass/fail requires nonzero GT, declared complete review, no review exclusions, and sufficient coverage. Raw counts remain available when a gate is `insufficient_evidence`; they are not promoted to an accuracy claim.

## 5. Optional ffmpeg evidence extraction

```bash
.venv/bin/python -m experiments.junction_eval.cli extract \
  --segment e0_capture/20261030T122835+0530/IIT_GATE_TIRAHA__Box4__cv96vl/seg_0000.ts \
  --media-time 4 --before 2 --after 2 \
  --clip --contact-sheet \
  --output-dir experiments/junction_eval/evidence/review-4s
```

Use `--clip` or `--contact-sheet` independently; no flag defaults to a contact sheet. Extraction uses local argv subprocesses (never a shell), `-n` (never overwrite), PTS normalization, a 120-second subprocess timeout, and ffprobe validation for a video stream. Missing, empty, streamless, or nonzero-exit artifacts are failures. Partial clips can be shorter than requested on damaged banked video.

## Limitations / next required evidence

1. BOX2 geometry is unapproved and existing candidate smoke events are not GT.
2. Box4 needs an independently reviewed gate configuration before its queue/evaluation.
3. Generated blank queues are incomplete review work; no human-reviewed GT JSONL is present.
4. Wall coverage is not full decoded coverage. High ratios on 2026-10-31 coexist with 68/69 deaths, so those windows are not automatically accuracy-qualified.
5. Mapping is estimated from recorder wall clock and media duration; ambiguous/unmapped rows require manual interval review.
6. The evaluator does not stitch fragmented tracks or infer cross-camera identity.
7. No live VLM/camera, end-to-end latency, detector/tracker, class-transfer, or night/rain validation was run.
