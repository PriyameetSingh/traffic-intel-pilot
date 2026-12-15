export const DEFAULT_MAX_INTERPOLATION_GAP_MS = 750;

/** Samples are [t,east,north,pixelX,pixelY,confidence,classIndex]. */
export function sampleTrack(samples, timeMs, maxGapMs = DEFAULT_MAX_INTERPOLATION_GAP_MS, out = {}) {
  if (!samples.length || timeMs < samples[0][0] || timeMs > samples[samples.length - 1][0]) return null;
  let lo = 0, hi = samples.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (samples[mid][0] < timeMs) lo = mid + 1;
    else hi = mid - 1;
  }
  const bIndex = lo;
  const b = samples[bIndex];
  if (!b) return null;
  if (b[0] === timeMs) {
    out.timeMs = timeMs; out.east = b[1]; out.north = b[2];
    out.classIndex = b[6]; out.sampleIndex = bIndex; out.alpha = 0;
    return out;
  }
  const a = samples[bIndex - 1];
  if (!a || b[0] - a[0] > maxGapMs) return null;
  const alpha = (timeMs - a[0]) / (b[0] - a[0]);
  out.timeMs = timeMs;
  out.east = a[1] + (b[1] - a[1]) * alpha;
  out.north = a[2] + (b[2] - a[2]) * alpha;
  out.classIndex = alpha < 1 ? a[6] : b[6];
  out.sampleIndex = bIndex - 1; out.alpha = alpha;
  return out;
}

export function movementDirection(movement) {
  const value = String(movement ?? '').trim().toLowerCase().replace(/[\s_]+/g, '-');
  if (['entry', 'enter', 'in', 'incoming', 'inbound'].includes(value) || /(^|-)entry($|-)/.test(value) || /(^|-)in($|-)/.test(value)) return 'entries';
  if (['exit', 'leave', 'out', 'outgoing', 'outbound'].includes(value) || /(^|-)exit($|-)/.test(value) || /(^|-)out($|-)/.test(value)) return 'exits';
  return 'unspecified';
}

export function computeRunMetrics(run, timeMs, maxGapMs = DEFAULT_MAX_INTERPOLATION_GAP_MS) {
  const classVolumes = Object.create(null);
  for (const name of run.classes ?? []) classVolumes[name] = 0;
  let visibleTracks = 0;
  const scratch = {};
  for (const track of run.tracks ?? []) {
    const sample = sampleTrack(track.samples, timeMs, maxGapMs, scratch);
    if (!sample) continue;
    visibleTracks++;
    const name = run.classes?.[sample.classIndex] ?? 'unknown';
    classVolumes[name] = (classVolumes[name] ?? 0) + 1;
  }
  const directions = { entries: 0, exits: 0, unspecified: 0 };
  let cumulativeCrossingProposals = 0;
  for (const event of run.events ?? []) {
    if (event.t_ms > timeMs) continue;
    cumulativeCrossingProposals++;
    directions[movementDirection(event.movement)]++;
  }
  return { visibleTracks, cumulativeCrossingProposals, ...directions, classVolumes };
}

export function escapeCsv(value) {
  const text = value === null || value === undefined ? '' : String(value);
  return /[",\r\n]/.test(text) ? `"${text.replace(/"/g, '""')}"` : text;
}

export function toCsv(headers, rows) {
  return [headers, ...rows].map((row) => row.map(escapeCsv).join(',')).join('\r\n') + '\r\n';
}

function sourceTimestamp(run, timeMs) {
  const start = Date.parse(run.source_start_iso);
  return Number.isFinite(start) ? new Date(start + timeMs).toISOString() : '';
}

export function eventsToCsv(run) {
  return toCsv(
    ['run_id', 'camera', 'event_id', 'media_time_ms', 'source_timestamp', 'tid', 'class_name', 'arm_id', 'movement', 'gate_id', 'turn_status'],
    (run.events ?? []).map((e) => [run.run_id, run.camera, e.event_id, e.t_ms, sourceTimestamp(run, e.t_ms), e.tid, e.class_name, e.arm_id, e.movement, e.gate_id, e.turn_status]),
  );
}

export function observationsToCsv(run) {
  const rows = [];
  for (const track of run.tracks ?? []) {
    for (const s of track.samples ?? []) {
      rows.push([
        run.run_id, run.camera, track.tid, run.classes?.[s[6]] ?? 'unknown', s[0], sourceTimestamp(run, s[0]),
        s[5], s[3], s[4], s[1], s[2],
      ]);
    }
  }
  return toCsv(
    ['run_id', 'camera', 'tid', 'class_name', 'media_time_ms', 'source_timestamp', 'confidence', 'pixel_x', 'pixel_y', 'east_m', 'north_m'],
    rows,
  );
}
