# Kanpur Junction Intelligence

**Product roadmap · 15 December 2026 · Proposed pilot**

Source baseline [ce6d4b0](https://github.com/PriyameetSingh/traffic-intel-pilot/commit/ce6d4b0f8e2e4fd8b95eca9e538ab5a8a3092f11) · [Engineering plan and acceptance tests](BUILD-PLAN.md) · [Run the demo](../../README.md)

## First municipal deliverable

Give a traffic engineer a repeatable 15-minute survey of one junction. For each approach, show how many vehicles entered and exited, the vehicle classes, equivalent passenger car units (PCU) where supported, and exactly how much of the interval was observable. An engineer must be able to trace a disputed value back to the counting line, source time, review decision and evidence.

Start with **Allenganj in daylight**, then repeat on a second geometry at IIT Gate. Expand to five monitored junctions and one connected corridor only when evidence supports the respective measurements. The first deployment is read-only and runs alongside the existing video management system (VMS).

### Decisions the product supports

| User | Question | Deliverable and action |
| --- | --- | --- |
| Municipal engineer | Which approach carries the most demand at the peak? | Classified hourly and 15-minute flows, PCU method, coverage and downloadable survey. Prioritize an intersection study. |
| Traffic police | Which movements dominate, and when? | Directional arrows and a turn matrix with unresolved movements. Review staffing, turning provisions or a signal study. |
| Integrated Command and Control Centre (ICCC) | Which numbers can I rely on right now? | Per-view freshness, gaps, framing changes and replay evidence. Dispatch a camera check or suppress stale results. |
| Planning team | Where would a new count or camera help most? | Corridor estimates with uncertainty and a ranked list of surveys, repairs or candidate installations. |

## Starting position

- The [registry](../../digital-twin/public/data/simulation/kanpur_camera_sites.csv) lists 131 locations. The dashboard maps 129. Baradevi and Gaushala Pratham need verified coordinates. The [3D demo](../../digital-twin/src/ui/SyntheticTraffic3D.js) has illustrative paths for 128. Atal Ghat lacks suitable mapped paths. Site registration, visibility and usable counts are different inventories.
- The demo derives class proportions from 2,890 tracks in four UVH runs. Demand, 2,400 passages/hour capacity, daily peaks, paths, speeds and ideal capture are scenario assumptions. Retain them for demonstrations only. [Scenario builder](../../experiments/digital_twin/build_kanpur_synthetic_demo.py)
- The [Allenganj replay](../../experiments/digital_twin/REBUILD_REPLAY_BUNDLES_20261210.md) shows three fixed views with approximately 296 seconds of overlap. The camera clocks use capture-host anchors. A changing PTZ view is excluded. The [independent source-video spot review](../../experiments/crossing_flow/ALLENGANJ-VIDEO-REVIEW.md) covered 30 seconds per fixed view and found unresolved inbound visibility at Chunni Ganj.
- The [IIT Gate BOX2 smoke test](../../experiments/crossing_flow/SMOKE-RESULTS.md) produced 101 candidate crossings including pedestrians, one paired turn and a 191-second timestamp gap. The December IIT BOX1 capture failed integrity review. Reacquire that view before quantitative use.
- The local spot review covered 29 selected moving objects, with 25 correct UVH classifications. It sampled single frames and cannot establish event recall, turn accuracy or PCU accuracy. The [independent evaluation tools](../../experiments/junction_eval/README.md) require reviewed events. No citywide accuracy or live capacity has been established.

## Milestones in priority order

Each milestone closes with a documented, tested, committed and pushed result, including the supported scope, review evidence and open exceptions. Qualified directional surveys can advance while unsupported metrics remain unavailable.

| Priority | Milestone | Evidence required to advance |
| --- | --- | --- | --- |
| 1 | Independently validate Allenganj directional counts from original daylight video | Freeze the lines, intervals and reference tally before scoring. Confirm direction and visibility, record gaps and assess both directions and supported vehicle classes for two 15-minute bins. Record the scope of any partial review. |
| 2 | Finalize PCU analytics and municipal survey reports | Reconcile qualified 15-minute rows, map totals and exports with the evidence. Approve versioned factors and score against independently classified reference PCU. |
| 3 | Replicate at IIT Gate | Qualify the source views and geometry, reacquire ineligible coverage where needed and repeat the independent count and survey workflow. |
| 4 | Expand to five connected junctions | Verify the directed links and sightlines in the field. Collect synchronized surveys and document the supported peak, off-peak and night conditions for each view. |
| 5 | Build aggregate flow estimation and interpolation | Compare outage, missing-arm and whole-site estimates against historical baselines on held-out data. Publish calibrated uncertainty and abstain where evidence is insufficient. |
| 6 | Revisit individual turning movements | Verify complete trajectories with a wide view or independent association evidence. Score turns and unresolved share separately from directional totals. |
| 7 | Benchmark infrastructure and prepare the live pilot | Verify sustained throughput and recovery at the declared load. Prepare authorized read-only shadow operation, report handoff and a rollout cost model. |

### First release experience

1. Pick a date, time range, junction and vehicle class. Start with **measured only**. The map shows the age and coverage of each approach. Missing data has an explicit reason.
2. Switch between vehicles and PCU. Arrow width encodes the selected unit with a visible scale. Arrows point along the named road in each direction. A click opens the count, class breakdown, evidence and exceptions.
3. After the turning movement milestone, open a matrix with incoming arms as rows and outgoing arms as columns. Show unmatched entries, unobserved movements and verified U-turns separately. Allow the user to inspect the contributing clips.
4. Compare peak hours, weekdays and weekends, historical growth or matched before/after periods. Restrict comparisons to comparable coverage, direction, geometry and factor versions. Disclose roadworks, weather and event-day differences.
5. Export a survey with interval counts, totals, quality, methods and exclusions. Estimates require explicit inclusion and separate columns. The optional 3D overlay loads for the selected site and can be switched off independently of reporting.

### Evidence visible in every view

| State | Map and reports | Use |
| --- | --- | --- |
| Measured | Solid arrows with source, interval and quality | Qualified, reviewed measurement process within its validated scope |
| Estimated | Dashed arrows, prediction range, input ages and model version | Planning and gaps where the estimator has passed a relevant holdout |
| Simulated | Scenario banner, assumptions and scenario ID | Demonstrations and what-if comparisons |
| Unknown | Grey gap and reason, blank numeric value | Missing or insufficient evidence. Never substitute zero. |

Candidate events stay in a review workspace until accepted. A measured zero requires an observed, eligible interval with counting enabled. Each report includes a breakdown of measured, estimated and unknown coverage. Keep simulated series in their own scenario.

## Scale and future releases

**Operational monitoring.** Once counts are reliable, qualify queue length, occupied road area, waiting time and spillback with their own ground truth. A high PCU value alone cannot identify a queue. Add pedestrian flows only after separate person coverage and classification tests. Calibrated distance and timing are prerequisites for speed and corridor travel time.

**Network estimation and investment planning.** Test outages, blind arms and entire hidden junctions independently. Evaluate temporary surveys and repair of existing cameras alongside new sites. Rank each intervention by expected reduction in held-out error or uncertainty across priority corridors per unit cost. Recheck rankings in the field before investment.

**Forecasting.** Benchmark 15-, 30- and 60-minute predictions against persistence and same-weekday baselines on future dates. Include unusual days and publish accuracy by horizon. Withhold predictions outside the supported conditions.

**Scenario planning.** Build a directed corridor network and calibrate a simulator such as SUMO against observed flows, turning ratios, queues, travel times and signal plans. Reproduce a held-out baseline before testing a road closure, diversion, extra turn lane or green-time change. Report impacts on neighboring roads and pedestrians, variability across replications and assumptions. Signal recommendations require engineering review. Direct controller actuation is outside the pilot.

## Decisions and ownership before operational use

- **Municipal sponsor** selects the operational decision, survey dates, required report format, agency acceptance thresholds and cost inputs. Record the manual survey effort and report turnaround to compare against the pilot.
- **Traffic engineer** confirms arms, permitted movements, applicable survey guidance and a cited PCU factor schedule by facility type. Agree on treatment of e-rickshaws, cycle-rickshaws, light commercial vehicles and uncertain classes. Use approved factors only for official outputs.
- **Data owner** confirms access, approved capture windows, retention, roles, audit logging and export policy. Restrict video to authorized reviewers. Default exports contain aggregate traffic measures. No persistent individual identifiers are needed for directional counts.
- **Operations lead** assigns owners for bad clocks, camera moves, outages and stale estimates. A failed view reverts to unknown, with affected reports versioned and recomputed after review. Retain the previous approved configuration for rollback.
- **Pilot lead** records decisions, dates, evidence paths, release scope and unresolved exceptions after each stage. The first release can deliver directional traffic surveys even where complete turns remain unavailable.

## Reference points

The proposed dashboard uses 15-minute reporting. For a survey under IRC SP 19-2020 §6.6, plan for at least a full working day's 24 hours in successive 15-minute intervals. A short engineering evaluation cannot fulfill that survey duration. Confirm the applicable edition and project terms with the city. [Indian Roads Congress survey guidance](https://irc.nic.in/admnis/admin/showimg.aspx?ID=167#page=18)

At signalized junctions, capacity analysis also requires saturation flow, effective green time and cycle time. Review the appropriate Indo-HCM facility chapter before selecting factors. [CSIR–CRRI Indo-HCM overview](https://crridom.gov.in/sites/default/files/files/Indo-HCM%20Snippets.pdf#page=11)

For monitoring coverage, representative continuous and short-duration count sites provide a useful study design. Local validation determines whether the resulting estimates work in Kanpur. [FHWA Traffic Monitoring Guide](https://www.fhwa.dot.gov/policyinformation/tmguide/tmg_2022/traffic-monitoring-program.cfm)
