# Municipal traffic pilot · engineering plan

[Roadmap](ROADMAP.md) · [Original crossing and compute protocol](../../CROSSING-FLOW-COMPUTE-PLAN.md) · [Digital twin handoff](../../AI-VMS-DIGITAL-TWIN-RND-HANDOFF.md)

This is the proposed build order after the December 15 snapshot. Work packages describe future outputs unless explicitly identified as existing. Preserve the offline E2/E3 evaluation conventions. P0 is the source-audit prerequisite. The next milestone is independent Allenganj video validation in P1. A short recording can establish feasibility and expose defects. Operational acceptance needs independent reference data and representative dates.

## P0 · Freeze a reviewable Allenganj window

**Implementation update, December 15** — the [offline audit and run record](../../experiments/junction_eval/ALLENGANJ-REVIEW-WINDOW.md) select December 9, 13:00–13:30 IST for manual review. Clock alignment, camera geometry and independent event labels are pending.

**Owner** — data engineer. **Inputs** — local December 9 daylight capture manifest and segments, timing configurations, and UVH26 cold-run frame metrics for BOX1 (Rave 3), BOX2 (Chunni Ganj) and Box4 (Rajeev Petrol Pump). Exclude the moving PTZ preset. All three pairs of original frame metrics and tracks are present in the local Allenganj results archive. Check the extracted cache before use.

1. Read the multi-feed JSON manifest and reconcile per-camera identifiers, segment paths, sizes, frame counts, time zones and timing configuration. The earlier [coverage reader](../../experiments/junction_eval/coverage.py) consumes recorder JSONL. Keep that interface intact.
2. Audit source times in file order, timestamp gaps, overlaps, decode diagnostics, reconnects and scheduled inference completion. Per-file media time starts at zero. Host segment-open time is approximate. A repeated or overlapping second contributes at most once to elapsed coverage. Report ambiguous and missing seconds separately.
3. Compare concurrent, clock-aligned half-hour candidates in IST, stepping every 15 minutes. Prefer the highest minimum usable coverage across cameras. Break ties by fewer ambiguous intervals and then earlier start. Publish segment references, exceptions, hashes, per-view denominators and the shared coverage. Preserve rejected candidates. If none qualify, name the failing intervals and a recovery action.
4. A candidate can enter **manual timing and geometry review** only. Check visible common events or an independent clock across views and at segment joins. Document uncertainty. Require a new synchronized capture when unresolved timing affects the intended measurement. Never repair gaps by joining track identities or shifting time without evidence.

**Exit** — offline CLI, reproducible review report, and regression tests for overlaps, loss, wrong cameras, duplicate frames, failed inference and no qualifying window. No detector run or live connection is needed.

## P1 · Directed crossing counts (E2)

**Implementation update, December 15** — the [two-quarter source review](../../experiments/crossing_flow/ALLENGANJ-FULL-SOURCE-REVIEW.md) checks gate direction and visibility in all 90 camera-minutes and records independent crossing samples in both quarters. Chunni Ganj foliage obscures inbound crossings. The event census, camera approval and scoring remain open. The [Allenganj pilot](../../experiments/crossing_flow/ALLENGANJ-P1.md) records model proposals separately.

**Owner** — vision engineer with traffic engineer and independent reviewer. Depends on P0.

- Freeze separate development and held-out periods. Write one versioned [gate configuration](../../experiments/crossing_flow/config.schema.json) per native camera preset. The reviewer confirms the counted lanes, signed entry direction, exit direction, ROI, visible limits and frame. A homography for the 3D view cannot approve a counting line.
- Use the saved original contact-point tracks. Scope identity by run, camera, segment continuity and tracker ID. Split at ambiguous clock boundaries and track resets. Reject unsupported interpolation across gaps. Review overlap areas and assign one authoritative camera per movement to prevent duplicate counts.
- Reuse the [crossing analyzer](../../experiments/crossing_flow/README.md) for signed events, hysteresis, confidence-weighted class votes and exclusion reasons. Keep raw labels and unknowns. Freeze pedestrian, rider, e-rickshaw, cycle-rickshaw and goods-vehicle mapping rules before scoring.
- Review the entire declared interval from video independently of model results, including times without detections. A second reviewer resolves disagreements. Use the [evaluation schema](../../experiments/junction_eval/ground_truth.schema.json) and [scorer](../../experiments/junction_eval/README.md). Include independent counts at class, direction and aggregate vehicle levels.
- Produce a complete calendar of expected 5-minute arm bins and roll up three valid bins into a 15-minute survey row. Use IST and half-open intervals. The existing analyzer omits empty bins. Distinguish reviewed zeros, gaps and disabled gates before aggregation. Assign a junction arrival total using entries only.

**Exit** — reconciled events, overlay previews, classified directional counts, coverage and an error report for each arm and direction. Record the scope of any partial video review and leave unqualified bins unavailable.

## P2 · Passenger car units

**Offline prototype** — the [Allenganj PCU experiment](../../experiments/crossing_flow/PCU.md) converts the refined proposal calendar using illustrative weights. Engineering approval, independently classified reference counts and PCU error scoring remain open.

**Owner** — traffic engineer and analytics engineer. Depends on qualified P1 classes and a reviewed conversion method.

1. Store each factor set with ID, version, source publication, edition, page/table, facility and control type, movement applicability, vehicle definitions, units, effective dates, reviewer and review status. Keep the mapping from detector labels separate. Require exactly one applicable factor for each converted class.
2. Compute interval PCU as the sum of class counts multiplied by their applicable factors. Keep full precision until display. Preserve original counts. Mark unknown classes or missing factors explicitly and show excluded counts. Withhold the complete PCU total if the mapping is incomplete. Recompute historical reports under a new version without overwriting old ones.
3. Sum four complete adjacent 15-minute bins for actual hourly PCU. A single 15-minute value times four is an equivalent hourly rate. Label it separately. Compute the peak hour over complete rolling 60-minute windows. Compare the same direction, method, coverage and scope.
4. Independently apply the same approved factors to manually classified counts. Score PCU error separately from raw count accuracy. Test duplicate factors, class mismatch, unknowns, zero truth, time boundaries, gaps and version changes. Do not apply the demo's nominal capacity to a real junction.

**Exit** — a reviewer can reproduce every published PCU from raw class counts, versioned factors and interval boundaries. Missing factors block PCU while preserving qualified counts. Deliver a printable municipal survey and UTF-8 CSV with the factor and coverage manifest. Reconcile map arrows, survey totals and evidence drill-down for supported intervals.

## P3 · Replicate at IIT Gate

Apply the P0–P2 workflow to original IIT Gate recordings. Independently qualify coverage, gates, classes and directional counts before generating surveys. Preserve the [operator correction](../../geo/overlay_fit_operator.json) for BOX2. The damaged December BOX1 preview is ineligible. Reacquire it if required for survey scope. Record which arms and conditions the survey covers.

## P4 · Expand to five connected junctions

Select five junctions whose directed links form a connected study network. Confirm lane and side-road connectivity, camera ownership, source clocks and coverage in the field. Collect synchronized peak, off-peak and night surveys with repeated dates. Publish the eligible conditions by view and reserve full time blocks and sites for P5 holdouts.


## P5 · Estimate and interpolate aggregate corridor flows

**Owner** — transportation modeler. Depends on P4, validated directional measurements, graph review and sufficient recordings across dates.

Begin with Allenganj and Rajeev Petrol Pump, whose candidate opposing arms share OSM way 44135015. Check the Rave Three link on 44135085, the Chunni Ganj approach and a possible extension toward Rani Ghat. Rave Three's candidate junction is about 103 m from its listed pole. Check location, direction, one-way rules, divided carriageways, side roads, service lanes and signal storage in the field. [Site arms](../../geo/site_arms.json) · [Camera bearings](../../geo/arm_bearings.csv)

**Model.** Represent junctions as nodes and directional road sections as edges. Each edge carries volume by class and interval, travel-time distribution, side entries/exits, change in vehicles stored and uncertainty. For a fixed boundary and period, downstream departures equal upstream entries plus side inflow minus side outflow minus the increase in stored vehicles. Model propagation and queues consistently to avoid deducting the same delayed vehicles twice. A residual identifies a net imbalance, rarely a unique turning matrix.

| Missing evidence | Baseline to beat | First estimator |
| --- | --- | --- |
| Temporary outage | Persistence and historical same-weekday/time median | Historical profile updated by current connected-camera changes and age of last reading |
| Missing arm | Historical directional share | Nonnegative flow balance with side traffic and queue uncertainty |
| Whole unmonitored site | Comparable monitored site by road type and context | Constrained network flows with travel lag, permitted turns and priors learned from other sites |
| Unmonitored area | Road-class and land-use profile | Obtain temporary counts. Abstain where transferable evidence is absent. |

Validate on 5–10 connected, synchronized sites when available. Mask continuous outages, one arm and whole sites separately. Hold out all data for an unseen site, including its fitted turning shares. Split future dates before fitting. Test peak, off-peak, night and disrupted periods. Compare simple baselines first. Record prediction interval coverage and width, bias, per-site error, abstentions and the percentage of requested intervals estimated. Publish intervals only after empirical calibration. Withhold unsupported movements and PCU when class mix is unknown.

Rank temporary counts, repairs, repositioning and new cameras by rerunning holdouts with each candidate measurement available. Estimate benefit across priority corridors relative to cost. Report sensitivity to assumptions. Retrain or withdraw predictions when observed errors drift, a road closes, inputs go stale or coverage changes materially.

## P6 · Individual turning movement counts (E3)

**Allenganj pilot** — open `?traffic=allenganj&flows=1&turns=1`. The exporter reconciles all 3,249 kept events with the five-minute survey. The 1,471 entries and 1,778 exits have no verified cross-arm association. Evidence cells remain unavailable. Select a cell to highlight its gates. Scenario mode adds a gold connector and hypothetical trip counts. CSV exports distinguish the two modes.

For each five-minute slice the scenario excludes U-turns, assumes all entries leave within that slice and distributes the entry total across exits in proportion to their observed counts using largest-remainder rounding. This leaves 307 excess exits outside the half-hour scenario. With three fixed row totals and three balanced column totals, choosing Rave 3 to Chunni Ganj determines all other off-diagonal cells. The slider interpolates between the nonnegative integer limits in each slice. The midpoint is illustrative. For example, Rajeev Petrol Pump to Chunni Ganj ranges from 383 to 638 trips, with 510 at the midpoint. These limits depend on the assumptions and cannot quantify detection error or substitute for independently verified turns.

Rebuild using the [survey export](../../experiments/crossing_flow/PCU.md) with the original refined logs present. Run `node digital-twin/scripts/test-turns.mjs` from the repository root. A wide junction view or reviewed cross-camera associations, timing validation and confirmation of permitted movements remain necessary for E3 acceptance.

**Owner** — vision and viewer engineers. Depends on P1 and independent complete-path evidence. Schedule after P5.

- A completed movement has one confirmed incoming gate followed by one confirmed outgoing gate for a continuous, unambiguous trajectory within the declared time limit. Validate permitted movements with a traffic engineer. U-turns require an explicit rule. Attribute a turn to its exit bin, retain both timestamps, and handle boundary carry-in and carry-out.
- Classify supported pairs as left, through, right or U-turn from the reviewed directed road graph. Keep entry-only, exit-only, ambiguous, fragmented and cross-camera-unresolved observations visible. Report completion share over eligible entries. Independent cameras showing an entry and an exit do not establish a pair. Use reviewed association evidence or a suitable wide view.
- Add a measured-flow view to the [dashboard](../../digital-twin/src/ui/CityTrafficSimulationView.js). Keep map arrows lightweight. Reuse the [replay](../../digital-twin/src/ui/TrafficReplayView.js) for evidence and the optional vehicle toggle. Link site → interval → arm → event → source frame. Test seeking, switching, hidden overlays, missing payloads and consistent units across map, table and export.
- Reconcile turn rows to attributable entry cohorts and exit counts including unresolved records, overlaps and window edges. Display unsupported cells as unavailable. Report completed turns and their denominator together.

**Exit** — a reviewer can reconstruct a selected cell from its paired events. Release arm counts independently when visibility prevents accurate turns.

## P7 · Benchmark infrastructure and prepare the live pilot

**Owner** — infrastructure engineer with the ICCC operator. Depends on P1 and explicit access to a pilot environment.

Process each stream once. Retain a run manifest, track evidence, separate event records, time-bucket aggregates and quality. The viewer queries aggregates and loads bounded evidence only on demand. Keep estimation and scenario jobs downstream of immutable observation records.

| Record | Required content |
| --- | --- |
| Run and coverage | Run ID, source hashes, camera/preset, segment, clock basis, UTC range, frame schedule, decoded, scheduled and processed counts, missing/ambiguous ranges, code and model versions |
| Crossing and turn | Stable event ID, run, track scope, gate and geometry version, arm, direction, time, class vote, review state, evidence reference and optional paired event ID |
| Survey row | Site, arm or ordered pair, interval and timezone, class, count, PCU and factor version, evidence state, quality reason, coverage, revision and contributing event references |
| Estimate | Target and interval, model version, input IDs and ages, point estimate, prediction bounds and nominal level, validation slice, abstention reason |
| Scenario | Scenario ID, assumptions, input dataset version, baseline, intervention, seed and results with units |

Use stable keys for retries. Stage complete outputs, reconcile them and publish a new immutable revision atomically. Late corrections supersede earlier reports with an audit trail. Provide read-only site, flow, turn, coverage and evidence queries with time range, unit, provenance and revision filters. Export UTF-8 CSV with a method manifest and a printable survey summary. Enforce role-based access, retention and audit trails for evidence. Monitor capture health, late events, repeated frames, framing changes, model drift, compute and export failures. Exercise outage recovery and rollback before shadow use.

Benchmark decode through durable event output, with the display disabled and enabled separately. Start with [offline benchmark tooling](../../experiments/video_benchmark/README.md). Record hardware, image size, sampling schedule, one cold run and at least three warm repetitions at 1/2/4/8 streams. Measure CPU, RAM, GPU, VRAM, queue age, throughput, p50/p95/p99 lag, drops, restarts, storage and camera-hours. Use a supplied rate card for cost. Revalidate event accuracy after changing resolution, frame rate, tracker or precision.

## Proposed release tests

These are project targets for review, not measured results or statutory thresholds. Declare minimum sample support, held-out windows, clock tolerances and excluded conditions before evaluation.

| Scope | Pass condition | Failure handling |
| --- | --- | --- |
| Source and scheduling | At least 99% usable scheduled frames per qualified view and bin, with gaps and ambiguous spans reviewed. Target at least 95% eligible planned bins across the pilot. | Suppress affected bins. The fleet availability target cannot override a failed bin. |
| Supported detection classes | Precision ≥0.90 and recall ≥0.85 on reviewed held-out labels | Restrict classes or conditions and rerun affected counts and PCU. |
| E2 and E3 | Absolute relative count error ≤10% in each adequately supported arm/direction or movement bin, scored separately | Report signed errors, event precision/recall, duplicates and misses. Zero truth uses absolute error. Low support stays inconclusive. |
| PCU | Absolute relative error ≤10% against independently classified reference PCU in supported nonzero bins | Withhold failed scope. Record absolute errors for zero truth and factor exclusions. |
| Missing-site estimation | Hourly directional WAPE below 20% and better than the applicable baseline on held-out sites | WAPE is sum of absolute errors divided by sum of reference counts. Report zero denominators separately. Do not pool away site failures. |
| Read-only shadow operation | 30 minutes at declared concurrency, at least 99% scheduled frames processed, p95 observation lag ≤2 seconds, bounded queue, no memory failure or restart | Reduce stream load and retest. This qualifies the tested configuration for counting only. |

For each decision, record date, responsible reviewer, frozen run IDs, eligible and excluded denominators, scoped result, failed examples, remedial action and the next review. Report coverage and error separately. Pilot progression requires operational sign-off on the supported subset.
