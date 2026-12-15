import './city-traffic-simulation.css';
import './kanpur-presentation.css';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { setTopbarCity } from './Topbar.js';
import {
  CLASS_LABELS, CLASS_COLORS, FLOW_BANDS,
  citySnapshot, cityDailySeries, dailyDemandFactor, formatSimulatedTime, wrapMinute,
} from '../controllers/CityTrafficSimulation.js';

const number = new Intl.NumberFormat('en-IN');
const SPEEDS = [60, 240, 960];
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));
function make(tag, className, text) {
  const element = document.createElement(tag);
  if (className) element.className = className;
  if (text !== undefined) element.textContent = text;
  return element;
}

/** Full-page, separate concept mode. No observed run is coupled to this clock. */
export async function mountCityTrafficSimulation({ baseUrl = 'data/simulation', fetchImpl = fetch, recorded = false, offlineMap = false, initialSite } = {}) {
  const root = make('main', 'city-simulation');
  root.append(make('p', 'city-simulation__loading', recorded ? 'Loading Kanpur camera locations…' : 'Loading Kanpur simulation…'));
  document.body.append(root);
  document.body.classList.add('is-city-simulation');
  setTopbarCity(recorded ? 'Camera map' : 'City simulation');
  const abort = new AbortController();
  let map = null;
  let disposeView = () => {};

  try {
    const response = await fetchImpl(`${baseUrl}/kanpur-ideal-demo.json`, { cache: 'no-store', signal: abort.signal });
    if (!response.ok) throw new Error(`Scenario data returned HTTP ${response.status}`);
    const data = await response.json();
    if (data.schema_version !== 'kanpur-synthetic-traffic-v1' || data.status !== 'synthetic_demo_not_observed') {
      throw new Error('Unsupported scenario data. No observed data is substituted.');
    }
    ({ map, dispose: disposeView } = buildDashboard(root, data, { recorded, offlineMap, initialSite, fetchImpl }));
  } catch (error) {
    if (error.name === 'AbortError') return { dispose() {} };
    root.replaceChildren();
    const panel = make('section', 'city-simulation__error');
    panel.append(make('h1', '', 'The synthetic scenario could not load'), make('p', '', error.message));
    const retry = make('a', 'city-simulation__button', 'Try again');
    retry.href = location.search || '?';
    const note = make('p', 'city-simulation__muted', 'Check the local scenario file, then retry. The observed UVH replays are unaffected.');
    panel.append(note, retry);
    root.append(panel);
  }

  return {
    dispose() {
      abort.abort();
      disposeView();
      map?.remove();
      root.remove();
      document.body.classList.remove('is-city-simulation');
    },
  };
}

function buildDashboard(root, data, { recorded, offlineMap, initialSite, fetchImpl }) {
  let minute = 9 * 60 + 24;
  let speed = 240;
  let playing = false;
  let frame = null;
  let lastTime = null;
  let lastRenderedMinute = null;
  let selectedId = data.sites.find((site) => site.observed_replay === 'allenganj')?.id ?? data.sites.find((site) => site.lat !== null)?.id;
  let filter = '';
  if (data.sites.some(site => site.id === initialSite && site.lat !== null)) selectedId = initialSite;
  const markers = new Map();
  const initial = citySnapshot(data, minute);
  const daily = cityDailySeries(data);
  const abort = new AbortController();
  const { signal } = abort;

  root.innerHTML = `
    <header class="city-simulation__header">
      <div class="city-simulation__identity">
        <span class="city-simulation__city-mark" aria-hidden="true">K</span>
        <div><p class="city-simulation__eyebrow">KANPUR · CITYWIDE CONCEPT</p><h1>Traffic intelligence</h1></div>
      </div>
      <p class="city-simulation__purpose">A citywide operational view, grounded in UVH vehicle mix.<br><strong>Assumed conditions. Illustrative demand. Not live monitoring.</strong></p>
      <div class="city-simulation__header-actions"><span class="city-simulation__demo-badge">SYNTHETIC DEMO</span><button type="button" class="city-simulation__text-button" data-assumptions>Model &amp; sources ↗</button><a class="city-simulation__text-button" href="?traffic">Observed replays</a></div>
    </header>
    <div class="city-simulation__workspace">
      <aside class="city-simulation__overview" aria-label="Synthetic network overview">
        <section class="city-simulation__panel">
          <div class="city-simulation__section-heading"><h2>Network snapshot</h2><span class="city-simulation__ideal">IDEAL</span></div>
          <div class="city-simulation__headline-stat"><strong data-mapped>${initial.mapped}</strong><span>mapped camera locations<span>of ${data.sites.length} supplied sites</span></span></div>
          <dl class="city-simulation__stats">
            <div><dt>Camera availability</dt><dd>100%<small>assumed</small></dd></div>
            <div><dt>High modeled load</dt><dd data-high>${initial.bands.high}<small>locations</small></dd></div>
          </dl>
          <div class="city-simulation__assumption"><span class="city-simulation__status-dot"></span><div>Ideal capture conditions<span>Clear views · stable calibration · full detections</span></div></div>
        </section>
        <section class="city-simulation__panel city-simulation__mix-panel">
          <div class="city-simulation__section-heading"><h2>UVH vehicle mix</h2><span>4 source runs</span></div>
          <p class="city-simulation__section-note">Observed class proportions.<br>Scenario volumes, not counted vehicles.</p>
          <div class="city-simulation__mix" data-global-mix></div>
          <span class="city-simulation__source-label">IITK BOX2 + ALLENGANJ FIXED CAMERAS</span>
        </section>
        <button class="city-simulation__unlocated" type="button" data-unlocated><strong>${data.sites.length - initial.mapped}</strong><span>locations awaiting coordinates<small>View missing locations ↗</small></span></button>
      </aside>
      <section class="city-simulation__map-panel" aria-label="Junction scenario map">
        <div class="city-simulation__map-toolbar"><div><h2>City network</h2><span><i></i> ${initial.mapped} mapped locations · synthetic status</span></div><label class="city-simulation__search"><span aria-hidden="true">⌕</span><input type="search" data-search placeholder="Find a junction…" aria-label="Find a camera location" autocomplete="off"></label><button type="button" class="city-simulation__icon-button" data-fit title="Show all mapped locations" aria-label="Show all mapped locations">⛶</button><a class="city-simulation__3d-link" data-3d-link href="?simulation=3d">Open 3D traffic</a></div>
        <div class="city-simulation__map-stage">
          <div id="kanpurSimulationMap" class="city-simulation__map" aria-label="Mapped synthetic camera locations"></div>
          <div class="city-simulation__map-caption"><span>ASSUMED CAPTURE CONDITIONS</span><strong>A network view of every supplied coordinate.</strong><small>Positions are supplied camera locations, not live detections.</small></div>
          <div class="city-simulation__legend" aria-label="Model load legend"><span><i style="--legend-color:${FLOW_BANDS.flowing.color}"></i>&lt;70%</span><span><i style="--legend-color:${FLOW_BANDS.busy.color}"></i>70–90%</span><span><i style="--legend-color:${FLOW_BANDS.high.color}"></i>≥90%</span><small>of assumed capacity</small></div>
          <div class="city-simulation__tooltip-hint">Select a location to inspect its estimate ↗</div>
        </div>
        <div class="city-simulation__timeline">
          <button type="button" class="city-simulation__play" data-play aria-label="Play simulation">▶</button>
          <div class="city-simulation__clock"><span>SIMULATED DAY</span><strong data-clock>${formatSimulatedTime(minute)}</strong></div>
          <div class="city-simulation__scrubber"><input data-time type="range" min="0" max="1439" step="1" value="${minute}" aria-label="Simulated time of day"><div class="city-simulation__time-ticks"><span>00:00</span><span>06:00</span><span>12:00</span><span>18:00</span><span>24:00</span></div></div>
          <label class="city-simulation__speed">Speed<select data-speed aria-label="Simulation speed">${SPEEDS.map((value) => `<option value="${value}" ${value === speed ? 'selected' : ''}>${value}×</option>`).join('')}</select></label>
        </div>
      </section>
      <aside class="city-simulation__inspector" aria-label="Selected junction estimate" aria-live="polite">
        <section class="city-simulation__panel city-simulation__location-panel">
          <div class="city-simulation__section-heading"><span class="city-simulation__eyebrow">SELECTED LOCATION</span><span data-location-index></span></div>
          <h2 data-location-name></h2><p class="city-simulation__coordinates" data-coordinates></p>
          <span class="city-simulation__location-tag" data-band></span>
          <div class="city-simulation__flow"><strong data-flow></strong><span>modeled passages / hour</span></div>
          <div class="city-simulation__load-label"><span>Estimated demand</span><span data-capacity></span></div><div class="city-simulation__load-track"><div data-load></div></div>
          <p class="city-simulation__load-note">Demand ÷ ${number.format(data.assumptions.capacity_per_hour)}/h assumed capacity. No site-specific capacity study.</p>
          <div class="city-simulation__local-mix" data-local-mix></div>
          <p class="city-simulation__provenance">Projected using aggregate UVH class proportions. No measured count or trajectory is assigned to this junction.</p>
          <a class="city-simulation__replay-link" data-replay-link hidden>Open observed UVH replay <span>↗</span></a>
        </section>
        <section class="city-simulation__panel city-simulation__directory-panel">
          <div class="city-simulation__section-heading"><h2>Camera directory</h2><span data-directory-count></span></div>
          <div class="city-simulation__directory" data-directory></div>
        </section>
      </aside>
    </div>
    <footer class="city-simulation__footer"><span>CONCEPT VISUALIZATION · NOT LIVE TRAFFIC DATA</span><span>Model: UVH26 class reference + assumed demand · Basemap © OpenStreetMap contributors</span></footer>
    <dialog class="city-simulation__dialog" data-dialog aria-labelledby="simulationModelTitle"><div class="city-simulation__dialog-heading"><div><span class="city-simulation__eyebrow">OPEN ABOUT THE SCENARIO</span><h2 id="simulationModelTitle">Assumptions, not measurements</h2></div><button class="city-simulation__icon-button" type="button" data-close-dialog aria-label="Close model explanation">×</button></div><p>${data.notice}</p><dl><div><dt>Camera conditions</dt><dd>All ${data.sites.length} supplied locations are modeled as online with clear visibility, stable calibration, and complete detections. This is an ideal-capture premise, not a coverage audit.</dd></div><div><dt>Vehicle proportions</dt><dd>Derived from the final class of tracks in four full-duration UVH26 runs: IITK BOX2 and Allenganj BOX1, BOX2, and Box4. The short failed-source preview and all COCO runs are excluded.</dd></div><div><dt>Estimated volumes</dt><dd>Each junction has a deterministic assumed base volume of 700–2,300 passages/hour, varied by an illustrative morning/evening demand curve. UVH tracks per hour are not treated as vehicle counts.</dd></div><div><dt>Load status</dt><dd>Estimated flow is divided by a flat 2,400 passages/hour assumed capacity. Green &lt;70%, amber 70–90%, red ≥90%. These are display bands, not operational congestion or signal performance.</dd></div><div><dt>Two locations off the map</dt><dd><strong>BARADEVI</strong> and <strong>GAUSHALA PRATHAM</strong> were supplied without latitude and longitude. They remain in the source registry without invented estimates.</dd></div></dl><div class="city-simulation__model-sources"><h3>Original UVH sources retained separately</h3>${data.sources.map((source) => `<div><span>${source.run_id}</span><code>${source.camera}</code><span>${number.format(source.tracks)} source tracks · ${(source.duration_ms / 60000).toFixed(1)} min</span></div>`).join('')}</div><p class="city-simulation__section-note">Reproducible fixture: <code>python experiments/digital_twin/build_kanpur_synthetic_demo.py</code></p></dialog>`;

  const $ = (selector) => root.querySelector(selector);
  const controls = make('div', 'kanpur-map-controls');
  controls.innerHTML = '<label><input type="checkbox" data-pins checked> Camera locations</label>' +
    (recorded ? '<label><input type="checkbox" data-replays-only> Recorded junctions only</label>' :
      '<label><input type="checkbox" data-intensity checked> Traffic intensity</label>') +
    (offlineMap ? '<label><input type="checkbox" data-roads> Roads</label><label><input type="checkbox" data-wards> Ward boundaries</label><span data-map-status role="status"></span>' : '');
  $('.city-simulation__map-toolbar').after(controls);
  if (offlineMap) $('.city-simulation__footer span:last-child').textContent = 'Local Kanpur Municipal Corporation map layers';
  if (recorded) {
    root.classList.add('kanpur-recorded-map');
    $('.city-simulation__eyebrow').textContent = 'KANPUR · CAMERA DIRECTORY';
    $('h1').textContent = 'Camera locations';
    $('.city-simulation__purpose').textContent = 'Explore registered camera sites and recorded junction research.';
    $('.city-simulation__demo-badge').textContent = 'RECORDED DATA';
    $('[data-assumptions]').hidden = true;
    $('.city-simulation__header-actions a').href = '?simulation=kanpur';
    $('.city-simulation__header-actions a').textContent = 'City simulation';
    $('.city-simulation__map-toolbar > div > span').textContent = initial.mapped + ' mapped locations';
    $('#kanpurSimulationMap').setAttribute('aria-label', 'Registered camera locations');
    $('.city-simulation__map-caption').hidden = true;
    $('.city-simulation__footer span:first-child').textContent = 'CAMERA REGISTRY · RECORDED JUNCTION RESEARCH';
    $('.city-simulation__inspector').setAttribute('aria-label', 'Selected camera location');
  }
  const map = L.map($('#kanpurSimulationMap'), { zoomControl: false, preferCanvas: true, minZoom: 10, maxZoom: 18, attributionControl: true });
  L.control.zoom({ position: 'bottomright' }).addTo(map);
  if (offlineMap) {
    const geography = L.featureGroup().addTo(map);
    const wards = L.featureGroup();
    map.createPane('localGeography').style.zIndex = '350';
    const addGeography = async (name, style, layer) => {
      try {
        const response = await fetchImpl('data/kanpur/' + name, { signal });
        if (!response.ok) throw new Error(String(response.status));
        const geometry = await response.json();
        if (!signal.aborted) L.geoJSON(geometry, { pane: 'localGeography', style, interactive: false }).addTo(layer);
      } catch {
        if (!signal.aborted) $('[data-map-status]').textContent = 'Some local map layers are unavailable.';
      }
    };
    for (const [name, color, weight, fillOpacity] of [
      ['Kanpur_city_boundaries.geojson', '#567986', 1, .07],
      ['water.geojson', '#417a9b', 1, .5],
      ['railways.geojson', '#69777c', .6, 0],
    ]) void addGeography(name, { color, weight, fillOpacity }, geography);
    $('[data-wards]').addEventListener('change', event => {
      if (event.target.checked) wards.addTo(map);
      else wards.remove();
    }, { signal });
    void addGeography('kmc_wards.geojson', { color: '#7baabe', weight: 1, fillOpacity: .06 }, wards);
    const roads = L.featureGroup();
    let roadsRequested = false;
    $('[data-roads]').addEventListener('change', event => {
      if (event.target.checked) {
        roads.addTo(map);
        if (!roadsRequested) {
          roadsRequested = true;
          void addGeography('kmc_roads.geojson', { color: '#607986', weight: .6, fillOpacity: .25 }, roads);
        }
      } else roads.remove();
    }, { signal });
  } else L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {
    attribution: '© OpenStreetMap contributors', maxZoom: 18,
  }).addTo(map);
  const renderer = L.canvas({ padding: 0.4 });
  const bounds = L.latLngBounds(data.sites.filter((site) => site.lat !== null).map((site) => [site.lat, site.lon]));
  const fitCity = () => map.fitBounds(bounds, { padding: [38, 38] });
  fitCity();
  const selectionRing = L.circleMarker([26.485343, 80.324388], { radius: 15, color: '#e8f2fa', weight: 1.5, fill: false, dashArray: '3 4', interactive: false, renderer }).addTo(map);
  const pins = L.layerGroup().addTo(map);
  $('[data-pins]').addEventListener('change', event => {
    if (event.target.checked) pins.addTo(map);
    else pins.remove();
    selectionRing.setStyle({ opacity: event.target.checked ? 1 : 0 });
  }, { signal });
  function refreshPins() {
    const intensity = $('[data-intensity]')?.checked ?? false;
    const replaysOnly = $('[data-replays-only]')?.checked ?? false;
    for (const { marker, estimate } of markers.values()) {
      const color = intensity ? estimate.color : '#58c5b0';
      marker.setStyle({ color, fillColor: color });
      marker.setRadius(intensity ? radiusFor(estimate) : 5);
      if (!replaysOnly || estimate.observed_replay) pins.addLayer(marker);
      else pins.removeLayer(marker);
    }
  }
  $('[data-intensity]')?.addEventListener('change', refreshPins, { signal });
  $('[data-replays-only]')?.addEventListener('change', refreshPins, { signal });
  for (const site of initial.junctions) {
    const marker = L.circleMarker([site.lat, site.lon], {
      radius: 7, color: site.color, weight: 1.5, opacity: 0.95,
      fillColor: site.color, fillOpacity: 0.65, bubblingMouseEvents: false, renderer,
    }).addTo(pins);
    marker.bindTooltip(site.name, { direction: 'top', offset: [0, -7], opacity: 1, className: 'city-simulation__map-tooltip' });
    marker.on('click', () => select(site.id));
    marker.on('mouseover', () => marker.setRadius(marker.getRadius() + 2));
    marker.on('mouseout', () => marker.setRadius(radiusFor(markers.get(site.id).estimate)));
    markers.set(site.id, { marker, estimate: site });
  }
  if (markers.get(selectedId)) selectionRing.setLatLng(markers.get(selectedId).marker.getLatLng());
  else selectionRing.remove();

  function radiusFor(estimate) { return 6 + clamp(estimate.load_ratio, 0, 1.2) * 4; }
  function select(id, pan = false) {
    const selected = markers.get(id);
    if (!selected) return;
    selectedId = id;
    selectionRing.setLatLng(selected.marker.getLatLng());
    if (pan) map.flyTo(selected.marker.getLatLng(), Math.max(map.getZoom(), 13), { duration: 0.7 });
    renderInspector();
    root.querySelectorAll('[data-site]').forEach((button) => {
      button.setAttribute('aria-pressed', String(button.dataset.site === id));
    });
  }

  function renderDirectory() {
    const query = filter.trim().toLocaleLowerCase();
    const sites = data.sites.filter((site) => site.name.toLocaleLowerCase().includes(query) || String(site.index) === query);
    $('[data-directory-count]').textContent = `${sites.length} / ${data.sites.length}`;
    const fragment = document.createDocumentFragment();
    if (!sites.length) fragment.append(make('p', 'city-simulation__section-note', 'No supplied locations match this search.'));
    for (const site of sites) {
      const marker = markers.get(site.id);
      const button = make('button', 'city-simulation__location-row');
      button.type = 'button';
      button.dataset.site = site.id;
      button.setAttribute('aria-pressed', String(site.id === selectedId));
      const name = make('span', 'city-simulation__location-row-name', `${String(site.index).padStart(3, '0')} · ${site.name}`);
      button.title = site.name;
      const description = recorded ? (site.observed_replay ? 'Replay' : 'Mapped') : number.format(marker?.estimate.flow_per_hour ?? 0);
      const value = make('span', 'city-simulation__location-row-value', marker ? description : 'No coordinates');
      if (marker) {
        const dot = make('i');
        dot.style.setProperty('--site-color', recorded ? '#58c5b0' : marker.estimate.color);
        button.append(dot, name, value);
        button.addEventListener('click', () => select(site.id, true), { signal });
      } else {
        button.classList.add('is-unmapped');
        button.disabled = true;
        button.append(name, value);
      }
      fragment.append(button);
    }
    $('[data-directory]').replaceChildren(fragment);
  }

  function renderInspector() {
    const selected = markers.get(selectedId)?.estimate;
    if (!selected) return;
    $('[data-location-index]').textContent = `#${String(selected.index).padStart(3, '0')} / ${data.sites.length}`;
    $('[data-location-name]').textContent = selected.name;
    $('[data-coordinates]').textContent = `${selected.lat.toFixed(6)}° N · ${selected.lon.toFixed(6)}° E`;
    $('[data-band]').textContent = selected.band_label;
    $('[data-band]').style.setProperty('--band-color', selected.color);
    $('[data-flow]').textContent = number.format(selected.flow_per_hour);
    $('[data-capacity]').textContent = `${Math.round(selected.load_ratio * 100)}%`;
    $('[data-load]').style.width = `${clamp(selected.load_ratio * 100, 0, 100)}%`;
    $('[data-load]').style.background = selected.color;
    const largest = selected.class_volumes.reduce((max, entry) => Math.max(max, entry.volume), 1);
    $('[data-local-mix]').replaceChildren(make('h3', '', 'Estimated class flow'), ...selected.class_volumes.map((entry) => {
      const row = make('div', 'city-simulation__class-row');
      const title = make('span', '', CLASS_LABELS[entry.id] ?? entry.id);
      const volume = make('span', '', `${number.format(entry.volume)}/h`);
      const track = make('div', 'city-simulation__class-track');
      const bar = make('span');
      bar.style.width = `${entry.volume / largest * 100}%`;
      bar.style.background = CLASS_COLORS[entry.id];
      track.append(bar);
      row.append(title, volume, track);
      return row;
    }));
    const link = $('[data-replay-link]');
    if (recorded) $('.city-simulation__provenance').textContent = selected.observed_replay
      ? 'Recorded camera research is available for this junction.'
      : 'Registered camera location. Recorded replay unavailable.';
    link.hidden = !selected.observed_replay;
    if (selected.observed_replay) {
      link.href = `?traffic=${encodeURIComponent(selected.observed_replay)}`;
      link.title = 'Separate observed proposal replay; not this synthetic clock';
    }
    $('[data-3d-link]').href = `?simulation=3d&site=${encodeURIComponent(selected.id)}`;
  }

  function render() {
    lastRenderedMinute = Math.floor(minute);
    const snapshot = citySnapshot(data, minute);
    for (const estimate of snapshot.junctions) {
      const item = markers.get(estimate.id);
      item.estimate = estimate;
    }
    refreshPins();
    $('[data-clock]').textContent = formatSimulatedTime(minute);
    $('[data-time]').value = Math.floor(minute);
    $('[data-high]').replaceChildren(document.createTextNode(snapshot.bands.high), make('small', '', 'locations'));
    $('[data-global-mix]').replaceChildren(...snapshot.class_volumes.map((entry) => {
      const row = make('div', 'city-simulation__mix-row');
      const label = make('div', 'city-simulation__mix-label');
      label.append(make('span', '', CLASS_LABELS[entry.id] ?? entry.label), make('span', '', `${(entry.share * 100).toFixed(1)}%`));
      const track = make('div', 'city-simulation__mix-track');
      const bar = make('span');
      bar.style.width = `${entry.share * 100}%`;
      bar.style.background = CLASS_COLORS[entry.id];
      track.append(bar);
      row.append(label, track);
      return row;
    }));
    renderDirectory();
    renderInspector();
    if (!recorded) renderProfile();
  }

  function renderProfile() {
    let canvas = $('[data-profile]');
    if (!canvas) {
      canvas = make('canvas', 'city-simulation__profile');
      canvas.dataset.profile = '';
      canvas.setAttribute('role', 'img');
      canvas.setAttribute('aria-label', 'Synthetic network demand across a 24-hour day. All volumes are assumptions.');
      const container = make('div', 'city-simulation__profile-wrap');
      const title = make('div', 'city-simulation__profile-title');
      title.append(make('span', '', 'Modeled citywide passages / hour'), make('span', '', 'illustrative daily demand'));
      container.append(title, canvas);
      $('[data-local-mix]').before(container);
    }
    const rect = canvas.getBoundingClientRect();
    if (rect.width < 5 || rect.height < 5) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.round(rect.width * ratio);
    canvas.height = Math.round(rect.height * ratio);
    const context = canvas.getContext('2d');
    context.scale(ratio, ratio);
    const width = rect.width, height = rect.height;
    const maximum = Math.max(...daily.map((point) => point.flow_per_hour));
    const points = daily.map((point, index) => [index / 24 * width, height - 5 - point.flow_per_hour / maximum * (height - 17)]);
    context.beginPath();
    points.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
    context.lineTo(width, height); context.lineTo(0, height); context.closePath();
    context.fillStyle = 'rgba(87, 194, 164, 0.09)'; context.fill();
    context.beginPath();
    points.forEach(([x, y], index) => index ? context.lineTo(x, y) : context.moveTo(x, y));
    context.strokeStyle = '#55c2a4'; context.lineWidth = 1.7; context.stroke();
    const x = minute / 1440 * width;
    const y = height - 5 - citySnapshot(data, minute).flow_per_hour / maximum * (height - 17);
    context.strokeStyle = 'rgba(255, 255, 255, 0.24)'; context.lineWidth = 1;
    context.beginPath(); context.moveTo(x, 6); context.lineTo(x, height - 5); context.stroke();
    context.fillStyle = '#e2f6ef'; context.beginPath(); context.arc(x, y, 3, 0, Math.PI * 2); context.fill();
  }

  function stop() {
    playing = false;
    lastTime = null;
    if (frame !== null) cancelAnimationFrame(frame);
    frame = null;
    $('[data-play]').textContent = '▶';
    $('[data-play]').setAttribute('aria-label', 'Play simulation');
  }

  function tick(now) {
    if (!playing) return;
    if (lastTime !== null) minute = wrapMinute(minute + (now - lastTime) / 60000 * speed);
    lastTime = now;
    if (Math.floor(minute) !== lastRenderedMinute) render();
    frame = requestAnimationFrame(tick);
  }

  $('[data-play]').addEventListener('click', () => {
    if (playing) return stop();
    playing = true;
    $('[data-play]').textContent = 'Ⅱ';
    $('[data-play]').setAttribute('aria-label', 'Pause simulation');
    frame = requestAnimationFrame(tick);
  }, { signal });
  $('[data-time]').addEventListener('input', (event) => {
    stop();
    minute = Number(event.target.value);
    render();
  }, { signal });
  $('[data-speed]').addEventListener('change', (event) => { speed = Number(event.target.value); }, { signal });
  $('[data-fit]').addEventListener('click', fitCity, { signal });
  $('[data-search]').addEventListener('input', (event) => { filter = event.target.value; renderDirectory(); }, { signal });
  const dialog = $('[data-dialog]');
  $('[data-assumptions]').addEventListener('click', () => dialog.showModal(), { signal });
  $('[data-close-dialog]').addEventListener('click', () => dialog.close(), { signal });
  dialog.addEventListener('click', (event) => { if (event.target === dialog) dialog.close(); }, { signal });
  $('[data-unlocated]').addEventListener('click', () => {
    $('[data-search]').value = '';
    filter = '';
    renderDirectory();
    dialog.showModal();
  }, { signal });
  document.addEventListener('visibilitychange', () => { if (document.hidden) stop(); }, { signal });
  const resize = new ResizeObserver(() => { if (!recorded) renderProfile(); });
  resize.observe($('.city-simulation__location-panel'));
  render();
  requestAnimationFrame(() => { map.invalidateSize(); fitCity(); if (!recorded) renderProfile(); });
  return {
    map,
    dispose() { stop(); resize.disconnect(); abort.abort(); },
  };
}
