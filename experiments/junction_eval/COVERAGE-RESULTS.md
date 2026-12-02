# Banked IIT GATE coverage results

Generated from `e0_capture/manifest.jsonl` by the checked-in `coverage` CLI. Values are closed-segment wall-clock coverage clipped to each planned window, not evaluated traffic accuracy or decoded-frame continuity.

| Camera | Window | Planned s | Closed-union s | Coverage | Gaps | Closed / unclosed | Died / reconnect |
|---|---|---:|---:|---:|---:|---:|---:|
| BOX2 | 20261030T123154+0530 | 10800 | 10793.993 | 99.9444% | 1 (6.007 s) | 2 / 0 | 0 / 0 |
| BOX2 | 20261031T100038+0530 | 10800 | 10795.983 | 99.9628% | 10 (4.017 s) | 33 / 0 | 68 / 67 |
| Box4 | 20261030T122835+0530 | 30 | 17.990 | 59.9667% | 2 (12.010 s) | 2 / 0 | 0 / 0 |
| Box4 | 20261030T123154+0530 | 10800 | 10789.988 | 99.9073% | 1 (10.012 s) | 1 / 0 | 0 / 0 |
| Box4 | 20261030T162703+0530 | 240 | 225.997 | 94.1654% | 1 (14.003 s) | 4 / 0 | 0 / 0 |
| Box4 | 20261031T100038+0530 | 10800 | 10791.983 | 99.9258% | 9 (8.017 s) | 36 / 0 | 69 / 69 |

Aggregates are descriptive only: BOX2 has 21,600 planned seconds and 21,589.976 closed-wall seconds; Box4 has 21,870 and 21,825.958 respectively. Do not pool them as one accuracy window.

Both filtered JSON audits preserve one global manifest warning at line 1099: `segment_close_without_open` for the PTZ `seg_0055.ts`. It does not belong to BOX2 or Box4 and was not treated as a closed BOX2/Box4 segment.

## Interpretation limits

- The recorder polls file creation and writes wall open/close timestamps. The union can include dead time between a `stream_died` and reconnect when the later close completes the segment.
- High wall ratios on 2026-10-31 therefore do not negate the 68 BOX2 and 69 Box4 death records. Inspect the recorded death/reconnect timelines and actual media before evaluation.
- Unclosed segments are excluded; all listed BOX2/Box4 cameras have zero unclosed segments at the final manifest state.
- The short Box4 30-second capture is coverage-deficient by wall accounting and must not pass an accuracy coverage gate.
- The sample timestamp map used ffprobe duration `306.121 s` for BOX2 `seg_0000.ts`, mapped media estimate `0.1 s`, and emitted review interval `[0, 2.1] s`. This proves mapping mechanics on banked data, not event correctness.
