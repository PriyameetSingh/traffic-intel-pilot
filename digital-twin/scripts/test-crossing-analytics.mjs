import assert from 'node:assert/strict';
import {
  CrossingAnalytics, visitsToCsv, midpointEventsToCsv,
  OCCUPANCY_GAP_EXPIRY_MS, MIDPOINT_MAX_SAMPLE_GAP_MS, MIDPOINT_HYSTERESIS_M,
} from '../src/controllers/CrossingAnalytics.js';
import { makeUnprojector } from '../src/workers/geo-utils.js';

let assertions = 0;
const equal = (actual, expected, message) => { assert.equal(actual, expected, message); assertions++; };
const deepEqual = (actual, expected, message) => { assert.deepEqual(actual, expected, message); assertions++; };
const ok = (value, message) => { assert.ok(value, message); assertions++; };

const ORIGIN = { lon: 80.3, lat: 26.5 };
const cityConfig = { origin: ORIGIN };
const unproject = makeUnprojector(ORIGIN);
const lonLat = (east, north) => {
  const point = unproject(-east, north);
  return [point.lon, point.lat];
};
const rectangle = [lonLat(-10, -10), lonLat(10, -10), lonLat(10, 10), lonLat(-10, 10)];
function makeGeometry({ midpoint = true, labels, zone = rectangle } = {}) {
  return {
    schema_version: 'iitk-crossing-geometry-v1', replay_id: 'iitk-gate', camera: 'test-camera',
    review_status: 'operator_drawn_unsurveyed', updated_at: '2026-01-01T00:00:00.000Z',
    zone: { label: 'Test zone', coordinates: zone },
    midpoint: midpoint ? { start: lonLat(-5, 0), end: lonLat(5, 0) } : null,
    direction_labels: labels ?? { positive: '', negative: '' },
    provenance: { source: '3d_operator_drawing' },
  };
}
const sample = (timeMs, eastM, northM, classIndex = 0) => [timeMs, eastM, northM, 1000 + timeMs, 2000 + timeMs, 0.9, classIndex];
function makeRun(tracks, { durationMs = 1000, classes = ['car'], zoneMidpoint = true, labels } = {}) {
  return {
    run_id: 'test-run', camera: 'test-camera', pole: { lat: ORIGIN.lat, lng: ORIGIN.lon },
    source_start_iso: '2026-01-01T00:00:00.000Z', duration_ms: durationMs,
    classes, tracks: tracks.map((samples, index) => ({ tid: `track-${index + 1}`, samples })),
  };
}
const loadedAnalytics = [];
const load = (run, geometry = makeGeometry()) => {
  const analytics = new CrossingAnalytics(cityConfig).load(run, geometry);
  loadedAnalytics.push(analytics);
  return analytics;
};

// Entry/exit observations, boundary-independent midpoint interpolation and visit evidence.
{
  const run = makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2),
    sample(300, 0, -1), sample(400, 0, 1), sample(500, 20, 1), sample(600, 20, 1),
  ]], { durationMs: 600 });
  const analytics = load(run);
  equal(analytics.metricsAt(199).occupancy, 0, 'two inside observations are only pending');
  equal(analytics.metricsAt(200).occupancy, 1, 'third consecutive inside observation enters');
  equal(analytics.metricsAt(599).occupancy, 1, 'first outside observation does not exit');
  equal(analytics.metricsAt(600).occupancy, 0, 'second outside observation exits at an exclusive interval end');
  equal(analytics.metricsAt(349).midpointPassages, 0);
  equal(analytics.metricsAt(350).midpointPassages, 1, 'interpolated crossing timestamp is exact');
  equal(analytics.metricsAt(350).directions.positive, 1);
  equal(analytics.metricsAt(350).directionLabels.positive, 'Northbound', 'normal vector supplies compass fallback');
  equal(analytics.metricsAt(350).directionLabels.negative, 'Southbound');
  const event = analytics.midpointEvents()[0];
  equal(event.timeMs, 350);
  equal(event.interpolated, true, 'midpoint evidence explicitly identifies interpolation');
  equal(event.beforeSample.timeMs, 300); equal(event.afterSample.timeMs, 400);
  equal(event.beforeSample.pixelX, 1300); equal(event.afterSample.pixelY, 2400);
  const visit = analytics.visits()[0];
  equal(visit.entryTimeMs, 200); equal(visit.endTimeMs, 600); equal(visit.status, 'completed');
  equal(visit.entrySample.pixelX, 1200); equal(visit.exitSample.timeMs, 600);
  equal(visit.samples.length, 7, 'entry candidates through both exit observations are retained');
}

// Polygon boundary is deterministically inside.
{
  const analytics = load(makeRun([[
    sample(0, 10, 5), sample(100, 10, 5), sample(200, 10, 5),
    sample(500, 10.1, 5), sample(600, 10.1, 5),
  ]], { durationMs: 600, zoneMidpoint: false }), makeGeometry({ midpoint: false }));
  equal(analytics.metricsAt(200).occupancy, 1, 'boundary observations count as inside');
  equal(analytics.metricsAt(600).occupancy, 0);
}

// A gap over two seconds abandons the old visit; its later observation can start a new one.
{
  const analytics = load(makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2), sample(300, 0, -2),
    sample(2301, 0, 2), sample(2501, 0, 2), sample(2701, 0, 2),
    sample(2801, 20, 2), sample(2901, 20, 2),
  ]], { durationMs: 2901 }));
  const visits = analytics.visits();
  equal(visits.length, 2, 'post-gap samples cannot extend the old visit');
  equal(visits[0].status, 'abandoned');
  equal(visits[0].endTimeMs, 300 + OCCUPANCY_GAP_EXPIRY_MS);
  equal(visits[0].lastSample.timeMs, 300, 'abandonment preserves actual last evidence');
  equal(visits[1].status, 'completed'); equal(visits[1].entryTimeMs, 2701);
  equal(analytics.midpointEvents().length, 0, 'abandoned gaps cannot be midpoint brackets');
  equal(analytics.metricsAt(2299).occupancy, 1);
  equal(analytics.metricsAt(2300).occupancy, 0, 'abandoned occupancy expires without interpolation');
  equal(analytics.metricsAt(2701).occupancy, 1);
  ok(visits[0].visitId !== visits[1].visitId);
}

// More than 750 ms is an active but invalid midpoint bracket, not an interpolated crossing.
{
  const analytics = load(makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2),
    sample(1000, 0, 2), sample(1100, 0, 2), sample(1200, 20, 2), sample(1300, 20, 2),
  ]], { durationMs: 1300 }));
  equal(analytics.visits()[0].status, 'completed', 'the sub-two-second gap does not itself abandon the visit');
  equal(analytics.midpointEvents().length, 0, 'over-750-ms side changes have no midpoint event');
}

// An off-zone observation breaks a midpoint bracket even when occupancy has not exited yet.
{
  const analytics = load(makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2),
    sample(300, 20, 1), sample(400, 0, 1), sample(500, 0, 1),
    sample(600, 20, 1), sample(700, 20, 1),
  ]], { durationMs: 700 }));
  equal(analytics.midpointEvents().length, 0, 'off-zone shortcuts cannot create midpoint evidence');
  equal(analytics.visits()[0].status, 'completed', 'one off-zone observation does not prematurely exit');
}

// Regression: stale negative hysteresis state must not turn +0.0562 -> +0.2206 into a crossing.
{
  const analytics = load(makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2), sample(300, 0, -1),
    sample(520, 0, 0.0562), sample(620, 0, 0.2206),
    sample(720, 20, 0.2206), sample(820, 20, 0.2206),
  ]], { durationMs: 820 }));
  equal(analytics.midpointEvents().length, 0, 'same-side and hysteresis-band endpoints cannot emit midpoint evidence');
  equal(analytics.visits()[0].status, 'completed');
}

// Both directions plus dead-band oscillation and per-visit/per-direction deduplication.
{
  const analytics = load(makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2), sample(300, 0, -1),
    sample(400, 0, 1), sample(500, 0, 0.05), sample(600, 0, -0.05), sample(700, 0, 1),
    sample(800, 0, -1), sample(900, 0, 1), sample(1000, 0, -1),
    sample(1100, 20, -1), sample(1200, 20, -1),
  ]], { durationMs: 1200 }));
  const events = analytics.midpointEvents();
  equal(events.length, 2, 'repeated oscillation cannot double-count a visit direction');
  deepEqual(events.map((event) => event.direction), ['positive', 'negative']);
  equal(events[0].timeMs, 350); equal(events[1].timeMs, 750);
  const forward = analytics.metricsAt(800);
  equal(forward.midpointPassages, 2);
  equal(analytics.metricsAt(300).midpointPassages, 0, 'reverse seek reconstructs earlier state');
  deepEqual(analytics.metricsAt(800), forward, 'returning forward does not mutate or double-count state');
  const visit = analytics.visits()[0];
  equal(visit.positivePassages, 1); equal(visit.negativePassages, 1);
}

// Real UVH/COCO vocabulary, simultaneous tracks, run-scoped identities and filters.
{
  const classes = ['Two Wheeler', 'three_wheeler', 'person', 'Sedan', 'mini-bus', 'bicycle', 'not-a-class'];
  const tracks = classes.map((_, index) => [
    sample(0, index - 3, -2, index), sample(100, index - 3, -2, index), sample(200, index - 3, -2, index),
  ]);
  const run = makeRun(tracks, { classes, durationMs: 200, zoneMidpoint: false });
  const analytics = load(run, makeGeometry({ midpoint: false }));
  equal(analytics.metricsAt(200, 'all').occupancy, 7, 'simultaneous track occupancy is summed');
  equal(analytics.metricsAt(200, 'person').occupancy, 1, 'COCO person uses the canonical person filter');
  equal(analytics.metricsAt(200, 'vehicles').occupancy, 5, 'UVH two/three-wheelers and sedan plus bus/bicycle are vehicles');
  equal(analytics.visits('person')[0].className, 'person');
  deepEqual(new Set(analytics.visits().map((visit) => visit.tid)), new Set(run.tracks.map((track) => track.tid)), 'track identities are not merged');
  ok(analytics.visits().every((visit) => visit.visitId.startsWith('test-run:')), 'visit IDs retain run scope');
  equal(analytics.visits('vehicles').some((visit) => visit.className === 'not-a-class'), false, 'unknown classes are only in all');
}

// One-second chart samples, exact final partial sample, early-window rate and sliding 60 s rate.
{
  const crossingTrack = (offset) => [
    sample(offset + 0, 0, -2), sample(offset + 100, 0, -2), sample(offset + 200, 0, -2),
    sample(offset + 300, 0, -1), sample(offset + 500, 0, 1),
  ];
  const analytics = load(makeRun([crossingTrack(9600), crossingTrack(19600)], { durationMs: 65500 }));
  equal(analytics.midpointEvents()[0].timeMs, 10000);
  equal(analytics.midpointEvents()[1].timeMs, 20000);
  equal(analytics.metricsAt(10000).midpointRatePerMinute, 6, 'early rate uses ten seconds actually elapsed');
  equal(analytics.metricsAt(30000).midpointRatePerMinute, 4, 'two passages in thirty elapsed seconds');
  equal(analytics.metricsAt(60000).midpointRatePerMinute, 2);
  equal(analytics.metricsAt(70000).midpointRatePerMinute, 1, 'lower edge of previous-60-second window is excluded');
  equal(analytics.metricsAt(70000).midpointPassages, 2, 'sliding rate does not reduce cumulative passages');
  const series = analytics.series();
  equal(series.occupancy.length, 67); equal(series.cumulative.length, 67);
  equal(series.occupancy[0].timeMs, 0); equal(series.occupancy[1].timeMs, 1000);
  equal(series.occupancy.at(-1).timeMs, 65500, 'non-integral final duration retains an exact endpoint');
  equal(series.cumulative[10].value, 1); equal(series.cumulative[20].value, 2);
  equal(series.occupancy[10].value, 1);
  equal(series.occupancy[30].value, 0);
}

// Null midpoint/geometry is explicit, and malformed geometry is rejected.
{
  const run = makeRun([[sample(0, 0, 0), sample(100, 0, 0), sample(200, 0, 0)]], { durationMs: 200 });
  const zoneOnly = load(run, makeGeometry({ midpoint: false }));
  equal(zoneOnly.metricsAt(200).occupancy, 1);
  equal(zoneOnly.metricsAt(200).midpointPassages, null);
  equal(zoneOnly.metricsAt(200).midpointRatePerMinute, null);
  equal(zoneOnly.metricsAt(200).directions, null);
  equal(zoneOnly.series().cumulative[0].value, null);
  const unconfigured = load(run, null);
  equal(unconfigured.metricsAt(200).configured, false);
  equal(unconfigured.metricsAt(200).occupancy, 0);
  equal(unconfigured.metricsAt(200).midpointConfigured, false);
  assert.throws(() => load(run, makeGeometry({ zone: rectangle.slice(0, 2) })), /3 to 32/); assertions++;
  const bowTie = [lonLat(-10, -10), lonLat(10, 10), lonLat(-10, 10), lonLat(10, -10)];
  assert.throws(() => load(run, makeGeometry({ zone: bowTie })), /zero area|simple polygon/); assertions++;
  const badMidpoint = makeGeometry(); badMidpoint.midpoint = { start: lonLat(0, 0), end: lonLat(0, 0) };
  assert.throws(() => load(run, badMidpoint), /distinct/); assertions++;
}

// RFC-style CSV escaping plus complete before/after and incomplete-visit evidence.
{
  const run = makeRun([[
    sample(0, 0, -2), sample(100, 0, -2), sample(200, 0, -2), sample(300, 0, -1), sample(400, 0, 1),
  ]], { durationMs: 400, classes: ['pers"on,person'], labels: { positive: 'North,"bound"\nlabel', negative: 'South' } });
  run.run_id = 'run,"one"\nnext'; run.camera = 'cam,"A"'; run.tracks[0].tid = 'track,\n"1"';
  const analytics = load(run, makeGeometry({ labels: { positive: 'North,"bound"\nlabel', negative: 'South' } }));
  const visitCsv = visitsToCsv(run, analytics);
  const eventCsv = midpointEventsToCsv(run, analytics);
  const visitRows = parseCsv(visitCsv), eventRows = parseCsv(eventCsv);
  const visit = rowObject(visitRows), event = rowObject(eventRows);
  equal(visit.run_id, run.run_id); equal(visit.camera, run.camera); equal(visit.tid, run.tracks[0].tid);
  equal(visit.class_name, 'pers"on,person'); equal(visit.status, 'incomplete');
  equal(visit.exit_time_ms, '', 'incomplete visit has no invented exit');
  equal(visit.end_time_ms, '', 'incomplete visit has no invented end');
  equal(visit.last_observation_time_ms, '400'); equal(visit.last_observation_pixel_x, '1400');
  equal(visit.entry_source_timestamp, '2026-01-01T00:00:00.200Z');
  equal(event.direction_label, 'North,"bound"\nlabel');
  equal(event.time_ms, '350'); equal(event.source_timestamp, '2026-01-01T00:00:00.350Z');
  equal(event.interpolated, 'true'); equal(event.before_time_ms, '300'); equal(event.after_time_ms, '400');
  equal(event.before_pixel_x, '1300'); equal(event.after_pixel_y, '2400');
  equal(event.before_source_timestamp, '2026-01-01T00:00:00.300Z');
  equal(event.after_source_timestamp, '2026-01-01T00:00:00.400Z');
}

// Global invariant over every event emitted by every scenario above.
let checkedEvents = 0;
for (const analytics of loadedAnalytics) {
  for (const event of analytics.midpointEvents()) {
    checkedEvents++;
    const before = event.beforeSample, after = event.afterSample;
    const visit = analytics.visits().find((candidate) => candidate.visitId === event.visitId);
    ok(visit && visit.tid === event.tid, ' midpoint event belongs to its visit and track');
    ok(visit.samples.includes(before) && visit.samples.includes(after), 'midpoint evidence is immediate visit evidence');
    for (const endpoint of [before, after]) {
      ok(Math.abs(endpoint.eastM) <= 10 + 1e-7 && Math.abs(endpoint.northM) <= 10 + 1e-7,
        'both midpoint bracket endpoints are inside the zone');
      ok(Math.abs(endpoint.northM) >= MIDPOINT_HYSTERESIS_M,
        'both midpoint bracket endpoints clear the hysteresis threshold');
    }
    const expectedDirection = before.northM < 0 && after.northM > 0 ? 'positive'
      : before.northM > 0 && after.northM < 0 ? 'negative' : null;
    ok(expectedDirection !== null, 'actual observed normals have opposite signs');
    equal(event.direction, expectedDirection, 'event direction is the actual negative-to-positive or positive-to-negative crossing');
    equal(Math.sign(event.signedNormalBeforeM), Math.sign(before.northM));
    equal(Math.sign(event.signedNormalAfterM), Math.sign(after.northM));
    const gapMs = after.timeMs - before.timeMs;
    ok(gapMs > 0 && gapMs <= MIDPOINT_MAX_SAMPLE_GAP_MS, 'midpoint bracket respects the maximum gap');
    const alpha = (event.timeMs - before.timeMs) / gapMs;
    ok(alpha > 0 && alpha < 1, 'ordinary midpoint crossing is strictly bracketed');
    const expectedTime = before.timeMs + (-before.northM / (after.northM - before.northM)) * gapMs;
    ok(Math.abs(event.timeMs - expectedTime) < 1e-9, 'timestamp interpolates the actual zero crossing');
  }
}
ok(checkedEvents >= 5, 'global midpoint invariants exercise emitted events');

console.log(`crossing analytics tests passed (${assertions} assertions)`);

function parseCsv(text) {
  const rows = [];
  let row = [], field = '', quoted = false;
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    if (quoted) {
      if (char === '"' && text[i + 1] === '"') { field += '"'; i++; }
      else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"' && field === '') quoted = true;
    else if (char === ',') { row.push(field); field = ''; }
    else if (char === '\r' && text[i + 1] === '\n') { row.push(field); rows.push(row); row = []; field = ''; i++; }
    else field += char;
  }
  if (field || row.length) { row.push(field); rows.push(row); }
  return rows;
}

function rowObject(rows) {
  equal(rows.length, 2, 'one escaped CSV record plus header');
  return Object.fromEntries(rows[0].map((header, index) => [header, rows[1][index]]));
}
