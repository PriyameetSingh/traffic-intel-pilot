# An AI-Enabled VMS Using Kanpur Camera Data: Curated Research and R&D Directions

_Status: literature synthesis and proposed experiments; 2026-12-01._
_Primary data: Kanpur municipal cameras. Public datasets are optional comparison,
pretraining, and implementation references—not substitutes for Kanpur validation._

Companion documents: `PLAN.md`, `PHASE2-EXPERIMENTS.md`, and
`AI-VMS-DIGITAL-TWIN-RND-HANDOFF.md` define the existing calibration, perception,
provenance, evaluation, and integration program. This report adds external research and
maps it onto that program; it does not replace the established experiment gates or
report new Kanpur model results.

## 1. Research direction

Much of the initial literature search centers on generic YOLO/violence-detection
models and overlapping surveys. For an intelligent VMS, the higher-value research
directions are:

1. **Reusable object and track analytics:** compute useful perception once and expose
   it to mobility, incident, search, and review applications.
2. **Natural-language evidence retrieval:** find timestamped visual evidence rather
   than returning a fluent answer without footage.
3. **Evidence-grounded incident understanding:** describe who/what, where, when, and
   the observable sequence, with uncertainty and references.
4. **Deployable city and industrial systems:** measure camera availability,
   geometry, false alerts, latency, privacy, and operating cost as well as model
   accuracy.

For Kanpur, these directions should build on the current camera census,
calibration/pose fitting, E0 capture, and YOLO + ByteTrack + homography E1 path. The
most promising new VMS capability is **language-based evidence search**. Mobility and
road-safety measurements remain the strongest sustainability-oriented applications;
incident explanation follows after the local evidence benchmark and foundation
analytics are trustworthy.

## 2. Highest-priority model and systems research

| Paper | Why it is relevant to the VMS | Important limitation |
|---|---|---|
| **[LAVA: Language Driven Scalable and Versatile Traffic Video Analytics](https://doi.org/10.1145/3746027.3754955)** — ACM MM 2025 · [code/data](https://github.com/yuyanrui/LAVA) | **Closest match to an advanced VMS.** Combines efficient segment localization, open-vocabulary detection, and long-term trajectories for language-based selection, top-k, and aggregation queries over fixed street-camera footage. | Selection F1 averages **0.64**, falling to **0.38** on Caldot2. Fine-grained retrieval still needs rejection, confirmation, and operator review. The benchmark primarily tests object appearance and does not evaluate Kanpur vehicle classes or incidents. |
| **[TAR and TAR-Bench: Multi-Task Traffic Anomaly Reasoning](https://arxiv.org/abs/2608.10317)** — NeurIPS 2026 · [dataset](https://huggingface.co/datasets/nvidia/PhysicalAI-Traffic-Anomaly-Reasoning) | Frames incident analysis as ten complementary tasks: event verification, temporal localization, causal linkage, scene description, and summarization. Useful reference for a structured incident schema rather than a generic anomaly score. | Training labels are automatically generated. Evaluation contains **80 clips from 17 public YouTube videos**. Text-similarity scores do not establish factual reliability on municipal cameras. |
| **[MITS: A Large-Scale Multimodal Benchmark for Intelligent Traffic Surveillance](https://doi.org/10.1016/j.imavis.2025.105736)** — Image and Vision Computing 2025 · [code/downloads](https://github.com/UnicomAI/UnicomBenchmark/tree/main/Multimodal-Intelligent-Traffic-Surveillance) | **170,400 desensitized images from approximately 1,100 real traffic cameras**, covering accidents, congestion, construction, smoke/fire, spills, weather, people, and vehicles. Includes detection labels and approximately 5M generated QA samples for domain adaptation. | Mostly **event-selected still images**, not continuous video. It does not establish temporal reasoning or generalization to Kanpur. VQA labels involve model generation and review, not 5M independently human-written examples. |
| **[Multi-modal Retrieval for Tracking Vehicles Using Natural Language](https://doi.org/10.1371/journal.pone.0327468)** — PLOS ONE 2025 | Retrieves vehicle trajectories using appearance **and motion/context**, not just image similarity. Directly relevant to queries such as "white van turning left near this junction." | Uses a constrained vocabulary for colors, vehicle types, and four motion categories. Results are specific to CityFlow-NL; underlying challenge data has access restrictions. |
| **[Streaming Long Video Understanding with Large Language Models](https://proceedings.neurips.cc/paper_files/paper/2024/hash/d7ce06e9293c3d8e6cb3f80b4157f875-Abstract-Conference.html)** — NeurIPS 2024 | Introduces reusable temporal memories: encode clips incrementally, then retrieve question-relevant memories. Strong design reference for captured footage where many questions are asked about the same windows. | Evaluated on general long-video/movie tasks, not surveillance. Its 1 FPS processing and limited memory selection could miss brief municipal-camera incidents. |
| **[OTIF: Efficient Tracker Pre-processing over Large Video Datasets](https://favyen.com/otif/)** — SIGMOD 2022 | Important architectural counterweight to VLM-first systems: produce reusable detection/tracking outputs and answer many queries over them. Sharing preprocessing can beat repeatedly optimizing individual queries. | Closed-set analytics, not unrestricted event understanding. Detector resolution, frame sampling, and tracker configuration need camera-specific accuracy tuning. |
| **[Open-Vocabulary Video Anomaly Detection](https://openaccess.thecvf.com/content/CVPR2024/html/Wu_Open-Vocabulary_Video_Anomaly_Detection_CVPR_2024_paper.html)** — CVPR 2024 | Separates class-agnostic anomaly detection from semantic event labeling. Relevant if the product needs "something happened" and "what type of event" for categories not present during anomaly training. | "Unseen" categories are anticipated through text and synthesized examples—not arbitrary real-world anomalies. Curated benchmark performance is not fixed-camera deployment evidence. |
| **[Rethinking Metrics and Benchmarks of Video Anomaly Detection](https://arxiv.org/abs/2505.19022)** — 2025 preprint | Read before investing in anomaly alerts. Documents annotation disagreement, frame-level AUC that ignores early detection, and models overfitting to scene appearance. | Proposed hard-normal datasets are synthetically generated. Use its evaluation lessons, not those synthetic results as the Kanpur acceptance benchmark. |

### Useful baseline components

- **[YOLO-World](https://openaccess.thecvf.com/content/CVPR2024/html/Cheng_YOLO-World_Real-Time_Open-Vocabulary_Object_Detection_CVPR_2024_paper.html):**
  a candidate for unfamiliar classes or attributes during search. Do not use a
  zero-shot result as an automatic safety alert without a separately measured gate.
  Its reference repository has a GPL-3.0 implementation license; evaluate downstream
  use separately.
- **[ByteTrack](https://www.ecva.net/papers/eccv_2022/papers_ECCV/html/315_ECCV_2022_paper.php):**
  already aligned with the E1 baseline. Compare alternative trackers on Kanpur tracks,
  counts, and event outcomes—not only on public MOT scores.

## 3. Deployment work worth reading

- **[From Lab to Field](https://arxiv.org/abs/2312.02078)** — 2025, related to the
  Ancilia/privacy work in the initial search list. Reports operation with **16
  existing CCTV cameras for 21 hours**, plus infrastructure and alert-latency
  measurements. Its event tests used staged objects and confrontations: evidence
  about system operation, not general anomaly-detection reliability.
- **[Estimating Vehicle and Pedestrian Activity from Town and City Traffic Cameras](https://doi.org/10.3390/s21134564)**
  — 2021. A strong sustainable-city example covering camera selection, data-quality
  filtering, mobility statistics, and independent time-series validation. Its
  particular 2021 cloud configuration reported approximately **115,000 images/day
  across roughly 800 cameras** at about £10/day; this is not a current cost estimate.
- **[Bellevue Vision Zero video analytics](https://bellevuewa.gov/sites/default/files/media/pdf_document/2020/VZ-ITS-Bellevue-Executive-Summary-web.pdf)**
  — 2020 municipal/project-team report. Approximately **5,000 hours over 40
  intersections**, converted into trajectories, speeds, and post-encroachment-time
  conflicts for safety prioritization. Excellent product direction; correlation with
  crashes is not proof of causation or prevented injuries.
- **[PAVE: Real-Time Video Analytics for Urban Safety](https://doi.org/10.1145/3769102.3770618)**
  — ACM/IEEE SEC 2025; [field details](https://mehmetkeremturkcan.com/projects/pave-urban-safety/).
  Shows why camera-to-user latency matters in addition to detector FPS. Vehicle
  trajectories and danger zones are generated at the edge; location matching remains
  on the user's phone. Evidence centers on one instrumented intersection and 24 rain
  trials, not citywide effectiveness.
- **[Edge-Computing Video Analytics for Real-Time Traffic Monitoring](https://doi.org/10.3390/s19092048)**
  — 2019. Preserve its lessons on existing-camera retrofitting, edge metadata exports,
  and resource bottlenecks. Its pedestrian detection/ground-truth count ratio averaged
  **0.69**, illustrating why real-time processing does not imply adequate analytics.

Use **[Edge Video Analytics for Public Safety](https://doi.org/10.1109/JPROC.2019.2925910)**
as a systems overview. Additional broad surveillance surveys are lower priority than
these primary model, deployment, and benchmark sources.

## 4. Public datasets: use beside, not instead of, Kanpur data

| Dataset | Potential use | What it cannot establish |
|---|---|---|
| **[LAVA dataset](https://huggingface.co/datasets/xiaoyu123hhh/Lava_Dataset)** | Six fixed-camera locations, language predicates, object boxes, and track IDs for comparing retrieval and aggregation approaches. | Kanpur retrieval quality, local vehicle attributes, complex junction behavior, or broader incident coverage. Query set is small and dominated by object appearance. Check repository/data terms before commercial work. |
| **[MITS](https://www.modelscope.cn/datasets/zhaokaikai/Multimodal_Intelligent_Traffic_Surveillance)** | Traffic-specific VLM baseline, annotation examples, and possible pretraining/domain-adaptation experiments. | Temporal evidence, camera-disjoint Kanpur robustness, or reliable causal reasoning from one frame. Check dataset and individual checkpoint licenses independently of the Apache-2.0 implementation license. |
| **[MTMMC](https://openaccess.thecvf.com/content/CVPR2024/html/Woo_MTMMC_A_Large-Scale_Real-World_Multi-Modal_Camera_Tracking_Benchmark_CVPR_2024_paper.html)** | Sixteen synchronized RGB+thermal cameras across campus/factory settings; useful for industrial tracking, low light, and domain-shift experiments. | Kanpur traffic behavior or continuous production performance. Recorded with compensated actors over a limited period; approval agreement required. |
| **[AI City 2026 Track 1](https://www.aicitychallenge.org/2026-track1/)** | Calibrated multi-camera warehouse experiments involving people, forklifts, robots, and pallet trucks. CC BY 4.0 data. | Synthetic 28.5-hour training corpus; real test data is hidden. RGB-only inference is required despite depth during training. Industrial geometry does not transfer automatically to Kanpur streets. |
| **[CityFlow](https://openaccess.thecvf.com/content_CVPR_2019/html/Tang_CityFlow_A_City-Scale_Benchmark_for_Multi-Target_Multi-Camera_Vehicle_Tracking_and_CVPR_2019_paper.html)** | Vehicle association across **40 cameras and 10 intersections**, including calibration and more than 200k bounding boxes. Useful reference for camera topology and cross-camera evaluation. | One city; only vehicles observed across cameras were annotated. Original 2019 release is absent from the current official dataset-access list; obtain an authorized version before planning around it. |
| **[AI City 2026 summary](https://arxiv.org/abs/2608.17044)** | Entry point for anomaly reasoning, text-based behavior retrieval, cross-city detection, and industrial perception. Cross-city detection directly addresses domain shift. | Challenge rankings are not production evidence. Some datasets are synthetic, restricted, or research-only. Read the individual task licenses and protocols. |

The official **[AI City dataset-access page](https://www.aicitychallenge.org/ai-city-challenge-dataset-access/)**
should be checked before treating an older dataset as reproducible or obtainable.

## 5. Kanpur data and evaluation design

### 5.1 Ground the work in the existing pilot, not a new parallel stack

Useful paths already in this repository:

- Camera census and historical availability: `CENSUS-RESULTS.md`, `census/`.
- Calibration and junction geometry: `calibration/`, `export/`, `analytics.sqlite`.
- Replayable capture and manifests: `e0_capture.py`, `e0_capture/`.
- Stock perception and counting: `e1_pipeline.py`.
- Day/night material: `daynight/` and `daynight_probe.py`.
- Provenance-oriented profiles: `irc/`.
- Current evaluation ladder: `PHASE2-EXPERIMENTS.md`.

Historical census and calibration numbers describe their capture runs, not current
availability or verified model accuracy. Revalidate site availability, PTZ preset,
calibration residual, source timestamp, and codec settings when constructing every
capture manifest.

**Availability constraint:** `PHASE2-EXPERIMENTS.md` reported that the pilot's VMS
recordings had been retention-purged and only eight MOTI JHEEL streams were recording
at that check (2026-10-30). Do not assume a general historical archive exists for
language-search experiments. Reconfirm the current recorder state, then create bounded
pilot-owned windows with `e0_capture.py`, including wall-clock manifests. Keep these
private research assets out of Git.

### 5.2 Select data by product question and geometry

- **Perception/speed mechanics:** `PHASE2-EXPERIMENTS.md` identifies SAKET NAGAR
  TIRAHA as the proposed E1/E4 fast path because of its cleaner geometry. Verify the
  current best fit and observed geometry before use.
- **Multi-arm movement analysis:** IIT GATE TIRAHA is the proposed multi-arm path.
  Resolve the documented calibration-version discrepancy rather than selecting a view
  from an old tier label.
- **Expansion camera:** ALLENGANJ enters after the initial path is stable.
- **Corridor/cross-camera work:** add only after single-camera detection, tracking,
  arm assignment, and timing are validated.

For each experiment, declare the camera/time/condition target before labeling. Gather
or reuse only footage that actually covers that target; do not describe material as
night-IR, rain, monsoon, congested, or free-flow without evidence. Plan additional E0
capture windows for missing evaluation slices.

### 5.3 Immutable local manifests and splits

Every dataset manifest should carry or reference:

```yaml
camera_id: stable VMS identifier, not a display name
capture_segment: immutable capture identifier
observed_at: source observation timestamp and timezone
media_time: mapping to source-relative frame/timestamp
ptz_preset: preset identity where applicable
calibration_version: exact geometry version or null
frame_quality: verified quality/condition annotations
source: frame | homography | tracking | survey | lookup
split: train | validation | test
label_version: ontology and adjudication version
```

Dataset rules:

- Use **camera-disjoint splits** to measure fleet transfer and **time-disjoint splits**
  to measure temporal robustness.
- Keep adjacent and near-duplicate frames in one split. A PTZ preset or changed view
  needs its own identity/calibration handling.
- Keep final test identities under separate custodianship. Do not optimize a model,
  prompt, threshold, or retrieval ensemble using the final test set.
- Report per-camera/junction and condition slices, not just a fleet-wide mean that
  conceals failed sites.
- Preserve the raw label, reviewer corrections, disagreement, and final adjudication;
  a VLM annotation is not independent human ground truth.
- Register code commit, model/weights, dataset hash, evaluation code, metrics, and
  failed runs beside the experiment.

### 5.4 Kanpur annotation layers

Create only labels needed for a declared experiment:

1. **Perception:** local target classes selected from actual requirements. The existing
   candidate set is two-wheeler, auto-rickshaw, car, bus, truck, cycle-rickshaw, and
   person. COCO does not directly model all of these distinctions.
2. **Traffic:** per-arm counts, entry/exit-arm movements, and reference positions/speed
   where verified geometry supports them.
3. **Retrieval:** real operator questions, relevant clips/objects, and hard negatives.
   Cover local classes, attributes, directions, zones, and time ranges. Avoid
   face/license-plate queries and permanent person identity labels by default.
4. **Incidents:** observable event boundaries and type for a small initial catalog,
   such as stopped vehicle, wrong-way movement, queue spillback, and congestion.
   Separate what is visible from inferred cause or intent.
5. **Review:** operator accept/reject/correction and reason, linked to the exact model,
   data, and calibration versions that generated the evidence.

Use VLM-assisted annotation with human spot-checking, matching the existing owner
decision per `PHASE2-EXPERIMENTS.md`. Add adjudication on ambiguous samples and report
reviewer agreement where the outcome changes an acceptance gate.

## 6. Recommended experiments on Kanpur data

### Experiment A — Complete the shared analytics baseline

Use the existing detector + ByteTrack + homography path before adding a new model or
fine-tune. Store timestamped tracks, camera/preset, ground/image positions, entry/exit
arm, and quality/provenance. Turn the same track representation into counts, movement
statistics, candidate events, and search filters.

Borrow the shared-preprocessing principle from OTIF rather than running a separate
expensive video model for each dashboard question. Follow the provisional E0–E5 gates
in `PHASE2-EXPERIMENTS.md`: successful code execution alone is not an E2/E3 count or
movement pass.

**Measurements:** per-arm/per-class and per-movement count error; HOTA/IDF1, ID switches,
fragmentation, and track completeness where relevant; verified position/speed error;
capture completeness; dropped frames; latency; per-stream GPU/VRAM and power where
measurable.

**Decision after baseline:** identify whether the dominant blocker is geometry,
detection/local class confusion, tracking, timestamps, or event definitions. Fine-tune
only for that measured blocker and compare on untouched cameras/dates.

### Experiment B — Language-based evidence search: the distinctive VMS experiment

Build a search prototype against the new, bounded Kanpur capture windows:

1. Filter by camera, time interval, direction/arm, and other structured constraints.
2. Rank stored objects/tracks using text-video embeddings and appearance/motion
   attributes.
3. If track quality is inadequate, compare a clip-level embedding baseline rather than
   concealing tracking errors.
4. Use open-vocabulary detection for genuinely new categories or attributes.
5. Run an approved VLM only on top candidates to verify attributes against source
   frames.

LAVA supplies the closest replication reference; vehicle-track retrieval supplies the
appearance-plus-motion design; VideoStreaming supplies a reusable-memory alternative
for repeated questions. Do not assume the complete LAVA per-video tuning stack is
necessary before comparing a simpler baseline on Kanpur.

**Return:** ranked timestamped clips, source camera, frames/boxes, and uncertainty—not
a narrative-only answer. Use the existing VMS evidence/review vocabulary.

**Measurements:** Recall@20, Precision@20, median time to first correct evidence,
operator time saved, abstention/failure behavior, and compute cost per processed
camera-hour. Include unseen cameras and hard negatives such as similarly colored
vehicles, similar movements, ambiguous lighting, and partially occluded objects.
Publish real failure cases alongside aggregate metrics.

### Experiment C — Grounded incident review

Run incident understanding only on deterministic candidates, event-triggered clips, or
clips retrieved by an operator—not continuously across every frame.

Use a bounded schema:

- camera/junction/arm and event interval;
- involved local object types;
- observed movement/interactions and supporting measurements;
- short clip, source frames/boxes, model and calibration versions;
- uncertainty, missing evidence, and review state.

TAR offers a useful task taxonomy. Generate a concise evidence-backed review result,
not a request to reproduce a model's private chain-of-thought and not a conclusive
causal or intent attribution. Operators can accept, reject, or correct it; those
outcomes become governed evaluation data.

**Measurements:** human-reviewed atomic-claim precision, unsupported-claim rate,
temporal interval IoU, missed-event rate, operator agreement and acceptance, abstention
quality, VLM latency/tokens/cost, and end-to-end event latency. Do not rely solely on
BERTScore or another model as judge.

### Experiment D — Mobility and sustainability value from the same data

Prioritize outputs that support city operations without person recognition:

- per-arm and turning-movement counts by class;
- pedestrian/cycle/two-wheeler flows where visible and accurately detected;
- queue length, stopped vehicles, dwell time, and congestion;
- curb/road-space occupancy and illegal stopping where geometry supports it;
- utilization heatmaps and coverage/unknown-state reports;
- later, road-user conflicts using post-encroachment time.

Validate with adjudicated samples or independent traffic measurements where available.
Treat conflict estimates as surrogate safety indicators, not proof of future crashes or
the effect of an intervention. The transition from validated single-camera tracks to
corridor metrics must remain gated; persistent cross-camera person or vehicle Re-ID is
not the default privacy-preserving shortcut.

## 7. Evaluation rules for every candidate model

- **Detection:** per-class precision/recall and mAP by small-object, occlusion,
  camera-quality, and local-class slice. A detector score is not a count accuracy gate.
- **Tracking/counting:** per-arm/per-movement errors, ID switches, fragmentation, and
  completeness over an entire capture window.
- **Geometry/speed:** error in meters and speed on verified calibration; shallow-angle
  and long-range camera views require separate results.
- **Incidents:** precision/recall at a declared **false-alert rate per camera-day**,
  plus median/p95 detection delay and operator acceptance. Set the operational target
  with operators after establishing the baseline; do not invent a universal threshold.
- **Search:** Recall@K and Precision@K, first-correct-evidence time, operator time
  saved, abstention behavior, and computation/storage cost.
- **VLM tasks:** factual claims, missing evidence, abstention/error behavior, and cost
  per accepted result—not only linguistic quality.
- **Efficiency:** the actual path `decode → detection → tracking → projection →
  arm/event logic → storage → optional VLM review`, including queueing and dropped
  frames. Detector-only FPS cannot size fleet deployment.
- **Generalization:** untouched cameras, times, night-IR, rain/weather when available,
  glare, blur, PTZ motion, and local classes. Daytime accuracy never transfers to
  night-IR by assumption.

Existing provisional thresholds such as ±10% count/speed error and ≤2 m defined-point
position error belong to the project experiment gate; they are not universal guarantees
from the cited literature. Record the exact evaluable subset and keep lower-quality
cameras visible as separate failures rather than silently excluding them.

## 8. Integration, privacy, and licensing constraints

- **Read-only research first:** capture and analyze outside the production VMS write
  path. Introduce shadow-mode evidence products before any approved VMS event writes
  or public alerts.
- **Fast models in the hot path:** keep detection/tracking/rule-based geometry in the
  normal stream. Use a provider/model actually enabled and measured for VLM-assisted
  annotation, incident verification, and investigation. Do not put a VLM in every
  frame's processing path by default.
- **Evidence before prose:** every operational result carries source, time, location,
  confidence, relevant model/calibration version, and supporting imagery or
  measurements. Missing coverage remains unknown, not an inferred normal state.
- **No unapproved external footage transfer:** sending Kanpur imagery to any external
  VLM/provider requires an explicit recorded data-flow decision. Do not place stream
  credentials, private URLs, raw sensitive video, or derived sensitive tracks in this
  report, Git, or unrestricted logs.
- **Metadata is not automatically anonymous:** trajectories, appearance embeddings,
  and persistent IDs can remain sensitive. Prefer local processing, minimum necessary
  outputs, bounded retention, least-privilege access, audit trails, and operator
  accountability. Faces and plates are out of scope by default.
- **VMS interoperability:** where compatible with the eventual production interface,
  evaluate **[ONVIF Profile M](https://www.onvif.org/profiles/profile-m/)** for
  analytics metadata/events such as generic object classifications, geolocation, and
  counting. Treat it as a transport/interface decision, not proof that analytics are
  accurate.
- **Licenses are separate assets:** open-access papers do not grant unrestricted use of
  code, weights, or footage. Check implementation, upstream model/checkpoint, dataset,
  challenge, and municipal-data terms independently before commercial deployment.
- **Safe fallback:** ordinary VMS operation must remain available when the camera,
  calibration, model, provider, or analytics service fails.

## 9. Work deliberately deferred

- **More generic surveillance surveys:** use the primary model/deployment sources above
  before accumulating overlapping review papers.
- **Generic violence/crime inference:** not the first sustainability or traffic
  product. Evaluate a narrow requirement separately with local evidence, bias,
  governance, and false-alarm costs if it is actually requested.
- **Indiscriminate VLM captioning of all streams:** preserve compute for selected
  clips, annotation, and queries with measurable operator value.
- **Persistent citywide identity tracking:** not a prerequisite for useful traffic
  metrics or evidence search, and adds privacy risk.
- **Generated future traffic video:** interesting research, but not needed for the
  initial VMS search, counting, incident-review, or mobility deliverables.
- **Full city digital-twin rendering:** current evidence contracts and trustworthy
  camera observations are prerequisites; the VMS research should not bypass them.

## 10. Recommended execution order

1. **Freeze the first Kanpur capture and evaluation manifests** after verifying
   availability, timestamps, stable camera identity, and calibration.
2. **Reproduce the stock E1/E2/E3 path** and document measured failures before any new
   fine-tuning or major model substitution.
3. **Build the first Kanpur retrieval set from real operator questions**, including
   correct evidence and hard negatives; compare track-based and clip-level retrieval.
4. **Prototype evidence-backed language search in shadow mode**, measuring retrieval
   quality, operator time saved, and compute against the baseline.
5. **Evaluate grounded incident summaries on selected candidates**, retaining human
   review and a no-evidence/abstain path.
6. **Graduate validated mobility/search outcomes into read-only VMS integrations**;
   only later consider approved event writes, wider fleet capture, and corridor-level
   association.

The intended product outcome is not merely detecting more classes. It is a VMS that can
answer **"show me the evidence, where and when it happened, how reliable the measurement
is, and what remains unknown"** using Kanpur's actual cameras and operating conditions.
