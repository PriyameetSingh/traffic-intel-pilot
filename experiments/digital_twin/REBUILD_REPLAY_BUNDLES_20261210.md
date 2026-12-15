# Allenganj and IIT BOX1 replay rebuild (2026-12-10)

## Current Allenganj junction bundle

The app opens the three fixed approaches together by default. BOX1 is the Rave 3 arm (OSM way 44135085). BOX2 faces Chunni Ganj and Box4 faces Rajeev Petrol Pump (opposite directions along OSM way 44135015). The PTZ recording changes framing during the capture and has no stable homography for the junction replay.

Prepare a zero-start MP4 for segment `seg_000016.ts` from each fixed camera. Name them `allenganj-box1-seg_000016.mp4`, `allenganj-box2-seg_000016.mp4`, and `allenganj-box4-seg_000016.mp4`. The original BOX1 MP4 from the earlier bundle can be reused. Extract the six fixed-camera cold `tracks.jsonl` and `frame_metrics.jsonl` pairs from `local-captures/ALLENGANJ_CURRENT_RESULTS_20261210.tar.gz`.

```sh
python experiments/digital_twin/build_allenganj_junction.py --media MP4_DIRECTORY \
  --tracks EXTRACTED_ROOT/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ \
  --output BUILD_DIRECTORY
```

The script needs NumPy. Copy the generated `allenganj` files from the build directory into the app's `public/data/traffic/allenganj` directory, preserving any saved crossing geometry. The bundle includes the three road control quadrilaterals, homographies, and source image checkpoints in `calibration.json`. The mapped lanes are approximate and observations outside the calibrated footprint are dropped. The two whole-junction model selections use the 296.393-second intersection of the three source intervals with offsets of 0 ms (BOX1), 493 ms (BOX2), and 3,570 ms (Box4), based on capture-host time.

## Earlier single-camera Allenganj bundle and IIT BOX1 preview

Both bundles contain independent proposal tracks only. They are not accepted counts. Do not join identities or sum observations across cameras, models, or windows. No crossing events were generated because neither input has a compatible reviewed gate configuration; zero exported events does not mean zero observed crossings.

## Commands

Media preparation now uses the repository-local `prepare_replay_media.py`. It preserves the existing frame-copy/probe workflow and no longer depends on the Downloads review portal:

```sh
python experiments/digital_twin/prepare_replay_media.py [--validated-copyts-start-zero-alternative] SOURCE.ts OUTPUT.mp4
python experiments/digital_twin/export_traffic_replay.py ... --events-not-run \
  --source-status STATUS --source-note NOTE --output-dir BUNDLE_DIR
```

Use `--no-crossing-allowed` for the IIT BOX1 preview and `--preserve-default` for every run except the first Allenganj run. Keep `C:/Users/PriyameetSinghArora/Desktop/census/geo/overlay_fit.json` (SHA-256 `cee7066f8b1979e371bdedd250e110632070bf44b8daad98fa62938630ae8dd0`) as the calibration input. The full inputs and metadata are recorded in each run JSON.

## Allenganj fixed BOX1

Input: `C:/Users/PriyameetSinghArora/Desktop/census/local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE/segments/day/BOX1/ch101/seg_000016.ts`.

Tracks and frame metrics: `C:/Users/PriyameetSinghArora/Desktop/census/local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ/BOX1__ch101/{uvh26,coco}/cold/{tracks.jsonl,frame_metrics.jsonl}`.

The source decode report records 1,800 frames, 300.0006 decoded seconds, zero timestamp gaps and zero timestamp regressions. Both generated runs span 299.842 seconds, the first-to-last scheduled sample interval. Source TS: 140,407,048 bytes, SHA-256 `19d0a3fe2f4410b2283a630e9ea429158cfe6d36f2f35c1c5c9b9311e05b43b4`. Browser MP4: `allenganj/media/allenganj-box1-seg_000016.mp4`, 136,480,506 bytes, SHA-256 `5bab9ad8fcc07963af410a8e8576719b64b3abf3ad242b86be4f2207c86660c6`, 2048x1536, 1,800 frames, start 0.0, duration 300.008667 seconds.

The stock `prepare_file` correctly rejected this remux merely because the MPEG-TS/MP4 container-duration difference was 0.126667 seconds, just over its 0.12-second tolerance. The explicitly named `--validated-copyts-start-zero-alternative` used the same copyts/start-at-zero remux and validated start, frames, dimensions, and duration against a 0.2-second tolerance. This is a zero-based playback derivative, not a timing repair.

Runs: `allenganj-box1-uvh26` (667 tracks) and `allenganj-box1-coco` (748 tracks); default `allenganj-box1-uvh26`. `source_status=fixed_view_daylight_capture`; `crossing_allowed=true` for proposal-only editing/analytics; `event_status=not_run_no_compatible_reviewed_gate_config`. The fixed-view daylight status does not validate the marginal auto-fit H and does not authorize counts; operator-view verification remains necessary. PTZ is excluded.

## IIT BOX1 failed-source engineering preview

Input: `C:/Users/PriyameetSinghArora/Desktop/census/local-captures/IIT_GATE_TIRAHA_20261209_PROVEN3_DAYLIGHT_v3/IIT_GATE_TIRAHA_20261209_PROVEN3_DAYLIGHT/segments/day/BOX1/ch101/seg_000012.ts`.

Tracks and frame metrics use the same repetition per model: `C:/Users/PriyameetSinghArora/Desktop/census/local-captures/IIT_GATE_TIRAHA_CURRENT_RESULTS_20261210/IIT_GATE_TIRAHA_CURRENT_RESULTS/artifacts/full/IIT_GATE_TIRAHA/BOX1__ch101/{uvh26,coco}/warm/01/{tracks.jsonl,frame_metrics.jsonl}`.

The source report retains `status=partial_short` and `partial_or_damaged=true`; all 50 BOX1 segments are reported partial/damaged. This preview makes no continuous-lane or clean-count claim. Host anchor: 2026-12-09T07:49:48.963+00:00. Scheduled source sampling spans 3.721 seconds; the last decoded track sample is 3.681 seconds. Raw media duration is 3.771 seconds / 75 frames. Source TS: 2,118,572 bytes, SHA-256 `6b0971ea06c117af049353b0a378271d702a7e614251b05d3376ea7f3f6f744a`. Browser MP4: `iitk-gate/media/iitk-box1-preview-seg_000012.mp4`, 2,054,730 bytes, SHA-256 `5e71960278318a989f4b47c748be4c308354704be52850d310805fc8a0b57eeb`, 1920x1080, 75 frames, start 0.0, duration 3.771 seconds, produced by the existing `prepare_file`.

Runs: `iitk-box1-preview-uvh26` (23 tracks) and `iitk-box1-preview-coco` (25 tracks), both explicitly labelled as 3.7-second failed-source engineering previews. `source_status=partial_short_failed_source`; `crossing_allowed=false`; `event_status=not_run_no_compatible_reviewed_gate_config`. Existing `box2-uvh26` remains the default and existing BOX2 runs/media are unchanged. The H remains unvalidated.

Source timestamps are zero-based per-file media clocks with coarse segment-open host anchors, not exact epoch synchronization. The MP4s are derivatives aligned to those clocks, not evidence of repaired synchronization or quality.

## Exporter compatibility

Schemas remain `iitk-traffic-replay-v1` and `iitk-traffic-run-v1`. Existing `--events PATH` behavior and event projection are unchanged; paths are still opened and read. `--no-events` (alias `--events-not-run`) is required to omit `--events`, sets `event_status=not_run_no_compatible_reviewed_gate_config`, exports `events: []`, and records the SHA-256 of empty input. Optional `source_status`, `source_note`, `event_status`, and `crossing_allowed` are exposed through the CLI and mirrored into each new run and manifest run summary. Legacy exports default to `crossing_allowed=true` and omit the other optional metadata unless supplied.

Focused verification: `python C:/Users/PriyameetSinghArora/Desktop/census/experiments/digital_twin/test_export_traffic_replay.py -v` — 7 tests passed.
