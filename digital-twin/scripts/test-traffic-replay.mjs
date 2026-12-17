import assert from 'node:assert/strict';
import * as THREE from 'three';
import { TrafficReplayClock } from '../src/controllers/TrafficReplayClock.js';
import {
  DEFAULT_MAX_INTERPOLATION_GAP_MS, sampleTrack, computeRunMetrics, movementDirection,
  escapeCsv, eventsToCsv, observationsToCsv,
} from '../src/controllers/TrafficReplayMath.js';
import { TrafficReplayLayer, CLASS_STYLES, canonicalTrafficClass } from '../src/layers/TrafficReplayLayer.js';

let assertions = 0;
function equal(actual, expected, message) { assert.equal(actual, expected, message); assertions++; }
function deepEqual(actual, expected, message) { assert.deepEqual(actual, expected, message); assertions++; }
function ok(value, message) { assert.ok(value, message); assertions++; }

const samples = [
  [0, 10, 20, 100, 200, 0.9, 0],
  [500, 20, 30, 110, 210, 0.8, 1],
  [2000, 30, 40, 120, 220, 0.7, 0],
];
ok(!sampleTrack(samples, -1), 'before lifespan is invisible');
deepEqual(sampleTrack(samples, 0), { timeMs: 0, east: 10, north: 20, classIndex: 0, sampleIndex: 0, alpha: 0 });
const inside = sampleTrack(samples, 250);
equal(inside.east, 15); equal(inside.north, 25); equal(inside.classIndex, 0, 'interpolation retains the previous frame model class');
equal(sampleTrack(samples, 500).classIndex, 1, 'exact latter sample class wins');
equal(sampleTrack(samples, 750), null, 'gap larger than declared maximum is invisible');
equal(DEFAULT_MAX_INTERPOLATION_GAP_MS, 750);
equal(sampleTrack(samples, 2000).east, 30);
ok(!sampleTrack(samples, 2001), 'after lifespan is invisible');
equal(sampleTrack(samples, 250, 750).east, 15, 'reverse seek is stateless and correct');
equal(sampleTrack(samples, 501), null, 'interpolation is prohibited just beyond the gap');
equal(sampleTrack([[0, 0, 0, 0, 0, 1, 0], [500, 10, 0, 0, 0, 1, 0]], 500).east, 10);
equal(sampleTrack([[0, 0, 0, 0, 0, 1, 0], [500, 10, 0, 0, 0, 1, 0]], 499).east, 9.98);

const run = {
  run_id: 'run,uvh-1', camera: 'box2', source_start_iso: '2026-01-01T00:00:00.000Z',
  source_end_iso: '2026-01-01T00:00:02.000Z', duration_ms: 2000,
  classes: ['car', 'bus'],
  tracks: [{ tid: 'uvh-1', samples }],
  events: [
    { event_id: 'event,"one"\nnext', t_ms: 100, tid: 'uvh-1', class_name: 'car', movement: 'ENTRY', arm_id: 'A,1', gate_id: 'G"1' },
    { event_id: 'e2', t_ms: 900, tid: 'uvh-1', class_name: 'bus', movement: 'out' },
    { event_id: 'e3', t_ms: 1900, tid: 'uvh-1', class_name: 'car', movement: 'turn_left' },
  ],
};
equal(movementDirection('north_entry'), 'entries');
equal(movementDirection('outbound'), 'exits');
equal(movementDirection('turn_left'), 'unspecified');
let metrics = computeRunMetrics(run, 250);
equal(metrics.visibleTracks, 1); equal(metrics.cumulativeCrossingProposals, 1);
equal(metrics.entries, 1); equal(metrics.exits, 0); equal(metrics.classVolumes.car, 1);
metrics = computeRunMetrics(run, 750);
equal(metrics.visibleTracks, 0); equal(metrics.cumulativeCrossingProposals, 1, 'event later in a rendering gap remains counted by its own time');
metrics = computeRunMetrics(run, 2000);
equal(metrics.cumulativeCrossingProposals, 3); equal(metrics.entries, 1); equal(metrics.exits, 1); equal(metrics.unspecified, 1);
equal(metrics.classVolumes.car, 1);

let time = 0;
const injectedNow = () => time;
const clockA = new TrafficReplayClock(1000, injectedNow);
clockA.play(); clockA.tick(); time = 250; clockA.tick(); clockA.setRate(2);
time = 500; clockA.tick();
equal(clockA.timeMs, 750, 'rate change does not retroactively reinterpret elapsed time');
clockA.seek(900); time = 1000; clockA.tick();
equal(clockA.timeMs, 1000); equal(clockA.playing, false, 'clock stops rather than loops');
clockA.seek(950); equal(clockA.playing, false, 'seek at stopped end stays stopped');
clockA.seek(clockA.durationMs);
clockA.play(); equal(clockA.timeMs, 0, 'play from end explicitly restarts');

const half = new TrafficReplayClock(10000, injectedNow), double = new TrafficReplayClock(10000, injectedNow);
half.setRate(0.5); double.setRate(2); half.play(); double.play();
time = 2000; half.tick(); double.tick(); time = 3000; half.tick(); double.tick();
equal(half.timeMs, 500); equal(double.timeMs, 2000);
half.seek(8000); half.pause(); time = 9000; half.tick(); equal(half.timeMs, 8000, 'paused time ignores now deltas');
half.seek(100); equal(half.timeMs, 100, 'reverse seeking paused clock');

equal(escapeCsv('plain'), 'plain'); equal(escapeCsv('a,b'), '"a,b"');
equal(escapeCsv('a"b'), '"a""b"'); equal(escapeCsv('a\nb'), '"a\nb"');
const eventCsv = eventsToCsv(run);
ok(eventCsv.includes('"event,""one""\nnext"'), 'event ID quotes/newline are escaped');
ok(eventCsv.includes('"A,1"')); ok(eventCsv.includes('"G""1"'));
ok(eventCsv.includes('\r\n"run,uvh-1",box2'), 'run identity is present and escaped');
ok(eventCsv.includes('2026-01-01T00:00:00.100Z'));
equal(eventCsv.trim().split('e2').length, 2, 'all events are exported');
const observationCsv = observationsToCsv(run);
equal(observationCsv.trim().split('\r\n').length, 4, 'header plus all retained track observations');
ok(observationCsv.includes('uvh-1,bus,500,2026-01-01T00:00:00.500Z,0.8,110,210,20,30'));
ok(!observationCsv.includes('coco-1'), 'no identity from another run is merged');

// Layer test uses only Three.js objects and DOM-free Three.js geometry.
const projectedRun = { ...run, pole: { lat: 26.5, lng: 80.3 } };
const scene = new THREE.Scene();
const layer = new TrafficReplayLayer(scene, { origin: { lat: 26.5, lon: 80.3 } });
layer.load(projectedRun);
equal(layer.meshes.length, 2);
equal(layer.update(-1), 0); equal(layer.meshes[0].count, 0);
equal(layer.update(250), 1); equal(layer.meshes[0].count, 1, 'interpolated pose uses the previous frame model class');
const matrix = new THREE.Matrix4(); layer.meshes[0].getMatrixAt(0, matrix);
const position = new THREE.Vector3(); const rotation = new THREE.Quaternion(); const scale = new THREE.Vector3();
matrix.decompose(position, rotation, scale);
equal(position.x, -15); equal(position.z, 25, 'pole-relative east/north use scene x=-east,z=+north');
ok([scale.x, scale.y, scale.z].every((v, i) => Math.abs(v - CLASS_STYLES.car.size[i]) < 1e-6), 'car cuboid dimensions');
equal(layer.update(500), 1); equal(layer.meshes[0].count, 0); equal(layer.meshes[1].count, 1, 'per-frame model class switches meshes');
equal(layer.update(750), 0, 'all classes disappear over a long gap');
equal(layer.update(2000), 1); equal(layer.meshes[0].count, 1);
equal(layer.update(250), 1, 'reverse seek reconstructs visible state');
equal(layer.meshes[0].count, 1);
const carStyle = CLASS_STYLES.car, busStyle = CLASS_STYLES.bus;
ok(carStyle.color !== busStyle.color && carStyle.size[2] < busStyle.size[2], 'class-differentiated colors and dimensions');
const iitkVocabulary = {
  'Two-wheeler': 'motorcycle', motorcycle: 'motorcycle', motorbike: 'motorcycle',
  'Three-wheeler': 'auto', auto: 'auto', 'auto-rickshaw': 'auto',
  Hatchback: 'car', Sedan: 'car', SUV: 'car', MUV: 'car', Van: 'car', car: 'car',
  LCV: 'truck', truck: 'truck',
  bus: 'bus', 'mini-bus': 'bus', 'tempo-traveller': 'bus',
  bicycle: 'bicycle', person: 'person',
};
for (const [label, canonical] of Object.entries(iitkVocabulary)) {
  equal(canonicalTrafficClass(label), canonical, `IITK class style: ${label}`);
  equal(canonicalTrafficClass(` ${label.toUpperCase().replace(/-/g, '_')} `), canonical, `normalized class style: ${label}`);
}
const uvhScene = new THREE.Scene();
const uvhLayer = new TrafficReplayLayer(uvhScene, { origin: { lat: 26.5, lon: 80.3 } });
const uvhClasses = Object.keys(iitkVocabulary);
uvhLayer.load({ ...projectedRun, classes: uvhClasses, tracks: [] });
for (let i = 0; i < uvhClasses.length; i++) {
  equal(uvhLayer.meshes[i].userData.style, CLASS_STYLES[iitkVocabulary[uvhClasses[i]]]);
  equal(uvhLayer.run.classes[i], uvhClasses[i], 'source UVH class labels remain unchanged');
}
uvhLayer.dispose();
const firstTraces = layer.tracks[0].samples;
layer.clear(); equal(layer.meshes.length, 0); equal(scene.children.includes(layer.group), true);
layer.load(projectedRun); equal(layer.tracks[0].samples !== firstTraces, true);
layer.dispose(); equal(scene.children.length, 0);

console.log(`traffic replay tests passed (${assertions} assertions)`);
