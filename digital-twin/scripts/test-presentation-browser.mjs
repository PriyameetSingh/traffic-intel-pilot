// In a fresh local /?demo=1 tab, run await import('/scripts/test-presentation-browser.mjs').
// Requires the recorded junction bundles. Exercises the presentation in place.
const find = selector => document.querySelector(selector);
const choose = mode => find('[data-mode="' + mode + '"]').click();
async function until(label, ready) {
  const deadline = performance.now() + 90000;
  while (!ready()) {
    if (performance.now() > deadline) throw Error('Timed out waiting for ' + label);
    await new Promise(resolve => setTimeout(resolve, 150));
  }
}

await until('registry', () => document.querySelectorAll('.kt-pins button').length === 129);
const engine = window.__twinEngine;
const pins = find('.kt-pins');
const visiblePins = () => pins.querySelectorAll('button:not([hidden])').length;
find('[data-recorded]').click();
await until('two recorded pins', () => visiblePins() === 2);
choose('2d');
await until('overhead view', () => engine.cameraRig.getView().tiltDeg < 1);
find('[data-replay="allenganj"]').click();
await until('junction cameras', () => find('video[src]'));
const video = find('video[src]');
find('[data-play]').click();
await until('replay', () => video.currentTime > .2);
choose('3d');
await until('perspective', () => engine.cameraRig.getView().tiltDeg > 40);
choose('count');
await until('survey', () => find('[data-totals] strong'));
const interval = find('[data-window]');
interval.selectedIndex = 1;
interval.dispatchEvent(new Event('change', {bubbles:true}));
choose('pcu');
await until('PCU for the same quarter', () => find('[data-metric]').value === 'pcu' && interval.selectedIndex === 1);
choose('turns');
await until('turns', () => !find('[data-turns]').hidden);
choose('allenganj');
await until('paused replay', () => find('video[src]') === video && video.paused && video.currentTime > .1);
choose('iitk-gate');
await until('IIT Gate', () => find('video[src]') && find('video[src]') !== video);
if (find('[data-run]').textContent.includes('BOX1')) throw Error('Failed preview offered');
find('[data-play]').click();
await until('IIT playback', () => find('video[src]').currentTime > .2);
choose('city');
const traffic = () => engine.scene.getObjectByName('kanpur-city-traffic');
await until('moving city traffic', () => pins.hidden && traffic()?.children[0].count > 100);
const roads = engine.scene.getObjectByName('modeled-road-load');
find('[data-load]').click();
find('[data-motion]').click();
if (!roads.visible || traffic().visible) throw Error('Road-only mode failed');
find('[data-at="1080"]').click();
const colors = roads.geometry.attributes.instanceColorStart.data;
const evening = colors.array.slice();
find('[data-at="780"]').click();
if (!evening.some((v,i) => colors.array[i] !== v)) throw Error('Road colors unchanged at midday');
find('[data-clock]').click();
await until('automatic day playback', () => Number(find('[data-minute]').value) > 780);
find('[data-clock]').click();
find('[data-load]').click();
find('[data-motion]').click();
if (roads.visible || !traffic().visible) throw Error('Vehicle-only mode failed');
find('[data-layers]').click();
if (!find('#kt-sidebar').hidden) throw Error('Cannot collapse layers');
find('[data-layers]').click();
const traces = traffic().children[0];
const frame = traces.instanceMatrix.array[12];
await until('motion', () => traces.instanceMatrix.array[12] !== frame);
find('[data-circles]').click();
await until('city estimates', () => !pins.hidden && visiblePins() === 129);
const rate = find('[data-flow]').textContent;
find('[data-minute]').value = 1080;
find('[data-minute]').dispatchEvent(new Event('input'));
await until('demand update', () => find('[data-flow]').textContent !== rate);
find('[data-replay="allenganj"]').click();
find('[data-circles]').click();
await until('street traffic', () => !engine.cameraRig.flyDestination && !traces.count &&
  traffic().children.slice(1).some(mesh => mesh.count > 0));
choose('cars');
if (traffic().visible) throw Error('City vehicles still visible in local simulation');
const vehicles = () => engine.scene.getObjectByName('kanpur-synthetic-vehicles');
await until('vehicle instances', () => vehicles()?.children.some(mesh => mesh.count > 0));
choose('reset');
await until('reset', () => !vehicles().visible && !pins.hidden && visiblePins() === 129);
if (engine !== window.__twinEngine || pins !== find('.kt-pins')) throw Error('Map replaced');
console.log('Kanpur presentation passed');
