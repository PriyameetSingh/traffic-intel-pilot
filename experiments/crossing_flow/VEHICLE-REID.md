# Allenganj vehicle ReID experiment

This offline experiment revisits the ambiguous entries in [the association screen](ASSOCIATION.md). It never changes verified counts or PCU totals. Use only with the frozen 9 December 2026 Allenganj survey, 13:00–13:30 IST. Keep images, event IDs and embeddings inside the ignored local capture directory.

## Local reproduction

Install NumPy, Pillow, opencv-python-headless and OpenVINO. The extraction run used OpenVINO 2026.5.1 on CPU and OpenCV 5.1.0.95. Save Intel's [public OSNet ONNX file](https://storage.openvinotoolkit.org/repositories/open_model_zoo/public/2022.1/vehicle-reid-0001/osnet_ain_x1_0_vehicle_reid.onnx) as local-captures/vehicle.onnx. The script verifies SHA-384 against the [model configuration](https://github.com/openvinotoolkit/open_model_zoo/blob/master/models/public/vehicle-reid-0001/model.yml). Use a fresh output folder when changing inputs. The optional previous argument adds the earlier 35-pair comparison using local review notes.

```powershell
python -m experiments.crossing_flow.vehicle_reid --source local-captures/allenganj-refined-v1 --tracks local-captures/replay-inputs-20261210/ALLENGANJ_CURRENT_RESULTS/artifacts/full/ALLENGANJ --capture local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE --output local-captures/reid-v1 --model local-captures/vehicle.onnx
python -m experiments.crossing_flow.reid_review --source local-captures/allenganj-refined-v1 --folder local-captures/reid-v1 --previous local-captures/association-v1/visual-review.json
```

The first command looks up nearest UVH26 track dimensions within 500 ms, anchors the box at the interpolated crossing, then reads the first available frame at that media time (1 ms tolerance, maximum offset 250 ms). It resizes to 208×208 RGB and normalizes the 512-dimensional output to unit length. offsets.json records decode offsets in seconds, not clock synchronization errors. A single frame can be blurred, occluded or off-centre. Resizing also changes aspect ratios.

## Association rules

- Build the same 1–16 second cross-arm, same-group candidate graph as before. Score every edge including weak competitors. Only previously ambiguous entry rows can become new proposals.
- Use cosine similarity with a linear timing penalty of up to 0.04 at either edge of the window. The centre of 8.5 seconds is an assumption. We have no independently measured route-specific travel times.
- Require each end to rank the other first, raw cosine ≥0.70 and a lead of ≥0.05 over alternatives in both directions wherever available. Keep the 3–14 second interior, direction and same-view checks. Missing comparisons cause abstention. This conservative partial one-to-one assignment does not force a second-choice match.
- These exploratory cutoffs do not estimate identity probability. audit.json includes rejected first choices for diagnosis. Only leads.json rows appear in index.html. Each row shows the entry, proposed exit and next-ranked exit. The reported margin also considers reverse competition.
- Shift exit timestamps by −120, −60, +60 and +120 seconds, rebuilding all candidates and ranks each time. Compare the same entries classified as ambiguous at every shift, including zero. This is a selected subset. Wrong-clock leads illustrate false associations without estimating precision. No clock offsets are inferred from the results.
## Results on the frozen survey

The extractor returned 3,249 vectors. Of 1,067 ambiguous entries (687 two-wheelers, 285 cars, 87 three-wheelers, seven LCVs and one bicycle), 511 lacked reciprocal agreement, 116 failed timing checks and 30 failed direction or same-view checks. All remaining 410 failed similarity or margin. Zero new movements were approved.

The 577 entries ambiguous under all five timing conditions included 502 two-wheelers and 75 cars. The table holds the margin at 0.05. Lower thresholds were explored after seeing the initial results.

| Minimum cosine | −120 s | −60 s | Original | +60 s | +120 s |
|---|---:|---:|---:|---:|---:|
| 0.70 | 0 | 0 | 0 | 1 | 0 |
| 0.60 | 6 | 8 | 8 | 5 | 5 |
| 0.50 | 26 | 23 | 33 | 27 | 24 |
| 0.40 | 46 | 39 | 56 | 48 | 42 |

The earlier 35 pairs also all scored below 0.70, including visually distinctive trucks. The cutoff is uncalibrated. Even relaxed thresholds yielded substantial numbers of wrong-clock proposals.

The local diagnostic.html lists the 410 rejected comparisons. In inspect.jpg, columns within each group are entry, proposed exit and runner-up. Visual spot checks covered ranks 1–8 and every 50th rank through 400. Rank 6 shows a plausible white MPV. Rank 2 pairs a white scooter with a motorcycle. Rank 8 pairs a motorcycle with a scooter. Rank 300 has foliage obscuring the front. These judgments are qualitative. The sample cannot establish precision.

Next use multiple clean observations per track, verify offsets independently and annotate synchronized full paths with held-out labels by vehicle group. Do not publish counts from these proposals.
