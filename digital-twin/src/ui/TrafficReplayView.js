import './traffic-replay.css';
import { TrafficReplayLayer } from '../layers/TrafficReplayLayer.js';
import { TrafficReplayClock } from '../controllers/TrafficReplayClock.js';
import { computeRunMetrics, eventsToCsv, observationsToCsv } from '../controllers/TrafficReplayMath.js';
import { makeViewCodec } from '../embed/viewParam.js';
import { CrossingAnalytics, visitsToCsv, midpointEventsToCsv } from '../controllers/CrossingAnalytics.js';
import { mountCrossingEditor } from './CrossingEditor.js';
import { paintSeriesChart, midpointRateSeries } from './CrossingCharts.js';

const DRIFT_TOLERANCE_S = 0.35;

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function formatTime(ms) {
  const total = Math.max(0, Math.floor(ms / 1000));
  return `${Math.floor(total / 60)}:${String(total % 60).padStart(2, '0')}`;
}

function qualityCount(run, kind) {
  const q = run.quality ?? {};
  const names = kind === 'accepted'
    ? ['accepted_projections', 'accepted_projections_count', 'accepted_ground_samples', 'accepted_observations']
    : ['rejected_projections', 'rejected_projections_count', 'rejected_ground_samples', 'rejected_observations'];
  for (const name of names) if (Number.isFinite(q[name])) return q[name];
  if (kind === 'accepted' && Number.isFinite(run.accepted_observations)) return run.accepted_observations;
  return 'unavailable';
}

/** Offline proposal-only replay. No accepted-traffic measurements are inferred or displayed. */
export default async function mountTrafficReplay({ engine, manifest, baseUrl, fetchImpl = fetch, now = () => performance.now(), integrated = false, onPanel }) {
  if (!manifest?.runs?.length) throw new Error('Traffic replay manifest contains no runs');
  const abort = new AbortController();
  const { signal } = abort;
  const root = el('aside', 'traffic-replay');
  root.setAttribute('aria-label', 'Offline traffic replay');
  root.innerHTML = `
    <div class="traffic-replay__notice" role="note">PROPOSAL ANALYTICS · UNVALIDATED GEOMETRY AND COUNTS</div>
    <div class="traffic-replay__heading"><div><h2 data-title></h2><span class="traffic-replay__offline">Offline replay · local media and tracks</span></div><button type="button" data-close aria-label="Close traffic replay">×</button></div>
    <label class="traffic-replay__field">Junction<select data-site aria-label="Select junction"><option>[current replay]</option></select></label>
    <label class="traffic-replay__field">Model / run<select data-run aria-label="Select traffic model and run"></select></label>
    <div class="traffic-replay__status" data-status role="status" aria-live="polite"></div>
    <button type="button" data-retry hidden>Retry run load</button>
    <p class="traffic-replay__source-note" data-source-note hidden></p>
    <video data-video muted playsinline preload="metadata" aria-label="Replay source video"></video>
    <div class="traffic-replay__controls">
      <button type="button" data-play aria-label="Play replay">Play</button>
      <label>Rate<select data-rate aria-label="Playback rate"><option value="0.5">0.5×</option><option value="1" selected>1×</option><option value="2">2×</option><option value="4">4×</option></select></label>
      <button type="button" data-top>Top view</button><button type="button" data-junction>Junction view</button>
      <button type="button" data-vehicles aria-pressed="true">3D vehicles: On</button>
    </div>
    <p class="traffic-replay__mode-link"><a data-synthetic>Open synthetic 3D traffic</a></p>
    <label class="traffic-replay__timeline">Timeline<input data-timeline type="range" min="0" max="0" step="10" value="0" aria-label="Replay timeline"></label>
    <div class="traffic-replay__time"><span data-time>0:00</span> / <span data-duration>0:00</span></div>
    <div data-camera-grid class="traffic-replay__cameras" hidden></div>
    <div data-single-camera-details>
    <dl class="traffic-replay__metrics">
      <div><dt>Visible tracks</dt><dd data-visible>0</dd></div><div><dt>Cumulative crossing proposals</dt><dd data-crossings>0</dd></div>
      <div><dt>Entry proposals</dt><dd data-entries>0</dd></div><div><dt>Exit proposals</dt><dd data-exits>0</dd></div>
    </dl>
    <p class="traffic-replay__provenance" data-event-status></p>
    <div data-classes class="traffic-replay__classes"></div>
    <section class="traffic-replay__crossing" aria-label="Crossing occupancy and midpoint analytics">
      <div class="traffic-replay__crossing-heading"><h3>Crossing analytics</h3><span class="traffic-replay__crossing-state" data-crossing-state>Geometry required</span></div>
      <div data-crossing-editor></div>
      <label class="traffic-replay__crossing-filter">Population<select data-crossing-filter aria-label="Crossing population filter"><option value="all">All tracked classes</option><option value="person">Persons only</option><option value="vehicles">Vehicles only</option></select></label>
      <dl class="traffic-replay__metrics">
        <div><dt>Visible occupancy</dt><dd data-occupancy>—</dd></div><div><dt>Midpoint passages</dt><dd data-midpoint-total>—</dd></div>
        <div><dt>Midpoint / minute</dt><dd data-midpoint-rate>—</dd></div><div><dt>Configuration</dt><dd data-crossing-review>Unset</dd></div>
      </dl>
      <div class="traffic-replay__crossing-directions"><div><small data-direction-positive-label>Positive side</small><strong data-direction-positive>—</strong></div><div><small data-direction-negative-label>Negative side</small><strong data-direction-negative>—</strong></div></div>
      <div class="traffic-replay__charts">
        <figure><figcaption>Observed crossing occupancy · visible tracks</figcaption><svg viewBox="0 0 320 88" role="img" aria-label="Crossing occupancy over replay time"><path class="traffic-replay__chart-grid" d="M4 42H316 M4 76H316"/><path class="traffic-replay__chart-line" data-chart-line d="M4,76 L316,76"/><line class="traffic-replay__chart-cursor" data-chart-cursor x1="4" x2="4" y1="8" y2="76"/><circle class="traffic-replay__chart-dot" data-chart-dot cx="4" cy="76" r="3.5"/></svg></figure>
        <figure><figcaption>Cumulative midpoint passages · both directions</figcaption><svg viewBox="0 0 320 88" role="img" aria-label="Cumulative midpoint passages over replay time"><path class="traffic-replay__chart-grid" d="M4 42H316 M4 76H316"/><path class="traffic-replay__chart-line" data-chart-line d="M4,76 L316,76"/><line class="traffic-replay__chart-cursor" data-chart-cursor x1="4" x2="4" y1="8" y2="76"/><circle class="traffic-replay__chart-dot" data-chart-dot cx="4" cy="76" r="3.5"/></svg></figure>
        <figure><figcaption>Midpoint passages / minute · trailing 60 seconds</figcaption><svg viewBox="0 0 320 88" role="img" aria-label="Midpoint passage rate over replay time"><path class="traffic-replay__chart-grid" d="M4 42H316 M4 76H316"/><path class="traffic-replay__chart-line" data-chart-line d="M4,76 L316,76"/><line class="traffic-replay__chart-cursor" data-chart-cursor x1="4" x2="4" y1="8" y2="76"/><circle class="traffic-replay__chart-dot" data-chart-dot cx="4" cy="76" r="3.5"/></svg></figure>
      </div>
      <p class="traffic-replay__crossing-note">Proposal events from visible tracks. Entry: 3 observations; exit: 2. Midpoint requires inside-zone evidence on both sides, at most 750 ms apart. <strong>UVH has no person class; use COCO for person-only occupancy.</strong></p>
      <div class="traffic-replay__exports"><button type="button" data-export-visits disabled>Export occupancy visits CSV</button><button type="button" data-export-midpoints disabled>Export midpoint passages CSV</button></div>
    </section>
    <p data-provenance class="traffic-replay__provenance"></p>
    <div class="traffic-replay__exports"><button type="button" data-export-events>Export all essential events CSV</button><button type="button" data-export-observations>Export all retained observations CSV</button></div>
    <details class="traffic-replay__events"><summary>Crossing proposal events</summary><div data-events></div></details></div>`;
  document.body.append(root);
  onPanel?.(root);

  const $ = (selector) => root.querySelector(selector);
  $('[data-title]').textContent = manifest.title || manifest.id || 'IITK Gate traffic replay';
  const demoSite = { allenganj: 'kanpur-002', 'iitk-gate': 'kanpur-051' }[manifest.id];
  if (manifest.id === 'allenganj') {
    const link = el('a', '', 'View directional counts & PCU · 13:00–13:30 IST');
    link.href = '?traffic=allenganj&flows=1';
    $('[data-site]').parentElement.before(link);
  }
  $('[data-synthetic]').href = demoSite ? `?simulation=3d&site=${demoSite}` : '?simulation=3d';
  $('[data-close]').addEventListener('click', () => { root.hidden = true; }, { signal });
  const siteSelect = $('[data-site]');
  if (integrated) {
    siteSelect.parentElement.hidden = true;
    $('.traffic-replay__offline').textContent = 'Recorded footage · approximate 3D alignment';
    $('.traffic-replay__notice').textContent = 'EXPERIMENTAL TRACKS · COUNTS UNVALIDATED';
    $('[data-title]').textContent = manifest.id === 'allenganj' ? 'Allenganj' : 'IIT Gate';
    $('[data-video]').preload = 'auto';
    root.querySelectorAll('a[href^="?"], [data-top], [data-junction], [data-close]').forEach(node => node.hidden = true);
  }
  siteSelect.replaceChildren(new Option(manifest.title || manifest.id, manifest.id));
  siteSelect.value = manifest.id;
  siteSelect.addEventListener('change', () => {
    location.href = `?traffic=${encodeURIComponent(siteSelect.value)}`;
  }, { signal });
  const runSelect = $('[data-run]');
  const junctionReplays = new Map((manifest.junction_replays ?? []).map((replay) => [replay.id, replay]));
  for (const replay of junctionReplays.values()) runSelect.add(new Option(replay.label, replay.id));
  for (const run of manifest.runs) {
    const option = el('option', '', run.label || run.id);
    option.value = run.id;
    runSelect.append(option);
  }
  runSelect.value = junctionReplays.has(manifest.default_junction_replay_id)
    ? manifest.default_junction_replay_id
    : manifest.runs.find((run) => run.id === manifest.default_run_id)?.id ?? manifest.runs[0].id;

  const layer = new TrafficReplayLayer(engine.scene, engine.cityConfig);
  const clock = new TrafficReplayClock(0, now);
  const viewCodec = makeViewCodec(engine.cityConfig.origin);
  const video = $('[data-video]');
  const cameraGrid = $('[data-camera-grid]');
  let junctionViews = [];
  let currentRun = null;
  let loadSequence = 0;
  let loadController = null;
  let disposed = false;
  let lastDomUpdate = -Infinity;
  let wasPlaying = false;
  let vehiclesVisible = true;
  let downloadTimer = null;
  const crossingAnalytics = new CrossingAnalytics(engine.cityConfig);
  const chartSvgs = root.querySelectorAll('.traffic-replay__charts svg');
  let crossingEditor = null;
  let crossingGeometry = null;
  let crossingFilter = 'all';
  let updateOccupancyChart = null;
  let updateMidpointChart = null;
  let updateMidpointRateChart = null;

  function numeric(value, digits = 0) {
    return Number.isFinite(value) ? value.toLocaleString('en-IN', { maximumFractionDigits: digits }) : '—';
  }

  function rebuildCrossingCharts() {
    const series = crossingGeometry ? crossingAnalytics.series(crossingFilter) : { occupancy: [], cumulative: [] };
    updateOccupancyChart = paintSeriesChart(chartSvgs[0], series.occupancy, { durationMs: clock.durationMs });
    updateMidpointChart = paintSeriesChart(chartSvgs[1], series.cumulative, { durationMs: clock.durationMs });
    updateMidpointRateChart = paintSeriesChart(chartSvgs[2], midpointRateSeries(series.cumulative), { durationMs: clock.durationMs });
  }

  function rebuildCrossing() {
    if (!currentRun) return;
    crossingAnalytics.load(currentRun, crossingGeometry);
    rebuildCrossingCharts();
    renderMetrics(true);
    engine.scheduler.markDirty();
  }

  function setView(top) {
    const base = manifest.default_view ?? {};
    const pole = currentRun?.pole;
    const geo = {
      lat: base.lat ?? pole?.lat, lon: base.lon ?? pole?.lng,
      distance: top ? Math.min(base.distance ?? 240, 240) : (base.distance ?? 180),
      heading: top ? 0 : (base.heading ?? 0), tilt: top ? 0 : (base.tilt ?? 52),
    };
    if (!Number.isFinite(geo.lat) || !Number.isFinite(geo.lon)) return;
    engine.cameraRig.setView(viewCodec.fromGeo(geo), { animate: true });
  }

  function syncVideo(element, offsetMs = 0, seek = false) {
    if (!element.hasAttribute('src')) return;
    element.playbackRate = clock.rate;
    const expected = (clock.timeMs + offsetMs) / 1000;
    if (seek || Math.abs(element.currentTime - expected) > DRIFT_TOLERANCE_S) element.currentTime = expected;
    if (clock.playing) {
      if (element.paused) element.play().catch(() => {});
    } else if (!element.paused) element.pause();
  }

  function syncVideoPlayback(seek = false) {
    syncVideo(video, 0, seek);
    for (const view of junctionViews) syncVideo(view.video, view.offsetMs, seek);
  }

  function updateTracks() {
    if (!vehiclesVisible) return;
    if (currentRun) layer.update(clock.timeMs);
    for (const view of junctionViews) view.layer.update(clock.timeMs + view.offsetMs);
  }

  function clearJunctionViews() {
    for (const view of junctionViews) {
      view.video.pause();
      view.video.removeAttribute('src');
      view.video.load();
      view.layer.dispose();
    }
    junctionViews = [];
    cameraGrid.replaceChildren();
    cameraGrid.hidden = true;
  }

  function renderClock() {
    const timeline = $('[data-timeline]');
    if (document.activeElement !== timeline) timeline.value = String(clock.timeMs);
    $('[data-time]').textContent = formatTime(clock.timeMs);
    const play = $('[data-play]');
    play.textContent = clock.playing ? 'Pause' : 'Play';
    play.setAttribute('aria-label', clock.playing ? 'Pause replay' : 'Play replay');
  }

  function renderMetrics(force = false, nowValue = now()) {
    if (!force && nowValue - lastDomUpdate < 100) return;
    lastDomUpdate = nowValue;
    renderClock();
    for (const view of junctionViews) {
      view.count.textContent = view.video.error ? 'Video unavailable' : vehiclesVisible ? `${view.layer.visibleTracks} visible tracks` : '3D overlay off';
    }
    if (!currentRun) return;
    const metrics = computeRunMetrics(currentRun, clock.timeMs);
    $('[data-visible]').textContent = String(metrics.visibleTracks);
    $('[data-crossings]').textContent = String(metrics.cumulativeCrossingProposals);
    $('[data-entries]').textContent = String(metrics.entries);
    $('[data-exits]').textContent = String(metrics.exits);
    const classes = $('[data-classes]');
    const lines = Object.entries(metrics.classVolumes).map(([name, count]) => `${name}: ${count}`);
    classes.textContent = lines.length ? `Visible class volumes · ${lines.join(' · ')}` : 'Visible class volumes · none';
    const crossing = crossingGeometry ? crossingAnalytics.metricsAt(clock.timeMs, crossingFilter) : null;
    const hasZone = Boolean(crossing?.configured);
    const hasMidpoint = Boolean(crossing?.midpointConfigured);
    $('[data-occupancy]').textContent = hasZone ? numeric(crossing.occupancy) : '—';
    $('[data-midpoint-total]').textContent = hasMidpoint ? numeric(crossing.midpointPassages) : '—';
    $('[data-midpoint-rate]').textContent = hasMidpoint ? numeric(crossing.midpointRatePerMinute, 1) : '—';
    $('[data-direction-positive]').textContent = hasMidpoint ? numeric(crossing.directions.positive) : '—';
    $('[data-direction-negative]').textContent = hasMidpoint ? numeric(crossing.directions.negative) : '—';
    $('[data-direction-positive-label]').textContent = crossing?.directionLabels?.positive || 'Positive normal';
    $('[data-direction-negative-label]').textContent = crossing?.directionLabels?.negative || 'Negative normal';
    $('[data-crossing-state]').textContent = crossingGeometry?.midpoint ? 'Zone + midpoint' : crossingGeometry ? 'Zone only' : 'Geometry required';
    $('[data-crossing-review]').textContent = hasZone ? 'Drawn*' : 'Unset';
    $('[data-crossing-review]').title = crossingGeometry?.review_status || 'No saved operator geometry';
    $('[data-export-visits]').disabled = !hasZone;
    $('[data-export-midpoints]').disabled = !hasMidpoint;
    updateOccupancyChart?.(clock.timeMs);
    updateMidpointChart?.(clock.timeMs);
    updateMidpointRateChart?.(clock.timeMs);
  }

  function seek(timeMs) {
    clock.seek(timeMs);
    updateTracks();
    syncVideoPlayback(true);
    renderMetrics(true);
    engine.scheduler.markDirty();
  }

  function download(filename, csv) {
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8' });
    const href = URL.createObjectURL(blob);
    const link = el('a');
    link.href = href; link.download = filename;
    document.body.append(link); link.click(); link.remove();
    downloadTimer = setTimeout(() => URL.revokeObjectURL(href), 0);
  }

  async function populateRun(run, sequence) {
    currentRun = run;
    $('[data-single-camera-details]').hidden = false;
    layer.load(run);
    clock.setDuration(run.duration_ms ?? run.end_ms ?? 0);
    $('[data-timeline]').max = String(clock.durationMs);
    $('[data-duration]').textContent = formatTime(clock.durationMs);
    video.muted = true;
    if (run.media?.url) {
      video.src = `${baseUrl}/${run.media.url}`;
      video.hidden = false;
    } else {
      video.removeAttribute('src'); video.load(); video.hidden = true;
    }
    const events = $('[data-events]');
    events.replaceChildren();
    for (const event of run.events ?? []) {
      const button = el('button', 'traffic-replay__event', `${formatTime(event.t_ms)} · ${event.class_name || ''} · ${event.movement || 'direction unspecified'} · TID ${event.tid}`);
      button.type = 'button';
      button.setAttribute('aria-label', `Seek to ${event.event_id || 'crossing proposal'} at ${formatTime(event.t_ms)}`);
      button.addEventListener('click', () => seek(event.t_ms));
      events.append(button);
    }
    if (!events.children.length) events.textContent = 'No crossing proposal events in this run.';
    const accepted = qualityCount(run, 'accepted'), rejected = qualityCount(run, 'rejected');
    $('[data-provenance]').textContent = `Status: proposal_analytics · ${run.world_status || 'unvalidated_homography'} · Model: ${run.model || 'unavailable'} · Camera: ${run.camera || 'unavailable'} · Source: ${run.source_start_iso || 'unavailable'}–${run.source_end_iso || 'unavailable'} · Accepted homography projections: ${accepted} · Rejected ground projections: ${rejected}. Proposals are not accepted traffic counts.`;
    const sourceNote = $('[data-source-note]');
    sourceNote.textContent = run.source_note || '';
    sourceNote.hidden = !run.source_note;
    $('[data-event-status]').textContent = run.event_status ? `Event-gate status: ${run.event_status}. This is not a finding of zero real-world crossings.` : '';
    root.querySelector('.traffic-replay__crossing').hidden = run.crossing_allowed === false;
    if (run.crossing_allowed !== false) {
      const editor = await mountCrossingEditor({
        root: $('[data-crossing-editor]'), engine, manifest, baseUrl, run,
        getRun: () => currentRun,
        onChange: async (geometry) => {
          if (disposed || sequence !== loadSequence) return;
          crossingGeometry = geometry;
          rebuildCrossing();
        },
      });
      if (disposed || sequence !== loadSequence) { editor.dispose(); return; }
      crossingEditor = editor;
      crossingGeometry = editor.geometry;
    }
    rebuildCrossing();
    seek(0);
  }

  async function fetchRun(id, signal) {
    const descriptor = manifest.runs.find((run) => run.id === id);
    if (!descriptor) throw new Error(`Missing camera run ${id}`);
    const response = await fetchImpl(`${baseUrl}/${descriptor.url}`, { signal });
    if (!response.ok) throw new Error(`HTTP ${response.status} loading ${descriptor.label || id}`);
    const run = await response.json();
    if (run.schema_version !== 'iitk-traffic-run-v1' || run.run_id !== id) {
      throw new Error('Run response does not match the selected run');
    }
    return run;
  }

  function populateJunction(replay, runs) {
    clock.setDuration(replay.duration_ms);
    $('[data-timeline]').max = String(clock.durationMs);
    $('[data-duration]').textContent = formatTime(clock.durationMs);
    junctionViews = runs.map((run, index) => {
      const offsetMs = replay.views[index].seek_offset_ms;
      const section = el('figure');
      const caption = el('figcaption', '', run.label);
      const count = el('span');
      const media = el('video');
      media.muted = true;
      media.playsInline = true;
      media.preload = integrated ? 'auto' : 'metadata';
      media.setAttribute('aria-label', run.label);
      media.addEventListener('loadedmetadata', () => syncVideo(media, offsetMs, true), { once: true });
      media.addEventListener('error', () => { count.textContent = 'Video unavailable'; });
      media.src = `${baseUrl}/${run.media.url}`;
      section.append(caption, media, count);
      cameraGrid.append(section);
      const cameraLayer = new TrafficReplayLayer(engine.scene, engine.cityConfig);
      cameraLayer.load(run);
      cameraLayer.group.visible = vehiclesVisible;
      return { video: media, layer: cameraLayer, count, offsetMs };
    });
    cameraGrid.hidden = false;
    const sourceNote = $('[data-source-note]');
    sourceNote.textContent = 'Three fixed approaches · approximate alignment by capture-host time';
    sourceNote.hidden = false;
    seek(0);
  }

  async function loadRun(id) {
    const replay = junctionReplays.get(id);
    const descriptor = replay ?? manifest.runs.find((r) => r.id === id);
    if (!descriptor) return;
    if (runSelect.value !== id) runSelect.value = id;
    const sequence = ++loadSequence;
    loadController?.abort();
    loadController = new AbortController();
    clock.setDuration(0);
    layer.clear();
    currentRun = null;
    clearJunctionViews();
    crossingEditor?.dispose();
    crossingEditor = null;
    crossingGeometry = null;
    video.pause(); video.removeAttribute('src'); video.load(); video.hidden = true;
    $('[data-single-camera-details]').hidden = true;
    $('[data-source-note]').hidden = true;
    $('[data-duration]').textContent = formatTime(0);
    $('[data-timeline]').max = '0';
    renderClock();
    engine.scheduler.markDirty();
    $('[data-retry]').hidden = true;
    $('[data-status]').textContent = `Loading ${descriptor.label || id}…`;
    root.setAttribute('aria-busy', 'true');
    runSelect.disabled = true;
    try {
      const requestSignal = loadController.signal;
      if (replay) {
        const runs = await Promise.all(replay.views.map((view) => fetchRun(view.run_id, requestSignal)));
        if (disposed || sequence !== loadSequence) return;
        populateJunction(replay, runs);
      } else {
        const run = await fetchRun(id, requestSignal);
        if (disposed || sequence !== loadSequence) return;
        await populateRun(run, sequence);
      }
      if (disposed || sequence !== loadSequence) return;
      $('[data-status]').textContent = `Loaded ${descriptor.label || id}. Proposal analytics only.`;
    } catch (error) {
      if (disposed || sequence !== loadSequence || error.name === 'AbortError') return;
      $('[data-status]').textContent = `Could not load ${descriptor.label || id}: ${error.message}`;
      $('[data-retry]').hidden = false;
    } finally {
      if (sequence === loadSequence && !disposed) { root.setAttribute('aria-busy', 'false'); runSelect.disabled = false; }
    }
  }

  const tween = () => {
    if (disposed) return false;
    const active = clock.tick();
    if (active || clock.playing) {
      updateTracks();
      syncVideoPlayback();
      renderMetrics(false);
    }
    if (wasPlaying && !clock.playing) { syncVideoPlayback(true); renderMetrics(true); }
    wasPlaying = clock.playing;
    return vehiclesVisible && Boolean(active || clock.playing);
  };
  engine.registerTween(tween);

  runSelect.addEventListener('change', () => loadRun(runSelect.value), { signal });
  $('[data-retry]').addEventListener('click', () => loadRun(runSelect.value), { signal });
  $('[data-play]').addEventListener('click', () => { if (!currentRun && !junctionViews.length) return; if (clock.playing) clock.pause(); else clock.play(); updateTracks(); syncVideoPlayback(true); renderMetrics(true); engine.scheduler.markDirty(); }, { signal });
  $('[data-rate]').addEventListener('change', (event) => { clock.setRate(Number(event.target.value)); syncVideoPlayback(); }, { signal });
  $('[data-timeline]').addEventListener('input', (event) => seek(Number(event.target.value)), { signal });
  $('[data-top]').addEventListener('click', () => setView(true), { signal });
  $('[data-junction]').addEventListener('click', () => setView(false), { signal });
  $('[data-vehicles]').addEventListener('click', (event) => {
    vehiclesVisible = !vehiclesVisible;
    event.currentTarget.setAttribute('aria-pressed', String(vehiclesVisible));
    event.currentTarget.textContent = `3D vehicles: ${vehiclesVisible ? 'On' : 'Off'}`;
    layer.group.visible = vehiclesVisible;
    for (const view of junctionViews) view.layer.group.visible = vehiclesVisible;
    updateTracks();
    renderMetrics(true);
    engine.scheduler.markDirty();
  }, { signal });
  $('[data-export-events]').addEventListener('click', () => { if (currentRun) download(`${currentRun.run_id}-essential-events.csv`, eventsToCsv(currentRun)); }, { signal });
  $('[data-export-observations]').addEventListener('click', () => { if (currentRun) download(`${currentRun.run_id}-retained-observations.csv`, observationsToCsv(currentRun)); }, { signal });
  video.addEventListener('loadedmetadata', () => syncVideo(video, 0, true), { signal });
  $('[data-crossing-filter]').addEventListener('change', (event) => {
    crossingFilter = event.target.value;
    rebuildCrossing();
  }, { signal });
  $('[data-export-visits]').addEventListener('click', () => {
    if (currentRun && crossingGeometry) download(`${currentRun.run_id}-occupancy-visits.csv`, visitsToCsv(currentRun, crossingAnalytics, crossingFilter));
  }, { signal });
  $('[data-export-midpoints]').addEventListener('click', () => {
    if (currentRun && crossingGeometry?.midpoint) download(`${currentRun.run_id}-midpoint-passages.csv`, midpointEventsToCsv(currentRun, crossingAnalytics, crossingFilter));
  }, { signal });

  if (!integrated) try {
    const response = await fetchImpl('data/traffic/sites.json', { signal });
    if (response.ok) {
      const sites = await response.json();
      for (const site of sites) {
        if (site.id !== manifest.id && /^[a-z0-9-]+$/.test(site.id)) siteSelect.append(new Option(site.title || site.id, site.id));
      }
    }
  } catch { /* the active replay remains available if the launcher registry is unavailable */ }

  await loadRun(runSelect.value);
  if (manifest.default_view && !integrated) setView(false);

  return {
    root,
    pause() {
      clock.pause();
      syncVideoPlayback();
      renderClock();
    },
    selectRun: loadRun,
    seek,
    get currentRun() { return currentRun; },
    get playing() { return clock.playing; },
    get timeMs() { return clock.timeMs; },
    dispose() {
      if (disposed) return;
      disposed = true;
      ++loadSequence;
      abort.abort(); loadController?.abort();
      clock.pause(); video.pause(); video.removeAttribute('src'); video.load();
      crossingEditor?.dispose();
      clearJunctionViews();
      layer.dispose();
      engine._activeTweens?.delete(tween);
      clearTimeout(downloadTimer);
      root.remove();
    },
  };
}
