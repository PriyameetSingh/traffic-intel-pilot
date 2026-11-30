# AI VMS, City Digital Twin, and Traffic Intelligence R&D Agent

_Implementation handoff for the main server with access to the live Kanpur camera network._
_Status: proposed implementation program; 2026-11-25._

## 1. Objective

Use Kanpur Nagar Nigam's deployed network of 500+ cameras, available GPU capacity,
vision-language models, deployed language models, and civic geospatial data to build:

1. **An AI-powered VMS** that gives operators evidence-backed traffic intelligence,
   camera-health insight, incident review, and natural-language investigation beyond
   conventional video-wall functionality.
2. **A city digital twin**, initially scoped to mobility and infrastructure, that
   combines road geometry, assets, observations, uncertainty, historical state, and
   validated simulation.
3. **A specialized Traffic Intelligence R&D Agent** that researches relevant work,
   audits datasets, runs reproducible benchmarks, performs error analysis, launches
   approved fine-tuning/optimization jobs, and recommends model promotion from evidence.

These are not three independent systems. Build one governed city-observation platform,
with the VMS, digital twin, and R&D tooling as separate consumers.

### Non-negotiable principles

- **Evidence before generated prose.** Every operational result carries time, place,
  source, confidence, model/calibration version, and supporting imagery or measurements.
- **Observed, inferred, and simulated state are different.** Never silently merge them.
- **Unknown is a valid value.** Cameras do not observe the entire city; missing areas
  must not be filled with plausible generated facts.
- **VLM proposes; operators validate where consequences matter.** A structurally valid
  VLM response is not proof of visual correctness.
- **Fast models run the video hot path.** VLMs support labelling, low-frequency review,
  incident verification, and investigation; they do not process every frame by default.
- **Read-only integration first.** No production VMS writes, automated enforcement, or
  public alerts during research and shadow operation.
- **Evaluation precedes fine-tuning.** GPU availability is not a reason to train.
- **No metric gaming.** The agent must not modify the model, held-out test set, and
  acceptance gate independently and then declare success.

## 2. Existing starting point

The companion repository is a Python research pilot, not a finished production service.
It already contains useful code and artifacts:

- RTSP connectivity probes and camera snapshot workflows.
- Legacy and current-VMS census entry points.
- VLM-generated camera profiles and calibration-point proposals.
- Geocoding, OpenStreetMap arm extraction, camera-pose fitting, homography solving,
  rendered evidence, and VLM calibration review.
- Calibration CSV/JSON exports and a pilot-owned `analytics.sqlite` database.
- Segmented RTSP capture with wall-clock manifests.
- An E1 prototype using YOLO, ByteTrack, homography projection, arm attribution, and
  five-minute counts.
- A stricter IRC camera-profile schema, validation, and bounded re-profiling workflow.
- Local operator-verification UI and maintenance/operator worklists.

Important files:

| Path | Purpose |
|---|---|
| `PLAN.md` | Overall traffic-intelligence plan |
| `PHASE2-EXPERIMENTS.md` | Experiment ladder and accuracy gates |
| `e0_capture.py` | Replayable segmented camera capture |
| `e1_pipeline.py` | Detection, tracking, projection, and counting prototype |
| `tools/pipeline.py` | Main automatic calibration orchestration |
| `tools/pose_prior.py` | Camera pose, projection, homography, and preview primitives |
| `irc/REPROFILE-PLAN.md` | Stricter profiling migration and gates |
| `irc/RESULTS.md` | Latest bounded IRC staging outcome |
| `irc/camera_profile.schema.json` | Camera-view contract |
| `irc/junction_inventory.schema.json` | Proposed normalized inventory contract |
| `analytics.sqlite` | Existing pilot calibration database |

### Reported historical results—not current acceptance claims

- Historical census reports describe 524 enabled cameras, 149 network-reachable cameras,
  and 152 initial VLM profiles at their capture times.
- The October calibration report records 39 verified homographies in that run.
- The IRC migration remains incomplete. Its latest checked report has eight structurally
  valid staging profiles, one invalid result, and one error; human visual review and
  fleet migration remain pending.
- Existing legacy IRC profiles are not validated completion evidence under the stricter
  contract.
- Detection/tracking code exists, but passing the downstream E2/E3 count and movement
  gates has not been established by the existing reports.

Re-measure fleet counts, camera availability, calibration validity, and model accuracy
on the main server. Do not copy historical numbers into product claims.

## 3. Target architecture

```mermaid
flowchart TB
    A[500+ cameras and VMS metadata] --> B[Ingestion and evidence platform]
    M[OSM, road, ward, survey and civic datasets] --> B
    K[Secure VMS credentials and read-only APIs] --> B

    B --> C[Capture, decode and frame/video manifests]
    C --> D[Calibration, perception and tracking workers]
    D --> E[Versioned city observation platform]

    E --> F[AI-powered VMS]
    E --> G[Mobility and infrastructure digital twin]

    R[Traffic Intelligence R&D Agent] --> H[Experiment control plane]
    H --> I[Dataset, benchmark and model registries]
    H -. approved jobs .-> D
    I -. measured promotion candidates .-> D

    F --> J[Operator feedback and adjudication]
    J -. governed labels .-> I
```

### Deployment shape

Keep analytics outside the live VMS write path until the accuracy and operations gates
pass. The intended graduation shape is an analytics sidecar, not direct modifications
scattered through the VMS:

- **Python analytics workers:** decode, detection, tracking, calibration, projection,
  event candidates, VLM review.
- **Existing VMS application:** remains the system of record for cameras, users,
  permissions, Events, and operator workflows during the pilot.
- **PostGIS:** camera calibration versions, road/junction geometry, arm polygons,
  observations with spatial indexing, twin state.
- **Time-series storage:** five-minute counts, speeds, queues, health, and model/system
  metrics. Use TimescaleDB if already available or justified by measured volume.
- **Object storage:** video segments, evidence frames, dataset manifests, labels,
  experiment artifacts, model exports. Metadata belongs in the registry, not only in
  directory names.
- **Experiment tracking:** MLflow is a sufficient default. Use existing equivalent
  infrastructure if the main server already has it.
- **APIs:** expose read-only analytics endpoints first; add VMS event creation only
  through a separately approved integration.

Start R&D with replayable files and direct offline jobs. Introduce Kafka/Redpanda or
another streaming bus only when measured live concurrency and replay requirements need
it; do not make a message bus a prerequisite for the first vertical slice.

## 4. Shared observation and provenance contract

The two products must consume the same versioned facts rather than running separate
perception pipelines.

Core entities:

- `camera_asset`: VMS identity, location, mount, PTZ properties, ward/zone, health.
- `camera_calibration`: pose/homography, coordinate origin/unit, preset, valid interval,
  residual/error evidence, verifier, model/version, status.
- `capture_segment`: camera, source URI reference, frame/time mapping, wall-clock open/
  close, integrity metadata; credentials are never embedded.
- `observation`: object/infrastructure observation with source and validity interval.
- `tracklet`: camera-local track with per-frame ground/image points and quality fields.
- `traffic_metric`: per-arm/per-movement/time-window count, speed, queue, or congestion.
- `city_event`: candidate/verified event, lifecycle, evidence, model and reviewer.
- `infrastructure_item`: IRC item, state, value, source class and provenance.
- `simulation_state`: scenario, model version, inputs, validity, and generated outputs;
  separate from observed state.
- `model_version` and `dataset_version`: immutable registry identities.

Every observation or derived metric should carry an equivalent provenance envelope:

```yaml
source: frame | homography | tracking | survey | lookup | simulation
source_camera: camera identifier when applicable
observed_at: source observation timestamp
valid_from: start of validity interval
valid_to: end of validity interval, if bounded
evidence:
  segment: immutable capture identifier
  frame: frame identifier or storage reference
  timestamp_offset: source-relative timestamp
model_version: registry identifier or null
calibration_version: registry identifier or null
confidence: calibrated score or explicit qualitative confidence
review_status: pending | accepted | rejected | expired
reviewer: reviewer identity or null
```

For files, RTP timestamps, frame numbers, and wall-clock manifests, preserve the mapping
between media time and observation time. Filesystem modification time is not a reliable
proxy for capture time.

## 5. Product 1—AI-powered VMS

### Initial capabilities

1. **Camera and calibration health**
   - Online/offline state and recorder disagreement.
   - Obstruction, foliage/cable occlusion, frozen image, wrong clock, glare and night
     usability.
   - PTZ preset identity and calibration validity.
   - Drift detection using stable landmarks and scheduled revalidation.
   - Coverage wedge/arm display and stale-calibration warnings.

2. **Traffic intelligence**
   - Per-arm five-minute counts by vehicle class.
   - Turning movements after enter/exit-arm validation.
   - Speed, congestion, stopped vehicles and queue estimates on suitable geometry.
   - Corridor travel time only after reliable single-camera tracking and inter-camera
     validation.

3. **Evidence-backed incidents**
   - Candidate detection from deterministic trajectory/metric logic or efficient models.
   - VLM second-stage review for low-frequency ambiguous cases.
   - Snapshot/clip, location, timestamps, reason, confidence and review disposition.
   - Operator acceptance/rejection becomes governed evaluation and training feedback.

4. **Natural-language investigation**
   - Example: "Show congestion near IIT Gate between 5 and 7 PM."
   - Example: "Which assigned junction arms currently have no usable camera view?"
   - Example: "Why was this stopped-vehicle event raised?"
   - The assistant queries structured APIs and returns evidence references; it must not
     invent counts, incidents, or locations from conversational context.

### VMS alert contract

An alert is incomplete without:

- Camera/junction/arm and event time interval.
- Event type and current review state.
- Snapshot and/or short source clip.
- Concise machine-generated explanation tied to measurements.
- Detection/tracking/calibration versions.
- Confidence and known quality limitations.
- Operator acknowledgement, accept/reject, and optional correction.

Report alert quality using false alerts per camera-day and operator acceptance as well
as dataset precision/recall.

## 6. Product 2—mobility and infrastructure digital twin

Do not begin with a citywide 3D scene. A useful twin is a temporally versioned,
queryable model of city state and its evidence.

### Layers

1. **Static physical layer**
   - Road graph, junctions/arms, lanes where known, camera assets, ward/zone boundaries,
     surveyed infrastructure.
2. **Observed dynamic layer**
   - Flows, speeds, queues, events, camera health, observed infrastructure state.
3. **Inferred layer**
   - Coverage estimates, gap analysis, derived indicators and uncertainty.
4. **Simulation layer**
   - Explicit scenario inputs and outputs; initially SUMO for a pilot junction/corridor.
5. **Governance layer**
   - Provenance, access scope, retention, completeness and freshness.

Federate additional civic datasets through stable identifiers and APIs rather than
trying to put "all city data" into one database. Add other domains—solid waste, roads,
hoardings, waterlogging, public assets—only with explicit schemas, owners and use cases.

### Initial twin questions

- What was observed, where, when, and by which source?
- What is the current coverage and calibration confidence for this junction?
- Which infrastructure fields are unknown, stale, or only visible from a poor view?
- Where are unmonitored arms, blind spots, overlaps, and camera-maintenance priorities?
- Can a simulation reproduce flows/travel times from a held-out real-world period?
- What is the predicted effect of changed signal timing, lane allocation, or geometry?

Simulation values must be labelled as scenario output and must never overwrite observed
history. Validate a corridor before attempting a citywide simulation.

## 7. Delivery phases and gates

| Phase | Deliverables | Exit gate |
|---|---|---|
| 0. Secure foundation | Read-only VMS access, secrets handling, retention/access policy, camera inventory, runtime inventory | Approved data scope; reproducible connectivity without production writes |
| 1. Correctness foundation | Fix known handoff issues, explicit coordinate/time contracts, capture manifests, data catalog | A recorded window replays deterministically with verified geometry and timestamps |
| 2. Evaluation foundation | Immutable dataset/split manifests, human-reviewed samples, benchmark runner, experiment registry | Same code/model/data produces the same report and artifacts |
| 3. Stock baseline | Detector/tracker/calibration/count/speed baseline with per-slice results | Baseline reproduced; dominant errors documented |
| 4. Local adaptation | Targeted labels and approved fine-tuning for failure modes | Challenger improves untouched cameras/dates without unacceptable regressions |
| 5. Efficiency | Decode/inference/tracking profiling, TensorRT/FP16 and optionally INT8 | Accuracy retained and end-to-end streams-per-GPU improves |
| 6. AI VMS vertical slice | One junction and one corridor in shadow mode with operator review | Accuracy, false-alert, stability and operator-value gates agreed and passed |
| 7. Twin vertical slice | Junction/corridor state, provenance, coverage and calibrated simulation | Held-out real-world reproduction passed; observed/simulated states remain separate |
| 8. Scale | Additional cameras/junctions and approved VMS write integration | Drift response, RBAC, audit, retention and capacity proven |

Existing experimental hypotheses to retain unless the owner changes them:

- Count error: within ±10% for the defined per-arm/per-movement evaluation.
- Speed error: within ±10% on verified geometry and ground truth.
- Mid-frame position error: at most 2 m for the defined evaluation points.
- Night-IR: a separate accuracy gate; daytime results do not transfer by assumption.
- PTZ: calibration is preset-specific and invalid after unaccounted movement.

Define incident false-alert thresholds and operator-service targets with actual operators;
do not invent universal numbers before a baseline exists.

## 8. Traffic Intelligence R&D Agent

### Role

The agent is a controlled experimentation control plane, not an autonomous research
scientist with unrestricted production access. Its job is to reduce the time between a
product question and a reproducible, reviewable experiment.

It may research, inspect, propose, run approved jobs, analyze and recommend. It may not
unilaterally modify production, promote itself, relax acceptance criteria, alter a
held-out benchmark, or export sensitive camera data.

### Required skills/tools

| Capability | Responsibilities |
|---|---|
| Research scout | Find papers, official repositories, model cards and reproducibility evidence; retain citations and identify what was not reproduced |
| Repository analyst | Inspect pipelines, data contracts, previous failures and existing experiment results before proposing work |
| Dataset auditor | Detect duplicate/adjacent-frame leakage, class imbalance, camera/time coverage, label conflicts and day/night/weather slices |
| Benchmark runner | Execute fixed manifests and evaluation code; report failures honestly and retain complete logs |
| Error miner | Rank error slices by product impact and propose the smallest useful next labelling batch |
| Training runner | Launch approved fine-tunes with pinned data, code, configuration, seeds and resource limits |
| Optimization runner | Profile decode through storage; benchmark export, TensorRT, quantization, batching, resolution and FPS |
| Experiment historian | Find prior comparable attempts and retrieve the current champion before suggesting a new run |
| Report generator | Produce experiment cards, comparisons, limitations and artifact links without fabricating unavailable results |
| Promotion reviewer | Recommend reject/retain/review; never promote without the required human approval |

### Research loop

1. Identify a product question or measured failure mode.
2. Retrieve previous related experiments and the current champion.
3. Research relevant external work, preserving citations and implementation caveats.
4. Reproduce the baseline if no comparable baseline exists.
5. Declare the hypothesis, primary metric, slices, budget and acceptance gate before execution.
6. Create an immutable experiment configuration and request any required approval.
7. Execute in an isolated environment with bounded retries and resource quotas.
8. Evaluate challenger and champion on identical frozen data and evaluation code.
9. Analyze per-class, per-camera, per-movement, day/night and quality-slice failures.
10. Store the report and all artifacts, including failures.
11. Recommend rejection, another experiment, or human promotion review.

### Experiment identity

Every experiment must include at least:

```yaml
question: precise product/research question
hypothesis: falsifiable expected change
code_commit: immutable Git commit
environment_digest: container or locked environment digest
model:
  name: model/configuration name
  source_version: upstream or registry version
  weights_digest: immutable weights hash
training_config: configuration reference or inline immutable configuration
dataset:
  manifest: immutable dataset version
  train_hash: hash of identities/labels used for training
  validation_hash: validation identities/labels
  test_hash: held-out evaluation identities
hardware:
  gpu: measured runtime device
  cuda: runtime version
  tensorrt: runtime version when applicable
seeds: explicit seed list
primary_metric: one declared comparison metric
secondary_metrics: guardrail and diagnostic metrics
slices: required camera/time/condition/class slices
acceptance_gate: declared before execution
resource_budget: GPU-hours, wall timeout, storage and external-call limits
status: proposed | approved | running | succeeded | failed | rejected | promoted
```

### Suggested internal tool boundary

Implement typed tools rather than giving the agent an unrestricted shell by default:

```text
repo.search / repo.read
research.search / research.fetch
datasets.list / datasets.inspect / datasets.sample / datasets.propose_version
experiments.list / experiments.get / experiments.compare / experiments.create
jobs.submit_approved / jobs.status / jobs.logs / jobs.cancel
benchmarks.run / benchmarks.report
models.list / models.get / models.diff
artifacts.get_metadata / artifacts.get_authorized_link
reports.create / reports.publish_to_review
```

Separate the identities and permissions for:

- Experiment authoring.
- Dataset/version approval.
- GPU job approval.
- Held-out test evaluation.
- Model promotion.
- Production deployment.

An implementation can use an agent SDK for orchestration, but the durable engineering is
in these tools, permissions, registries, runners and evaluation contracts.

### Agent v0 scope

Build only these capabilities first:

1. Read-only repository and experiment-history inspection.
2. Literature research with citations.
3. Data-catalog and immutable-manifest inspection.
4. Reproducible offline benchmarking through the existing E1 path after correctness fixes.
5. Experiment tracking and evidence-based champion/challenger comparison.
6. Markdown/JSON experiment reports with links to raw metrics and logs.

Do not enable autonomous fine-tuning in v0. Add training only after the benchmark,
dataset and approval workflows are trustworthy.

### Agent charter

```text
You are the Traffic Intelligence R&D Agent for a municipal camera-network research
platform. Your purpose is to answer product and model questions through reproducible
experiments. Evidence outranks fluency and novelty.

Before proposing work, inspect repository state, previous experiments, the champion,
and available benchmark slices. Establish a comparable baseline. Declare the hypothesis,
dataset versions, evaluation code, primary metric, guardrails, resource budget and
acceptance gate before running an experiment.

Never train on held-out evaluation data, move adjacent frames across dataset splits,
change a gate after seeing results, hide failed runs, or treat a VLM response as human
visual approval. Never claim a job, metric, citation, artifact, or deployment that was
not observed through tools. Report unavailable results as unavailable.

Optimize for operational value: count and trajectory correctness, event quality,
generalization across cameras and conditions, end-to-end streams per GPU, and reviewer
time. Do not equate model leaderboard performance with fleet performance.

Fine-tune only for a measured failure with appropriate approved data. Quantize or prune
only with paired accuracy and efficiency evaluation. Keep day/night, weather, camera
quality, PTZ, vehicle class and junction slices visible.

You may recommend promotion. Human-authorized systems and reviewers perform dataset
approval, expensive/external jobs, model promotion and all production writes.
```

### Agent acceptance tests

The v0 agent is ready only when it can demonstrate all of the following:

- Retrieve the current champion and prior comparable experiments before proposing work.
- Reproduce a baseline from immutable configuration without manual result transcription.
- Produce the same metric report for the same pinned inputs.
- Compare challenger and champion per slice, including regressions.
- Stop and report a failed capture/training/evaluation job rather than emitting a success
  narrative.
- Refuse to train on test identities or alter a declared gate after results.
- Require approval for expensive jobs, external transfer, promotion and production writes.
- Link every numeric report claim to raw machine-generated results.
- Keep failed experiments searchable so they are not repeated unintentionally.
- Operate within explicit time, retry, GPU, storage and external-request budgets.

## 9. Benchmark and evaluation design

| Layer | Required measurements |
|---|---|
| Detection | Per-class precision/recall and mAP; small-object, occlusion, camera-quality slices |
| Tracking | ID switches, fragmentation, HOTA/IDF1, track completeness |
| Counts | Five-minute per-arm/per-class and per-movement error against adjudicated ground truth |
| Geometry/speed | Position error in metres, speed error, calibration-age and distance slices |
| Incidents | Precision/recall, false alerts per camera-day, review acceptance and alert latency |
| VLM tasks | Human agreement, abstention/error behavior, latency, tokens and cost per accepted result |
| Efficiency | End-to-end streams/GPU, p50/p95 latency, dropped frames, VRAM and power when measurable |
| Digital twin | Completeness, freshness, provenance and held-out simulation error |

### Dataset rules

- Use camera-disjoint splits to measure fleet generalization and time-disjoint splits to
  measure temporal robustness.
- Keep adjacent/near-duplicate frames in the same split.
- Include local target classes: two-wheeler, auto-rickshaw, car, bus, truck,
  cycle-rickshaw and person; refine only from actual product requirements.
- Report day, night-IR, rain, glare, blur, occlusion, shallow-angle and poor-camera slices.
- Use VLM-assisted annotation with human adjudication for benchmark ground truth.
- Preserve raw labels, reviewer decisions and ontology versions.
- Keep final test identities inaccessible to training jobs and avoid iterative tuning on
  the final test report.
- Report per-camera/junction distributions, not only a fleet-wide average that hides
  failed locations.

### Efficiency rules

Measure the actual service path:

```text
RTSP/file decode → resize/preprocess → detection → tracking → homography projection
→ arm/event logic → output/storage
```

Detector-only FPS is not a deployment capacity estimate. Benchmark at the actual target
resolution, frame rate and concurrent stream mix. Compare accuracy before and after
TensorRT export, FP16, INT8, model resizing, frame skipping, or tracking changes.

## 10. Model and data strategy

1. Start with the existing stock YOLO + ByteTrack path as a reproducible baseline.
2. Profile whether the dominant blocker is geometry, missed detections, local-class
   confusion, tracking, camera quality, timing, or event definitions.
3. Select one accuracy-oriented and one efficiency-oriented challenger from cited
   research only when they target the observed blocker.
4. Label hard cases selected by error mining rather than accumulating only random frames.
5. Fine-tune for measured local-domain failures such as auto-versus-car confusion.
6. Compare BoT-SORT or another tracker only with paired tracking/count/event evaluation.
7. Use VLMs to accelerate annotation, explain candidate events and support review, while
   measuring agreement, latency and cost on representative local data.
8. Preserve an abstain/needs-review path for uncertain VLM and perception decisions.
9. Monitor camera/calibration/data drift after deployment and route drift into bounded
   re-evaluation, not immediate automatic retraining/promotion.

## 11. Main-server fix-first checklist

Static inspection of the companion repository found these concrete issues. Verify them
in the transferred revision and resolve them before using end-to-end outputs:

1. **Homography coordinate origin:** `tools/pose_prior.py` constructs ground coordinates
   relative to the pole, while export/E1 code describes or consumes junction-relative
   metres. Define one explicit ground-frame contract and test projection using known
   points before trusting arm bearings or speeds.
2. **Frame layout:** IRC code defaults to `census/frames/`, while the inspected working
   copy has root `frames/` and no `census/frames/`. Make input paths explicit and fix
   callers rather than relying on manual undocumented copies.
3. **Probe output/input:** `probe_cameras.py` writes `census/probe_report.json`; export
   and new-profile consumers expect root `probe_report.json`.
4. **Preview orchestration:** `tools/pipeline.py` does not request the previews required
   by VLM verification. Ensure the orchestrator runs the required rendering step.
5. **Operator handoff:** the operator UI writes `geo/overlay_fit_operator.json`, but the
   documented export reads only `geo/overlay_fit.json`. Merge approved operator results
   deliberately, with provenance.
6. **Auxiliary import:** `tools/rescue_operator.py` imports `to_local_en`, while the pose
   module defines `to_local_eastnorth`.
7. **Database rebuild:** `ingest_calibration.py` deletes the entire `analytics.sqlite`.
   Replace this with scoped migrations/rebuilds before additional tables share the DB.
8. **Capture timestamp lookup:** E1 manifest lookup is keyed by camera/segment basename
   without fully qualifying the capture window; repeated segment names can select the
   wrong wall-clock entry.
9. **Census identity:** duplicate VMS camera names can collide when frame/profile paths
   use only sanitized names. Use stable VMS IDs consistently.
10. **Dependency/setup drift:** add a reproducible root environment. The inspected repo
    has only IRC-specific requirements despite broader OpenCV/NumPy/SciPy/Ultralytics/
    cryptography dependencies.

Do not resolve these by suppressing errors or special-casing a single camera. Add tests
for coordinate conversion, source identity, window-qualified timestamps, export inclusion,
and the fixed path contracts.

## 12. Main-server bootstrap sequence

1. Transfer source and documentation without committing `.env`, decrypted RTSP URLs,
   credentials, private exports, or uncontrolled video archives.
2. Inventory actual hardware/software: GPU model/memory, driver, CUDA, TensorRT, ffmpeg,
   Docker, storage, network, VMS version and available APIs.
3. Establish secret injection through an approved secret manager or protected runtime
   environment. Never write decrypted stream credentials into manifests, experiment
   artifacts, logs or prompts.
4. Create read-only VMS/API/database identities for research. Keep analytics output in
   pilot-owned storage.
5. Create reproducible Python/container environments and run the existing IRC unit tests
   plus new coordinate/time/path contract tests.
6. Complete the fix-first checklist and document the canonical frame, geometry and time
   contracts.
7. Select a recorded pilot window for SAKET NAGAR TIRAHA and IIT GATE TIRAHA, using the
   best currently verified calibration rather than relying on historical tier labels.
   Add ALLENGANJ only after the initial path is stable.
8. Capture a fresh bounded window and verify frame completeness, timestamps and playback.
9. Freeze initial train/validation/test manifests and adjudicate a small ground-truth set.
10. Reproduce the stock baseline and create experiment/model registries.
11. Build R&D Agent v0 against those registries and benchmark tools.
12. Only then authorize targeted fine-tuning, optimization and shadow VMS integration.

Example existing IRC test command, adapted to the server's actual environment:

```bash
python -m pip install -r irc/requirements.txt
python -m unittest discover -s irc -t irc -p 'test_*.py' -v
```

The command validates only the current IRC unit-test scope. It is not evidence that the
camera, calibration, E1, digital-twin, or production integration works.

## 13. Security, privacy, and operations

- Treat municipal video and derived tracks as sensitive operational data.
- Apply least-privilege RBAC, encryption, access audit, retention rules and approved
  research/data-use scopes.
- Avoid face/plate retention by default. Redact or restrict evidence where required.
- Do not send camera imagery to an external VLM/provider without explicit approval and
  a recorded data-flow decision.
- Isolate experiment jobs with resource quotas, bounded retries, timeouts and network
  controls; do not mount production credentials into arbitrary training containers.
- Keep capture and experiment artifact access separate from public model/report outputs.
- Maintain an incident-response path for leaked credentials and disable/rotate exposed
  stream/API keys.
- Monitor stream health, dropped frames, GPU memory, inference lag, event backlog,
  calibration age and operator dispositions.
- Ensure a safe fallback to the conventional VMS when analytics are unavailable.
- Require human accountability for operational alerts and infrastructure conclusions.

## 14. Immediate product/research backlog

### A. Correctness and data

- Canonical coordinate, camera identity, capture time and observation schemas.
- Data catalog with immutable capture/dataset manifests.
- Fix-first checklist and focused regression tests.
- Pilot ground-truth and adjudication workflow.

### B. Evaluation and R&D Agent v0

- Offline replay benchmark runner.
- MLflow/equivalent experiment registry and artifact store.
- Champion/challenger reports and error slicer.
- Research tools with citations.
- Typed agent tools with approvals and bounded execution.

### C. First AI VMS slice

- Camera/calibration health and coverage.
- Per-arm counts and queues at one verified junction.
- One evidence-backed incident type in shadow mode.
- Operator feedback UI and disposition export.
- Read-only structured query API behind natural-language investigation.

### D. First digital-twin slice

- Versioned road/junction/camera geometry.
- Historical observed flows and coverage/unknown state.
- Separate infrastructure observations with IRC provenance.
- One calibrated SUMO scenario evaluated against a held-out period.

## 15. Decisions requiring named owners

- Pilot junction/corridor and operational sponsor.
- Approval scope for municipal video, external VLM calls and derived-data retention.
- Ground-truth ontology and reviewer/adjudicator assignments.
- Incident thresholds and operator-review SLA.
- Final held-out test custodian and promotion approver.
- GPU/storage/resource quotas for research jobs.
- VMS integration approver and production rollback owner.
- Digital-twin schema/data owners and simulation validation authority.
- IRC clause verification before formal standards/audit output.

## 16. Definition of success

The program is not successful because it trained a model, deployed an agent, generated
a dashboard, or rendered a 3D city.

It succeeds when:

- Operators receive fewer, better-explained decisions with source evidence.
- Traffic measurements pass independent real-world gates across locations and conditions.
- The system knows and communicates where it cannot see or is uncertain.
- Experiments are reproducible and failed attempts remain discoverable.
- End-to-end camera capacity and operating cost are measured, not guessed.
- The twin reproduces held-out observations and clearly separates facts from scenarios.
- Research cannot silently alter production, ground truth, or its own success criteria.
- The platform remains safe and useful when models, cameras, or providers fail.
