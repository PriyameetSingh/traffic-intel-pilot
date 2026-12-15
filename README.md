# Kanpur traffic digital twin and analytics

One repository for the browser-based junction twin, camera calibration/review, replay export, media preparation, inputs and original analysis tooling.

## Municipal pilot

Start with the [product roadmap](docs/municipal/ROADMAP.md) for the proposed Kanpur pilot, release criteria and decisions. The [engineering plan](docs/municipal/BUILD-PLAN.md) defines the Allenganj work packages, measurement contracts, PCU calculation and missing-junction evaluation. The working baseline is commit `ce6d4b0`.

Operational replay is **proposal analytics**, not accepted traffic measurement. Capture quality, camera calibration, model accuracy and reviewed truth are separate gates. Camera/model identities are never merged across runs and no zero-count result is inferred from unobserved gaps or unrun gates.

## Run the digital twin

The [commissioner walkthrough](docs/municipal/COMMISSIONER-DEMO.md) covers the default Kanpur presentation, its research labels and the local rehearsal sequence.

Requirements:

- **Node.js 24 or newer** for the web viewer.
- **Python 3.10+** for exporter/calibration/test tooling (standard-library scripts need no extra Python packages).
- **ffmpeg and ffprobe on PATH** only when preparing new MP4 derivatives; prebuilt local media needs neither.

On Windows, run **`START-DIGITAL-TWIN.bat`** from the repository root. It checks Node, installs the locked frontend dependencies if needed, and opens <http://127.0.0.1:5173/?demo=1>.

Equivalent shell commands:

```powershell
cd digital-twin
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1
```

Direct replay links:

- Commissioner presentation: <http://127.0.0.1:5173/?demo=1>
- Engineering junction launcher: <http://127.0.0.1:5173/?traffic>
- IITK Gate: <http://127.0.0.1:5173/?traffic=iitk-gate>
- Allenganj: <http://127.0.0.1:5173/?traffic=allenganj>

The frontend, local map, tracks and replay videos load from this repository. The current setup starts no cloud deployment and requires no external video-upload service. Node development services listen on loopback by default.

## Synthetic citywide demo

Select a mapped junction and choose **Open 3D traffic** or open [Allenganj in 3D](http://127.0.0.1:5173/?simulation=3d&site=kanpur-002). Switch **3D vehicles** on to run the illustrative two-minute loop. The demand slider selects the modeled time of day. Switching off removes the vehicles and stops their updates. In the separate recorded replay the same switch hides the overlay while video playback continues. Use the port shown by Vite if it differs.

The 3D paths cover 128 sites. Atal Ghat lacks suitable local road geometry. To regenerate paths from the KMC road polygons, install Shapely 2 in the Python environment and run `python experiments/digital_twin/build_kanpur_vehicle_routes.py` from the root. Rendering paths describe neither measured turns nor legal network connectivity.

Open <http://127.0.0.1:5173/?simulation=kanpur> for a **synthetic concept demo**, not live or validated traffic data. It maps the 129 supplied camera locations that have coordinates; BARADEVI and GAUSHALA PRATHAM remain listed as awaiting coordinates. The demo assumes ideal camera availability and visibility, assigns assumed volumes and capacity to each site, and uses only vehicle-class proportions from the four full-duration UVH runs (IITK BOX2 and the three fixed Allenganj approaches). It excludes the short failed-source preview and does not turn raw UVH track rates into traffic counts.

The registry and deterministic generated scenario live under `digital-twin/public/data/simulation/`; the observed replay manifests and runs are never modified. To rebuild the fixture, run `python experiments/digital_twin/build_kanpur_synthetic_demo.py` from the repository root. The dashboard's **Model & sources** panel states every modeling assumption.

## Repository layout

| Path | Owner / purpose |
|---|---|
| `digital-twin/` | Node/Vite Three.js viewer, replay UI, tests and optional city-upload backend |
| `digital-twin/public/data/kanpur/` | Built-in Kanpur GIS assets and baked map tiles |
| `digital-twin/public/data/traffic/` | Junction manifests and generated local replay bundles |
| `experiments/digital_twin/` | Standard-library exporters, media copy/validation, tests and rebuild guides |
| `local-captures/` | Original captures, selected extracted model outputs and legacy replay inputs; locally required, not versioned |
| `geo/` | Camera pose/homography evidence and operator-provided corrections |
| `tools/` | Camera calibration review UI and supporting utilities |
| `e0_capture/`, `experiments/`, `irc/`, `audit/` | Original research, video analytics and evaluation tools |

The uploaded-city backend is optional for traffic replay. If the GIS city uploader is needed, configure `digital-twin/server/` from its `.env.example` and documentation; do not create an administrator token in shared files or chat.

## Local assets versus version control

Both code and required runtime assets are retained in this repository directory. Not all runtime bytes belong in Git history:

- `local-captures/` is intentionally ignored and can contain tens of GB of source media/archive data.
- `local-captures/legacy/iit-gate-full30/` preserves the selected underlying tracks, events, frame metrics and source media for the original IITK replay.
- `local-captures/replay-inputs-20261210/` preserves the exact selected Allenganj model inputs recovered from its supplied archive.
- `digital-twin/node_modules/`, `dist/`, backend dependencies and production build output regenerate with package/build commands.
- `digital-twin/server/storage/` contains uploaded city state and private share links, if that optional backend is used. Keep it local.
- Packaged traffic `runs/*.json`, `media/` and large baked-map/raw-building assets are generated/local runtime assets, not default version-control content. Manifests, source exporter code and operator crossing geometry remain reviewable configuration.

**Do not delete ignored runtime assets merely because they are untracked.** The viewer needs the baked map tiles and packaged replay payloads. Preserve them in backups or reproduce them with the documented builders. A fresh machine needs the chosen source/runtime data package in addition to source code.

## Add or update a replay

1. Establish camera identity, fixed preset/view, media clock, usable coverage and source-quality status. Keep damaged/partial inputs explicitly bounded and labelled.
2. Review the camera/osm arm/map overlay. A VLM or auto-fit label is not verified ground control. Version the chosen calibration and preserve its hash.
3. Prepare bounded, aligned browser media; never repair timing silently or concatenate clips with unverified gaps.
4. Export real observations through the correct camera/view calibration and per-file media clock. Preserve per-frame classes and explicit evidence limitations.
5. Add the replay manifest and any crossing configuration under the proper junction and camera. Never reuse a different camera's homography or polygon.
6. Register the junction in `digital-twin/public/data/traffic/sites.json`. If a new site needs editable crossing geometry, also add its ID to the explicit allowlist in `digital-twin/server/lib/crossingGeometryDevPlugin.mjs`.
7. Run focused exporter/data tests, then build and exercise the actual camera, video, model switching and source restrictions in Chromium.

Canonical rebuild/input provenance: `experiments/digital_twin/REBUILD_REPLAY_BUNDLES_20261210.md`. The workflow guide is `experiments/digital_twin/README.md`.

## Calibration review

```powershell
python tools/verify_ui.py --camera "IIT GATE TIRAHA _BOX2" --arm-way-id 1105715128 --arm-bearing 141 --yaw 141
```

The local UI preserves legacy inputs while previewing an operator candidate. Saving records the selected pose in `geo/overlay_fit_operator.json`. Operator-view alignment is not surveyed metric calibration or ground-truth traffic accuracy.

## Verify

From the repository root:

```powershell
python -m unittest discover -s experiments/digital_twin -p "test_*.py" -v
python -m unittest discover -s tools -p "test_verify_ui.py" -v

cd digital-twin
node scripts/test-traffic-sites.mjs
node scripts/test-crossing-geometry.mjs
node scripts/test-crossing-analytics.mjs
node scripts/test-crossing-charts.mjs
node scripts/test-traffic-replay.mjs
npm.cmd run build
```

For one-shot production output, `npm.cmd run build` creates `digital-twin/dist/`. Serving the development viewer or running that build does not start the optional upload backend.

## Before committing

Use normal Git status/diff review, but never add `.env`, API keys, private share links, entire captured media folders, generated `node_modules` or `dist`. Unexpected changes made by other operators are preserved as their work; do not normalize or overwrite source evidence to make a test pass.
