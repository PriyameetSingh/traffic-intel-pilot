import { Group, Vector3 } from 'three';
import { makeViewCodec } from '../embed/viewParam.js';
import { citySnapshot, formatSimulatedTime, FLOW_BANDS } from '../controllers/CityTrafficSimulation.js';
import { LOOP_MS, makeSyntheticVehicleRun } from '../controllers/SyntheticVehicleRun.js';
import { TrafficReplayLayer } from '../layers/TrafficReplayLayer.js';
import { CityVehicleLayer } from '../layers/CityVehicleLayer.js';
import mountTrafficReplay from './TrafficReplayView.js';
import { mountFlows } from './ApproachFlowView.js';

const labels = {
  cameras: 'Cameras', allenganj: 'Allenganj', 'iitk-gate': 'IIT Gate',
  count: 'Counts', pcu: 'PCU', turns: 'Turning movements', city: 'Demo flows', cars: 'Vehicles',
};
const number = n => n.toLocaleString('en-IN');

function initialMode(params) {
  if (params.get('simulation') === '3d') return 'cars';
  if (params.get('simulation') === 'kanpur') return 'city';
  if (params.get('traffic') === 'iitk-gate') return 'iitk-gate';
  if (params.get('traffic') !== 'allenganj') return 'cameras';
  if (params.get('flows') !== '1') return 'allenganj';
  return params.get('turns') === '1' ? 'turns' : 'count';
}

async function json(path) {
  const response = await fetch('data/' + path + '.json');
  if (!response.ok) throw Error(path + ' unavailable');
  return response.json();
}

export async function mountKanpurPresentation(engine, params) {
  const nav = document.querySelector('.topnav');
  nav.innerHTML = Object.entries({'2d':'2D', '3d':'3D', ...labels, reset:'Reset'}).map(
    ([id, label]) => `<button class="navbtn" data-mode="${id}">${label}</button>`).join('');
  const panel = document.createElement('aside');
  panel.className = 'kt-key';
  panel.innerHTML = `
    <section data-registry>
      <h2>Camera locations</h2>
      <p data-coverage></p>
      <label><input type="checkbox" data-recorded> Recorded junctions only</label>
    </section>
    <section data-scenario hidden>
      <small>SIMULATED · ASSUMED DEMAND</small>
      <h2 data-title></h2>
      <strong data-flow></strong> passages / hour
      <p data-bands></p>
      <section data-network>
        <label><input type="checkbox" data-circles> Show junction estimates</label>
        <p data-speed></p>
      </section>
      <label>Time of day · <output data-time></output>
        <input type="range" min="0" max="1439" value="564" data-minute>
      </label>
      <details><summary>Vehicle mix & assumptions</summary>
        <div data-mix></div>
        <p>Class shares from four recorded UVH runs. Demand and daily peaks are illustrative. Busy starts at 70% and high at 90% of an assumed 2,400 passages/hour per junction. A trip may pass multiple sites.</p>
      </details>
    </section>
    <select aria-label="Find junction" data-find></select>
    <p data-note role="status"></p>
    <button data-drive hidden>Simulate vehicles here</button>`;
  const pins = document.createElement('div');
  pins.className = 'kt-pins';
  document.body.append(pins, panel);
  const get = name => panel.querySelector('[data-' + name + ']');
  get('note').textContent = 'Loading camera locations…';
  const data = await json('simulation/kanpur-ideal-demo');
  let snapshot = citySnapshot(data, 564);
  const sites = snapshot.junctions;
  const byId = id => sites.find(s => s.id === id);
  const recorded = id => sites.find(s => s.observed_replay === id);
  const { camera, cameraRig: rig, scheduler, cityConfig: { origin } } = engine;
  const codec = makeViewCodec(origin);
  const points = sites.map(site => codec.fromGeo(site));
  const bounds = axis => {
    const values = points.map(p => p[axis]);
    const min = Math.min(...values), max = Math.max(...values);
    return { center:(min + max)/2, span:max - min };
  };
  const x = bounds('x'), z = bounds('z');
  rig.orbit.maxDistance = 48000;
  engine.fog.near = 32000;
  engine.fog.far = 57000;
  let flat = false, mode, selected = byId(params.get('site')), generation = 0;
  let survey, vehicles, routes, cityTraffic, stopAnimation, focused, overview = true;
  const players = new Map();
  const pinsBySite = sites.map((site, i) => {
    const button = document.createElement('button');
    if (site.observed_replay) button.dataset.replay = site.observed_replay;
    button.onclick = () => choose(site);
    pins.append(button);
    return {button, point:new Vector3(points[i].x, 3, points[i].z)};
  });

  const screen = new Vector3();
  function project() {
    if (pins.hidden) return;
    camera.updateMatrixWorld();
    for (const {button, point} of pinsBySite) {
      screen.copy(point).project(camera);
      button.hidden = screen.z > 1 || screen.z < -1 || Math.abs(screen.x)>1 || Math.abs(screen.y)>1 ||
        (mode === 'cameras' && get('recorded').checked && !button.dataset.replay);
      if (!button.hidden) button.style.transform =
        `translate(${(1+screen.x)*innerWidth/2}px,${(1-screen.y)*innerHeight/2}px)`;
    }
  }
  rig.orbit.addEventListener('change', project);

  function frame() {
    const inset = innerWidth > 700 ? (panel.hidden ? -390 : 295) : 0;
    camera.setViewOffset(innerWidth, innerHeight, -inset/2, -24, innerWidth, innerHeight);
    scheduler.markDirty();
    project();
  }
  function fly(view, animate = true) {
    rig.setView({...view, ...(flat && {headingDeg:0, tiltDeg:0})}, {animate});
    scheduler.markDirty();
    project();
  }
  function fit(animate) {
    overview = true;
    focused = null;
    const aspect = Math.max(.5, (innerWidth - (innerWidth>700 ? 330 : 0))/innerHeight);
    const distance = Math.max(z.span, x.span/aspect) * 1.65;
    fly({x:x.center, z:z.center, distance, headingDeg:0, tiltDeg:27}, animate);
  }
  window.addEventListener('resize', () => {
    frame();
    if (overview) fit(false);
  });
  rig.orbit.addEventListener('start', () => { overview = false; });
  function highlight() {
    for (const button of nav.children) {
      button.setAttribute('aria-pressed', String([mode, flat?'2d':'3d'].includes(button.dataset.mode)));
    }
  }
  function directory() {
    const find = get('find');
    find.replaceChildren(new Option(mode === 'city' ? 'All mapped junctions' : 'Find a junction…', ''));
    for (const site of sites) {
      if (mode === 'cameras' && get('recorded').checked && !site.observed_replay) continue;
      find.add(new Option(site.name + (site.observed_replay ? ' · replay' : ''), site.id));
    }
    find.value = selected?.id ?? '';
  }
  function choose(site) {
    if (!site) return switchMode(mode);
    if (mode === 'cameras' && site.observed_replay) return switchMode(site.observed_replay);
    selected = site;
    overview = false;
    focused = site.id;
    get('find').value = site.id;
    get('drive').hidden = mode !== 'cameras';
    if (mode === 'cameras') get('note').textContent = site.name + ' · Registered location. No recording available.';
    else renderDemand();
    fly(codec.fromGeo({...site, distance:mode==='cameras'?750:215, heading:345, tilt:50}));
  }

  function renderDemand() {
    const minute = Number(get('minute').value);
    snapshot = citySnapshot(data, minute);
    const local = snapshot.junctions.find(s => s.id === selected?.id);
    const metric = local ?? snapshot;
    get('title').textContent = local?.name ?? 'Kanpur · demo flows';
    get('time').textContent = formatSimulatedTime(minute);
    get('flow').textContent = number(metric.flow_per_hour);
    get('mix').replaceChildren(...metric.class_volumes.map(entry => {
      const row = document.createElement('div');
      row.textContent = entry.label;
      const value = document.createElement('b');
      value.textContent = number(entry.volume);
      row.append(value);
      return row;
    }));
    get('bands').replaceChildren(...Object.entries(snapshot.bands).map(([id,count]) => {
      const label = document.createElement('span');
      label.style.color = FLOW_BANDS[id].color;
      label.textContent = count + ' ' + ({flowing:'low',busy:'busy',high:'high'})[id];
      return label;
    }));
    if (mode === 'cars' && vehicles) {
      const paths = routes.sites[local.id] ?? [];
      vehicles.load(makeSyntheticVehicleRun(local, paths, data.class_mix, origin));
      get('note').textContent = paths.length ? 'Illustrative paths and speeds · simulated vehicles' : 'No mapped driving paths here.';
    } else if (mode === 'city') {
      cityTraffic?.setDemand(snapshot);
      get('note').textContent = local && cityTraffic && !cityTraffic.hasRoadNear(codec.fromGeo(local))
        ? 'No simulated road within 200 m of this site. Zoom out or choose another junction.'
        : 'Zoom in or choose a junction to see vehicles. Moving marks show modeled load. Vehicles loop on individual road segments.';
      paintPins();
    }
  }
  async function animateCity(token) {
    if (!cityTraffic) {
      get('speed').textContent = 'Loading road paths…';
      const network = await json('simulation/kanpur-city-routes');
      if (token !== generation) return;
      if (network.schema_version !== 1 || network.origin.lat !== origin.lat || network.origin.lon !== origin.lon)
        throw Error('Incompatible city routes.');
      cityTraffic = new CityVehicleLayer(engine.scene, network.roads, points, data.class_mix);
    }
    renderDemand();
    cityTraffic.group.visible = true;
    let last = performance.now();
    stopAnimation = engine.registerTween(() => {
      const now = performance.now();
      if (now-last < 1000/30) return false;
      cityTraffic.update((now-last)/1000, camera, rig.getView().distance, innerHeight);
      last = now;
      const speed = cityTraffic.speedFactor;
      const label = speed > 1.05 ? 'Map playback · ' + speed.toFixed(1) + '×' : 'Map playback · 1×';
      if (get('speed').textContent !== label) get('speed').textContent = label;
      return true;
    });
  }
  function paintPins() {
    pins.classList.toggle('is-demo', mode === 'city');
    pinsBySite.forEach(({button},i) => {
      const site = snapshot.junctions[i];
      const name = labels[site.observed_replay] ?? site.name;
      button.style.setProperty('--pin', mode==='city' ? site.color : '');
      button.style.setProperty('--size', (7 + 16 * site.load_ratio) + 'px');
      button.setAttribute('aria-label', mode==='city' ? name + ' · ' + number(site.flow_per_hour) + '/h' : name);
    });
    project();
  }
  const manifests = new Map();
  async function showRecorded(site, token) {
    const id = site.observed_replay;
    const baseUrl = 'data/traffic/' + id;
    if (!manifests.has(id)) {
      const manifest = await json('traffic/' + id + '/manifest');
      if (id === 'iitk-gate') {
        manifest.runs = manifest.runs?.filter(r => r.camera === 'IIT GATE TIRAHA _BOX2');
        manifest.junction_replays = [];
      }
      if (manifest.schema_version !== 'iitk-traffic-replay-v1' || !manifest.runs?.length ||
          manifest.status === 'calibration_rejected') throw Error('No usable replay at this junction.');
      manifests.set(id, manifest);
    }
    if (token !== generation) return;
    const manifest = manifests.get(id);
    if (focused !== site.id) fly(codec.fromGeo(manifest.default_view));
    focused = site.id;
    if (mode === id) {
      // Keep each clip, timeline and all its scene objects together, even
      // if a different layer is selected while the first run is loading.
      let entry = players.get(id);
      if (!entry) {
        const scene = new Group();
        engine.scene.add(scene);
        entry = {scene};
        players.set(id, entry);
        const replayEngine = Object.create(engine, {scene:{value:scene}});
        entry.ready = mountTrafficReplay({
          engine:replayEngine, manifest, baseUrl, integrated:true,
          onPanel: root => { entry.root = root; },
        }).then(player => { entry.player = player; }).catch(error => {
          entry.root?.remove();
          scene.removeFromParent();
          players.delete(id);
          throw error;
        });
      }
      entry.scene.visible = true;
      if (!entry.root.isConnected) document.body.append(entry.root);
      await entry.ready;
    } else {
      if (!survey) {
        survey = mountFlows(engine, baseUrl, {integrated:true}).then(view => {
          view.show(null);
          view.root.querySelector('[data-metric]').addEventListener('change', event => {
            mode = event.target.value;
            highlight();
          });
          return view;
        }).catch(error => { survey = null; throw error; });
      }
      const view = await survey;
      if (token === generation) view.show(mode);
    }
  }

  async function switchMode(next, animate = true) {
    const token = ++generation;
    mode = next;
    for (const [id, entry] of players) {
      if (id === next) continue;
      entry.player?.pause();
      entry.scene.visible = false;
      entry.root.remove();
    }
    survey?.then(view => view.show(null), () => {});
    stopAnimation?.();
    stopAnimation = null;
    if (vehicles) vehicles.group.visible = false;
    if (cityTraffic) cityTraffic.group.visible = false;
    highlight();
    overview = false;
    pins.hidden = mode !== 'cameras' && !(mode === 'city' && get('circles').checked);
    panel.hidden = !['city','cameras','cars'].includes(mode);
    get('network').hidden = mode !== 'city';
    get('registry').hidden = mode !== 'cameras';
    get('scenario').hidden = mode === 'cameras';
    get('drive').hidden = true;
    frame();
    try {
      if (mode === 'city' || mode === 'cameras') {
        selected = null;
        directory();
        if (mode === 'city') renderDemand();
        else {
          get('coverage').textContent = sites.length + ' mapped · ' + snapshot.unmapped + ' without coordinates';
          get('note').textContent = 'Orange pins open recorded junctions. Blue pins show registered locations.';
          paintPins();
        }
        fit(animate);
        if (mode === 'city') await animateCity(token);
        return;
      }
      if (mode === 'cars') {
        selected ??= recorded('allenganj');
        directory();
        get('note').textContent = 'Loading illustrative routes…';
        routes ??= await json('simulation/kanpur-vehicle-routes');
        if (token !== generation) return;
        if (routes.schema_version !== 1 || routes.origin.lat !== origin.lat || routes.origin.lon !== origin.lon)
          throw Error('Incompatible vehicle routes.');
        vehicles ??= new TrafficReplayLayer(engine.scene, engine.cityConfig);
        vehicles.group.visible = true;
        vehicles.group.name = 'kanpur-synthetic-vehicles';
        const start = performance.now();
        let last = 0;
        stopAnimation = engine.registerTween(() => {
          const now = performance.now();
          if (now-last < 1000/30) return false;
          last = now;
          vehicles.update((now-start)%LOOP_MS);
          return true;
        });
        choose(selected);
        return;
      }
      selected = recorded(mode) ?? recorded('allenganj');
      await showRecorded(selected, token);
    } catch (error) {
      if (token !== generation) return;
      panel.hidden = false;
      get('scenario').hidden = true;
      get('note').textContent = error.message + ' Select another layer or retry.';
    }
  }

  get('recorded').onchange = () => { directory(); project(); };
  get('circles').onchange = () => { pins.hidden = !get('circles').checked; project(); };
  get('find').onchange = event => choose(byId(event.target.value));
  get('drive').onclick = () => switchMode('cars');
  get('minute').oninput = renderDemand;
  nav.onclick = event => {
    const id = event.target.dataset.mode;
    if (!id) return;
    if (id === '2d' || id === '3d') {
      flat = id === '2d';
      rig.orbit.enableRotate = !flat;
      fly({...rig.getView(), tiltDeg:overview?27:55});
      highlight();
    } else if (id === 'reset') {
      flat = false;
      rig.orbit.enableRotate = true;
      get('minute').value = '564';
      get('recorded').checked = false;
      get('circles').checked = false;
      switchMode('cameras', false);
    } else switchMode(id);
  };
  await switchMode(initialMode(params), false);
}
