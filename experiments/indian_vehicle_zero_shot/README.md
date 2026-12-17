# Indian vehicle zero-shot smoke benchmark

Run from the repository root with `.venv/bin/python`. Weights must already exist locally; the runner hashes them and does not download models.

```bash
# Build a deterministic manifest from census/frames/*.jpg.
.venv/bin/python experiments/indian_vehicle_zero_shot/build_manifest.py \
  --output experiments/indian_vehicle_zero_shot/manifest.jsonl

# Re-verify all manifest frame hashes.
.venv/bin/python experiments/indian_vehicle_zero_shot/build_manifest.py \
  --validate experiments/indian_vehicle_zero_shot/manifest.jsonl

# Example only: use the local weight paths and runtime device for the run.
.venv/bin/python experiments/indian_vehicle_zero_shot/run_benchmark.py \
  --manifest experiments/indian_vehicle_zero_shot/manifest.jsonl \
  --output-dir experiments/indian_vehicle_zero_shot/results/smoke \
  --model-spec coco=models/LOCAL_COCO_WEIGHTS.pt \
  --model-spec uvh26=models/LOCAL_UVH_WEIGHTS.pt \
  --conf 0.25 --imgsz 640 --device 0 --save-previews
```

`NAME` in each `NAME=WEIGHTS` model spec selects that model's entry in `model_mappings.json`. Add future model mappings to that JSON rather than adding class-ID filters to code. Ultralytics receives no `classes=` filter: predictions retain all returned class IDs, with unsupported IDs and UVH `Others` left operationally unmapped.

Outputs are `predictions.jsonl` and `summary.json`; `--save-previews` additionally writes labelled JPEGs under `previews/<model>/`. Every manifest frame is hash-validated before any model is loaded, including frames beyond `--limit`. Models run sequentially over the same ordered frame prefix.

This is an **unlabelled smoke test only**. Detection counts and inter-model agreement are not accuracy. Summary precision, recall, and mAP are explicitly null until ground-truth evaluation is implemented. No PCU calculation is performed.

Run the new tests without real weights or GPU inference:

```bash
.venv/bin/python -m unittest discover \
  -s experiments/indian_vehicle_zero_shot -p 'test_*.py' -v
```
