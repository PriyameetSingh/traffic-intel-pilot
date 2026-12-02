# Junction evaluation TDD log

All implementation is under `experiments/junction_eval/`. Tests use `unittest` and synthetic fixtures. No live camera, VLM, or network was used. Commands ran from the repository root with `PYTHONDONTWRITEBYTECODE=1 .venv/bin/python -m unittest ...`.

## Coverage audit

1. Entry point RED: `test_audit_manifest_entry_point_exists` failed `AssertionError: unexpectedly None`; minimal entry point passed. It was replaced by behavioral tests.
2. Interleaved windows RED: `test_segments_inherit_full_stream_directory_across_overlapping_windows` failed `[] != ['e0_capture/A', 'e0_capture/B']`. A preceding `KeyError` run was classified as a test-harness failure, changed to an assertion, and not counted as behavioral RED. GREEN: full stream directory ownership and both tests passed.
3. Coverage arithmetic RED: `test_planned_coverage_clips_segment_union_and_preserves_gaps_and_reconnects` failed `None != 60.0`. GREEN: 2 coverage tests passed for clipping, gaps, unclosed exclusion, deaths, and reconnects.

## Timestamp evidence and blank queue

4. ffprobe entry point RED: missing function assertion failed; stub passed.
5. argv/duration RED: `None != 12.5`; minimal checked argv call passed. Returned-value RED: `12.5 != 8.25`; real stdout parsing passed.
6. Probe failure RED: unavailable tool produced `'raised' is not None`; bounded failure/nonpositive handling passed. GREEN: 3 probe tests.
7. Mapping RED: `0 != 1`; implementation using measured 50-second media duration beyond a 30-second wall close passed. Output includes segment, media estimate/interval, tolerance, and provenance.
8. Blank queue RED: missing `make_review_queue`; GREEN: full `test_evidence`, 5 tests. Queue has two gate tasks, empty observations, pending review, and no model provenance copied.

## Independent ground truth

9. Valid point observation RED: missing `validate_event`; minimal field/timestamp validation passed.
10. Candidate-as-truth RED: no independence error (`False is not true : []`); `provenance.method=independent_video_review` requirement passed.
11. Review evidence RED: missing reviewer/evidence not detected; reviewer and nonempty video-evidence conditional passed.
12. Interval RED: reversed interval was accepted; point XOR ordered-interval validation passed.
13. JSON Schema RED: `ground_truth.schema.json must exist` failed; checked-in schema passed. GREEN: full `test_ground_truth`, 5 tests.

## Evaluator

14. Crossing scorer RED: missing `evaluate_events`; GREEN: TP=1/FP=1/FN=0, signed/absolute/relative error, and failed count gate.
15. Same-camera turn RED: no turn bucket (`0 != 1`); reciprocal ordered pair derivation passed while retaining crossing buckets.
16. Cross-camera RED: unreviewed pair produced a pass bucket; explicit `cross_camera_incomplete` exclusions on GT and candidate passed.
17. Evidence preservation RED: missing evidence limitations (`None != [...]`); exact counts can no longer hide low coverage or pending review. Full new suite reached 23 tests OK.
18. Multiwindow coverage RED: last duplicate view yielded `1.0 != 0.0`; timestamp-bounded selection and conservative ambiguity handling passed. GREEN: 5 evaluator tests.

## ffmpeg evidence and CLI

19. Clip argv RED: missing `build_clip_command`; bounded non-overwrite command passed. Contact-sheet argv RED: missing builder; computed `3x4` tile command passed.
20. Runner RED: missing `run_extraction`; checked argv/text/timeout and artifact reporting passed. Nonzero-exit RED: `RuntimeError not raised`; nonzero, empty, and missing artifact guards passed. Full extraction module reached 6 tests.
21. Real contact-sheet integration RED: ffmpeg exited 0 but created no JPEG. Root cause was irregular source PTS pushing tile output beyond `-t`; a null-output probe confirmed `setpts=PTS-STARTPTS`. Filter argv regression went RED on the missing prefix, then GREEN; real JPEG retry succeeded at 69,902 bytes.
22. Real clip integration RED: a nominal 262-byte MP4 had no streams. Stream-validation RED showed only `['ffmpeg']` instead of `['ffmpeg','ffprobe']`; streamless-container regression was added. ffprobe-required validation passed all 7 extraction tests. Clip PTS argv RED then GREEN. Fresh real run produced stream-valid MP4 (1,871,326 bytes) and JPEG (69,902 bytes). Rejected smoke artifacts were removed.
23. Coverage CLI RED: missing `main`; filtering and explicit-output integration passed. No-op filter scaffolding was removed after green.

## Final verification

Final `experiments/junction_eval` discovery after review fixes: **30 tests OK**. Regression checks in the same final run: **27 crossing-flow tests OK** and **47 Indian-vehicle zero-shot tests OK**. `TMPDIR` for all three final suites was confined to `experiments/junction_eval/.test-tmp/`; temporary outputs were removed after empty-directory checks. No other repository modules were edited. `ruff` and `mypy` executables were not installed; all source imports were exercised by unittest.

## Post-green self-review RED/GREEN slices

24. Duplicate GT IDs RED: `ValueError not raised`; both GT and candidate inputs now reject duplicate event IDs before matching.
25. Low-coverage evidence RED: top-level flag was `False`; it now follows incomplete review, exclusions, and any insufficient bucket gate.
26. Rejected pair RED: one turn remained from a rejected entry; both pair members now require confirmed status. An initial expectation also removed a legitimate confirmed exit crossing, so the test was corrected to the intended turn-only assertion and rerun RED before the fix.
27. Exit-camera coverage RED: reviewed cross-camera turn incorrectly passed (`pass != insufficient_evidence`); coverage now uses every involved view, minimum ratio, and per-view gaps.
28. Schema consistency RED: wrong schema/direction produced no errors; dependency-free validation now enforces both exact version and `entry|exit`.
29. Static review found no hardcoded-secret/eval/exec/pickle/shell-True/SQL-format patterns. No network or live credentials are used.

## Real-data invocations (outside synthetic tests)

- Two `coverage` CLI runs generated BOX2 and Box4 JSON under `experiments/junction_eval/audits/`.
- One `map` run consumed two actual BOX2 track timestamps and ffprobe only the banked local segment; evidence is explicitly not GT.
- One `review-queue` run generated 8 pending tasks over 2 segments × 4 proposal gates. Programmatic read-back confirmed every `observed_crossings` list is empty.
- Local `extract` runs used only the banked 20261030 Box4 segment. Final MP4 and JPEG were independently probed for video streams. No visual traffic observations were inferred or recorded.
