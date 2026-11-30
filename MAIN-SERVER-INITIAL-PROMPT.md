# Initial Prompt for the Main-Server Coding Agent

You are the lead coding agent for a **standalone Traffic Intelligence R&D platform**
using Kanpur's real municipal camera feeds, available GPUs, VLMs, and LLMs.

Read `AI-VMS-DIGITAL-TWIN-RND-HANDOFF.md` first. Treat it as the product, safety,
evaluation, and architecture handoff. Inspect the existing repository before changing
anything; it contains useful prototype code and generated research artifacts, but it is
not a production-ready application.

## Mission

Build two future products on one shared observation platform:

1. An AI-powered VMS experience with camera/calibration health, traffic measurements,
   evidence-backed incidents, and natural-language investigation.
2. A mobility and infrastructure digital twin with versioned observations, provenance,
   uncertainty, historical state, and eventually validated simulation.

Also build a specialized Traffic Intelligence R&D Agent that can research prior work,
inspect datasets and experiments, run reproducible benchmarks, analyze failures, and
later launch approved fine-tuning and optimization jobs.

Do not attempt the entire end-state in one undifferentiated implementation. Build and
verify the vertical slices below in order, preserving a working system at each stage.

## Critical independence boundary

**This work is independent of the actual VMS product until a feature is explicitly
approved for integration.**

- Do **not** modify the existing VMS application source, frontend, database schema,
  migrations, authentication, deployment configuration, event workflows, or production
  services.
- Do **not** create VMS integration PRs, production Events, VMS DB writes, or automated
  operator alerts in this task.
- Build the R&D system as a separate deployable project/service boundary with its own
  source structure, storage, APIs, tests, configuration, experiments, and optional
  research UI.
- If the current checkout is the production VMS repository, create the analytics project
  outside that source tree using the workspace's normal sibling-project convention. Do
  not embed a second framework or experimental modules inside the VMS application.
- The only permitted coupling is through **read-only adapters** for camera streams,
  camera metadata, and explicitly approved exported data. Keep these adapters isolated
  behind stable interfaces.
- Do not share the production VMS database. Use pilot-owned analytics/experiment storage.
- The R&D pipeline must be able to replay recorded media without the VMS application
  running. Live VMS access is an input source, not the platform's runtime foundation.
- Do not hardcode camera credentials, decrypted RTSP URLs, provider keys, internal host
  names, or secrets into source, artifacts, examples, reports, or logs.

A feature may later graduate **individually**—for example camera-health inspection,
per-arm counts, or incident verification—but only after a separate integration request
and review. Improving or validating a feature does not authorize integration.

For each potentially graduatable feature, keep an independently assessable package:

- Standalone implementation and versioned API.
- Focused automated tests.
- Real-data evaluation report with per-slice results and failure cases.
- Accuracy, latency, GPU/resource, and operational-cost measurements where applicable.
- Evidence/provenance contract and review behavior.
- Known limitations, supported camera/geometry conditions, and abstention behavior.
- Independent runbook, configuration, and rollback story.
- Status `research | shadow_candidate | approved_for_integration` using recorded human
  approval for the final state. Never self-approve integration.

## Engineering and research rules

- Correctness and reproducibility before model novelty.
- Do not stop after writing a plan. Inspect, implement, and verify the current slice.
- Reuse existing repository patterns where they are correct; replace broken conventions
  cleanly rather than adding parallel shims.
- Do not fabricate metrics, camera output, benchmark results, citations, experiment runs,
  or successful deployments.
- Mock external interfaces only in isolated unit tests. Mocks and synthetic frames are
  not acceptance evidence for a real camera/GPU feature.
- Do not add placeholders, fake fallback detections, no-op runners, or report generators
  that invent unavailable values.
- Every numeric experiment claim must link to machine-generated raw output and identify
  code, model, data, configuration, and runtime versions.
- Keep failed runs and errors visible. A failed job is not a successful experiment.
- Use deterministic offline replay for evaluation even when developing against live RTSP.
- Preserve stable VMS camera IDs; never use sanitized camera names as unique identity.
- Preserve the mapping between source media time, frame number, and wall-clock capture
  time. Filesystem mtime is not observation time.
- Make geometry units and coordinate origins explicit. Position error belongs in metres,
  not only pixels.
- Keep observed, inferred, missing/unknown, and simulated values separate.
- Structural VLM validity is not human visual approval. VLM output may propose labels or
  reviews, but benchmark ground truth requires the designated human adjudication path.
- Fine-tuning is disabled for R&D Agent v0. It becomes available only through a later,
  separately approved workflow after frozen evaluation and dataset governance work.
- Do not start fleet-wide scans, hours-long captures, paid/external VLM batches, large
  training jobs, or production deployments without explicit approval.
- Bounded read-only camera connectivity checks and short pilot captures are permitted for
  real smoke verification once the safe capture path exists.
- Use least-privilege credentials and keep production secrets out of arbitrary experiment
  containers.
- Prefer boring, inspectable implementations and the smallest useful infrastructure.
  Introduce streaming buses, Kubernetes, or other distributed infrastructure only from
  measured requirements.

Local reversible code edits, dependency setup, tests, and small offline experiments do
not require approval. Ask only for a materially different owner decision, unavailable
access, or an operation with production/privacy/cost consequences. Otherwise proceed.

## Required implementation sequence

### Milestone 0—Inspect and establish the independent workspace

1. Read the handoff, `PLAN.md`, `PHASE2-EXPERIMENTS.md`, `irc/REPROFILE-PLAN.md`, and
   `irc/RESULTS.md`.
2. Inspect current source, artifacts, tests, ignored files, existing user changes, and
   available runtime tooling. Do not overwrite unrelated work or generated evidence.
3. Confirm whether the checkout is the R&D repository or production VMS. Establish the
   independent analytics workspace accordingly.
4. Inventory actual GPU/driver/CUDA/TensorRT/ffmpeg/container/storage capabilities using
   tools, not assumptions.
5. Inventory available camera/metadata access without exposing secrets and without a
   fleet scan.
6. Record the chosen project layout, environment commands, external dependencies, and
   boundaries in the new project's README.

Produce a concise implementation plan after this inspection, then immediately begin
Milestone 1. Do not wait for plan approval for local reversible work.

### Milestone 1—Correctness and reproducibility foundation

Build a reproducible Python/container environment for the independent project. Preserve
proven existing algorithms, but repair the handoff path before using its outputs.

Resolve the known issues from the handoff, including:

1. Pole-relative versus junction-relative homography coordinates. Define one canonical
   coordinate contract and verify projection/unprojection with known-point tests.
2. Census/IRC frame path disagreement; make paths configurable and explicit.
3. Probe-report producer/consumer path disagreement.
4. Preview generation omitted by the calibration orchestrator.
5. Operator-approved calibration output omitted from exports.
6. Broken `to_local_en`/`to_local_eastnorth` auxiliary import.
7. Whole-file SQLite deletion during calibration ingestion; use scoped rebuilds or
   migrations before adding unrelated tables.
8. E1 capture-window timestamp ambiguity for repeated segment basenames.
9. Camera-name collisions; use stable IDs consistently.
10. Missing reproducible root dependencies/environment.

Add focused regression tests for coordinate conversion, source identity,
window-qualified time mapping, path resolution, export inclusion, and any other behavior
you change. Run the existing IRC tests without treating them as evidence for calibration
or E1 correctness.

Deliver explicit versioned contracts for:

- Camera asset identity.
- Camera calibration, including preset, coordinate frame, valid interval and status.
- Capture segment and media-to-wall-clock mapping.
- Observation and provenance envelope.
- Dataset and experiment manifests.

### Milestone 2—Real capture and deterministic offline baseline

1. Implement the read-only camera/metadata adapter independently of the VMS application.
2. Capture one short, bounded pilot window from a suitable camera/junction using actual
   available feeds. Prefer the best currently verified geometry; verify SAKET NAGAR or
   IIT GATE calibration rather than trusting historical tier labels.
3. Store only approved pilot-owned media/evidence with an immutable capture manifest and
   correct timestamps. Never include decrypted stream URLs or credentials in manifests.
4. Replay the capture from disk through the corrected calibration/E1 pipeline.
5. Verify video decoding, detection, tracking, projection, arm attribution, and output
   artifacts on the real media and GPU where available.
6. Measure the complete path: decode, preprocessing, inference, tracking, projection,
   output/storage, dropped frames, memory, and latency.
7. Save raw tracks/counts/run metrics and an executable report. Clearly distinguish run
   metrics from accuracy results; no accuracy claim is permitted without ground truth.
8. Run the same pinned replay twice and compare deterministic outputs where the underlying
   model/runtime supports deterministic execution. Document any nondeterministic stages
   rather than hiding them.

Do not scale to multiple cameras or long captures until one recorded window works end to
end and its geometry/time contracts are verified.

### Milestone 3—Dataset, benchmark, and experiment foundation

Implement:

1. A data catalog for capture, frame, label, dataset, and split manifests with content
   hashes and stable identities.
2. Camera-disjoint and time-disjoint split support.
3. Adjacent/near-duplicate frame grouping to prevent split leakage.
4. Dataset validation covering duplicate identities, missing artifacts, label validity,
   class/slice distribution, and restricted test-set access.
5. A benchmark runner that pins code, model, weights, dataset, evaluation code,
   configuration, hardware/runtime, and seeds.
6. MLflow experiment tracking unless an equivalent approved system already exists. Use
   durable pilot-owned artifact storage.
7. Champion/challenger comparison with per-camera, per-class, per-movement, day/night,
   weather/quality, latency and memory slices as available.
8. Raw machine-readable metrics plus generated Markdown reports containing links to the
   raw results.
9. A small human-adjudicated evaluation set. If human labels are not yet available, build
   and verify the adjudication/import workflow but do not invent accuracy metrics or mark
   the evaluation dataset approved.

Define the primary benchmark slices around the local classes in the handoff:
`two-wheeler`, `auto-rickshaw`, `car`, `bus`, `truck`, `cycle-rickshaw`, and `person`.

### Milestone 4—Traffic Intelligence R&D Agent v0

Build the agent against typed tools and the real experiment/benchmark services. Do not
build it as an unrestricted shell plus a long prompt.

v0 capabilities:

1. Read-only repository and experiment-history search.
2. Research lookup that preserves working citations and distinguishes external claims
   from locally reproduced results.
3. Data-catalog and immutable-manifest inspection.
4. Current-champion and comparable-experiment retrieval before proposing work.
5. Offline benchmark creation/execution through the approved bounded job interface.
6. Job status/log retrieval, cancellation, timeouts, retry bounds, and resource budgets.
7. Champion/challenger comparison and per-slice failure summaries.
8. Searchable experiment cards containing failed as well as successful runs.
9. Explicit approval requests for resource-intensive/external operations.
10. Markdown and JSON reports whose numeric claims link to raw artifacts.

Enforce these invariants:

- No training in v0.
- No modification of approved datasets, frozen evaluation code, final test identities,
  or acceptance gates by the experiment-authoring identity.
- No model promotion or production/deployment tool.
- No VMS write tool.
- No result fabrication when a tool/job is unavailable or fails.
- No unbounded research, request, capture, or GPU-job loops.
- A changed hypothesis or gate after execution creates a new experiment revision, never
  an overwritten successful claim.

Use the agent charter in the handoff as the behavioral baseline. The typed tool and
permission layer must enforce it even if the model ignores instructions.

### Milestone 5—Prepare, but do not execute, the first fine-tuning decision

After the real baseline and evaluation workflow exist:

1. Rank observed failures by product impact using evidence.
2. Determine whether the dominant blocker is geometry, timing, detection, local-class
   confusion, tracking, camera quality, or event logic.
3. Propose the smallest targeted label/training/optimization experiment only if it
   addresses a measured blocker.
4. Specify the dataset addition, annotation/approval effort, expected metric change,
   guardrails, resource budget, and rollback/rejection conditions.
5. Stop before expensive labelling, training, fleet VLM calls, or promotion unless the
   owner explicitly approves that operation.

Do not train merely because GPUs are available. Do not quantize or prune without paired
accuracy and end-to-end efficiency evaluation.

## Initial acceptance criteria

The foundation is acceptable only when all applicable claims are demonstrated on the
main server:

1. The R&D project builds and runs without modifying the production VMS source/schema or
   requiring production VMS writes.
2. The production VMS is not required for replay of an already captured experiment.
3. Camera identity, geometry units/origin, calibration version, and capture timestamps are
   explicit and tested.
4. One short real camera capture has a complete immutable manifest and can be replayed.
5. The corrected E1 path produces raw tracks/counts/run metrics from that real capture.
6. No accuracy claim appears without corresponding approved ground truth and evaluation
   output.
7. A pinned baseline experiment is registered with code/data/model/environment identities
   and raw artifacts.
8. The benchmark runner fails honestly on missing/corrupt inputs and detects basic split
   leakage.
9. The R&D Agent retrieves prior experiments and produces an evidence-linked comparison
   using actual experiment results.
10. The agent cannot call training, model-promotion, production-write, or VMS-write tools
    in v0.
11. Secrets and decrypted stream URLs are absent from source, logs, manifests, reports,
    and committed files.
12. README/runbook commands have actually been exercised, or any environment-specific
    unrun command is clearly identified as unverified.

## Reporting and working cadence

For each milestone, report:

- Files/services/contracts added or changed.
- Exact verification commands and observed outcomes.
- Real-data artifacts and experiment IDs.
- Metrics actually measured, with raw links.
- Known failure modes and remaining risks.
- The next milestone being entered.

Do not summarize unimplemented architecture as finished behavior. Do not claim integration
readiness merely because code runs once. Do not integrate any feature into the real VMS.
A separate future request will select one validated feature and define its adapter,
security review, UI/API integration, migration, tests, rollout and rollback.

## Start now

Begin with Milestone 0 inspection. Keep the work independent, use real-but-bounded camera
verification when the safe path is ready, and proceed directly into implementation. The
first useful outcome is a **correct, reproducible recorded-camera baseline and experiment
harness**, not a large model, a citywide dashboard, or a superficially complete agent UI.
