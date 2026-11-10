# Camera census — results summary (2026-10-16)

Source data: `census/` (probe_report.json, failed.json, census_summary.ndjson,
frames/, profiles/). OneDrive: `ai-camera-census-20261016.zip`.

## Coverage

- 524 enabled cameras in VMS
- 149 network-reachable at probe time (RTSP port answers)
- 152 VLM profiles produced (some cameras had cached frames)
- 368 failed to produce a frame (offline/link/config) — see `failed.json`

## Distribution across 152 profiles

| Metric | Counts |
|---|---|
| Usability for analytics | good 80, marginal 53, poor 19 |
| Geometry | mid_block 115, four_arm_chauraha 20, t_junction 7, flyover 1, other 9 |
| Calibration priority | high 49, medium 84, low 19 |
| Density at capture | moderate 74, free_flow 62, congested 14, jammed 2 |
| Traffic signal visible | yes 28, no 124 |
| Crosswalk visible | yes 43, no 109 |
| Mount | medium_pole 115, building 28, high_mast 8, low_pole 1 |
| Time of day | day 152/152 |

## API health cross-check (probe vs `Camera.streamHealth`)

- HEALTHY: 143 reachable / 2 down
- STALLED: 6 reachable / 19 down
- ERROR: 354 down / 0 reachable
- Median RTT to reachable cameras: 2 ms

The dashboard's health view is largely consistent with ground truth; the
interesting cases are the 6 STALLED cameras that actually answer on 554 and the
2 marked HEALTHY that were down at probe time.

## Pilot candidates (currently reachable + high-priority calibration profile)

- KARSET CHAURAHA (PARADE CHAURAHA)_Box4
- IMA TIRAHA _Box4 / IMA TIRAHA _PTZ
- KABADI CHAURAHA_PTZ
- ARYA NAGAR CHAURAHA _PTZ
- HALIM COLLEGE CHAURAHA _Box4
