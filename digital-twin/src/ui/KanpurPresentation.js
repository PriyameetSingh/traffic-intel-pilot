import { Group, Vector3 } from 'three';
import { makeViewCodec } from '../embed/viewParam.js';
import { citySnapshot, formatSimulatedTime, FLOW_BANDS } from '../controllers/CityTrafficSimulation.js';
import { LOOP_MS, makeSyntheticVehicleRun } from '../controllers/SyntheticVehicleRun.js';
import { TrafficReplayLayer } from '../layers/TrafficReplayLayer.js';
import { CityVehicleLayer } from '../layers/CityVehicleLayer.js';
import mountTrafficReplay from './TrafficReplayView.js';
import { mountFlows } from './ApproachFlowView.js';
import { junctionInspector } from './JunctionInspector.js';
import { closureView } from './ClosureView.js';
import { mountPresenter } from './Presenter.js';

const labels = {
  cameras: 'Cameras', allenganj: 'Allenganj', 'iitk-gate': 'IIT Gate', closure: 'What if · Road closure',
  count: 'Counts', pcu: 'PCU', turns: 'Turning movements', city: 'Demo flows', cars: 'Vehicles',
};
const number = n => n.toLocaleString('en-IN');

function initialMode(params) {
  if (params.get('simulation') === 'closure') return 'closure';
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
  nav.setAttribute('aria-label','Kanpur map controls');
  document.querySelector('.brand .logo').textContent = 'VMS';
  document.querySelector('.brand').title = 'Kanpur Digital Twin';
  nav.innerHTML = Object.entries({'2d':'2D', '3d':'3D', reset:'Reset'}).map(
    ([id, label]) => `<button class="navbtn" data-mode="${id}">${label}</button>`).join('');
  nav.insertAdjacentHTML('afterbegin','<button class="navbtn" data-layers aria-expanded="true" aria-controls="kt-sidebar">Layers</button>');
  const sidebar = document.createElement('aside');
  sidebar.id = 'kt-sidebar';
  const section = (title, ids) => `<section><h3>${title}</h3><div>${ids.map(id =>
    `<button data-mode="${id}">${labels[id]}</button>`).join('')}</div></section>`;
  sidebar.innerHTML = `<header class="kt-overview" aria-label="Network coverage"></header>
  <nav aria-label="Map layers">
    ${section('City map', ['cameras','city','cars'])}
    ${section('Recorded junctions', ['allenganj','iitk-gate'])}
    ${section('Allenganj survey · provisional', ['count','pcu','turns'])}
    <button data-mode="closure">${labels.closure}</button>
  </nav>`;
  const timeline = document.createElement('section');
  timeline.className = 'kt-day';
  timeline.hidden = true;
  timeline.innerHTML = `
    <div><button data-clock aria-pressed="false">▶ Play day</button>
      <span class="kt-clock"><small>SIMULATED</small><output data-time></output></span>
      <select data-rate-day aria-label="Simulated day duration">
        <option value="120">2 min / day</option><option value="60" selected>1 min / day</option>
        <option value="30">30 sec / day</option>
      </select>
      <button data-at="540">Morning</button><button data-at="780">Midday</button><button data-at="1080">Evening</button>
    </div>
    <input type="range" min="0" max="1439" value="564" data-minute aria-label="Simulated time of day">
    <div class="kt-ticks"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div>`;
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
      <div data-summary-metric>
      <h2 data-title></h2>
      <strong data-flow></strong> passages / hour
      <p data-bands></p>
      <div class="kt-scale" data-scale><i></i><i></i><i></i></div>
      <div class="kt-ticks">Assumed capacity <span>70% busy · 90% high</span></div>
      </div>
      <section data-network>
        <label><input type="checkbox" data-motion checked> Moving vehicles</label>
        <label><input type="checkbox" data-load> Road congestion</label>
        <label><input type="checkbox" data-circles> Junction estimates</label>
        <p data-speed></p>
      </section>
      <label data-local-time>Time of day · <output></output>
        <input type="range" min="0" max="1439" value="564" data-local-minute>
      </label>
      <details><summary>Vehicle mix & assumptions</summary>
        <div data-mix></div>
        <p>Class shares from four recorded UVH runs. Demand and daily peaks are illustrative. Busy starts at 70% and high at 90% of an assumed 2,400 passages/hour per junction. A trip may pass multiple sites.</p>
      </details>
    </section>
    <select aria-label="Find junction" data-find></select>
    <p data-note role="status"></p>
    `;
  const pins = document.createElement('div');
  pins.className = 'kt-pins';
  document.body.append(pins, sidebar, timeline);
  const get = name => panel.querySelector('[data-' + name + ']') ?? timeline.querySelector('[data-' + name + ']');
  get('note').textContent = 'Loading camera locations…';
  const data = await json('simulation/kanpur-ideal-demo');
  const inspect = junctionInspector(sidebar, data.class_mix, (id,site) => switchMode(id,true,site));
  sidebar.append(panel);
  const present = mountPresenter(nav, id => {
    if (sidebar.hidden) nav.querySelector('[data-layers]').click();
    if (id === 'city') {
      get('minute').value = '1080';
      get('load').checked = true;
      get('motion').checked = true;
      get('circles').checked = false;
    }
    if (id === 'cameras') get('recorded').checked = false;
    if (id === 'cameras') warmReplays();
    switchMode(id);
  });
  let snapshot = citySnapshot(data, 564);
  const sites = snapshot.junctions;
  sidebar.querySelector('.kt-overview').innerHTML = [
    [sites.length,'Mapped sites'],[sites.filter(s => s.observed_replay).length,'Replay sites'],
    [snapshot.unmapped,'Unmapped']
  ].map(([n, label]) => `<div><b>${n}</b>${label}</div>`).join('');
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
  let closure;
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
    const inset = innerWidth > 700 ? (sidebar.hidden ? 0 : 304) - (panel.hidden && mode !== 'closure' ? 390 : 0) : 0;
    camera.setViewOffset(innerWidth, innerHeight, -inset/2, timeline.hidden ? -24 : 30, innerWidth, innerHeight);
    scheduler.markDirty();
    project();
  }
  function fly(view, animate = true) {
    rig.setView({...view, ...(flat && {headingDeg:0, tiltDeg:0})}, {
      animate:animate && !matchMedia('(prefers-reduced-motion: reduce)').matches,
      cinematic:true,
    });
    scheduler.markDirty();
    project();
  }
  function fit(animate) {
    overview = true;
    focused = null;
    const aspect = Math.max(.5, (innerWidth - (innerWidth>700 ? 330 : 0))/innerHeight);
    const distance = Math.max(z.span, x.span/aspect) * (mode === 'city' ? 2.12 : 1.65);
    fly({x:x.center, z:z.center, distance, headingDeg:0, tiltDeg:27}, animate);
  }
  window.addEventListener('resize', () => {
    frame();
    if (overview) fit(false);
  });
  rig.orbit.addEventListener('start', () => { overview = false; });
  function highlight() {
    present(mode);
    for (const button of document.querySelectorAll('.topnav [data-mode], #kt-sidebar [data-mode]')) {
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
    if (mode === 'cameras') inspect(site,mode,Number(get('minute').value));
    else renderDemand();
    fly(codec.fromGeo({...site, distance:mode==='cameras'?750:215, heading:345, tilt:50}));
  }

  function renderDemand() {
    const minute = Number(get('minute').value);
    snapshot = citySnapshot(data, minute);
    const local = snapshot.junctions.find(s => s.id === selected?.id);
    const metric = local ?? snapshot;
    inspect(mode === 'city' ? local : null,mode,minute);
    panel.classList.toggle('kt-focused',Boolean(local) && mode === 'city');
    get('title').textContent = local?.name ?? 'Kanpur · demo flows';
    get('time').textContent = formatSimulatedTime(minute);
    get('local-minute').value = minute;
    get('local-time').querySelector('output').textContent = get('time').textContent;
    get('flow').textContent = number(metric.flow_per_hour);
    Array.from(get('scale').children).forEach((bar,i) => {
      const band = ['flowing','busy','high'][i];
      bar.style.flex = String(snapshot.bands[band]);
      bar.style.background = FLOW_BANDS[band].color;
    });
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
      updateCityNote();
      paintPins();
    }
  }
  function updateCityNote() {
    let note = 'Zoom in or choose a junction to see vehicles. Vehicles loop on individual road segments.';
    if (!get('motion').checked) note = get('circles').checked ? 'Select a junction to inspect its modeled flow.' : 'Select a layer to show simulated traffic.';
    if (get('load').checked) note = 'Road colors use the nearest junction’s modeled demand. Busy starts at 70% of assumed capacity and high at 90%.';
    if (selected && cityTraffic && !cityTraffic.hasRoadNear(codec.fromGeo(selected)))
      note = 'No simulated road within 200 m of this site. Zoom out or choose another junction.';
    if (get('note').textContent !== note) get('note').textContent = note;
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
    showNetwork();
    let last = performance.now();
    stopAnimation = engine.registerTween(() => {
      const now = performance.now();
      if (now-last < 1000/30) return false;
      if (playing) {
        dayMinute = (dayMinute + Math.min(now-last,1000)*1.44/Number(get('rate-day').value)) % 1440;
        if (now-lastDemand >= 450) {
          get('minute').value = Math.floor(dayMinute);
          renderDemand();
          lastDemand = now;
          scheduler.markDirty();
        }
      }
      const distance = rig.getView().distance;
      cityTraffic.roads.material.linewidth = Math.min(7, 3.3 + 1100/distance);
      if (!cityTraffic.group.visible) { last = now; return false; }
      cityTraffic.update((now-last)/1000, camera, distance, innerHeight);
      last = now;
      const speed = cityTraffic.speedFactor;
      const label = speed > 1.05 ? 'Vehicle speed · ' + speed.toFixed(1) + '×' : 'Vehicle speed · 1×';
      if (get('speed').textContent !== label) get('speed').textContent = label;
      return true;
    });
  }
  function showNetwork() {
    if (mode === 'city') updateCityNote();
    if (!cityTraffic) return;
    cityTraffic.group.visible = mode === 'city' && get('motion').checked;
    cityTraffic.roads.visible = mode === 'city' && get('load').checked;
    get('speed').hidden = !cityTraffic.group.visible;
    scheduler.markDirty();
  }
  let playing = false, dayMinute = 0, lastDemand = 0;
  function playDay(enabled) {
    playing = enabled;
    dayMinute = Number(get('minute').value);
    get('clock').textContent = enabled ? 'Ⅱ Pause' : '▶ Play day';
    get('clock').setAttribute('aria-pressed', String(enabled));
  }
  function seekDay(minute) {
    playDay(false);
    get('minute').value = minute;
    renderDemand();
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
  async function loadManifest(site) {
    const id = site.observed_replay;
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
    return manifests.get(id);
  }
  function preparePlayer(id, manifest) {
    const baseUrl = 'data/traffic/' + id;
    let entry = players.get(id);
    if (!entry) {
      const scene = new Group();
      scene.visible = false;
      engine.scene.add(scene);
      entry = {scene};
      players.set(id, entry);
      const replayEngine = Object.create(engine, {scene:{value:scene}});
      entry.ready = mountTrafficReplay({
        engine:replayEngine, manifest, baseUrl, integrated:true,
        onPanel: root => { entry.root = root; root.remove(); },
      }).then(player => { entry.player = player; }).catch(error => {
        entry.root?.remove();
        scene.removeFromParent();
        players.delete(id);
        throw error;
      });
    }
    return entry;
  }
  async function warmReplays() {
    // Reuse the same paused media and track objects when a stop opens.
    for (const id of ['allenganj','iitk-gate']) {
      if (!document.body.classList.contains('kt-touring')) break;
      try { await preparePlayer(id, await loadManifest(recorded(id))).ready; }
      catch { /* Allow the normal view to retry and report any failure. */ }
    }
  }
  async function showRecorded(site, token) {
    const id = site.observed_replay;
    const baseUrl = 'data/traffic/' + id;
    const manifest = await loadManifest(site);
    if (token !== generation) return;
    if (focused !== site.id || rig.getView().distance > 400) fly(codec.fromGeo(manifest.default_view));
    focused = site.id;
    if (mode === id) {
      // Keep each clip, timeline and all its scene objects together, even
      // if a different layer is selected while the first run is loading.
      const entry = preparePlayer(id, manifest);
      entry.scene.visible = true;
      if (!entry.root.isConnected) document.body.append(entry.root);
      await entry.ready;
      if (token === generation && document.body.classList.contains('kt-touring')) {
        const videos = [...entry.root.querySelectorAll('video[src]')];
        const start = () => {
          if (token !== generation || !document.body.classList.contains('kt-touring')) return;
          if (videos.length && videos.every(v => v.readyState >= 2) && !entry.player.playing)
            entry.root.querySelector('[data-play]').click();
        };
        for (const v of videos) if (v.readyState < 2) v.addEventListener('loadeddata', start, {once:true});
        start();
      }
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

  async function switchMode(next, animate = true, target = null) {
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
    closure?.hide();
    stopAnimation = null;
    if (vehicles) vehicles.group.visible = false;
    playDay(false);
    timeline.hidden = mode !== 'city';
    get('local-time').hidden = mode !== 'cars';
    showNetwork();
    highlight();
    overview = false;
    pins.hidden = mode !== 'cameras' && !(mode === 'city' && get('circles').checked);
    panel.hidden = !['city','cameras','cars'].includes(mode);
    get('network').hidden = mode !== 'city';
    get('registry').hidden = mode !== 'cameras';
    get('scenario').hidden = mode === 'cameras';
    inspect(null);
    sidebar.scrollTop = 0;
    frame();
    try {
      if (mode === 'closure') {
        selected = recorded('allenganj');
        focused = null;
        if (!closure) {
          const center = codec.fromGeo(selected);
          const neighbors = sites.map((site,i) => ({site, d:Math.hypot(points[i].x-center.x,points[i].z-center.z)}))
            .filter(item => item.site.id !== selected.id).sort((a,b) => a.d-b.d).slice(0,2);
          closure = closureView(engine,sidebar,selected,data.class_mix,neighbors.map(item => item.site));
        }
        stopAnimation = closure.start();
        fly({x:796,z:3908,distance:145,headingDeg:0,tiltDeg:32},animate);
        return;
      }
      if (mode === 'city' || mode === 'cameras') {
        selected = null;
        directory();
        if (mode === 'city') renderDemand();
        else {
          get('coverage').innerHTML = '<i></i> Registered <i></i> With replay';
          get('note').textContent = 'Select a site to inspect it. Orange pins open recorded footage.';
          paintPins();
        }
        if (target) choose(target);
        else fit(animate);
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
      inspect(selected,mode,Number(get('minute').value));
      await showRecorded(selected, token);
    } catch (error) {
      if (token !== generation) return;
      panel.hidden = false;
      get('scenario').hidden = true;
      get('note').textContent = error.message + ' Select another layer or retry.';
    }
  }

  get('recorded').onchange = () => { directory(); project(); };
  get('circles').onchange = () => { pins.hidden = !get('circles').checked; project(); updateCityNote(); };
  get('find').onchange = event => choose(byId(event.target.value));
  get('minute').oninput = event => seekDay(event.target.value);
  get('local-minute').oninput = event => seekDay(event.target.value);
  get('clock').onclick = () => playDay(!playing);
  timeline.querySelectorAll('[data-at]').forEach(button => {
    button.onclick = () => seekDay(button.dataset.at);
  });
  get('motion').onchange = get('load').onchange = showNetwork;
  nav.querySelector('[data-layers]').onclick = event => {
    sidebar.hidden = !sidebar.hidden;
    event.currentTarget.setAttribute('aria-expanded',String(!sidebar.hidden));
    frame();
  };
  nav.onclick = sidebar.querySelector('nav').onclick = event => {
    const id = event.target.dataset.mode;
    if (!id) return;
    if (id === '2d' || id === '3d') {
      flat = id === '2d';
      rig.orbit.enableRotate = !flat;
      fly({...rig.getView(), tiltDeg:overview?27:55});
      highlight();
    } else if (id === 'reset') {
      present('reset');
      flat = false;
      rig.orbit.enableRotate = true;
      get('minute').value = '564';
      get('recorded').checked = false;
      get('circles').checked = false;
      get('motion').checked = true;
      get('load').checked = false;
      get('rate-day').value = '60';
      if (sidebar.hidden) nav.querySelector('[data-layers]').click();
      switchMode('cameras', false);
    } else switchMode(id);
  };
  await switchMode(initialMode(params), false);
}
