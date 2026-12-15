import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { PerspectiveCamera, Scene, Vector3 } from 'three';
import { CityVehicleLayer, poseAt } from '../src/layers/CityVehicleLayer.js';
import { citySnapshot } from '../src/controllers/CityTrafficSimulation.js';
import { makeProjector } from '../src/workers/geo-utils.js';

const load = name => JSON.parse(readFileSync(new URL('../public/data/simulation/kanpur-'+name+'.json',import.meta.url)));
const data = load('ideal-demo'), routes = load('city-routes');
const project = makeProjector(routes.origin);
const morning = citySnapshot(data,564);
const sites = morning.junctions.map(site => project(site.lon,site.lat));
const layer = new CityVehicleLayer(new Scene(), routes.roads, sites, data.class_mix);
const missing = morning.junctions.filter((_,i) => !layer.hasRoadNear(sites[i]));
assert.deepEqual(missing.map(site => site.name), ['ATAL GHAT']);
assert.ok(layer.paths.length > 1000);
for (const path of layer.paths) {
  assert.ok(path.length > 0 && Number.isFinite(path.length));
  assert.ok(path.distances.every((d,i,a) => !i || d > a[i-1]));
  const pose = poseAt(path,path.length/2,{});
  assert.ok([pose.x,pose.z,pose.angle].every(Number.isFinite));
}
const camera = new PerspectiveCamera(45,16/9,2,60000);
function render(x,z,height) {
  camera.position.set(x,height,z-.1);
  camera.lookAt(x,0,z);
  layer.update(.1,camera,height,768);
}
layer.setDemand(morning);
render(0,0,24500);
const peak = layer.traces.count;
assert.ok(peak>100);
assert.equal(layer.models.reduce((n,m) => n+m.count,0),0);
const before = layer.traces.instanceMatrix.array.slice(0,16);
render(0,0,24500);
assert.notDeepEqual(layer.traces.instanceMatrix.array.slice(0,16),before);
layer.setDemand(citySnapshot(data,180));
render(0,0,24500);
assert.ok(layer.traces.count < peak);
layer.setDemand(morning);
const position = new Vector3();
let covered = 0;
for (const {x,z} of sites) {
  render(x,z,215);
  assert.equal(layer.traces.count,0);
  assert.equal(layer.speedFactor,1);
  let visible = 0;
  for (const mesh of layer.models) {
    for (let i=0;i<mesh.count;i++) {
      position.fromArray(mesh.instanceMatrix.array,16*i+12);
      if (layer.frustum.containsPoint(position)) visible++;
    }
  }
  if (visible) covered++;
}
console.log({peak,covered,sites:sites.length});
assert.ok(covered >= sites.length*.9);
