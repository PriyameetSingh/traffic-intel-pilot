import * as THREE from 'three';
import './crossing-editor.css';
import { makeProjector, makeUnprojector } from '../workers/geo-utils.js';
import {
  CROSSING_SCHEMA_VERSION,
  validateCrossingGeometry,
} from '../controllers/CrossingGeometry.js';
import { CrossingLayer } from '../layers/CrossingLayer.js';

const COMPASS = ['North', 'North-east', 'East', 'South-east', 'South', 'South-west', 'West', 'North-west'];
const DRAW_EVENTS = ['pointerdown', 'pointerup', 'click', 'dblclick', 'contextmenu'];
const DEFAULT_IITK_CAMERA = 'IIT GATE TIRAHA _BOX2';

function defaultRun(manifest) {
  return manifest.runs?.find((run) => run.id === manifest.default_run_id) ?? manifest.runs?.[0];
}

function cameraName(manifest, run) {
  return run?.camera ?? manifest.camera ?? defaultRun(manifest)?.camera
    ?? (manifest.id === 'iitk-gate' ? DEFAULT_IITK_CAMERA : '');
}

function dataBaseUrl(baseUrl) {
  return String(baseUrl).replace(/\/+$/, '');
}

function viewGeometryUrl(baseUrl, camera) {
  return `${dataBaseUrl(baseUrl)}/crossings/${encodeURIComponent(camera)}.json`;
}

function crossingEndpoint(siteId, camera) {
  return `/api/traffic/${siteId}/crossing?view=${encodeURIComponent(camera)}`;
}

/**
 * Mount the authoritative operator geometry editor. Detector model identity is
 * deliberately ignored; only the active run's camera selects a geometry view.
 */
export async function mountCrossingEditor({
  root,
  engine,
  manifest,
  baseUrl,
  onChange = async () => {},
  fetchImpl = fetch,
  getRun,
  run,
}) {
  if (!root || !engine?.scene || !engine.camera || !engine.renderer?.domElement) {
    throw new TypeError('Crossing editor requires a root and an initialized engine');
  }
  if (!manifest || !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(manifest.id ?? '')) {
    throw new TypeError('Crossing editor requires a kebab-case manifest.id');
  }
  const siteId = manifest.id;
  const initialRun = run ?? (getRun ? await getRun() : defaultRun(manifest));
  const initialCamera = cameraName(manifest, initialRun);
  if (typeof initialCamera !== 'string' || !initialCamera.trim()) {
    throw new TypeError('The initial run must identify its camera');
  }

  const panel = document.createElement('section');
  panel.className = 'crossing-editor';
  panel.setAttribute('aria-label', 'Operator crossing geometry');
  panel.innerHTML = `
    <div class="crossing-editor__surface" data-surface hidden aria-hidden="true"></div>
    <div class="crossing-editor__panel">
      <div class="crossing-editor__notice">PROPOSAL GEOMETRY · OPERATOR-DRAWN · UNSURVEYED</div>
      <h2>Crossing geometry</h2>
      <p class="crossing-editor__camera" data-camera></p>
      <p class="crossing-editor__summary" data-summary>Loading saved geometry…</p>
      <label>Zone label<input data-zone-label type="text" maxlength="120" value="Operator-drawn crossing"></label>
      <div class="crossing-editor__labels">
        <label>Positive direction<input data-positive type="text" maxlength="80" value="North" placeholder="Compass direction"></label>
        <label>Negative direction<input data-negative type="text" maxlength="80" value="South" placeholder="Compass direction"></label>
      </div>
      <div class="crossing-editor__actions">
        <button type="button" data-open-zone>Draw / replace zone</button>
        <button type="button" data-open-midpoint>Set / replace midpoint</button>
        <button type="button" class="crossing-editor__primary" data-finish>Finish &amp; save</button>
        <button type="button" data-cancel disabled>Cancel drawing</button>
        <button type="button" class="crossing-editor__danger" data-remove disabled>Remove saved geometry</button>
      </div>
      <p class="crossing-editor__counter" data-counter role="status" aria-live="polite">No active drawing.</p>
      <p class="crossing-editor__help" data-help>Draw 3–32 zone vertices, or a separate 2-point midpoint line. Saved geometry remains visible while you draft.</p>
      <p class="crossing-editor__error" data-error role="alert"></p>
      <p class="crossing-editor__status" data-status role="status" aria-live="polite"></p>
    </div>`;
  root.append(panel);

  const $ = (selector) => panel.querySelector(selector);
  const surface = $('[data-surface]');
  const canvas = engine.renderer.domElement;
  const layer = new CrossingLayer(engine.scene, engine.cityConfig);
  const project = makeProjector(engine.cityConfig.origin);
  const unproject = makeUnprojector(engine.cityConfig.origin);
  const raycaster = new THREE.Raycaster();
  const ground = new THREE.Plane(new THREE.Vector3(0, 1, 0), 0);
  const ndc = new THREE.Vector2();
  const hit = new THREE.Vector3();
  const abort = new AbortController();
  let loadController = null;
  let activeCamera = initialCamera;
  let endpoint = crossingEndpoint(siteId, activeCamera);
  let acceptedGeometry = null;
  let mode = null;
  let points = [];
  let hover = null;
  let saving = false;
  let loading = false;
  let disposed = false;
  let previousOrbitEnabled = null;
  let viewSequence = 0;

  function dirty() {
    engine.scheduler?.markDirty();
  }

  function setError(message = '') {
    $('[data-error]').textContent = message;
  }

  function setStatus(message = '') {
    $('[data-status]').textContent = message;
  }

  function updateSummary() {
    $('[data-camera]').textContent = `Site: ${siteId} · Camera: ${activeCamera}`;
    $('[data-remove]').disabled = saving || loading || !acceptedGeometry || Boolean(mode);
    if (!acceptedGeometry) {
      $('[data-summary]').textContent = 'No accepted geometry for this camera. Occupancy is unavailable until a zone is drawn and saved.';
      return;
    }
    $('[data-summary]').textContent = acceptedGeometry.midpoint
      ? `Saved camera zone with ${acceptedGeometry.zone.coordinates.length} vertices and midpoint · ${acceptedGeometry.review_status}`
      : `Saved camera zone with ${acceptedGeometry.zone.coordinates.length} vertices · midpoint analytics unavailable`;
  }

  function syncControls() {
    const busy = saving || loading;
    $('[data-open-zone]').disabled = busy;
    $('[data-open-midpoint]').disabled = busy;
    $('[data-finish]').disabled = busy;
    $('[data-cancel]').disabled = busy || !mode;
    $('[data-zone-label]').disabled = busy;
    $('[data-positive]').disabled = busy;
    $('[data-negative]').disabled = busy;
    panel.setAttribute('aria-busy', String(busy));
    updateSummary();
  }

  function updateDraft() {
    if (!mode) return;
    const displayedPoints = hover ? [...points, hover] : [...points];
    layer.setDraft({ mode, points: displayedPoints });
    dirty();
    const count = points.length;
    if (mode === 'zone') {
      $('[data-counter]').textContent = `${count} / 32 zone vertices${count < 3 ? ` · ${3 - count} more required` : ' · Finish & save when ready'}`;
      if (count > 32) setError('A zone cannot contain more than 32 vertices.');
      else setError();
    } else {
      $('[data-counter]').textContent = `${count} / 2 midpoint points${count < 2 ? ' · click the ground to continue' : ' · Finish & save when ready'}`;
      if (count === 2 && points[0][0] === points[1][0] && points[0][1] === points[1][1]) {
        setError('The midpoint line must have two different endpoints.');
      } else {
        setError();
      }
    }
  }

  function compassLabels(start, end) {
    const a = project(start[0], start[1]);
    const b = project(end[0], end[1]);
    const east = -(b.x - a.x);
    const north = b.z - a.z;
    // The positive direction crosses start→end from its negative signed
    // normal side to its positive signed normal side (the left normal).
    const normalEast = -north;
    const normalNorth = east;
    if (Math.abs(normalEast) + Math.abs(normalNorth) < 1e-12) {
      return { positive: 'Positive normal', negative: 'Negative normal' };
    }
    const index = ((Math.round(Math.atan2(normalEast, normalNorth) / (Math.PI / 4)) % 8) + 8) % 8;
    return { positive: COMPASS[index], negative: COMPASS[(index + 4) % 8] };
  }

  function restoreOrbit() {
    if (previousOrbitEnabled !== null && engine.cameraRig?.orbit) {
      engine.cameraRig.orbit.enabled = previousOrbitEnabled;
    }
    previousOrbitEnabled = null;
  }

  function stopDrawing() {
    mode = null;
    points = [];
    hover = null;
    surface.hidden = true;
    layer.setDraft(null);
    $('[data-counter]').textContent = 'No active drawing.';
    restoreOrbit();
    syncControls();
    dirty();
  }

  function open(nextMode) {
    if (disposed || saving || loading) return;
    if (nextMode !== 'zone' && nextMode !== 'midpoint') throw new RangeError('Drawing mode must be zone or midpoint');
    if (previousOrbitEnabled === null) previousOrbitEnabled = engine.cameraRig?.orbit?.enabled ?? null;
    if (engine.cameraRig?.orbit) engine.cameraRig.orbit.enabled = false;
    mode = nextMode;
    points = [];
    hover = null;
    surface.hidden = false;
    setStatus();
    $('[data-help]').textContent = nextMode === 'zone'
      ? 'Click 3–32 ground vertices in order. The last segment closes automatically. Escape cancels this draft.'
      : 'Click two different ground endpoints. The dashed orange line is the midpoint; its positive direction is the left normal of start→end.';
    updateSummary();
    syncControls();
    updateDraft();
  }

  function populateLabels(geometry) {
    $('[data-zone-label]').value = geometry?.zone?.label ?? 'Operator-drawn crossing';
    $('[data-positive]').value = geometry?.direction_labels?.positive ?? 'North';
    $('[data-negative]').value = geometry?.direction_labels?.negative ?? 'South';
  }

  function candidateFromInputs() {
    if (mode === 'zone' && (points.length < 3 || points.length > 32)) {
      setError('Finish the zone with 3 to 32 vertices before saving.');
      return undefined;
    }
    if (mode === 'midpoint' && points.length !== 2) {
      setError('Set exactly two midpoint endpoints before saving.');
      return undefined;
    }
    const coordinates = mode === 'zone' ? points.map((point) => [...point]) : acceptedGeometry?.zone?.coordinates;
    const midpoint = mode === 'midpoint'
      ? { start: [...points[0]], end: [...points[1]] }
      : acceptedGeometry?.midpoint ?? null;
    let labels = {
      positive: $('[data-positive]').value.trim(),
      negative: $('[data-negative]').value.trim(),
    };
    const defaults = midpoint
      ? compassLabels(midpoint.start, midpoint.end)
      : { positive: 'North', negative: 'South' };
    labels = {
      positive: labels.positive || defaults.positive,
      negative: labels.negative || defaults.negative,
    };
    return {
      schema_version: CROSSING_SCHEMA_VERSION,
      replay_id: siteId,
      camera: activeCamera,
      review_status: 'operator_drawn_unsurveyed',
      updated_at: new Date().toISOString(),
      zone: {
        label: $('[data-zone-label]').value.trim(),
        coordinates,
      },
      midpoint,
      direction_labels: labels,
      provenance: { source: '3d_operator_drawing' },
    };
  }

  async function responseError(response) {
    const payload = await response.json().catch(() => null);
    return payload?.errors?.join('; ') || `HTTP ${response.status}`;
  }

  async function persist(candidate) {
    if (saving || loading || disposed) return;
    const sequence = viewSequence;
    if (candidate !== null) {
      const validation = validateCrossingGeometry(candidate, { replayId: siteId });
      if (!validation.ok || candidate.camera !== activeCamera) {
        setError([...validation.errors, ...(candidate.camera === activeCamera ? [] : ['Camera changed before the candidate was created.'])].join(' '));
        return;
      }
    }
    saving = true;
    setError();
    setStatus(candidate === null ? 'Removing saved camera geometry…' : 'Saving camera geometry…');
    syncControls();
    try {
      const response = await fetchImpl(endpoint, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(candidate),
      });
      if (!response.ok) throw new Error(await responseError(response));
      if (disposed || sequence !== viewSequence) return;
      acceptedGeometry = candidate;
      layer.setGeometry(acceptedGeometry);
      stopDrawing();
      populateLabels(acceptedGeometry);
      updateSummary();
      setStatus('Saved locally. Applying camera geometry…');
      dirty();
    } catch (error) {
      if (!disposed && sequence === viewSequence) {
        setError(`Save failed: ${error.message}. The previously accepted camera geometry is unchanged.`);
        setStatus('Geometry was not saved.');
      }
      return;
    } finally {
      if (!disposed && sequence === viewSequence) {
        saving = false;
        syncControls();
      }
    }

    // Persistence and accepted state have already succeeded. A consumer error
    // is reported as such rather than falsely claiming that the save rolled back.
    try {
      await onChange(candidate);
      if (!disposed && sequence === viewSequence) {
        setStatus(candidate ? 'Camera geometry saved. Proposal analytics updated.' : 'Saved camera geometry removed. Proposal analytics updated.');
      }
    } catch (error) {
      if (!disposed && sequence === viewSequence) setStatus(`Geometry was saved, but the analytics update failed: ${error.message}`);
    }
  }

  function finish() {
    const candidate = candidateFromInputs();
    if (candidate !== undefined) persist(candidate);
  }

  function groundCoordinate(event) {
    const rect = canvas.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    ndc.set(
      ((event.clientX - rect.left) / rect.width) * 2 - 1,
      -((event.clientY - rect.top) / rect.height) * 2 + 1,
    );
    raycaster.setFromCamera(ndc, engine.camera);
    if (!raycaster.ray.intersectPlane(ground, hit)) return null;
    const coordinate = unproject(hit.x, hit.z);
    if (!Number.isFinite(coordinate.lon) || !Number.isFinite(coordinate.lat)
      || Math.abs(coordinate.lon) > 180 || Math.abs(coordinate.lat) > 90) return null;
    return [coordinate.lon, coordinate.lat];
  }

  for (const type of DRAW_EVENTS) {
    surface.addEventListener(type, (event) => {
      if (!mode) return;
      event.preventDefault();
      event.stopPropagation();
      if (type !== 'pointerdown' || event.button !== 0 || saving) return;
      const coordinate = groundCoordinate(event);
      if (!coordinate) {
        setError('Click where the camera ray meets the ground plane.');
        return;
      }
      const maximum = mode === 'zone' ? 32 : 2;
      if (points.length >= maximum) {
        setError(`This ${mode} already has the maximum ${maximum} points. Finish or replace the drawing.`);
        return;
      }
      points.push(coordinate);
      hover = null;
      if (mode === 'midpoint' && points.length === 2) {
        const labels = compassLabels(points[0], points[1]);
        $('[data-positive]').value = labels.positive;
        $('[data-negative]').value = labels.negative;
      }
      updateDraft();
    }, { signal: abort.signal });
  }

  surface.addEventListener('pointermove', (event) => {
    if (!mode || saving || points.length >= (mode === 'zone' ? 32 : 2)) return;
    event.preventDefault();
    event.stopPropagation();
    const coordinate = groundCoordinate(event);
    hover = coordinate;
    if (coordinate) updateDraft();
  }, { signal: abort.signal });
  surface.addEventListener('pointerleave', () => {
    if (!mode) return;
    hover = null;
    updateDraft();
  }, { signal: abort.signal });
  surface.addEventListener('wheel', (event) => {
    if (mode) {
      event.preventDefault();
      event.stopPropagation();
    }
  }, { signal: abort.signal, passive: false });
  document.addEventListener('keydown', (event) => {
    if (mode && event.key === 'Escape' && !saving) {
      event.preventDefault();
      event.stopPropagation();
      stopDrawing();
      setStatus('Draft cancelled; saved geometry is unchanged.');
    }
  }, { signal: abort.signal, capture: true });

  $('[data-open-zone]').addEventListener('click', () => open('zone'), { signal: abort.signal });
  $('[data-open-midpoint]').addEventListener('click', () => open('midpoint'), { signal: abort.signal });
  $('[data-finish]').addEventListener('click', finish, { signal: abort.signal });
  $('[data-cancel]').addEventListener('click', () => {
    if (saving) return;
    stopDrawing();
    populateLabels(acceptedGeometry);
    setError();
    setStatus('Draft cancelled; saved geometry is unchanged.');
  }, { signal: abort.signal });
  $('[data-remove]').addEventListener('click', () => persist(null), { signal: abort.signal });

  async function setRun(run) {
    const nextCamera = run?.camera;
    if (typeof nextCamera !== 'string' || !nextCamera.trim()) {
      throw new TypeError('setRun requires run.camera');
    }
    const sequence = ++viewSequence;
    loadController?.abort();
    loadController = new AbortController();
    const { signal } = loadController;
    saving = false;
    loading = true;
    activeCamera = nextCamera;
    endpoint = crossingEndpoint(siteId, activeCamera);
    acceptedGeometry = null;
    layer.setGeometry(null);
    stopDrawing();
    populateLabels(null);
    setError();
    setStatus(`Loading geometry for ${activeCamera}…`);
    syncControls();
    dirty();

    try {
      let response = await fetchImpl(viewGeometryUrl(baseUrl, activeCamera), { cache: 'no-store', signal });
      if (disposed || sequence !== viewSequence) return;
      let legacyFallback = false;
      if (response.status === 404 && siteId === 'iitk-gate' && activeCamera === DEFAULT_IITK_CAMERA) {
        // The original file belongs only to BOX2; it is never a fallback for
        // another IITK camera or for another junction.
        response = await fetchImpl(`${dataBaseUrl(baseUrl)}/crossing.json`, { cache: 'no-store', signal });
        if (disposed || sequence !== viewSequence) return;
        legacyFallback = true;
      }
      let loaded = null;
      if (response.status !== 404) {
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        loaded = await response.json();
        if (disposed || sequence !== viewSequence) return;
        if (loaded !== null) {
          const validation = validateCrossingGeometry(loaded, { replayId: siteId });
          if (!validation.ok || loaded.camera !== activeCamera) {
            const cameraError = loaded.camera === activeCamera ? [] : ['saved camera does not match the active view'];
            throw new Error([...validation.errors, ...cameraError].join(' '));
          }
        }
      }
      acceptedGeometry = loaded;
      layer.setGeometry(acceptedGeometry);
      populateLabels(acceptedGeometry);
      setStatus(acceptedGeometry
        ? `Loaded saved operator geometry for this camera${legacyFallback ? ' from legacy crossing.json' : ''}.`
        : 'No saved crossing geometry for this camera.');
    } catch (error) {
      if (disposed || sequence !== viewSequence) return;
      acceptedGeometry = null;
      layer.setGeometry(null);
      setError(`Could not load saved camera geometry: ${error.message}`);
      setStatus('No saved geometry was accepted for this camera.');
    } finally {
      if (!disposed && sequence === viewSequence) {
        loading = false;
        syncControls();
        dirty();
      }
    }
  }

  const handle = {
    get geometry() { return acceptedGeometry; },
    open,
    setRun,
    dispose: handleDispose,
  };

  function handleDispose() {
    if (disposed) return;
    disposed = true;
    loadController?.abort();
    abort.abort();
    surface.hidden = true;
    layer.setDraft(null);
    restoreOrbit();
    layer.dispose();
    panel.remove();
    dirty();
  }

  await setRun({ camera: initialCamera });
  return handle;
}
