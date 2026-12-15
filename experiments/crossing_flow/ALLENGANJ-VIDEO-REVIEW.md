# Allenganj independent video spot review

**15 December 2026 · P1 diagnostic · Municipal measurement approval pending**

Codex inspected a fixed 30-second interval on each of the three original recordings, then locked the observations before opening either event log for the interval. The sample was chosen as a common, continuous span before a segment join. Previous aggregate findings and the known foliage issue were available in the project documentation. This was one reviewer pass through 90 camera-seconds, covering 1.67% of each camera's planned half hour. Neither quarter-hour bin is complete.

## Original video and procedure

The half-open sample was **9 December 2026, [13:03:00, 13:03:30) IST** on the approximate capture-host clock. Each source is `segments/day/<view>/ch101/seg_000002.ts`. The [P0 report](../junction_eval/ALLENGANJ-REVIEW-WINDOW.md) supplies the per-view mapping.

| View | Segment-relative interval in seconds | Original video SHA-256 |
| --- | --- | --- |
| BOX1 · Rave 3 | [240.438, 270.438) | `8755959eef454bdb782498758dfca3ec5c783c8acdf49af56df04f997c6ed7ba` |
| BOX2 · Chunni Ganj | [239.122, 269.122) | `a760c278c54b6394c2586333269fef139e3978b0e8afb657b207d1cd85f15dd9` |
| Box4 · Rajeev Petrol Pump | [240.378, 270.378) | `57bf41bb8f8800a05315a4ea01cae2877765062394acfec37622a2283a79ac1c` |

1. Run the [prediction-free packet builder](ALLENGANJ-P1.md#reproduce-locally) with `--review-only`. It verifies the original media against P0 and copies the frozen `allenganj-<view>-p1-v1` gates.
2. Inspect frames in order, with only the frozen finite gate line drawn. Sweep the full sample, including quiet periods, and use decoded source PTS around boundaries and obscured passages. Near the start, frames in the initial seek-based sheets were about 0.56 s, 1.24 s and 0.74 s later than labeled, respectively. The reviewed sample boundaries use decoded segment-relative PTS. The preview builder now decodes to the requested PTS in file order.
3. Count a moving vehicle once per visible traversal of the line. The direction toward the foreground is entry on these outward-facing views. Use the road contact area to place the traversal, count riders with their vehicle and omit parked traffic and pedestrians. Keep obstructed contact points and uncertain bin membership unresolved. Record only coarse visible vehicle classes.
4. Freeze the [reference records](../junction_eval/ground_truth.schema.json). The local packet is `local-captures/allenganj-independent-packet-v1`. Its `reference.jsonl` contains 33 visually supported and 10 unresolved observations with source paths and review intervals. SHA-256 `fa833791d161394488af1322b78c171d1d56f571e79c56a4375de335716bf4db`. CCTV frames and event-level notes stay in local storage.

To reproduce the timing for a view, decode from the first frame. This example selects the Chunni Ganj sample and prints the PTS of each selected native frame. Use local-only output when saving images.

```powershell
$capture = 'local-captures/ALLENGANJ_20261209_SYNCED_CAPTURE_DAY/ALLENGANJ_20261209_SYNCED_CAPTURE'
$segment = Join-Path $capture 'segments/day/BOX2/ch101/seg_000002.ts'
ffmpeg -hide_banner -i $segment -map 0:v:0 -an -vf 'select=gte(t\,239.122)*lt(t\,269.122),showinfo' -t 269.2 -fps_mode passthrough -f null -
```

## Source-video observations

The unresolved column counts visible vehicles whose finite-line crossing or bin membership remained unclear. Fully obscured vehicles could be absent from both columns. The visible totals therefore describe the sample and are unsuitable for inferring whole-arm volumes.

| View | Direction | Visually supported | Coarse classes | Unresolved |
| --- | --- | ---: | --- | ---: |
| Rave 3 | Entry | 6 | 4 cars, 2 two-wheelers | 0 |
| Rave 3 | Exit | 4 | 2 cars, 2 two-wheelers | 1 |
| Chunni Ganj | Entry | 5 | 1 car, 1 light commercial vehicle, 3 two-wheelers | 7 |
| Chunni Ganj | Exit | 3 | 1 three-wheeler, 2 two-wheelers | 1 |
| Rajeev Petrol Pump | Entry | 6 | 5 cars, 1 three-wheeler | 1 |
| Rajeev Petrol Pump | Exit | 9 | 4 three-wheelers, 5 two-wheelers | 0 |

Chunni Ganj foliage masks the contact point and right endpoint for several inbound two- and three-wheelers. A boundary car is partly obscured by an oncoming goods vehicle. At Rajeev Petrol Pump, a rider is partly hidden by cars at the gate. Parked traffic narrows the visible passage at Rave 3, and one departing car is close to the sample boundary. The sample supports the image movement directions. Field approval of arm ownership and independent clock checks across views and joins are still pending.

## Separate comparison with experimental proposals

Filter the existing `<view>-events.jsonl` under `local-captures/allenganj-p1-v1/proposals` and `<view>-kept.jsonl` under `local-captures/allenganj-refined-v1` to the same half-open interval, then group by direction. The selected event IDs agreed when filtering by host timestamp and by segment-relative time.

| View | Direction | Original proposals | Refined proposals |
| --- | --- | ---: | ---: |
| Rave 3 | Entry | 7 | 7 |
| Rave 3 | Exit | 4 | 4 |
| Chunni Ganj | Entry | 5 | 5 |
| Chunni Ganj | Exit | 2 | 2 |
| Rajeev Petrol Pump | Entry | 8 | 7 |
| Rajeev Petrol Pump | Exit | 9 | 9 |

At Chunni Ganj, both runs proposed two exits against three visually supported exits. Neither run proposed the departing scooter around 13:03:07.4 IST, when another scooter was entering. The matching entry totals coexist with seven unresolved inbound observations and different class counts. At Rajeev Petrol Pump, the refinement suppressed one of two car proposals with the same confirmation time and crossing positions about one native pixel apart. Leave precision, recall, quarter-hour count error and PCU error unpublished for this sample.

## Acceptance status

Complete both quarters with a second reviewer for adjudication and verify clock joins separately. Chunni Ganj inbound needs a source with a clear view of the gate or an on-site reference. If the gate is moved, version the geometry and reserve a fresh disjoint evaluation window. This review leaves all measured survey rows unavailable. Keep the PCU demo and turning scenarios in their existing experimental scope.
