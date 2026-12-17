import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import {
  FLOW_BANDS, dailyDemandFactor, estimateJunction, citySnapshot,
  cityDailySeries, allocateClassVolumes, formatSimulatedTime, wrapMinute,
} from '../src/controllers/CityTrafficSimulation.js';

let assertions = 0;
const equal = (actual, expected, message) => { assert.equal(actual, expected, message); assertions++; };
const ok = (value, message) => { assert.ok(value, message); assertions++; };
const data = JSON.parse(readFileSync(new URL('../public/data/simulation/kanpur-ideal-demo.json', import.meta.url), 'utf8'));

equal(data.schema_version, 'kanpur-synthetic-traffic-v1');
equal(data.status, 'synthetic_demo_not_observed', 'demo cannot masquerade as observed traffic');
equal(data.sites.length, 131, 'all supplied camera junctions are retained');
const mapped = data.sites.filter((site) => Number.isFinite(site.lat) && Number.isFinite(site.lon));
const unmapped = data.sites.filter((site) => !Number.isFinite(site.lat) || !Number.isFinite(site.lon));
equal(mapped.length, 129);
deepNames(unmapped.map((site) => site.name), ['BARADEVI', 'GAUSHALA PRATHAM'], 'missing-coordinate locations stay explicit');
equal(unmapped.every((site) => site.lat === null && site.lon === null), true);
equal(new Set(data.sites.map((site) => site.id)).size, 131, 'site IDs are unique');
equal(new Set(data.sites.map((site) => site.index)).size, 131);
equal(data.sources.length, 4, 'exactly the full-duration UVH sources are referenced');
ok(data.sources.every((run) => run.camera && run.sha256?.length === 64 && !run.run_id.includes('preview') && !run.run_id.includes('coco')), 'failed preview and COCO runs cannot enter the demo baseline');
ok(data.sources.some((run) => run.run_id === 'box2-uvh26'));
equal(data.class_mix.reduce((total, entry) => total + entry.share, 0), 1, 'UVH normalized mixture');
ok(data.class_mix.every((entry) => Number.isFinite(entry.share) && entry.share > 0));

const snapshot = citySnapshot(data, 9 * 60 + 24);
equal(snapshot.mapped, 129);
equal(snapshot.unmapped, 2);
equal(snapshot.junctions.length, 129);
equal(snapshot.bands.flowing + snapshot.bands.busy + snapshot.bands.high, 129, 'every mapped site has a status');
ok(snapshot.flow_per_hour > 0);
for (const site of snapshot.junctions) {
  equal(site.flow_per_hour, site.class_volumes.reduce((total, entry) => total + entry.volume, 0), `${site.name}: vehicle classes reconcile to the site estimate`);
  equal(site.assumed_capacity_per_hour, 2400, 'capacity remains a stated assumption');
  equal(site.color, FLOW_BANDS[site.band].color);
  if (['allenganj', 'iitk-gate'].includes(site.observed_replay)) ok(true, 'observed replay location stays separately linked');
  else equal(site.observed_replay, null);
}
assert.deepEqual(citySnapshot(data, 9 * 60 + 24), citySnapshot(data, 9 * 60 + 24), 'repeated reads remain deterministic');
assertions++;
const night = citySnapshot(data, 3 * 60);
const morning = citySnapshot(data, 9 * 60);
const evening = citySnapshot(data, 17.5 * 60);
ok(morning.flow_per_hour > night.flow_per_hour, 'morning demand exceeds the overnight minimum');
ok(evening.flow_per_hour > morning.flow_per_hour, 'modeled evening peak exceeds the morning peak');
const series = cityDailySeries(data);
equal(series.length, 25, 'hourly profile plus the closing midnight');
equal(series[0].flow_per_hour, series[24].flow_per_hour, 'daily clock wraps at midnight');
equal(series[24].minute, 0);
equal(wrapMinute(1441), 1);
equal(wrapMinute(-1), 1439);
equal(formatSimulatedTime(1440), '00:00');
equal(formatSimulatedTime(9 * 60 + 24), '09:24');
assert.throws(() => estimateJunction(data.sites.at(-1), data.class_mix, 0), /coordinates/, 'unmapped sites never receive invented positions');
assert.throws(() => wrapMinute(NaN), /finite/, 'bad simulation time is rejected');
const allocations = allocateClassVolumes(7, [{ id: 'car', label: 'Cars', share: 0.5 }, { id: 'bus', label: 'Buses', share: 0.5 }]);
equal(allocations.reduce((total, entry) => total + entry.volume, 0), 7, 'class rounding keeps the exact estimated total');
ok(dailyDemandFactor(540, 45) > dailyDemandFactor(180, 45));

// Reading a scenario never mutates the original normalized proportions or sites.
const before = JSON.stringify({ class_mix: data.class_mix, sites: data.sites });
citySnapshot(data, 700);
equal(JSON.stringify({ class_mix: data.class_mix, sites: data.sites }), before, 'scenario computation is side-effect free');

console.log(`city simulation tests passed (${assertions} assertions)`);

function deepNames(actual, expected, message) {
  assert.deepEqual(actual, expected, message);
  assertions++;
}
