# Ground-truth annotation protocol — Indian vehicle evaluation

The 40 rows in `annotation_queue.jsonl` are **evaluation-only**. Their source cameras/frames must not enter training or tuning. They were selected deterministically to cover auto-positive, two-wheeler-dense, model-disagreement, sparse and background slices; this is a challenging benchmark, not a random estimate of fleet prevalence.

## Review unit

Annotate the original frame referenced by `source_path`, not a model preview. Record image dimensions and verify `sha256` before accepting labels. Mark the whole frame `unusable` if blur/glare/occlusion prevents credible annotation rather than guessing.

## Minimum taxonomy

Keep a detailed source label before operational rollups:

- `two_wheeler`: motorcycle/scooter, including rider(s) in the box.
- `auto_rickshaw`: powered three-wheeled passenger vehicle.
- `cycle_rickshaw`: human-pedalled passenger/goods tricycle; do not merge with auto-rickshaw or bicycle.
- `bicycle`: bicycle and rider, excluding cycle-rickshaw.
- `car`: retain optional subtype `hatchback|sedan|suv|muv|van|unknown` when visible.
- `bus`: retain optional subtype `bus|mini_bus|tempo_traveller|unknown` when visible.
- `truck`: rigid/heavy goods vehicle.
- `lcv`: light goods carrier; flag uncertain truck/LCV boundaries for review.
- `other_vehicle`: require a text note; never silently convert this to cycle-rickshaw.
- `person`: separate road-user class; not included in vehicle PCU.

The review UI may propose UVH/ITD/COCO boxes, but the reviewer must accept/correct every accepted object and add missed objects. Model confidence is never confidence in the ground truth.

## Box and visibility fields

For each object store:

- `bbox_xyxy` in original integer pixel coordinates.
- Detailed class plus optional subtype.
- `occlusion`: `none|partial|heavy`.
- `truncated`: whether the image border cuts the object.
- `difficult`: true only when a second reviewer may reasonably disagree; preserve rather than deleting difficult objects.
- `review_status`: `pending|accepted|rejected`, reviewer identity and timestamp.

Use one consistent box convention for vehicles with riders across all datasets. UVH includes riders for two-wheeler/bicycle boxes; COCO's differing convention must be documented during evaluation. Do not compare unaligned box conventions without a stated rule.

## Output and metrics

Store immutable COCO JSON plus the detailed-class sidecar fields. Keep accepted, rejected and difficult annotations with provenance. Evaluation reports:

- Per-class AP/precision/recall and confusion, including autos and two-wheelers explicitly.
- Small/occluded/truncated slices and camera/city/date slices.
- Person performance separately from vehicle performance.
- No PCU or junction-flow claim from these still images. Video tracks, arm attribution, class-count gates and a separately approved PCU-factor table remain necessary.

A second reviewer should adjudicate a sample and all `difficult` rows. The evaluation version freezes before any fine-tuning; later tuning may add new training data but may not rewrite this held-out set.
