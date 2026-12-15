// @ts-check
import { canonicalTrafficClass } from '../layers/TrafficReplayLayer.js';
import { makeProjector } from '../workers/geo-utils.js';
import { toCsv } from './TrafficReplayMath.js';

export const OCCUPANCY_ENTRY_SAMPLES = 3;
export const OCCUPANCY_EXIT_SAMPLES = 2;
export const OCCUPANCY_GAP_EXPIRY_MS = 2000;
export const MIDPOINT_MAX_SAMPLE_GAP_MS = 750;
export const MIDPOINT_HYSTERESIS_M = 0.15;

const GEOMETRY_SCHEMA = 'iitk-crossing-geometry-v1';
const BOUNDARY_EPSILON_M = 1e-7;
const VEHICLES = new Set(['bicycle', 'motorcycle', 'auto', 'car', 'bus', 'truck']);
const COMPASS_LABELS = [
  'Eastbound', 'Northeastbound', 'Northbound', 'Northwestbound',
  'Westbound', 'Southwestbound', 'Southbound', 'Southeastbound',
];

function assertFinitePoint(value, name) {
  if (!Array.isArray(value) || value.length !== 2 || !Number.isFinite(value[0]) || !Number.isFinite(value[1])
    || value[0] < -180 || value[0] > 180 || value[1] < -90 || value[1] > 90) {
    throw new TypeError(`${name} must be a finite [longitude, latitude] pair`);
  }
}

function distinctProjected(a, b) {
  return Math.abs(a.east - b.east) > 1e-9 || Math.abs(a.north - b.north) > 1e-9;
}

function segmentsIntersect(a, b, c, d) {
  const cross = (p, q, r) => (q.east - p.east) * (r.north - p.north) - (q.north - p.north) * (r.east - p.east);
  const onSegment = (p, q, r) => Math.abs(cross(p, q, r)) <= BOUNDARY_EPSILON_M
    && r.east >= Math.min(p.east, q.east) - BOUNDARY_EPSILON_M
    && r.east <= Math.max(p.east, q.east) + BOUNDARY_EPSILON_M
    && r.north >= Math.min(p.north, q.north) - BOUNDARY_EPSILON_M
    && r.north <= Math.max(p.north, q.north) + BOUNDARY_EPSILON_M;
  const abC = cross(a, b, c), abD = cross(a, b, d);
  const cdA = cross(c, d, a), cdB = cross(c, d, b);
  if (((abC > 0 && abD < 0) || (abC < 0 && abD > 0))
    && ((cdA > 0 && cdB < 0) || (cdA < 0 && cdB > 0))) return true;
  return onSegment(a, b, c) || onSegment(a, b, d) || onSegment(c, d, a) || onSegment(c, d, b);
}

function validateSimplePolygon(ring) {
  let twiceArea = 0;
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i], b = ring[(i + 1) % ring.length];
    if (!distinctProjected(a, b)) throw new TypeError('Crossing zone has a zero-length edge');
    twiceArea += a.east * b.north - b.east * a.north;
  }
  if (Math.abs(twiceArea) <= 1e-8) throw new TypeError('Crossing zone has zero area');
  for (let i = 0; i < ring.length; i++) {
    const a = ring[i], b = ring[(i + 1) % ring.length];
    for (let j = i + 1; j < ring.length; j++) {
      if (j === i + 1 || (i === 0 && j === ring.length - 1)) continue;
      const c = ring[j], d = ring[(j + 1) % ring.length];
      if (segmentsIntersect(a, b, c, d)) throw new TypeError('Crossing zone must be a simple polygon');
    }
  }
}

/** Project lon/lat to the same pole-relative ENU convention as replay samples. */
function projectPoint(project, pole, lonLat) {
  const point = project(lonLat[0], lonLat[1]);
  return { east: pole.x - point.x, north: point.z - pole.z };
}

function normalizeGeometry(geometry, project, pole) {
  if (geometry === null || geometry === undefined) return null;
  if (typeof geometry !== 'object' || Array.isArray(geometry)) throw new TypeError('Crossing geometry must be an object or null');
  if (geometry.schema_version !== GEOMETRY_SCHEMA) throw new TypeError(`Crossing geometry schema must be ${GEOMETRY_SCHEMA}`);
  const coordinates = geometry.zone?.coordinates;
  if (!Array.isArray(coordinates) || coordinates.length < 3 || coordinates.length > 32) {
    throw new TypeError('Crossing zone must contain 3 to 32 positions');
  }
  coordinates.forEach((point, index) => assertFinitePoint(point, `zone.coordinates[${index}]`));
  let localRing = coordinates.map((point) => projectPoint(project, pole, point));
  const first = coordinates[0], last = coordinates[coordinates.length - 1];
  if (first[0] === last[0] && first[1] === last[1]) localRing = localRing.slice(0, -1);
  if (localRing.length < 3) throw new TypeError('Crossing zone must have at least three distinct vertices');
  validateSimplePolygon(localRing);

  let midpoint = null;
  if (geometry.midpoint !== null && geometry.midpoint !== undefined) {
    assertFinitePoint(geometry.midpoint.start, 'midpoint.start');
    assertFinitePoint(geometry.midpoint.end, 'midpoint.end');
    const start = projectPoint(project, pole, geometry.midpoint.start);
    const end = projectPoint(project, pole, geometry.midpoint.end);
    const east = end.east - start.east, north = end.north - start.north;
    const length = Math.hypot(east, north);
    if (length <= 1e-9) throw new TypeError('Midpoint start and end must be distinct');
    midpoint = { start, end, normalEast: -north / length, normalNorth: east / length };
  }

  const labels = geometry.direction_labels;
  if (labels !== undefined && (typeof labels !== 'object' || labels === null
    || (labels.positive !== undefined && typeof labels.positive !== 'string')
    || (labels.negative !== undefined && typeof labels.negative !== 'string'))) {
    throw new TypeError('direction_labels must contain string labels');
  }
  let directionLabels = null;
  if (midpoint) {
    const angle = (Math.atan2(midpoint.normalNorth, midpoint.normalEast) * 180 / Math.PI + 360) % 360;
    const compassIndex = Math.round(angle / 45) % 8;
    directionLabels = {
      positive: labels?.positive?.trim() || COMPASS_LABELS[compassIndex],
      negative: labels?.negative?.trim() || COMPASS_LABELS[(compassIndex + 4) % 8],
    };
  }
  return { ring: localRing, midpoint, directionLabels };
}

function pointOnSegment(eastM, northM, a, b) {
  const east = b.east - a.east, north = b.north - a.north;
  const length = Math.hypot(east, north);
  const cross = (eastM - a.east) * north - (northM - a.north) * east;
  if (Math.abs(cross) > BOUNDARY_EPSILON_M * Math.max(1, length)) return false;
  return eastM >= Math.min(a.east, b.east) - BOUNDARY_EPSILON_M
    && eastM <= Math.max(a.east, b.east) + BOUNDARY_EPSILON_M
    && northM >= Math.min(a.north, b.north) - BOUNDARY_EPSILON_M
    && northM <= Math.max(a.north, b.north) + BOUNDARY_EPSILON_M;
}

/** Boundary is inside. The explicit segment test removes ray-casting tie ambiguity. */
function containsPoint(ring, eastM, northM) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const a = ring[j], b = ring[i];
    if (pointOnSegment(eastM, northM, a, b)) return true;
    const crosses = (a.north > northM) !== (b.north > northM);
    if (crosses) {
      const intersectionEast = a.east + (northM - a.north) * (b.east - a.east) / (b.north - a.north);
      if (eastM < intersectionEast) inside = !inside;
    }
  }
  return inside;
}

function signedMidpointDistance(midpoint, sample) {
  return midpoint.normalEast * (sample.eastM - midpoint.start.east)
    + midpoint.normalNorth * (sample.northM - midpoint.start.north);
}

function normalizeFilter(filter) {
  if (filter === 'all' || filter === 'person' || filter === 'vehicles') return filter;
  throw new RangeError(`Unknown crossing filter: ${filter}`);
}

function matchesFilter(sampleOrVisit, filter) {
  if (filter === 'all') return true;
  if (filter === 'person') return sampleOrVisit.canonicalClass === 'person';
  return VEHICLES.has(sampleOrVisit.canonicalClass);
}

function upperBound(values, target) {
  let low = 0, high = values.length;
  while (low < high) {
    const middle = (low + high) >>> 1;
    if (values[middle] <= target) low = middle + 1;
    else high = middle;
  }
  return low;
}

function sourceTimestamp(run, timeMs) {
  const start = Date.parse(run.source_start_iso);
  return Number.isFinite(start) && Number.isFinite(timeMs) ? new Date(start + timeMs).toISOString() : '';
}

function parseRunSamples(run) {
  return (run.tracks ?? []).map((track, trackIndex) => {
    if (!Array.isArray(track.samples)) throw new TypeError(`Track ${trackIndex} samples must be an array`);
    const samples = track.samples.map((raw, sampleIndex) => {
      if (!Array.isArray(raw) || raw.length < 7 || !Number.isFinite(raw[0]) || !Number.isFinite(raw[1]) || !Number.isFinite(raw[2])) {
        throw new TypeError(`Invalid sample at track ${trackIndex}, index ${sampleIndex}`);
      }
      const classIndex = raw[6];
      const className = run.classes?.[classIndex] ?? 'unknown';
      return {
        timeMs: raw[0], eastM: raw[1], northM: raw[2],
        pixelX: Number.isFinite(raw[3]) ? raw[3] : null,
        pixelY: Number.isFinite(raw[4]) ? raw[4] : null,
        confidence: Number.isFinite(raw[5]) ? raw[5] : null,
        classIndex, className, canonicalClass: canonicalTrafficClass(className),
        sourceTimestamp: sourceTimestamp(run, raw[0]),
      };
    });
    samples.sort((a, b) => a.timeMs - b.timeMs);
    for (let i = 1; i < samples.length; i++) {
      if (samples[i].timeMs === samples[i - 1].timeMs) throw new TypeError(`Track ${trackIndex} has duplicate sample timestamps`);
    }
    return { tid: track.tid, samples };
  });
}

/**
 * Stateless-over-time proposal analytics for operator-drawn crossing geometry.
 * Visits use [entryTimeMs, occupancyEndTimeMs) intervals; no samples are interpolated
 * except the explicitly evidenced midpoint crossing timestamp.
 */
export class CrossingAnalytics {
  constructor(cityConfig) {
    if (!Number.isFinite(cityConfig?.origin?.lon) || !Number.isFinite(cityConfig?.origin?.lat)) {
      throw new TypeError('cityConfig.origin with finite lon/lat is required');
    }
    this.cityConfig = cityConfig;
    this.project = makeProjector(cityConfig.origin);
    this.run = null;
    this.geometry = null;
    this._normalized = null;
    this._visits = [];
    this._events = [];
    this._indices = new Map();
    this._durationMs = 0;
  }

  load(run, geometry) {
    if (!run || typeof run !== 'object') throw new TypeError('A replay run is required');
    if (!Number.isFinite(run.pole?.lng) || !Number.isFinite(run.pole?.lat)) throw new TypeError('run.pole with finite lng/lat is required');
    const projectedPole = this.project(run.pole.lng, run.pole.lat);
    const normalized = normalizeGeometry(geometry, this.project, projectedPole);
    const tracks = parseRunSamples(run);

    this.run = run;
    this.geometry = geometry ?? null;
    this._normalized = normalized;
    this._visits = [];
    this._events = [];
    this._durationMs = Number.isFinite(run.duration_ms) && run.duration_ms >= 0 ? run.duration_ms : 0;
    if (!Number.isFinite(run.duration_ms)) {
      for (const track of tracks) this._durationMs = Math.max(this._durationMs, track.samples.at(-1)?.timeMs ?? 0);
    }
    this._indices = new Map();
    if (!normalized) return this;

    let nextVisitNumber = 0;
    let nextEventNumber = 0;
    for (const track of tracks) {
      let active = null;
      let insideStreak = 0;
      let pendingEvidence = [];
      let previousObservation = null;

      const finish = (status, endTimeMs = null, exitSample = null) => {
        if (!active) return;
        const visit = active.visit;
        visit.status = status;
        visit.endTimeMs = endTimeMs;
        visit.exitSample = exitSample;
        visit.lastSample = active.lastSample;
        visit.occupancyEndTimeMs = status === 'completed' ? endTimeMs : active.lastSample.timeMs + OCCUPANCY_GAP_EXPIRY_MS;
        this._visits.push(visit);
        active = null;
        insideStreak = 0;
        pendingEvidence = [];
      };

      for (const sample of track.samples) {
        const inside = containsPoint(normalized.ring, sample.eastM, sample.northM);
        if (previousObservation && sample.timeMs - previousObservation.timeMs > OCCUPANCY_GAP_EXPIRY_MS) {
          if (active) finish('abandoned', active.lastSample.timeMs + OCCUPANCY_GAP_EXPIRY_MS);
          insideStreak = 0;
          pendingEvidence = [];
        }

        if (!active) {
          if (inside) {
            insideStreak++;
            pendingEvidence.push(sample);
            if (insideStreak === OCCUPANCY_ENTRY_SAMPLES) {
              const visitId = `${String(run.run_id ?? 'run')}:${String(track.tid)}:${nextVisitNumber++}`;
              const visit = {
                visitId, tid: track.tid,
                classIndex: sample.classIndex, className: sample.className, canonicalClass: sample.canonicalClass,
                status: 'incomplete', entryTimeMs: sample.timeMs, endTimeMs: null,
                occupancyEndTimeMs: sample.timeMs + OCCUPANCY_GAP_EXPIRY_MS,
                entrySample: sample, exitSample: null, lastSample: sample,
                samples: pendingEvidence.slice(), positivePassages: 0, negativePassages: 0,
              };
              active = { visit, lastSample: sample, previousMidpointSample: sample, directions: new Set() };
              pendingEvidence = [];
              insideStreak = 0;
            }
          } else {
            insideStreak = 0;
            pendingEvidence = [];
          }
          previousObservation = sample;
          continue;
        }

        active.visit.samples.push(sample);
        const gapMs = sample.timeMs - active.lastSample.timeMs;
        if (normalized.midpoint) {
          const previous = active.previousMidpointSample;
          const signedBefore = signedMidpointDistance(normalized.midpoint, previous);
          const signedAfter = signedMidpointDistance(normalized.midpoint, sample);
          const positive = signedBefore <= -MIDPOINT_HYSTERESIS_M && signedAfter >= MIDPOINT_HYSTERESIS_M;
          const negative = signedBefore >= MIDPOINT_HYSTERESIS_M && signedAfter <= -MIDPOINT_HYSTERESIS_M;
          const previousInside = containsPoint(normalized.ring, previous.eastM, previous.northM);
          const validBracket = inside && previousInside && gapMs <= MIDPOINT_MAX_SAMPLE_GAP_MS && (positive || negative);
          if (validBracket) {
            const direction = positive ? 'positive' : 'negative';
            if (!active.directions.has(direction)) {
              const denominator = signedAfter - signedBefore;
              const alpha = -signedBefore / denominator;
              const timeMs = previous.timeMs + alpha * (sample.timeMs - previous.timeMs);
              const event = {
                eventId: `${active.visit.visitId}:midpoint:${nextEventNumber++}`,
                visitId: active.visit.visitId, tid: track.tid,
                classIndex: active.visit.classIndex, className: active.visit.className, canonicalClass: active.visit.canonicalClass,
                timeMs, sourceTimestamp: sourceTimestamp(run, timeMs), direction,
                directionLabel: normalized.directionLabels[direction], interpolated: true,
                beforeSample: previous, afterSample: sample,
                signedNormalBeforeM: signedBefore, signedNormalAfterM: signedAfter,
              };
              active.directions.add(direction);
              if (direction === 'positive') active.visit.positivePassages++;
              else active.visit.negativePassages++;
              this._events.push(event);
            }
          }
          active.previousMidpointSample = sample;
        }

        active.lastSample = sample;
        if (inside) {
          insideStreak = 0;
        } else {
          insideStreak++;
          if (insideStreak === OCCUPANCY_EXIT_SAMPLES) finish('completed', sample.timeMs, sample);
        }
        previousObservation = sample;
      }

      if (active) {
        const gapAtRunEnd = this._durationMs - active.lastSample.timeMs;
        if (gapAtRunEnd > OCCUPANCY_GAP_EXPIRY_MS) finish('abandoned', active.lastSample.timeMs + OCCUPANCY_GAP_EXPIRY_MS);
        else finish('incomplete');
      }
    }

    this._visits.sort((a, b) => a.entryTimeMs - b.entryTimeMs || String(a.visitId).localeCompare(String(b.visitId)));
    this._events.sort((a, b) => a.timeMs - b.timeMs || String(a.eventId).localeCompare(String(b.eventId)));
    this._buildIndices();
    return this;
  }

  _buildIndices() {
    for (const filter of ['all', 'person', 'vehicles']) {
      const visits = this._visits.filter((visit) => matchesFilter(visit, filter));
      const events = this._events.filter((event) => matchesFilter(event, filter));
      this._indices.set(filter, {
        visits,
        entryTimes: visits.map((visit) => visit.entryTimeMs),
        occupancyEndTimes: visits.map((visit) => visit.occupancyEndTimeMs).sort((a, b) => a - b),
        events,
        eventTimes: events.map((event) => event.timeMs),
        positiveTimes: events.filter((event) => event.direction === 'positive').map((event) => event.timeMs),
        negativeTimes: events.filter((event) => event.direction === 'negative').map((event) => event.timeMs),
      });
    }
  }

  metricsAt(timeMs, filter = 'all') {
    normalizeFilter(filter);
    if (!Number.isFinite(timeMs)) throw new TypeError('timeMs must be finite');
    const midpointConfigured = Boolean(this._normalized?.midpoint);
    const base = {
      configured: Boolean(this._normalized), midpointConfigured, occupancy: 0,
      midpointPassages: midpointConfigured ? 0 : null,
      midpointRatePerMinute: midpointConfigured ? 0 : null,
      directions: midpointConfigured ? { positive: 0, negative: 0 } : null,
      directionLabels: midpointConfigured ? { ...this._normalized.directionLabels } : null,
    };
    if (!this._normalized) return base;
    const index = this._indices.get(filter);
    base.occupancy = timeMs < 0 ? 0 : upperBound(index.entryTimes, timeMs) - upperBound(index.occupancyEndTimes, timeMs);
    if (!midpointConfigured) return base;
    const count = upperBound(index.eventTimes, timeMs);
    base.midpointPassages = count;
    base.directions.positive = upperBound(index.positiveTimes, timeMs);
    base.directions.negative = upperBound(index.negativeTimes, timeMs);
    if (timeMs > 0) {
      const elapsedMs = Math.min(60000, timeMs);
      const windowCount = count - upperBound(index.eventTimes, timeMs - 60000);
      base.midpointRatePerMinute = windowCount * 60000 / elapsedMs;
    }
    return base;
  }

  series(filter = 'all') {
    normalizeFilter(filter);
    const occupancy = [], cumulative = [];
    const append = (timeMs) => {
      const metrics = this.metricsAt(timeMs, filter);
      occupancy.push({ timeMs, value: metrics.occupancy });
      cumulative.push({ timeMs, value: metrics.midpointPassages });
    };
    for (let timeMs = 0; timeMs <= this._durationMs; timeMs += 1000) append(timeMs);
    if (this._durationMs % 1000 !== 0) append(this._durationMs);
    return { occupancy, cumulative };
  }

  visits(filter = 'all') {
    normalizeFilter(filter);
    return (this._indices.get(filter)?.visits ?? []).slice();
  }

  midpointEvents(filter = 'all') {
    normalizeFilter(filter);
    return (this._indices.get(filter)?.events ?? []).slice();
  }
}

export function visitsToCsv(run, analytics, filter = 'all') {
  const rows = analytics.visits(filter).map((visit) => {
    const entry = visit.entrySample, exit = visit.exitSample, last = visit.lastSample;
    return [
      run.run_id, run.camera, visit.visitId, visit.tid, visit.className, visit.canonicalClass,
      visit.status, visit.entryTimeMs, entry?.sourceTimestamp ?? '', visit.exitSample ? visit.endTimeMs : '', exit?.sourceTimestamp ?? '',
      visit.status === 'incomplete' ? '' : visit.endTimeMs, visit.status === 'incomplete' ? '' : sourceTimestamp(run, visit.endTimeMs),
      last?.timeMs ?? '', last?.sourceTimestamp ?? '', visit.positivePassages, visit.negativePassages,
      entry?.pixelX ?? '', entry?.pixelY ?? '', entry?.confidence ?? '',
      exit?.pixelX ?? '', exit?.pixelY ?? '', exit?.confidence ?? '',
      last?.pixelX ?? '', last?.pixelY ?? '', last?.confidence ?? '',
    ];
  });
  return toCsv([
    'run_id', 'camera', 'visit_id', 'tid', 'class_name', 'canonical_class', 'status',
    'entry_time_ms', 'entry_source_timestamp', 'exit_time_ms', 'exit_source_timestamp',
    'end_time_ms', 'end_source_timestamp', 'last_observation_time_ms', 'last_observation_source_timestamp',
    'positive_passages', 'negative_passages',
    'entry_pixel_x', 'entry_pixel_y', 'entry_confidence',
    'exit_pixel_x', 'exit_pixel_y', 'exit_confidence',
    'last_observation_pixel_x', 'last_observation_pixel_y', 'last_observation_confidence',
  ], rows);
}

export function midpointEventsToCsv(run, analytics, filter = 'all') {
  const rows = analytics.midpointEvents(filter).map((event) => {
    const before = event.beforeSample, after = event.afterSample;
    return [
      run.run_id, run.camera, event.eventId, event.visitId, event.tid, event.className, event.canonicalClass,
      event.timeMs, event.sourceTimestamp, event.direction, event.directionLabel, event.interpolated,
      before.timeMs, before.sourceTimestamp, before.pixelX ?? '', before.pixelY ?? '', before.confidence ?? '',
      before.eastM, before.northM, event.signedNormalBeforeM,
      after.timeMs, after.sourceTimestamp, after.pixelX ?? '', after.pixelY ?? '', after.confidence ?? '',
      after.eastM, after.northM, event.signedNormalAfterM,
    ];
  });
  return toCsv([
    'run_id', 'camera', 'event_id', 'visit_id', 'tid', 'class_name', 'canonical_class',
    'time_ms', 'source_timestamp', 'direction', 'direction_label', 'interpolated',
    'before_time_ms', 'before_source_timestamp', 'before_pixel_x', 'before_pixel_y', 'before_confidence',
    'before_east_m', 'before_north_m', 'signed_normal_before_m',
    'after_time_ms', 'after_source_timestamp', 'after_pixel_x', 'after_pixel_y', 'after_confidence',
    'after_east_m', 'after_north_m', 'signed_normal_after_m',
  ], rows);
}
