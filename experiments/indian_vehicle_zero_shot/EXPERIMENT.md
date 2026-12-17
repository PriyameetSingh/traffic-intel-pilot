# Indian vehicle detection — governed zero-shot experiment

_Status: active; initial detection smoke and silver-labelled evaluation complete, not an accuracy claim or production rollout._
_Silver-label metrics and human-review gates: [SILVER-EVALUATION.md](SILVER-EVALUATION.md)._
_Owner scope reaffirmed 2026-11-30: Indian cities generally; Kanpur is the first validation domain, not the product boundary._

## Product reason

The detector is one input to a city-observation platform, not the final product. The required planning outputs are:

- Per-junction, per-arm and per-turning-movement flows by detailed vehicle class and by audited personal/passenger/goods rollups.
- Raw class counts and PCU values in explicit time bins. PCU uses a separately versioned, source-cited factor table; every PCU row retains its factor version and raw counts.
- Peak-hour/directional flow, vehicle composition, queues and congestion, corridor travel time, stopped/wrong-way/spillback candidates, active-mobility observations where supported, and camera coverage/maintenance gaps.
- Temporally versioned observations for a digital twin, with city/camera/model/calibration/data provenance. Scenario outputs must remain distinct from observed state.
- Graduation into the main VMS only after measured accuracy and operator gates: offline Python analytics → registry and PostGIS analytics tables → read-only APIs/web overlays → explicitly approved VMS Events.

This image experiment cannot validate tracking, turning counts, PCU, night performance or citywide generalisation. Those remain separate gates.

## Question and hypothesis

**Question:** does an Indian-traffic detector reduce the stock COCO model's observed local-class failures on identical, unmodified Kanpur surveillance frames?

**Hypothesis:** official UVH-26-MV YOLOv11-S will produce useful zero-shot Three-wheeler and Two-wheeler detections on Kanpur frames. It may still require city-specific adaptation and separate handling for person and cycle-rickshaw.

**Primary initial evidence:** raw predictions and human-reviewable previews on a frozen frame manifest. Detection totals and model disagreement are not precision, recall or mAP. Accuracy fields remain null until independently reviewed ground truth exists.

## Models

1. `coco_yolo11n`: stock YOLO11n, current pipeline baseline family. Pinned local weights and SHA-256 in the run record.
2. `uvh26_yolo11s`: official IISc AIM UVH-26-MV YOLOv11-S. Source revision `4a22412775adb6f97f22735647afee976b4638a0`; pinned local weights and SHA-256 in the run record. Training configuration says 640 px, so the first comparison uses `imgsz=640` for both models.
3. `itd_yolov8_v1_2`: candidate later challenger, **not yet available in this run**. IIT Roorkee describes 9,200+ images, 280,000+ objects, 25+ locations across 14 states/UTs, day/night and varied road/weather conditions, with Indo-HCM-oriented categories including pedestrians. The published page reports YOLOv8 mAP50=0.91, precision=0.87 and recall=0.86, but these are upstream metrics, not Kanpur evidence. Access is request-based. Its weights are CC BY-NC 4.0; research use must preserve attribution, and production/government use needs explicit licensing review rather than assuming non-commercial permission. **Version caveat:** the 2024 paper abstract describes 17,666 images, nine classes and about 341,000 objects, so the v1.2 repository release must be audited independently rather than treated as identical to the paper data.

ITD is strategically valuable for geographic diversity, night coverage and Indo-HCM alignment. UVH-26 is the open first challenger; ITD joins the same frozen benchmark if access permits. A later combined training set must preserve source/license boundaries and deduplicate images.

## Data and split discipline

- Initial smoke: banked `census/frames/*.jpg` frames, with city and camera identity, SHA-256 and dimensions in a deterministic JSONL manifest.
- No frame is relabelled from a model's own output and then used as unquestioned truth.
- For labelled evaluation, freeze camera/date/city holdouts before training. Adjacent frames from one video must stay in one split; run perceptual-duplicate and exact-hash leakage checks.
- Report slices by city, camera, date, class, vehicle size/occlusion, day/night and weather where labels support them.
- Kanpur is the first city. A model is not considered nationally transferable from Kanpur plus Bengaluru-derived training alone; expansion requires untouched-city validation and targeted local labels for measured gaps.

## Execution stages and gates

1. **Unlabelled real-frame smoke:** validate both weight files and class maps; run identical inference; preserve manifest, predictions, environment, timings and previews.
2. **Ground-truth benchmark:** create/review annotations on a diverse frozen sample. VLM can propose labels, but accepted human/operator review is required for promotion evidence. Report per-class P/R, confusion and count error with confidence intervals where practical.
3. **Challenger decision:** retain UVH zero-shot, add ITD comparison, or fine-tune from a permitted challenger using UVH/ITD plus targeted reviewed local data. Fine-tuning must address measured residual errors rather than merely adding data volume.
4. **Video gate:** run track-life majority class voting and motion filtering; validate per-arm class counts within ±10% before using class shares or PCU.
5. **PCU gate:** approve an exact Indo-HCM/other governing source and versioned class-to-factor mapping. Keep unmapped classes visible instead of silently assigning a factor.
6. **National transfer gate:** repeat on untouched cameras/dates/cities, with night-IR as an independent gate. No promotion from a single city's result.
7. **VMS graduation:** efficiency and operator/false-alert gates, then sidecar/API integration; no production DB writes in this experiment.

## References

- [1] IISc AIM UVH-26 dataset: https://huggingface.co/datasets/iisc-aim/UVH-26
- [2] UVH-26 technical report: https://arxiv.org/pdf/2511.02563
- [3] IISc AIM UVH-26 models: https://huggingface.co/iisc-aim/UVH-26
- [4] IIT Roorkee ITD repository, v1.2 description and license: https://github.com/teg-iitr/ITD-Indian-traffic-dataset
