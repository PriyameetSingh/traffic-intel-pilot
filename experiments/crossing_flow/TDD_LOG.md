# TDD execution log

All commands were run from `/home/iitk-user/dev/traffic-intel-pilot` with `.venv/bin/python`. Each RED command was run before implementing that behavior. A GREEN run used the complete current experiment suite after each implementation:

```bash
.venv/bin/python -m unittest discover -s experiments/crossing_flow -p 'test_*.py' -v
```

`1 error` below means the test executed and hit the intentional `NotImplementedError` or missing evidence field; no collection-only failure is counted as behavioral RED.

| Slice | Behavior | Exact RED command | RED result | GREEN suite |
| --- | --- | --- | --- | --- |
| 01 | Load synthetic config | `.venv/bin/python -m unittest experiments.crossing_flow.test_config.ConfigTests.test_loads_synthetic_example -v` | 1 test, 1 error | 1 pass |
| 02 | Reject duplicate gate IDs | `.venv/bin/python -m unittest experiments.crossing_flow.test_config.ConfigTests.test_rejects_duplicate_gate_ids -v` | 1 test, 1 failure | 2 pass |
| 03 | Reject invalid geometry/thresholds | `.venv/bin/python -m unittest experiments.crossing_flow.test_config.ConfigTests.test_rejects_invalid_geometry_and_thresholds -v` | 1 test, 7 failures | 3 pass |
| 04 | No events for exact-line/jitter/loitering/reversal/outside gate | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_non_crossing_tracks_do_not_emit_events -v` | 1 test, 5 errors | 4 pass |
| 05 | Simultaneous tracks, signed entry, duplicate suppression | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_simultaneous_tracks_emit_only_one_entry_per_gate -v` | 1 test, 1 failure | 5 pass |
| 06 | Opposite signed exit | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_emits_opposite_signed_exit_crossing -v` | 1 test, 1 failure | 6 pass |
| 07 | Do not interpolate across timestamp gaps | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_timestamp_gap_does_not_create_interpolated_crossing -v` | 1 test, 1 failure | 7 pass |
| 08 | Confidence-weighted track-life class vote | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_track_life_class_vote_uses_confidence_weight -v` | 1 test, 1 error | 8 pass |
| 09 | Equal class-weight tie is unknown | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_equal_weight_class_tie_is_unknown -v` | 1 test, 1 failure | 9 pass |
| 10 | Insufficient vote support is unknown | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_insufficient_class_support_is_unknown -v` | 1 test, 2 failures | 10 pass |
| 11 | Ordered entry→exit completes turn | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_ordered_entry_then_exit_completes_turn -v` | 1 test, 1 failure | 11 pass |
| 12 | Fragmented tracks retained without stitching | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_fragmented_tracks_remain_incomplete_without_stitching -v` | 1 test, 1 failure | 12 pass |
| 13 | Turn deadline produces timeout evidence | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_exit_after_turn_deadline_is_timeout_evidence -v` | 1 test, 1 failure | 13 pass |
| 14 | Timestamp gap retained as coverage gap | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_observation_gap_is_retained_as_coverage_gap -v` | 1 test, 1 failure | 14 pass |
| 15 | Multiple entry candidates are ambiguous | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_multiple_entry_candidates_are_ambiguous_not_a_turn -v` | 1 test, 1 error | 15 pass |
| 16 | Determinism with unordered duplicate timestamps | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_analysis_is_deterministic_for_unordered_duplicate_timestamp_rows -v` | 1 test, 1 failure | 16 pass |
| 17 | Exact flow-bin boundaries and rollups | `.venv/bin/python -m unittest experiments.crossing_flow.test_flows.FlowTests.test_bin_boundaries_and_class_rollups -v` | 1 test, 1 error | 17 pass |
| 18 | Golden CLI artifacts/counts/hash provenance | `.venv/bin/python -m unittest experiments.crossing_flow.test_cli.CliTests.test_golden_fixture_writes_exact_events_counts_and_provenance -v` | 1 test, 1 error | 18 pass |
| 19 | Reject malformed track observations | `.venv/bin/python -m unittest experiments.crossing_flow.test_cli.CliTests.test_cli_rejects_invalid_track_observations -v` | 1 test, 2 failures + 1 error | 19 pass |
| 20 | SVG gates/hysteresis/direction overlay | `.venv/bin/python -m unittest experiments.crossing_flow.test_overlay.OverlayTests.test_overlay_cli_writes_reviewable_gate_geometry_and_directions -v` | 1 test, 1 error | 20 pass |
| 21 | Source-frame and gate-geometry event evidence | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_event_contains_reviewable_source_and_gate_geometry -v` | 1 test, 1 error | 21 pass |
| 22 | Minimum observed-span exclusion | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_track_below_minimum_observed_span_is_retained_not_counted -v` | 1 test, 1 failure | 22 pass |
| 23 | Out-of-ROI track exclusion | `.venv/bin/python -m unittest experiments.crossing_flow.test_engine.CrossingEngineTests.test_track_outside_movement_roi_is_retained_not_counted -v` | 1 test, 1 failure | 23 pass |
| 24 | ROI/minimum-span config validation | `.venv/bin/python -m unittest experiments.crossing_flow.test_config.ConfigTests.test_rejects_invalid_roi_and_minimum_span -v` | 1 test, 4 failures | 24 pass |
| 25 | Movement ROI in overlay preview | `.venv/bin/python -m unittest experiments.crossing_flow.test_overlay.OverlayTests.test_overlay_cli_writes_reviewable_gate_geometry_and_directions -v` | 1 test, 1 failure | 24 pass |
| 26 | Source reference on incomplete-track rows | `.venv/bin/python -m unittest experiments.crossing_flow.test_cli.CliTests.test_golden_fixture_writes_exact_events_counts_and_provenance -v` | 1 test, 1 error | 24 pass |
| 27 | Optional input-camera list and wrong-camera CLI rejection before artifacts | `.venv/bin/python -m unittest experiments.crossing_flow.test_cli.CliTests.test_cli_rejects_tracks_from_cameras_not_in_config -v` | 1 test, 1 failure | 25 pass |
| 28 | Separate same-line entry/exit display geometry with source-coordinate audit and readable overlay legend | `.venv/bin/python -m unittest experiments.crossing_flow.test_overlay.OverlayTests.test_same_line_entry_exit_are_separated_readably_without_changing_source_geometry -v` | 1 test, 1 failure: entry/exit `data-role="gate"` coordinates were both `(100.0, 100.0, 300.0, 100.0)` | 26 pass |
| 29 | Clip partially offscreen gate placement to the visible segment; contain labels and omit invisible-gate annotations | `.venv/bin/python -m unittest experiments.crossing_flow.test_overlay.OverlayTests.test_partially_offscreen_gate_places_direction_and_label_on_visible_segment -v` | 1 test, 1 failure: direction reference x `2051.95` instead of visible-segment midpoint x `1559.35` | 27 pass |

Implementation note: slice 11 had one intermediate GREEN attempt fail because the implementation accidentally referenced Python's `exit` site helper instead of the exit event; correcting that implementation typo produced the recorded 11-test GREEN. A misspelled test selector during slice 04 and an invalid test-helper argument during slice 23 were corrected before their valid behavioral RED runs and are not counted above.
