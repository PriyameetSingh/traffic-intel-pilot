# Allenganj two-quarter source-video review

**9 December 2026 survey · 13:00–13:30 IST · Direction and visibility review complete · Event census open**

Codex inspected the frozen gate areas from the original BOX1, BOX2 and Box4 recordings across every minute of both quarters. The review used time-ordered image strips at the gate and on either side, with original scene frames for context. The strips summarize traffic and occlusions. Dense, overlapping traces or vehicle contact points behind objects require frame-by-frame adjudication. A separate timed review confirmed individual examples in all six directions in each quarter. No quarter-hour crossing total was approved.

## Source coverage

The local packet verifies all 21 TS files against the [P0 manifest hashes](../junction_eval/ALLENGANJ-REVIEW-WINDOW.md). It decodes from the start of each segment, reconciles the sampled frame count with P0 and uses decoded segment-relative timestamps. BOX1 uses every frame. BOX2 and Box4 use every third frame, approximately 6.7 samples per second. The 90 minute sheets cover 34,777 eligible samples. The clip clock uses the P0 capture-host mapping. Independent synchronization of camera clocks and joins is still open.

| Original view | 13:00–13:15 usable seconds / samples | 13:15–13:30 usable seconds / samples | Excluded joins |
| --- | ---: | ---: | ---: |
| BOX1 · Rave 3 | 899.366 / 5,396 | 899.330 / 5,396 | 6 |
| BOX2 · Chunni Ganj | 899.584 / 5,996 | 899.539 / 5,998 | 6 |
| Box4 · Rajeev Petrol Pump | 899.436 / 5,996 | 899.332 / 5,995 | 6 |

Usable seconds describe video coverage. Occlusion can prevent an event count even in usable video. The packet preserves the exact boundaries and reasons for the 18 view-specific exclusions. Treat a crossing whose time straddles a gap, overlap or bin boundary as unresolved until the source evidence places it unambiguously.

I inspected two PTS-checked source frames on each side of all 18 joins. For adjudication, start with the departing silver hatchback at Rave 3 around 13:28:59, the departing three-wheeler at Chunni Ganj around 13:04:00, and the two-wheeler close to the Rajeev Petrol Pump line around 13:13:59. The local sheets in `local-captures/allenganj-source-joins` label the file-relative and host times. These checks preserve the exclusions and leave affected events for adjudication.

## Direction and visibility findings

The original imagery supports the frozen sign in both bins on all three views. Entry travels from the far side toward the foreground junction. Exit travels from the foreground to the far side.

| View | Direction | 13:00–13:15 IST | 13:15–13:30 IST | Evidence needed |
| --- | --- | --- | --- | --- |
| Rave 3 | Entry | Central passage visible. The light goods vehicle masks part of the right gate area early in the window. | Central passage visible. A dark vehicle encroaches on the right endpoint in the final minutes. | Second reviewer for curbside passages and traffic beside parked vehicles. Clearer view where the vehicle contact point stays hidden. |
| Rave 3 | Exit | Central passage visible. The left endpoint meets parked motorcycles and a pedestrian area. | A stopped three-wheeler occupies the left end from around 13:22 into the final minutes. | Second reviewer for edge paths, stationary vehicles and pedestrians. Check whether the line includes all moving paths beside the curb. |
| Chunni Ganj | Entry | Leaves obscure the right endpoint and parts of approaching vehicles throughout the quarter. | The same obstruction persists, including side-by-side riders and three-wheelers. | Clear alternate view or timed on-site count. Leave contacts behind the foliage unresolved. |
| Chunni Ganj | Exit | Most departing traffic crosses the exposed part of the gate. Vehicles and riders sometimes pass together at the left endpoint. | Exposed lane remains visible. Review shoulder riders, clustered departures and vehicles near the join at 13:29. | Second reviewer for endpoint crossings, closely spaced departures and class adjudication. |
| Rajeev Petrol Pump | Entry | The central and right portions are usually usable. Crowding and larger vehicles obscure smaller vehicles, including near 13:05 and 13:08. | Crowding recurs around 13:18 and 13:20–13:21. A rider is concealed by a goods vehicle just after 13:22:00. | Second reviewer with native frames for overlapping traffic. Clearer perspective if a vehicle stays concealed across the line. |
| Rajeev Petrol Pump | Exit | The left edge is partly screened by trees. Grouped departures and slow traffic need review. | Trees and a dark parked vehicle constrain the left endpoint around 13:20–13:23. | Second reviewer for the central lane. Clear alternate view for movements that disappear behind the left obstruction. |

Priority checks include Rave 3 around 13:11–13:12, 13:21–13:23 and 13:25 onward, Chunni Ganj's right endpoint throughout, and Rajeev Petrol Pump at 13:05, 13:08, 13:18 and 13:20–13:23. These times locate visibility and adjudication issues. They are not the limits of the required event census.

## Independently tallied sample in the second quarter

The [first-quarter review](ALLENGANJ-VIDEO-REVIEW.md) covered [13:03:00, 13:03:30) IST per view. The follow-up swept **[13:22:00, 13:22:12) IST** on all three views from `seg_000006.ts`. Visual judgments were locked before opening the proposal logs for this interval. The native-length gate was retained and contact times that straddled either sample boundary were left unresolved.

| View | Segment-relative seconds | Supported entry / exit | Unresolved entry / exit |
| --- | --- | ---: | ---: |
| Rave 3 | [180.471, 192.471) | 2 / 5 | 0 / 0 |
| Chunni Ganj | [179.998, 191.998) | 3 / 7 | 2 / 2 |
| Rajeev Petrol Pump | [180.469, 192.469) | 4 / 5 | 1 / 1 |

At Chunni Ganj, two inbound two-wheelers remained unresolved at the leaves. The visible outbound cycle vehicle counts once with its class unresolved. A blue three-wheeler at the start and a two-wheeler at the end need boundary adjudication. At Rajeev Petrol Pump, a goods vehicle blocks one inbound crossing and a departing two-wheeler is near the end boundary. The 32 event records, including 26 visually supported and six unresolved observations, passed schema validation. Local file `local-captures/allenganj-second-quarter-reference/reference.jsonl`, SHA-256 `dfe02b6683130e7b85281c6b9263827bd39ad4e49cdbd750a93942567de2d6c6`.

## Experimental comparison for the 12-second sample

Original and refined logs give the same counts for this sample. Filters using the source-media offsets and the approximate host clock selected the same event IDs.

| View | Proposed entries | Proposed exits |
| --- | ---: | ---: |
| Rave 3 | 2 | 6 |
| Chunni Ganj | 2 | 8 |
| Rajeev Petrol Pump | 4 | 5 |

At Chunni Ganj, the model proposed two inbound two-wheelers and no inbound car. The source review shows two cars visibly crossing toward the foreground alongside one visible two-wheeler. At Rave 3, the extra departure proposal is stamped just after 13:22:00 despite the corresponding departure appearing before the cut. Reconcile the convention for road contact versus detector confirmation at boundaries before scoring. These samples supply discrepancy examples. Quarter-hour accuracy, class accuracy and PCU accuracy remain unavailable.

## Reproduce or adjudicate locally

Use the original recordings and Python with NumPy and Pillow, with FFmpeg on PATH. Keep the source sheets and labels in controlled local storage.

```powershell
python -m experiments.crossing_flow.source_review --report local-captures/allenganj-review-window.json --capture local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE --output local-captures/allenganj-full-source-review-v2
python -m unittest discover -s experiments/crossing_flow -t .
python -m unittest discover -s experiments/junction_eval -t .
```

`index.json` gives the source and gate hashes, sampled frame counts, excluded intervals and one image per camera-minute. Time runs left to right on each ribbon. Top to bottom runs from the gate's first endpoint to its second. Far → gate → near indicates an entry; near → gate → far indicates an exit. The local [blind-review queue](ALLENGANJ-P1.md#how-to-review) gives the exact original file and offsets for second-review decisions. In the index, `event_review` remains pending until the reviewer has counted every eligible traversal and resolved disagreements or documented the unsupported scope.

The six direction checks in each quarter establish sign and visibility only. Finish the event census and adjudicate the listed cases before releasing directional counts. Chunni Ganj inbound needs additional source evidence even after adjudication of the exposed lane.
