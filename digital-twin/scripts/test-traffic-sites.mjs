import assert from 'node:assert/strict';
import { existsSync, readFileSync } from 'node:fs';

let assertions = 0;
const ok = (value, message) => { assert.ok(value, message); assertions++; };
const equal = (actual, expected, message) => { assert.equal(actual, expected, message); assertions++; };
const root = new URL('../', import.meta.url);
const readJson = (relative) => JSON.parse(readFileSync(new URL(relative, root), 'utf8'));
const sites = readJson('public/data/traffic/sites.json');
const ids = new Set();
let checks = 0;

for (const site of sites) {
  ok(/^[a-z0-9-]+$/.test(site.id), 'site uses a route-safe id');
  ok(!ids.has(site.id), `unique site ${site.id}`);
  ids.add(site.id);
  const manifest = readJson(`public/data/traffic/${site.id}/manifest.json`);
  equal(manifest.id, site.id, `${site.id}: manifest belongs to its junction`);
  ok(manifest.runs.some((run) => run.id === manifest.default_run_id), `${site.id}: default run exists`);
  for (const descriptor of manifest.runs) {
    const run = readJson(`public/data/traffic/${site.id}/${descriptor.url}`);
    equal(run.run_id, descriptor.id, `${descriptor.id}: run identity matches descriptor`);
    equal(run.camera, descriptor.camera, `${descriptor.id}: camera identity matches descriptor`);
    equal(run.source_end_iso && Date.parse(run.source_end_iso) - Date.parse(run.source_start_iso), run.duration_ms,
      `${descriptor.id}: source span matches duration`);
    if (run.source_status) equal(run.source_resolution.join('x'), run.calibration_resolution.join('x'),
      `${descriptor.id}: selected new input uses matching frame/calibration dimensions`);
    ok(Array.isArray(run.events) && Array.isArray(run.tracks), `${descriptor.id}: source arrays retained`);
    for (const track of run.tracks) {
      ok(track.samples.every((sample, i, a) => i === 0 || a[i - 1][0] <= sample[0]),
        `${descriptor.id}:${track.tid}: sample timestamps stay ordered`);
      for (const sample of track.samples) {
        ok(sample[0] >= 0 && sample[0] <= run.duration_ms, `${descriptor.id}: samples stay inside the replay window`);
        ok(Number.isFinite(sample[1]) && Number.isFinite(sample[2]), `${descriptor.id}: finite world coordinates`);
        ok(run.classes[sample[6]], `${descriptor.id}: class vocabulary is retained`);
      }
      checks++;
    }
    if (run.event_status) {
      equal(run.events.length, 0, `${descriptor.id}: not-run gates generate no event claims`);
      equal(run.event_status, 'not_run_no_compatible_reviewed_gate_config', `${descriptor.id}: absence remains machine-readable`);
    }
    if (run.source_status === 'partial_short_failed_source') {
      equal(run.crossing_allowed, false, `${descriptor.id}: failed-source previews disable crossing analytics`);
      ok(run.source_note.includes('failed-source'), `${descriptor.id}: source warning is user-visible`);
      ok(run.duration_ms < 4000, `${descriptor.id}: bounded preview cannot masquerade as continuous footage`);
    }
    if (site.id === 'allenganj') {
      equal(run.event_status, 'not_run_no_compatible_reviewed_gate_config', 'Allenganj does not inherit another junction gate');
      ok(['ALLENGANJ_BOX1', 'ALLENGANJ_BOX2', 'ALLENGANJ_Box4'].includes(run.camera), 'Allenganj uses its three fixed approaches');
      equal(run.segment_id, 'seg_000016', 'Allenganj source segments match');
      equal(run.world_status, 'road_aligned_proposal_homography', 'Allenganj uses the approach fits');
      ok(run.tracks.length > 0, 'Allenganj camera has rendered track samples');
    }
  }
  if (manifest.junction_replays) {
    ok(manifest.junction_replays.some((replay) => replay.id === manifest.default_junction_replay_id), 'junction default exists');
    for (const replay of manifest.junction_replays) {
      const runs = replay.views.map((view) => {
        const descriptor = manifest.runs.find((run) => run.id === view.run_id);
        return readJson(`public/data/traffic/${site.id}/${descriptor.url}`);
      });
      equal(new Set(runs.map((run) => run.camera)).size, 3, 'whole junction has three distinct cameras');
      equal(new Set(runs.map((run) => run.model)).size, 1, 'whole junction uses a consistent model');
      const commonStart = Math.max(...runs.map((run) => Date.parse(run.source_start_iso)));
      const commonEnd = Math.min(...runs.map((run) => Date.parse(run.source_end_iso)));
      equal(replay.duration_ms, commonEnd - commonStart, 'junction clock uses the overlap');
      replay.views.forEach((view, index) => {
        equal(Date.parse(runs[index].source_start_iso) + view.seek_offset_ms, commonStart, 'camera offset aligns the approximate host clocks');
      });
    }
  }
}
const iit = readJson('public/data/traffic/iitk-gate/manifest.json');
equal(iit.default_run_id, 'box2-uvh26', 'existing validated BOX2 default is preserved');
equal(iit.runs.filter((run) => run.camera === 'IIT GATE TIRAHA _BOX2').length, 2, 'original BOX2 models remain excluded from new preview paths');
ok(iit.runs.filter((run) => run.camera === 'IIT GATE TIRAHA _BOX1').every((run) => run.crossing_allowed === false), 'every failed-source preview model has the same limitation');
console.log(`traffic site tests passed (${assertions} assertions; ${checks} tracks checked)`);
