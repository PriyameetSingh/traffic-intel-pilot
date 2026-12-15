import assert from 'node:assert/strict';
import { mkdtemp, readFile, readdir, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import path from 'node:path';
import { Readable } from 'node:stream';
import * as THREE from 'three';
import {
  CROSSING_REPLAY_ID,
  CROSSING_SCHEMA_VERSION,
  validateCrossingGeometry,
} from '../src/controllers/CrossingGeometry.js';
import { CrossingLayer } from '../src/layers/CrossingLayer.js';
import { crossingDevPlugin } from '../server/lib/crossingGeometryDevPlugin.mjs';

let assertions = 0;
function equal(actual, expected, message) { assert.equal(actual, expected, message); assertions++; }
function deepEqual(actual, expected, message) { assert.deepEqual(actual, expected, message); assertions++; }
function ok(value, message) { assert.ok(value, message); assertions++; }

function geometry() {
  return {
    schema_version: CROSSING_SCHEMA_VERSION,
    replay_id: CROSSING_REPLAY_ID,
    camera: 'IIT GATE TIRAHA _BOX2',
    review_status: 'operator_drawn_unsurveyed',
    updated_at: '2026-12-09T10:20:30.000Z',
    zone: {
      label: 'Crosswalk proposal',
      coordinates: [[80.23, 26.51], [80.2302, 26.51], [80.2302, 26.5102], [80.23, 26.5102]],
    },
    midpoint: null,
    direction_labels: { positive: 'North', negative: 'South' },
    provenance: { source: '3d_operator_drawing' },
  };
}

function invalid(mutate, expected) {
  const value = geometry();
  mutate(value);
  const result = validateCrossingGeometry(value);
  ok(!result.ok, expected);
  ok(result.errors.some((error) => error.includes(expected)), `error names ${expected}`);
}

const zoneOnly = geometry();
deepEqual(validateCrossingGeometry(zoneOnly), { ok: true, errors: [] }, 'legacy zone-only configuration is valid');
const full = geometry();
full.midpoint = { start: [80.23002, 26.51004], end: [80.23016, 26.51014] };
full.updated_at = '2026-12-09T15:50:30+05:30';
ok(validateCrossingGeometry(full).ok, 'full geometry and an ISO offset are valid');
ok(validateCrossingGeometry(full, { replayId: 'iitk-gate' }).ok, 'explicit legacy replay validation remains valid');
ok(!validateCrossingGeometry(full, { replayId: 'allenganj' }).ok, 'IITK geometry is not accepted for Allenganj');
const allenganjGeometry = { ...full, replay_id: 'allenganj', camera: 'Allenganj Camera/A + North' };
ok(validateCrossingGeometry(allenganjGeometry, { replayId: 'allenganj' }).ok, 'Allenganj geometry validates only in its site context');
ok(!validateCrossingGeometry(allenganjGeometry).ok, 'legacy default does not silently accept another site');
ok(!validateCrossingGeometry(null).ok, 'null is not a full geometry document');
ok(!validateCrossingGeometry([]).ok, 'arrays are not geometry documents');
invalid((value) => { value.schema_version = 'iitk-crossing-geometry-v2'; }, 'schema_version');
invalid((value) => { value.replay_id = 'other-replay'; }, 'replay_id');
invalid((value) => { value.review_status = 'surveyed'; }, 'review_status');
invalid((value) => { value.updated_at = 'yesterday'; }, 'updated_at');
invalid((value) => { value.camera = ' '; }, 'camera');
invalid((value) => { value.zone.label = ''; }, 'zone.label');
invalid((value) => { value.direction_labels.positive = ''; }, 'direction_labels.positive');
invalid((value) => { value.provenance.source = 'invented_crosswalk'; }, 'provenance.source');
invalid((value) => { value.zone.coordinates = value.zone.coordinates.slice(0, 2); }, '3 to 32');
invalid((value) => {
  value.zone.coordinates = Array.from({ length: 33 }, (_, index) => [80.23 + index * 1e-5, 26.51]);
}, '3 to 32');
invalid((value) => { value.zone.coordinates[0][0] = 181; }, 'longitude');
invalid((value) => { value.zone.coordinates[0][1] = -91; }, 'latitude');
invalid((value) => { value.zone.coordinates[0][0] = Infinity; }, 'finite');
invalid((value) => { value.zone.coordinates[0] = [80.23]; }, 'longitude, latitude');
invalid((value) => { value.midpoint = { start: [80.23, NaN], end: [80.231, 26.52] }; }, 'finite');
invalid((value) => { value.midpoint = { start: [80.23, 26.51], end: [80.23, 26.51] }; }, 'different');
invalid((value) => { value.midpoint = {}; }, 'midpoint.start');
invalid((value) => { value.zone.coordinates = null; }, 'zone.coordinates');

// The Three.js overlay is DOM-free and can be checked without a browser/GPU.
const scene = new THREE.Scene();
const layer = new CrossingLayer(scene, { origin: { lon: 80.23, lat: 26.51 } });
layer.setGeometry(full);
ok(scene.children.includes(layer.group), 'saved overlay is attached independently of a run');
ok(layer.saved.children.some((child) => child.isMesh), 'polygon fill is displayed');
ok(layer.saved.children.some((child) => child.isLine && child.material.isLineDashedMaterial), 'midpoint has a distinct dashed line');
for (const child of layer.saved.children) {
  const positions = child.geometry.getAttribute('position');
  for (let index = 0; index < positions.count; index++) ok(positions.getY(index) > 0.5, 'overlay is above ground to avoid z-fighting');
}
layer.setDraft({ mode: 'zone', points: full.zone.coordinates.slice(0, 3) });
ok(layer.draft.children.length > 0, 'live draft is built');
layer.setDraft(null);
equal(layer.draft.children.length, 0, 'draft cancellation is clean');
layer.dispose();
equal(scene.children.length, 0, 'layer disposal removes its scene group');

const ENDPOINT = '/api/traffic/iitk-gate/crossing';
const root = await mkdtemp(path.join(tmpdir(), 'crossing-geometry-test-'));
const output = path.join(root, 'public/data/traffic/iitk-gate/crossing.json');

function makeHandler() {
  let handler;
  const plugin = crossingDevPlugin();
  equal(plugin.apply, 'serve', 'persistence plugin is development-only');
  plugin.configureServer({
    config: { root },
    middlewares: { use(callback) { handler = callback; } },
  });
  ok(handler, 'configureServer installs middleware');
  return handler;
}

async function invoke(handler, {
  body,
  method = 'PUT',
  url = ENDPOINT,
  remoteAddress = '127.0.0.1',
  headers = {},
} = {}) {
  const buffer = body === undefined ? null : Buffer.from(body);
  const req = Readable.from(buffer ? [buffer] : []);
  req.method = method;
  req.url = url;
  req.socket = { remoteAddress, encrypted: false };
  req.headers = {
    host: 'localhost:5173',
    origin: 'http://localhost:5173',
    ...(buffer ? { 'content-type': 'application/json', 'content-length': String(buffer.length) } : {}),
    ...headers,
  };
  let nextCalled = false;
  let responseBody = '';
  const responseHeaders = {};
  const res = {
    statusCode: 200,
    headersSent: false,
    writableEnded: false,
    setHeader(name, value) { responseHeaders[name.toLowerCase()] = value; },
    end(chunk = '') {
      responseBody += chunk;
      this.headersSent = true;
      this.writableEnded = true;
    },
  };
  let finished;
  const completion = new Promise((resolve) => { finished = resolve; });
  const originalEnd = res.end.bind(res);
  res.end = (chunk) => { originalEnd(chunk); finished(); };
  await handler(req, res, () => { nextCalled = true; finished(); });
  await completion;
  return {
    nextCalled,
    status: res.statusCode,
    headers: responseHeaders,
    payload: responseBody ? JSON.parse(responseBody) : null,
  };
}

try {
  const handler = makeHandler();
  let result = await invoke(handler, { body: JSON.stringify(full) });
  equal(result.status, 200, 'same-origin loopback PUT succeeds');
  deepEqual(JSON.parse(await readFile(output, 'utf8')), full, 'atomic output stores exact full geometry');

  result = await invoke(handler, { body: JSON.stringify(zoneOnly) });
  equal(result.status, 200, 'zone-only PUT succeeds');
  deepEqual(JSON.parse(await readFile(output, 'utf8')), zoneOnly, 'zone-only geometry persists without a midpoint');

  const beforeRejectedWrites = await readFile(output, 'utf8');
  const invalidGeometry = geometry();
  invalidGeometry.zone.coordinates = invalidGeometry.zone.coordinates.slice(0, 2);
  result = await invoke(handler, { body: JSON.stringify(invalidGeometry) });
  equal(result.status, 422, 'schema-invalid storage is rejected');
  ok(result.payload.errors.some((error) => error.includes('3 to 32')), 'validation errors reach the editor');

  result = await invoke(handler, { body: '{broken' });
  equal(result.status, 400, 'invalid JSON is rejected');
  result = await invoke(handler, { body: JSON.stringify(zoneOnly), headers: { origin: 'https://localhost:5173' } });
  equal(result.status, 403, 'a different origin scheme cannot write');
  result = await invoke(handler, { body: JSON.stringify(zoneOnly), headers: { origin: 'http://localhost:5173@evil.example' } });
  equal(result.status, 403, 'a misleading Origin cannot write');
  result = await invoke(handler, { body: JSON.stringify(zoneOnly), remoteAddress: '10.0.0.8' });
  equal(result.status, 403, 'a remote client cannot write');
  result = await invoke(handler, { body: JSON.stringify(zoneOnly), headers: { 'content-type': 'text/plain' } });
  equal(result.status, 415, 'non-JSON content is rejected');
  result = await invoke(handler, { body: ' '.repeat(65 * 1024) });
  equal(result.status, 413, 'bodies over 64 KiB are rejected');
  equal(await readFile(output, 'utf8'), beforeRejectedWrites, 'all rejected writes preserve the accepted file');

  result = await invoke(handler, { method: 'POST', body: JSON.stringify(zoneOnly) });
  ok(result.nextCalled, 'other methods pass through');
  result = await invoke(handler, { url: `${ENDPOINT}?other=1`, body: JSON.stringify(zoneOnly) });
  equal(result.status, 400, 'unknown query parameters cannot select arbitrary storage');
  result = await invoke(handler, { url: '/api/traffic/other', body: JSON.stringify(zoneOnly) });
  ok(result.nextCalled, 'other paths pass through');

  result = await invoke(handler, { body: JSON.stringify(zoneOnly), headers: { origin: undefined } });
  equal(result.status, 200, 'same-origin browser clients that omit Origin remain supported on loopback');
  result = await invoke(handler, { body: 'null' });
  equal(result.status, 200, 'explicit null removes the legacy saved configuration atomically');
  equal(JSON.parse(await readFile(output, 'utf8')), null, 'removed legacy configuration reloads as no geometry');

  const allenganjCamera = allenganjGeometry.camera;
  const allenganjUrl = `/api/traffic/allenganj/crossing?view=${encodeURIComponent(allenganjCamera)}`;
  const allenganjOutput = path.join(root, 'public/data/traffic/allenganj/crossings', `${encodeURIComponent(allenganjCamera)}.json`);
  result = await invoke(handler, { url: allenganjUrl, body: JSON.stringify(allenganjGeometry) });
  equal(result.status, 200, 'Allenganj per-camera PUT succeeds');
  deepEqual(JSON.parse(await readFile(allenganjOutput, 'utf8')), allenganjGeometry, 'encoded camera output remains in its fixed site directory');

  // Identical camera names share storage across sites only when the site also
  // matches; detector model ids never enter either URL or file naming.
  const iitkShared = { ...allenganjGeometry, replay_id: 'iitk-gate' };
  const iitkSharedUrl = `/api/traffic/iitk-gate/crossing?view=${encodeURIComponent(allenganjCamera)}`;
  const iitkSharedOutput = path.join(root, 'public/data/traffic/iitk-gate/crossings', `${encodeURIComponent(allenganjCamera)}.json`);
  result = await invoke(handler, { url: iitkSharedUrl, body: JSON.stringify(iitkShared) });
  equal(result.status, 200, 'IITK can use the same camera label independently');
  equal(allenganjUrl === iitkSharedUrl, false, 'sites use separate API targets');
  deepEqual(JSON.parse(await readFile(iitkSharedOutput, 'utf8')), iitkShared, 'IITK and Allenganj files do not overwrite each other');
  deepEqual(JSON.parse(await readFile(allenganjOutput, 'utf8')), allenganjGeometry, 'Allenganj remains unchanged after IITK write');

  const secondModel = { ...iitkShared, updated_at: '2026-12-10T00:00:00.000Z', zone: { ...iitkShared.zone, label: 'UVH and COCO shared camera edit' } };
  result = await invoke(handler, { url: iitkSharedUrl, body: JSON.stringify(secondModel) });
  equal(result.status, 200, 'a second detector model writes the same camera view');
  deepEqual(JSON.parse(await readFile(iitkSharedOutput, 'utf8')), secondModel, 'models with run.camera share one geometry file');

  const otherCamera = 'IIT GATE OTHER LANE_BOX3';
  const otherGeometry = { ...full, camera: otherCamera };
  const otherOutput = path.join(root, 'public/data/traffic/iitk-gate/crossings', `${encodeURIComponent(otherCamera)}.json`);
  result = await invoke(handler, {
    url: `/api/traffic/iitk-gate/crossing?view=${encodeURIComponent(otherCamera)}`,
    body: JSON.stringify(otherGeometry),
  });
  equal(result.status, 200, 'a genuinely different IITK camera has its own view');
  deepEqual(JSON.parse(await readFile(otherOutput, 'utf8')), otherGeometry, 'different camera values do not overwrite each other');
  deepEqual(JSON.parse(await readFile(iitkSharedOutput, 'utf8')), secondModel, 'shared camera file survives another camera write');

  const beforeMismatch = await readFile(otherOutput, 'utf8');
  result = await invoke(handler, {
    url: `/api/traffic/iitk-gate/crossing?view=${encodeURIComponent(otherCamera)}`,
    body: JSON.stringify(full),
  });
  equal(result.status, 422, 'a body camera/query mismatch is rejected');
  equal(await readFile(otherOutput, 'utf8'), beforeMismatch, 'mismatched camera request cannot overwrite a view');
  result = await invoke(handler, { url: '/api/traffic/allenganj/crossing', body: JSON.stringify(allenganjGeometry) });
  equal(result.status, 400, 'Allenganj cannot use the IITK legacy no-view endpoint');
  result = await invoke(handler, { url: '/api/traffic/unknown-site/crossing?view=Camera', body: JSON.stringify(full) });
  ok(result.nextCalled, 'unknown sites pass through without storage');
  result = await invoke(handler, { url: '/api/traffic/iitk-gate/crossing?view=%E0%A4%A', body: JSON.stringify(full) });
  equal(result.status, 400, 'malformed view encoding is rejected');
  result = await invoke(handler, { url: `/api/traffic/iitk-gate/crossing?view=${encodeURIComponent(otherCamera)}&view=Other`, body: JSON.stringify(otherGeometry) });
  equal(result.status, 400, 'ambiguous duplicate views are rejected');
  result = await invoke(handler, { url: '/api/traffic/iitk-gate/crossing?view=Camera&path=..%2Fescape', body: JSON.stringify(full) });
  equal(result.status, 400, 'extra path-controlling query parameters are rejected');

  result = await invoke(handler, { url: allenganjUrl, body: 'null' });
  equal(result.status, 200, 'null deletion applies to the selected camera view');
  equal(JSON.parse(await readFile(allenganjOutput, 'utf8')), null, 'Allenganj camera is removed');
  deepEqual(JSON.parse(await readFile(iitkSharedOutput, 'utf8')), secondModel, 'camera deletion does not remove another site');
  equal(JSON.parse(await readFile(output, 'utf8')), null, 'per-view writes never replace legacy crossing.json');

  const files = await readdir(path.dirname(output));
  deepEqual(files.sort(), ['crossing.json', 'crossings'], 'no temporary files or unrelated manifests are written');
  deepEqual((await readdir(path.dirname(allenganjOutput))).sort(), [`${encodeURIComponent(allenganjCamera)}.json`], 'Allenganj storage leaves no temporary files');
} finally {
  await rm(root, { recursive: true, force: true });
}

console.log(`crossing geometry tests passed (${assertions} assertions)`);
