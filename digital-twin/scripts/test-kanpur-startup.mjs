import assert from 'node:assert/strict';
import { gzipSync } from 'node:zlib';
import { mapAsset } from '../src/engine/mapAsset.js';
import { kanpurConfig } from '../src/config/cities/kanpur.config.js';

const road = 'data/kanpur/kmc_roads.geojson';
const calls = [];
const mock = (response) => {
  calls.length = 0;
  globalThis.fetch = async url => {
    calls.push(url);
    return response(url);
  };
};
mock(() => new Response(gzipSync('abc')));
assert.equal(await (await mapAsset(road, true)).text(), 'abc');
assert.deepEqual(calls, ['packed/' + road + '.pack']);
mock(url => new Response(url === road ? 'original' : 'broken'));
assert.equal(await (await mapAsset(road, true)).text(), 'original');
mock(() => new Response(null, {status:401}));
assert.equal((await mapAsset(road, true)).status, 401);
assert.equal(calls.length, 1);
await mapAsset('data/traffic/cameras.json', true);
assert.equal(calls.at(-1), 'data/traffic/cameras.json');

globalThis.window = {location:{href:'https://example.org/digital-twin/'}};
globalThis.document = {createElement: () => ({getContext: () => ({fillRect(){}})})};
const { BuildingLayer } = await import('../src/layers/BuildingLayer.js');
const layer = new BuildingLayer(null, kanpurConfig);
mock(() => Response.json({
  tileSizeM:2000, radiusMetric:'nearest-edge',
  radii:{fullRadiusM:1000, mediumRadiusM:1975, coarseRadiusM:35400},
  tiles:[1000,15000].map(centerX => ({centerX, centerZ:1000, tiers:{coarse:{bounds:{}}}}))
}));
await layer._loadStreaming({url:'data/kanpur/tiles/manifest.json'});
assert.equal(calls.length, 1);
const requested = [];
layer.ensureTier = (tile, tier) => requested.push([tile.centerX,tier]);
const city = {x:0,y:12000,z:0};
layer.updateTiers(city);
assert.deepEqual(requested, []);
layer.updateTiers(city, {x:1000,y:150,z:1000});
assert.deepEqual(requested, [[1000,'full']]);
console.log('Kanpur startup, zoom, packed geometry and fallback passed');
