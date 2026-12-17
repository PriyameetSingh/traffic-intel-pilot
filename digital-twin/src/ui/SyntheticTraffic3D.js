import './traffic-replay.css';
import { estimateJunction, formatSimulatedTime } from '../controllers/CityTrafficSimulation.js';
import { LOOP_MS, makeSyntheticVehicleRun } from '../controllers/SyntheticVehicleRun.js';
import { makeViewCodec } from '../embed/viewParam.js';
import { TrafficReplayLayer } from '../layers/TrafficReplayLayer.js';

async function loadJson(name) {
  const response = await fetch(`data/simulation/${name}.json`);
  if (!response.ok) throw new Error(`${name} returned HTTP ${response.status}.`);
  return response.json();
}

export async function mountSyntheticTraffic3D({ engine, initialSite }) {
  const [data, routes] = await Promise.all([loadJson('kanpur-ideal-demo'), loadJson('kanpur-vehicle-routes')]);
  const { origin } = engine.cityConfig;
  if (routes.schema_version !== 1 || routes.origin.lat !== origin.lat || routes.origin.lon !== origin.lon) {
    throw new Error('The demo paths do not match the Kanpur map.');
  }
  const sites = data.sites.filter((site) => site.lat !== null && site.lon !== null);
  const byId = new Map(sites.map((site) => [site.id, site]));
  const codec = makeViewCodec(origin);
  const panel = document.createElement('aside');
  panel.className = 'traffic-replay';
  panel.setAttribute('aria-label', 'Synthetic 3D traffic');
  panel.innerHTML = `
    <div class="traffic-replay__notice">SYNTHETIC DEMO</div>
    <div class="traffic-replay__heading"><div><h2>Kanpur 3D traffic</h2><span class="traffic-replay__offline">UVH vehicle mix · assumed demand</span></div></div>
    <label class="traffic-replay__field">Junction<select data-site></select></label>
    <label class="traffic-replay__timeline">Demand at <output data-time>09:24</output><input data-minute type="range" min="0" max="1439" value="564" aria-label="Time of day for modeled demand"></label>
    <p class="traffic-replay__status" data-demand></p>
    <div class="traffic-replay__controls">
      <button type="button" data-vehicles aria-pressed="false">3D vehicles: Off</button>
      <button type="button" data-top>Top view</button><button type="button" data-junction>Junction view</button>
    </div>
    <p class="traffic-replay__source-note" data-status role="status"></p>
    <p class="traffic-replay__provenance">Vehicles follow illustrative paths within mapped road polygons. Demand assumes ideal camera conditions and uses vehicle proportions from the four original UVH runs. Speed and direction are illustrative.</p>
    <a data-dashboard href="?simulation=kanpur">City dashboard</a> · <a data-replay href="?traffic">Observed replays</a>
    <a data-flows href="?traffic=allenganj&flows=1">Directional counts &amp; PCU</a>`;
  document.body.append(panel);
  const $ = (key) => panel.querySelector(`[data-${key}]`);
  const selector = $('site');
  for (const site of sites) selector.add(new Option(site.name, site.id));
  selector.value = byId.has(initialSite) ? initialSite : sites.find((site) => site.observed_replay === 'allenganj').id;
  let layer = null;
  let unregister = null;
  let lastUpdate = 0;
  let elapsed = 0;

  function setCamera(top = false, animate = true) {
    const site = byId.get(selector.value);
    const view = { ...site, distance: 290, heading: top ? 0 : 345, tilt: top ? 0 : 55 };
    engine.cameraRig.setView(codec.fromGeo(view), { animate });
  }

  function setVehicles(enabled) {
    if (enabled) {
      layer = new TrafficReplayLayer(engine.scene, engine.cityConfig);
      layer.group.name = 'kanpur-synthetic-vehicles';
      lastUpdate = performance.now();
      unregister = engine.registerTween(() => {
        const now = performance.now();
        if (now - lastUpdate < 1000 / 30) return false;
        elapsed = (elapsed + Math.min(now - lastUpdate, 100)) % LOOP_MS;
        lastUpdate = now;
        layer.update(elapsed);
        return true;
      });
    } else {
      unregister?.();
      unregister = null;
      layer?.dispose();
      layer = null;
    }
    render();
  }

  function render() {
    const site = byId.get(selector.value);
    const minute = Number($('minute').value);
    const estimate = estimateJunction(site, data.class_mix, minute);
    const paths = routes.sites[site.id] ?? [];
    $('time').textContent = formatSimulatedTime(minute);
    $('demand').textContent = `${estimate.flow_per_hour.toLocaleString('en-IN')} modeled passages / hour`;
    $('vehicles').disabled = !paths.length;
    $('vehicles').setAttribute('aria-pressed', String(Boolean(layer)));
    $('vehicles').textContent = `3D vehicles: ${layer ? 'On' : 'Off'}`;
    $('status').textContent = paths.length ? `${paths.length} illustrative driving paths at this junction` : 'No suitable road paths are available at this junction.';
    $('replay').href = site.observed_replay ? `?traffic=${encodeURIComponent(site.observed_replay)}` : '?traffic';
    $('flows').hidden = site.observed_replay !== 'allenganj';
    if (layer) {
      elapsed = 0;
      layer.load(makeSyntheticVehicleRun(estimate, paths, data.class_mix, origin));
    }
    engine.scheduler.markDirty();
  }

  selector.addEventListener('change', () => {
    setCamera();
    if (!routes.sites[selector.value]?.length && layer) setVehicles(false);
    else render();
  });
  $('minute').addEventListener('change', render);
  $('minute').addEventListener('input', () => { $('time').textContent = formatSimulatedTime(Number($('minute').value)); });
  $('vehicles').addEventListener('click', () => setVehicles(!layer));
  $('top').addEventListener('click', () => setCamera(true));
  $('junction').addEventListener('click', () => setCamera());
  setCamera(false, false);
  render();
}
