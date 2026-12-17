# Kanpur Digital Twin commissioner demo

Sign in to [VMS](https://vms.airawat.org/) and open [Kanpur Digital Twin](https://vms.airawat.org/digital-twin/) in the same browser. On the demonstration laptop, run `START-KANPUR-OFFLINE.bat` in advance as a backup. It serves the private build on [loopback](http://127.0.0.1:4198/?demo=1). Leave its terminal open and close it after presenting.

## Three-minute walkthrough

Press **Full screen**, then **Start tour**. The tour prepares both recordings in the background. Use **Next**, **Back** or the left and right arrows outside form controls. **Finish** returns to the city map. Use **End tour** to explore IIT Gate, turning evidence or individual sites. Use **Reset** before restarting.

| Time | Screen | Speaking cue |
| --- | --- | --- |
| 0:00-0:30 | Camera network | Of 131 registered locations, 129 are mapped. The two orange pins have recordings in this demo. Switch between 2D and 3D. |
| 0:30-1:00 | Evening traffic | These road colors illustrate assumed demand. Compare Midday and Evening. Zoom in for individual vehicles. |
| 1:00-2:00 | Allenganj | Follow the three recordings alongside the reconstructed tracks. The alignment is approximate. Pause or scrub to inspect a moment. |
| 2:00-2:15 | Counts | The separate 9 December survey shows provisional entries and exits by approach. Choose a 15-minute interval. |
| 2:15-2:30 | PCU | Passenger car units weight different vehicle types. The selected interval stays the same. Mention excluded classes. |
| 2:30-3:00 | Road closure | Close the direct road. At 18:00, 350 passages per hour on the alternate leaves 94 unserved. Raise capacity to 500. Ask which five junctions to validate in the field. |

The two nearby sites illustrate a hypothetical equal split of diverted traffic. Their proximity does not establish route connectivity. The alternate road selector reverses which path is unavailable.

## Likely questions

- **Can we implement the diversion?** The two paths fit KMC polygons on one block west of Allenganj. Legal access, road widths, turn restrictions and capacities require field review. The model assigns half of junction demand to this block and splits that demand 60/40 before closure. Unserved means demand above the assumed capacity. It is not a queue length or travel time. Vehicle density is illustrative.

- **Is this live?** The two junctions use stored recordings. The citywide demand is simulated. The live-feed box is the next integration step after the recorded walkthrough is stable.
- **Can we report these counts officially?** The survey shows detector proposals. The Allenganj full-bin manual tally and second review are still open. Chunni Ganj inbound needs a clearer angle or a timed on-site count.
- **Does the turn table show where individual drivers went?** The evidence view shows unresolved movements. The scenario illustrates a possible allocation of departures under the stated assumptions.
- **Do these colors show congestion?** They represent simulated demand relative to an assumed capacity. Field validation would be needed before using comparable indicators operationally.
- **What would the city need to provide for the pilot?** Read-only access to selected feeds, camera locations and orientations, and a municipal reviewer for independent counts and corridor selection.

## Rehearsal and backup

The hosted Chrome rehearsal of release `46ed28c` passed all six stops, Back and Finish. If Full screen shows **Use F11**, press **F11** in Chrome. All three Allenganj recordings advanced together. IIT Gate playback and the turning evidence and scenario views also worked outside the tour. Signed-out HTTPS checks returned 401 for the page, packed roads, site data and all four recording URLs.

For a repeat check, the provisional entering/exiting display showed 752/897 for the first quarter hour and 719/881 for the second. Switching the first interval to PCU retained the interval and showed 545.5/683.8 with partial coverage. These are software checks only. Independent field validation remains open.

Use **Layers** to collapse or reopen the sidebar. Demo flows lets you independently toggle Moving vehicles, Road congestion and Junction estimates. The timeline controls simulated demand. One day takes 30, 60 or 120 seconds. Scrubbing or choosing a preset pauses it. Vehicles continue driving at the selected demand. The vehicle speed multiplier only affects animation at different zoom levels. The load legend totals all mapped junctions even when inspecting one location.

**Demo flows** uses accelerated playback at city scale and returns to 1× near street level. The overview samples traffic for legibility. Road colors and density use the nearest modeled junction. Up close, vehicle colors indicate vehicle class. Vehicles loop within separate road segments. The display does not reconstruct trips, simulate signals or measure congestion. Of the 129 mapped sites, 128 have a simulated path within 200 metres. Atal Ghat has none.

Rebuild the 10,552 directed paths with `python experiments/digital_twin/build_kanpur_city_routes.py` from the repository root with Shapely 2 installed. The generator uses KMC polygons of at least 850 square metres and checks that each simplified path stays inside its polygon. Run `node digital-twin/scripts/test-city-vehicles.mjs` for geometry, coverage, demand and level-of-detail checks.

On the demonstration laptop, check camera locations, both recorded playbacks, vehicle overlays, the count interval and PCU toggle, evidence and scenario tabs, simulated time controls, 3D movement and reset. Rehearse once with off-machine requests blocked and once on the presentation display. Keep the local rehearsal backup handy. The local capture directory holds the footage, review clips and screenshots.

Activate live integration after the recorded rehearsal. Start with one authorized read-only feed and verify its timestamp and freshness before expanding. Keep the recorded demo available throughout.

For an automated check on the demo laptop, open a fresh Vite presentation tab and run `await import('/scripts/test-presentation-browser.mjs')` in its browser console. This exercises the same engine across both views, replay, survey, simulated demand, vehicle playback and reset. Allow the buildings to finish loading before presenting each site. In headless Edge rehearsals, some local tile requests needed a retry during startup or rapid changes of view. The three sampled files returned HTTP 200 on direct checks.
