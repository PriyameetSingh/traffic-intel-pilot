# Kanpur Digital Twin commissioner demo

Use [the local presentation](http://127.0.0.1:5173/?demo=1) on the laptop with the replay bundles. `START-DIGITAL-TWIN.bat` launches the same view. Keep the presentation on loopback. One map stays open throughout. Use **2D** for a north-up overhead view or **3D** to tilt and rotate. **Reset** returns to the citywide camera layer in 3D.

## Five-minute walkthrough

Press **Full screen**, then **Start tour**. Advance with **Next** at your own pace. Use **Back** to revisit a step and **Finish** to restore the camera map. Playback stays under presenter control. The evening step automatically enables road colors at 18:00. Use the browser fullscreen shortcut if the embedded browser hides the fullscreen button.

Select a camera pin or a junction estimate to inspect a site. The inspector separates the available recordings and provisional survey from the simulated hourly profile and vehicle mix. **Explore on map** keeps the selected site and opens the demand timeline. At Allenganj, **Survey & PCU** opens the 9 December survey.

| Time | Screen | Speaking cue |
| --- | --- | --- |
| 0:00–0:40 | Cameras | “This is our research view of Kanpur. The registry has 131 locations, with 129 mapped. The network gives us places to validate traffic observations.” Switch between 2D and 3D. Choose Recorded junctions only and click the Allenganj pin. |
| 0:40–1:40 | Allenganj | “Recorded footage and reconstructed vehicle tracks show how camera observations can be placed on a junction map.” Play the clip and toggle the 3D vehicles. The replay shows one recorded segment. |
| 1:40–2:40 | Counts and PCU | “A separate half-hour survey on 9 December shows provisional entry and exit proposals by approach and vehicle class. Passenger car units illustrate how we could compare the load from different vehicle types.” Select a 15-minute interval, then click PCU. The survey layers always focus on Allenganj. |
| 2:40–3:20 | Turning movements | “The evidence view shows which trips are unresolved. The scenario shows how a turn matrix could behave under stated assumptions.” Open Scenario and move the slider. |
| 3:20–4:00 | IIT Gate | “Here is the recorded BOX2 replay at a different junction. Its geometry and detector outputs are still being evaluated.” |
| 4:00–4:25 | Demo flows | “These colors illustrate demand relative to an assumed capacity. They change as the simulated day progresses.” Enable Road congestion, choose Morning, select 30 sec / day and press Play day. Choose Evening to pause at 18:00. |
| 4:25–4:45 | What if · Road closure | Close the road. At 18:00, the assumed alternate capacity of 350 passages per hour leaves 94 unserved. Increase capacity to 500 to absorb the balance. “This illustrates how we could compare options before commissioning a field study.” |
| 4:45–5:00 | Reset | “The proposed next step is a five-junction pilot, beginning with independent directional counts and a read-only live integration.” |

## Likely questions

- **Can we implement the diversion?** The two paths fit KMC polygons on one block west of Allenganj. Legal access, road widths, turn restrictions and capacities require field review. The model assigns half of junction demand to this block and splits that demand 60/40 before closure. Unserved means demand above the assumed capacity. It is not a queue length or travel time. Vehicle density is illustrative.

- **Is this live?** The two junctions use stored recordings. The citywide demand is simulated. The live-feed box is the next integration step after the recorded walkthrough is stable.
- **Can we report these counts officially?** The survey shows detector proposals. The Allenganj full-bin manual tally and second review are still open. Chunni Ganj inbound needs a clearer angle or a timed on-site count.
- **Does the turn table show where individual drivers went?** The evidence view shows unresolved movements. The scenario illustrates a possible allocation of departures under the stated assumptions.
- **Do these colors show congestion?** They represent simulated demand relative to an assumed capacity. Field validation would be needed before using comparable indicators operationally.
- **What would the city need to provide for the pilot?** Read-only access to selected feeds, camera locations and orientations, and a municipal reviewer for independent counts and corridor selection.

## Rehearsal and backup

Use **Layers** to collapse or reopen the sidebar. Demo flows lets you independently toggle Moving vehicles, Road congestion and Junction estimates. The timeline controls simulated demand. One day takes 30, 60 or 120 seconds. Scrubbing or choosing a preset pauses it. Vehicles continue driving at the selected demand. The vehicle speed multiplier only affects animation at different zoom levels. The load legend totals all mapped junctions even when inspecting one location.

**Demo flows** uses accelerated playback at city scale and returns to 1× near street level. The overview samples traffic for legibility. Road colors and density use the nearest modeled junction. Up close, vehicle colors indicate vehicle class. Vehicles loop within separate road segments. The display does not reconstruct trips, simulate signals or measure congestion. Of the 129 mapped sites, 128 have a simulated path within 200 metres. Atal Ghat has none.

Rebuild the 10,552 directed paths with `python experiments/digital_twin/build_kanpur_city_routes.py` from the repository root with Shapely 2 installed. The generator uses KMC polygons of at least 850 square metres and checks that each simplified path stays inside its polygon. Run `node digital-twin/scripts/test-city-vehicles.mjs` for geometry, coverage, demand and level-of-detail checks.

On the demonstration laptop, check camera locations, both recorded playbacks, vehicle overlays, the count interval and PCU toggle, evidence and scenario tabs, simulated time controls, 3D movement and reset. Rehearse once with off-machine requests blocked and once on the presentation display. Keep the local rehearsal backup handy. The local capture directory holds the footage, review clips and screenshots.

Activate live integration after the recorded rehearsal. Start with one authorized read-only feed and verify its timestamp and freshness before expanding. Keep the recorded demo available throughout.

For an automated check on the demo laptop, open a fresh Vite presentation tab and run `await import('/scripts/test-presentation-browser.mjs')` in its browser console. This exercises the same engine across both views, replay, survey, simulated demand, vehicle playback and reset. Allow the buildings to finish loading before presenting each site. In headless Edge rehearsals, some local tile requests needed a retry during startup or rapid changes of view. The three sampled files returned HTTP 200 on direct checks.
