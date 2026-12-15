# Kanpur Digital Twin commissioner demo

Use [the local presentation](http://127.0.0.1:5173/?demo=1) on the laptop with the replay bundles. `START-DIGITAL-TWIN.bat` launches the same view. Keep the presentation on loopback. Reset demo returns to the camera map. The presentation uses the municipal boundary, water and rail geometry locally. Roads and ward boundaries can be enabled on the map.

## Five-minute walkthrough

| Time | Screen | Speaking cue |
| --- | --- | --- |
| 0:00–0:40 | Camera map | “This is our research view of Kanpur. The registry has 131 locations, with 129 mapped. The network gives us places to validate traffic observations.” Toggle Camera locations, then choose Recorded junctions only. |
| 0:40–1:40 | Allenganj | “Recorded footage and reconstructed vehicle tracks show how camera observations can be placed on a junction map.” Play the clip and toggle the 3D vehicles. The replay shows one recorded segment. |
| 1:40–2:40 | Counts & PCU | “A separate half-hour survey on 9 December shows provisional entry and exit proposals by approach and vehicle class. Passenger car units illustrate how we could compare the load from different vehicle types.” Select a 15-minute interval, then switch the map metric to PCU. |
| 2:40–3:20 | Turning movements | “The evidence view shows which trips are unresolved. The scenario shows how a turn matrix could behave under stated assumptions.” Open Scenario and move the slider. |
| 3:20–4:00 | IIT Gate | “Here is the recorded BOX2 replay at a different junction. Its geometry and detector outputs are still being evaluated.” |
| 4:00–4:45 | City simulation and 3D simulation | “This simulated day illustrates the scale we could study. Adjusting the time changes modeled demand. At junction level, we can animate vehicles along illustrative paths.” |
| 4:45–5:00 | Reset demo | “The proposed next step is a five-junction pilot, beginning with independent directional counts and a read-only live integration.” |

## Likely questions

- **Is this live?** The two junctions use stored recordings. The citywide demand is simulated. The live-feed box is the next integration step after the recorded walkthrough is stable.
- **Can we report these counts officially?** The survey shows detector proposals. The Allenganj full-bin manual tally and second review are still open. Chunni Ganj inbound needs a clearer angle or a timed on-site count.
- **Does the turn table show where individual drivers went?** The evidence view shows unresolved movements. The scenario illustrates a possible allocation of departures under the stated assumptions.
- **Do these colors show congestion?** They represent simulated demand relative to an assumed capacity. Field validation would be needed before using comparable indicators operationally.
- **What would the city need to provide for the pilot?** Read-only access to selected feeds, camera locations and orientations, and a municipal reviewer for independent counts and corridor selection.

## Rehearsal and backup

On the demonstration laptop, check camera locations, both recorded playbacks, vehicle overlays, the count interval and PCU toggle, evidence and scenario tabs, simulated time controls, 3D movement and reset. Rehearse once with off-machine requests blocked and once on the presentation display. Keep the local rehearsal backup handy. The local capture directory holds the footage, review clips and screenshots.

Activate live integration after the recorded rehearsal. Start with one authorized read-only feed and verify its timestamp and freshness before expanding. Keep the recorded demo available throughout.
