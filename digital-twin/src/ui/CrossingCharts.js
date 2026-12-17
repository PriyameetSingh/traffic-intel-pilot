const WIDTH = 320;
const TOP = 8;
const BOTTOM = 76;

function finiteTime(value) {
  return Number.isFinite(value) ? Math.max(0, value) : 0;
}

/** Build one static chart path and a cheap stateless cursor lookup for playback. */
export function makeSeriesChart(series, { durationMs = 0, width = WIDTH, height = 88 } = {}) {
  const points = (Array.isArray(series) ? series : [])
    .filter((p) => Number.isFinite(p?.timeMs) && Number.isFinite(p?.value))
    .map((p) => ({ timeMs: Math.max(0, p.timeMs), value: Math.max(0, p.value) }))
    .sort((a, b) => a.timeMs - b.timeMs);
  const span = Math.max(1, finiteTime(durationMs));
  const maxValue = Math.max(1, ...points.map((p) => p.value));
  const usableWidth = width - 8;
  const usableHeight = height - TOP - 12;
  const coords = points.map((p) => ({
    x: 4 + Math.min(1, p.timeMs / span) * usableWidth,
    y: BOTTOM - (p.value / maxValue) * usableHeight,
    timeMs: p.timeMs,
    value: p.value,
  }));
  const path = coords.length
    ? coords.map((p, i) => `${i ? 'L' : 'M'}${p.x.toFixed(2)},${p.y.toFixed(2)}`).join(' ')
    : 'M4,76 L316,76';

  function at(timeMs) {
    const time = Math.max(0, Number.isFinite(timeMs) ? timeMs : 0);
    let lo = 0, hi = coords.length;
    while (lo < hi) {
      const mid = (lo + hi) >> 1;
      if (coords[mid].timeMs <= time) lo = mid + 1;
      else hi = mid;
    }
    const before = coords[Math.max(0, lo - 1)];
    const after = coords[Math.min(coords.length - 1, lo)];
    if (!before || !after) return { x: 4, y: BOTTOM, value: 0 };
    const span = after.timeMs - before.timeMs;
    const fraction = lo === 0 ? 0 : span > 0 ? Math.max(0, Math.min(1, (time - before.timeMs) / span)) : 0;
    return {
      x: 4 + Math.min(1, time / spanFor(durationMs)) * usableWidth,
      y: before.y + (after.y - before.y) * fraction,
      value: before.value + (after.value - before.value) * fraction,
    };
  }
  return { path, at, maxValue, empty: points.length === 0 };
}

function spanFor(durationMs) { return Math.max(1, finiteTime(durationMs)); }

export function midpointRateSeries(cumulative, windowMs = 60000) {
  const points = (Array.isArray(cumulative) ? cumulative : [])
    .filter((p) => Number.isFinite(p?.timeMs) && Number.isFinite(p?.value))
    .sort((a, b) => a.timeMs - b.timeMs);
  let start = 0;
  return points.map((point) => {
    const cutoff = Math.max(0, point.timeMs - windowMs);
    while (start + 1 < points.length && points[start + 1].timeMs <= cutoff) start++;
    const elapsedMs = Math.min(windowMs, Math.max(0, point.timeMs));
    return {
      timeMs: point.timeMs,
      value: elapsedMs > 0 ? Math.max(0, point.value - points[start].value) * windowMs / elapsedMs : 0,
    };
  });
}

/** Paint once per series; returned update only touches cursor coordinates. */
export function paintSeriesChart(svg, series, options) {
  const chart = makeSeriesChart(series, options);
  svg.querySelector('[data-chart-line]').setAttribute('d', chart.path);
  const vertical = svg.querySelector('[data-chart-cursor]');
  const point = svg.querySelector('[data-chart-dot]');
  vertical.setAttribute('y1', '8');
  vertical.setAttribute('y2', '76');
  point.setAttribute('r', '3.5');
  return (timeMs) => {
    const position = chart.at(timeMs);
    vertical.setAttribute('x1', String(position.x));
    vertical.setAttribute('x2', String(position.x));
    point.setAttribute('cx', String(position.x));
    point.setAttribute('cy', String(position.y));
  };
}
