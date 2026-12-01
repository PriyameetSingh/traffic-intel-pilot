# Kanpur Crossing-Flow Analytics and Compute-Viability Plan

_Status: proposed for owner approval, 2026-12-01. Research and planning only; no implementation or live-VMS writes are authorized by this document._

Supplements `PHASE2-EXPERIMENTS.md` and `KANPUR-VMS-RESEARCH.md`. The immediate product is per-arm and turning-movement flow from existing captured video, with accuracy and end-to-end compute measured together. Language evidence search remains deferred.

## 1. Decisions proposed for approval

1. **Build an offline crossing-event analyzer before changing the detector.** Reuse existing track JSONL to test counting mechanics cheaply and independently of model inference.
2. **Count signed crossings, not track presence.** Current E1 counts each track ID appearing in an arm/time bin. The new output is a directed crossing event; a turning movement requires an ordered entry-arm and exit-arm crossing.
3. **Author arm gates in image space for the MVP.** Anchor versioned directed lines/regions to visible road features and export review overlays. Use projected ground tracks for sanity checks and later motion products, but do not make a simple count inherit all homography error. Speed remains a separate homography-gated product.
4. **Treat detector, tracker, and optimization choices as separate challengers.** Change one layer at a time on identical footage, then evaluate the best combinations. ByteTrack remains the baseline; BoT-SORT is a challenger only if measured association failures justify it.
5. **Make compute a first-class result from the first implementation run.** Detector-only latency and offline FPS cannot establish live viability.
6. **Use UVH as the leading vehicle challenger, not as a complete detector.** Person output remains separate and independently gated.
7. **Do not integrate a count into VMS merely because it is available.** Production graduation requires reviewed count accuracy, coverage, compute, and operator acceptance. Research remains read-only.

## 2. Evidence that shapes the design

- CountingApp derives turning counts from trajectories, but its reported 14% MAPE was condition-dependent; poor viewpoints and video quality produced much worse aggregate results in its 500-hour study. This supports treating our ±10% gates as project acceptance criteria, not expected model performance.[1]
- Virtual traffic lanes show the value of camera-specific movement polygons/entry regions and trajectory reconstruction rather than a universal junction geometry. Heavy traffic and occlusion remain difficult.[2]
- A 2026 Louisiana DOT research report uses an ordered sequence of virtual-zone crossings: the first line identifies origin and the last identifies destination. We adopt that auditable event structure, not its reported accuracy on different cameras and traffic.[6]
- ByteTrack associates lower-scoring detections to recover objects and reduce fragmentation; BoT-SORT adds motion/appearance association and camera-motion compensation. Their public MOT results do not establish Kanpur traffic-count accuracy or their cost in this pipeline.[7][4]
- HOTA explicitly balances detection, association, and localization and decomposes error types. It is useful on an identity-annotated diagnostic subset, but it does not replace downstream arm/movement count gates.[3]
- OTIF supports computing reusable tracks once and serving multiple downstream queries over them; its reported multi-query savings are architecture evidence, not a promised speedup for this repository.[5]
- End-to-end video-analytics characterization found that either decoding or inference can be the bottleneck depending on platform and workload. This directly rules out fleet sizing from detector FPS alone.[10]
- MLPerf Inference emphasizes reproducible scenarios and accuracy-constrained performance comparisons rather than one summary score. MLPerf Power aligns power measurements with workload phases and distinguishes system-level measurement from narrower instrumentation. We use those principles without claiming MLPerf compliance.[9][8]
- Bellevue demonstrates the downstream value of validated trajectories at municipal scale. It is a later safety-product reference, not evidence for unvalidated Kanpur trajectories or causal crash reduction.[11]

## 3. Current local baseline and gaps

### Assets to reuse

- `e0_capture/` currently contains 226 `.ts` segments, approximately 7.71 GiB, across IIT GATE TIRAHA and KIDWAI NAGAR captures. Several windows were configured for 180 minutes; segment manifests also record stream deaths/reconnects. Actual usable coverage must be calculated from open/close events before selecting evaluation windows.
- Existing main E1 outputs cover IIT GATE BOX1 and BOX2. Their recorded offline processed throughput was 41.75 and 37.67 FPS respectively, but these short runs lack complete resource telemetry, cold/warm separation, concurrency, and a count-accuracy result.
- The UVH experiment supplies pinned weights and hashes, model-specific class maps, a frozen manifest, raw COCO/UVH predictions, evaluator/tests, 40 silver annotations, and review overlays.
- Calibration, arm identities, capture manifests, day/night material, and the pilot-owned analytics DB remain reusable. The IIT GATE calibration-version discrepancy must be resolved before geometry-dependent acceptance results are claimed.

### What must not be misread as a result

- Existing E1 arm presence counts are not entry/exit or turning counts.
- Existing track totals are not unique vehicle totals: fragmented tracks and stationary objects can inflate them.
- The initial detector smoke run's mean inference latencies are not a controlled COCO-versus-UVH performance ranking. The complete pipeline was not measured under matched warm/cold and concurrency protocols.
- Silver labels are not human ground truth. Current UVH-versus-COCO figures are provisional diagnostics and cannot promote a detector.

## 4. How the UVH work contributes

### Directly useful now

1. **A stronger Indian-vehicle challenger.** On the frozen 40-frame silver set, vehicle-only precision/recall was 0.635/0.549 for UVH versus 0.514/0.220 for COCO. UVH auto-rickshaw P/R was 0.846/0.606 and two-wheeler P/R was 0.576/0.629. These results justify a video-count comparison after annotation review, not promotion.
2. **The right vehicle ontology.** UVH supplies explicit Two-wheeler, Three-wheeler, car subtypes, LCV, bus, truck, and other Indian-traffic classes over 26,646 Bengaluru CCTV images and released detector families.[12] Preserve detailed labels through track-life voting, then apply explicit operational rollups. Never invent cycle-rickshaw or person from `Others`.
3. **A measured error target.** COCO auto-rickshaw confusion and UVH's residual LCV/truck, two-wheeler, and small/occluded-object errors tell us what to inspect in crossing failures. UVH's lack of person output and absent explicit cycle-rickshaw class remain hard product gaps.
4. **A starting checkpoint for targeted adaptation.** If reviewed Kanpur evidence confirms residual local failures, fine-tune from the best legally usable UVH checkpoint using a separate reviewed training set. Preserve camera/date/city splits and source licenses.
5. **Reusable governance tooling.** The same manifest, hashes, model mappings, per-class evaluator, preview/review pattern, and no-network reproducibility checks become the foundation for video and compute experiments.
6. **Another compute configuration to measure.** Compare official UVH YOLO11-S and COCO YOLO11n fairly; UVH's larger accuracy coverage may justify its resource use, but only complete-pipeline measurements can answer that.

### What UVH cannot establish

- UVH still images do not provide track IDs, crossing events, turn labels, timestamp continuity, or speed ground truth.
- Bengaluru daytime transfer does not establish Kanpur camera transfer, night-IR performance, or national transfer.
- UVH alone cannot produce person counts. Its current truck/LCV/cycle-rickshaw behavior is inadequate, and neither model met the pilot's 0.90 precision / 0.85 recall detection gate.
- The 40 frozen evaluation frames must never enter training or threshold tuning. Human-review them before quoting detection accuracy as accepted evidence.

## 5. Target architecture and artifacts

### 5.1 Frozen run manifest

Each run binds:

- city, camera ID, camera preset/view, capture segments, source timestamps/timezone;
- capture coverage and gaps, target/source FPS, codec/resolution;
- calibration/gate-config versions and preview hashes;
- model/weights hash, class-map version, tracker/config, precision/input size/confidence;
- code commit, environment, dataset/split IDs, and evaluation-label version.

Keep development, validation, and final test identities separate. Adjacent/near-duplicate frames stay in one split. Failed cameras/windows remain visible with a status rather than disappearing from denominators.

### 5.2 Versioned crossing configuration

For each camera/preset:

- `gate_id`, `arm_id`, directed pixel-space line or polygon, inward/outward side;
- movement ROI, hysteresis distance/buffer, minimum observed span, and maximum entry-to-exit time;
- config version, author/reviewer, source-frame reference, and rendered overlay;
- optional corresponding ground-space geometry and calibration version.

Initial parameters are hypotheses tuned only on development clips. PTZ movement creates a new view identity and invalidates the configuration until reviewed.

### 5.3 Crossing-event engine

- Smooth the observed contact point minimally; do not invent dense trajectory points between missing observations.
- Detect sign changes against a directed gate with hysteresis. Require a real outside-to-inside transition rather than a point touching a boundary.
- Emit at most one confirmed event per track/gate/direction unless a later, separately reviewed re-entry occurs.
- A turn is `entered` only after a valid inward arm gate, then `completed` after a valid ordered outward gate on another/the permitted arm within the declared window.
- Preserve `incomplete`, `fragmented`, `ambiguous`, `out_of_roi`, and `coverage_gap` outcomes. Do not force them into the nearest movement or silently stitch track IDs.
- Majority-vote detailed class over track life using a declared confidence/support rule; emit `class_unknown` when support is inadequate. Preserve raw per-frame classes and vote evidence.
- Export evidence rows containing event/track IDs, gate crossings, timestamps, arms, class/vote, confidence, positions, status/exclusion reason, and all model/calibration/data versions.
- Aggregate raw class counts in 5- and 15-minute bins plus personal/passenger/goods rollups. PCU remains blocked until its source-cited factor table is separately approved.

Initial outputs: `crossing_events.jsonl`, `arm_flow_5min.csv`, `turn_flow_15min.csv`, `incomplete_tracks.jsonl`, gate/trajectory previews, `run_metrics.json`, and per-window coverage/quality reports.

### 5.4 Tracker comparison

1. Freeze one detector and compare ByteTrack versus BoT-SORT on identical detections where feasible.
2. Measure HOTA/IDF1, ID switches, fragmentation, and track completeness on a small identity-reviewed subset, but select on event/arm/movement errors and compute.
3. Add ReID only for a measured association failure and with a separate accuracy/privacy/compute review. Persistent cross-camera identity is not part of this work.

## 6. Ground truth and acceptance gates

### Gate A — engineering correctness

- Synthetic cases cover single crossings, opposite directions, exact-on-line points, jitter, loitering, reversal, duplicate IDs, fragmented tracks, simultaneous objects, timestamp gaps, and bin boundaries.
- Golden-track fixtures produce exact expected event rows and counts.
- Every production count links back to event evidence and a reviewable clip/frame reference.

### Gate B — reviewed perception

- Human-review the existing 40 silver annotations, prioritizing difficult objects, rider/person conventions, cycle-rickshaws, LCV/truck boundaries, tiny/occluded objects, and the zero-object frame.
- Freeze a new label version and rerun the same evaluator before model selection.
- Retain the existing 0.90 precision / 0.85 recall detection gate on the declared supported classes. Unsupported and insufficient-support classes remain failures or `insufficient_evidence`, not hidden omissions.

### Gate C — capture and video events

- Reconfirm the E0 requirement of at least 99% usable scheduled-frame coverage with explicit gaps. A window that fails coverage cannot generate a clean operational count; retained diagnostic output must be labelled incomplete.
- Build VLM-assisted, human-reviewed event ground truth from source video independent of candidate event output. Review crossing time/direction, class, origin/destination, duplicates, and misses.
- Use the existing E2 scope of 30 minutes across three arms after coverage validation. If banked footage does not support it, capture a clean bounded window rather than weakening the gate.
- **E2:** per-arm count error within ±10% in each declared bin.
- **E3:** per-movement count error within ±10%, with minimum review support declared before scoring; low-support movements are `insufficient_evidence`, not passes.
- Report event precision/recall, duplicates, missed and fragmented events, class confusion, signed/count error, and confidence intervals where practical. Do not use ordinary MAPE for zero-truth bins; show absolute/signed errors and the zero-bin count explicitly.
- Score day, night-IR, congestion, camera, and weather slices independently. Daytime passage does not unlock night output.

### Gate D — product progression

- First pass: total vehicle arm crossings, then turning movements, then detailed vehicle-class counts.
- Person, bicycle, cycle-rickshaw, rare truck/bus subclasses, speed, PCU, and safety conflicts each retain separate gates.
- Do not infer queue/congestion, wrong-way, or incidents from an unvalidated crossing engine.

## 7. Compute-viability benchmark

### 7.1 Controlled protocol

- Use identical frozen windows, frame schedules, regions, output requirements, and evaluation subsets across contenders.
- Record hardware, power limits/clocks where available, OS, driver, Python, CUDA, PyTorch, Ultralytics, decoder, weights hashes, backend, precision, image size, confidence, tracker, and batch/concurrency settings.
- Measure one cold start separately: process start, imports, model load/export, engine build, first inference, and first complete output.
- After warm-up, run at least three measured repetitions and retain every raw run. Report distribution/variation, not only the best run.
- Separate detector/tracker microbenchmarks from the required complete path: `decode → detect → track → project/gates → events → storage`.
- Run single-stream tests first, then 1/2/4/8 concurrent streams and a capacity sweep until a resource/latency/drop gate fails. Use repeatable local replay before any live shadow test.
- Any optimization—TensorRT, FP16, batching, hardware decode, frame skipping, resolution change—is a new configuration whose accuracy and event outputs must be revalidated.

### 7.2 Raw telemetry

- Wall time, source/scheduled/processed/dropped frames, decode failures, queue depth/age, throughput, and capture coverage.
- p50/p95/p99 inference and end-to-end latency, output completion lag, cold-start time, and errors/restarts.
- CPU utilization and RAM per process/system; GPU utilization, VRAM, clocks, temperature, and power where available.
- Sample power/resource telemetry on a declared interval aligned to run start/stop. Distinguish gross power from idle-subtracted delta. GPU-only power must never be reported as whole-system energy; wall-meter/system measurement is required for that claim.
- VLM annotation/review remains a separate workload with calls, tokens, provider/model, cost, latency, retries, and accepted reviewed outputs.

### 7.3 Normalized outcomes

- processed frames and GPU/CPU seconds per source camera-hour;
- joules per 1,000 processed frames and per source camera-hour where instrumentation supports them;
- infrastructure time and energy per 1,000 accepted crossing events;
- maximum sustained streams at the declared input FPS and accuracy configuration;
- storage for tracks, events, previews, and telemetry per camera-hour;
- monetary cost only after a versioned electricity/hardware/cloud rate card is supplied. No guessed rupee estimate.

### 7.4 Provisional live-readiness gate

For a counting-only dashboard candidate, sustain the declared per-stream input rate for a 30-minute concurrency run with at least 99% scheduled frames processed, no unbounded queue, no OOM/restart, and p95 end-to-end observation lag no greater than 2 seconds. Record the actual accuracy configuration at that operating point. This 2-second value is a proposed project target, not a literature standard, and does not qualify real-time incident alerts.

## 8. Model/configuration experiment matrix

Run in this order to isolate causes:

1. **COCO YOLO11n + ByteTrack:** current engineering baseline.
2. **UVH YOLO11-S + ByteTrack:** vehicle challenger using its mandatory class map.
3. **The selected detector + BoT-SORT:** only if track diagnostics justify the comparison.
4. **Best accuracy configuration + deployment optimization:** TensorRT/FP16/decode changes, each revalidated end to end.
5. **Optional disjoint-label two-detector path:** UVH for vehicles plus a person-only model. This is not an ensemble for duplicate vehicle suppression; person results and extra compute are reported separately and it runs only if person flow is required now.
6. **Targeted Kanpur fine-tune:** only after reviewed evidence identifies residual errors, using separate local training data and the untouched test protocol.
7. **ITD or another challenger:** only on the same frozen benchmark after access, license, class-map, and compute reviews.

Select on the accuracy–throughput–energy Pareto frontier. A faster model that misses a class cannot win by dropping that class from evaluation; a more accurate model that cannot sustain the target workload is not live-viable.

## 9. Implementation sequence after approval

1. **PR 1 — offline flow foundation:** config schema, gate overlays, event engine, track-life voting, outputs, synthetic/golden tests, and baseline timing/provenance. No model change or live calls.
2. **PR 2 — benchmark instrumentation:** complete-path telemetry, cold/warm runner, replay manifests, raw metric storage, and single-stream COCO/UVH runs.
3. **PR 3 — reviewed evaluation:** freeze human-reviewed detection labels and video event ground truth; add event/count/tracker evaluators and failure reports.
4. **PR 4 — controlled challengers:** tracker and backend/concurrency comparisons, capacity sweep, accuracy–compute report, and champion decision. No optimization without corresponding accuracy evidence.
5. **PR 5 — next junction/night validation:** repeat untouched camera/date and condition gates before expansion.
6. **Graduation only after passes:** read-only analytics sidecar/API and web overlays with provenance and incomplete/unknown states. VMS Events remain a separate later approval.

Each PR stays independently reviewable and testable; no production DB writes or live-stack rebuilds are included.

## 10. Immediate owner-facing output

At the next review, the decision should be supported by:

- gate-placement previews and synthetic-test evidence;
- reviewed UVH/COCO detection results;
- per-arm and per-movement video-count errors with raw event evidence;
- track diagnostics that explain misses/duplicates;
- accuracy-versus-throughput/energy results for every configuration;
- a clear `pass`, `fail`, or `insufficient_evidence` status for every requested class and product;
- a measured recommendation: stop, fix detection, fix tracking, fix geometry/coverage, optimize compute, or graduate to read-only integration.

## Sources

[1] https://openaccess.thecvf.com/content_cvpr_2016_workshops/w25/papers/Lessard_The_CountingApp_or_CVPR_2016_paper.pdf — The CountingApp, or How to Count Vehicles in 500 Hours of Video
[2] https://openaccess.thecvf.com/content_CVPRW_2020/papers/w35/Abdelhalim_Towards_Real-Time_Traffic_Movement_Count_and_Trajectory_Reconstruction_Using_Virtual_CVPRW_2020_paper.pdf — Towards Real-Time Traffic Movement Count and Trajectory Reconstruction Using Virtual Traffic Lanes
[3] https://link.springer.com/article/10.1007/s11263-020-01375-2 — HOTA: A Higher Order Metric for Evaluating Multi-object Tracking
[4] https://arxiv.org/abs/2206.14651v2 — BoT-SORT: Robust Associations Multi-Pedestrian Tracking
[5] https://favyen.com/otif.pdf — OTIF: Efficient Tracker Pre-processing over Large Video Datasets
[6] https://www.ltrc.la.gov/pdf/2026/FR_724.pdf — Improved Signalized Intersection Performance Using Computer Vision and Artificial Intelligence
[7] https://www.ecva.net/papers/eccv_2022/papers_ECCV/html/315_ECCV_2022_paper.php — ByteTrack: Multi-Object Tracking by Associating Every Detection Box
[8] https://arxiv.org/html/2410.12032 — MLPerf Power: Benchmarking the Energy Efficiency of Machine Learning Systems
[9] https://arxiv.org/html/1911.02549v2 — MLPerf Inference Benchmark
[10] https://onlinelibrary.wiley.com/doi/10.1002/cpe.6317 — Performance characterization of video analytics workloads in heterogeneous edge infrastructures
[11] https://bellevuewa.gov/sites/default/files/media/pdf_document/2020/VZ-ITS-Bellevue-Executive-Summary-web.pdf — Bellevue Vision Zero Video Analytics Executive Summary
[12] https://arxiv.org/abs/2511.02563 — UVH-26: A Large-scale Benchmark Dataset for Vehicle Detection in Indian Traffic Conditions
