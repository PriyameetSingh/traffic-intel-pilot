# Digital-twin replay exporters

Standard-library Python tools for turning observed video/model tracks into browser replay bundles. Outputs remain **proposal analytics**, not accepted traffic counts or proven world-coordinate geometry.

## Repo-local paths

Run commands from the repository root. Current source families:

| Data | Source and calibration |
|---|---|
| Original IITK BOX2 | `local-captures/legacy/iit-gate-full30/` plus `geo/overlay_fit_operator.json` |
| New IITK BOX1 bounded preview | `local-captures/IIT_GATE_TIRAHA_20261209_PROVEN3_DAYLIGHT_v3/` and matching `IIT_GATE_TIRAHA_CURRENT_RESULTS_20261210/`, through `geo/overlay_fit.json` |
| Allenganj fixed BOX approaches (BOX1/BOX2/Box4) | `local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/` and recovered `local-captures/replay-inputs-20261210/`, with per-camera calibration evidence including `geo/overlay_fit.json` and package-specific `calibration.json` |
| Generator output | `digital-twin/public/data/traffic/<junction-id>/` |

Input archives, archive extraction caches and generated runtime payloads are intentionally local/unversioned. `local-captures/legacy/iit-gate-full30/` contains the underlying BOX2 tracks, frame metrics, gate events and first-segment source media needed to rerun the existing replay without external Downloads paths.

## Media preparation

```powershell
python experiments/digital_twin/prepare_replay_media.py SOURCE.ts OUTPUT.mp4
```

The helper uses a lossless MPEG-TS → MP4 frame copy with `-copyts -start_at_zero`, then verifies zero start, frame count, dimensions and duration before atomically replacing output. It retains the original source unchanged. It is self-contained in this repository; no external review-portal helper or absolute path is required.

Allenganj's container-duration difference needs the explicitly named fallback:

```powershell
python experiments/digital_twin/prepare_replay_media.py `
  --validated-copyts-start-zero-alternative SOURCE.ts OUTPUT.mp4
```

This changes only the documented container-duration tolerance to 0.2 s. It retains every frame/dimension/start check and does not repair timing claims, infer wall-clock synchronization, or change source-quality status.

## Replay export

`export_traffic_replay.py` applies a camera-specific ground homography to native-resolution track pixels and joins selected scheduled observations/events to per-file media time. It preserves per-observation classes, excludes rejected ground positions rather than relocating them, records hashes and groups run-scoped IDs. Always use the correct camera preset and actual source/calibration dimensions.

Existing event file exports remain supported. Use `--events-not-run` (or `--no-events`) when no compatible reviewed event gate was run; this produces `events: []` plus an explicit `event_status`, not a zero-crossing claim. Optional source metadata—`--source-status`, `--source-note`, `--event-status`, and `--crossing-allowed`—is carried into the run and manifest.

Use `--preserve-default` for every added run except the intentionally selected default run. Repeated invocations merge/replace only that run entry.

The full current rebuild/provenance guide is `REBUILD_REPLAY_BUNDLES_20261210.md`.

## Calibration incident: IITK BOX2

The older automatic BOX2 fit incorrectly assigned the Kalyanpur approach to IIT Kanpur Main Road. **Do not regenerate that view from `geo/overlay_fit.json`.** The current replay uses `geo/overlay_fit_operator.json` with the operator-assigned NH34 way `1105715128` and pose yaw 156°, pitch 19.45°, FOV 73.8°.

Review or revise a camera with:

```powershell
python tools/verify_ui.py --camera "IIT GATE TIRAHA _BOX2" --arm-way-id 1105715128 --arm-bearing 141 --yaw 141
```

The seed never overwrites legacy inputs. Only saving after operator-view review creates an operator calibration. Operator-view alignment is still not surveyed metric accuracy. Apply the same verification to new inputs: Allenganj's older fit remains marginal/unvalidated and IIT BOX1 is only a short failed-source engineering preview with crossing analytics disabled.

## Verification

From the repository root:

```powershell
python -m unittest discover -s experiments/digital_twin -p "test_*.py" -v
cd digital-twin
node scripts/test-traffic-sites.mjs
node scripts/test-crossing-geometry.mjs
node scripts/test-crossing-analytics.mjs
node scripts/test-crossing-charts.mjs
node scripts/test-traffic-replay.mjs
npm.cmd run build
```

Also exercise the actual viewer: valid scene alignment, media playback, camera/model isolation, geometry persistence and source-specific feature restrictions. A success message or production build alone does not establish calibration or traffic accuracy.
