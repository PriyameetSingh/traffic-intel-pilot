// Pure scenario math for the Kanpur concept dashboard.
// Real UVH runs only supply class proportions. Volumes, capacities, and the
// daily demand curve are assumptions -- never measurements or calibrated V/C.
export const FLOW_BANDS = Object.freeze({
  flowing: { label: 'Within capacity', color: '#3ddc97' },
  busy: { label: 'Busy', color: '#f5bd5c' },
  high: { label: 'High load', color: '#ff7079' },
});
export const CLASS_LABELS = Object.freeze({
  motorcycle: 'Two-wheelers',
  car: 'Cars & SUVs',
  auto: 'Auto-rickshaws',
  bus: 'Buses & tempos',
  truck: 'Goods vehicles',
  bicycle: 'Bicycles',
});
export const CLASS_COLORS = Object.freeze({
  motorcycle: '#73a7ff', car: '#55d6c2', auto: '#f5bd5c',
  bus: '#b99afd', truck: '#ff917d', bicycle: '#99c66b',
});
const MINUTES_PER_DAY = 1440;

export function wrapMinute(minute) {
  if (!Number.isFinite(minute)) throw new TypeError('Simulation minute must be finite');
  return ((minute % MINUTES_PER_DAY) + MINUTES_PER_DAY) % MINUTES_PER_DAY;
}

export function formatSimulatedTime(minute) {
  const normalized = Math.floor(wrapMinute(minute));
  const hour = Math.floor(normalized / 60);
  const min = normalized % 60;
  return `${String(hour).padStart(2, '0')}:${String(min).padStart(2, '0')}`;
}

function gaussian(minute, center, spread) {
  // Circular distance: demand at 00:10 still has the previous evening's tail.
  const distance = Math.min(Math.abs(minute - center), MINUTES_PER_DAY - Math.abs(minute - center));
  return Math.exp(-0.5 * (distance / spread) ** 2);
}

/** A shared illustrative day shape, with modest site-specific peak offsets. */
export function dailyDemandFactor(minute, peakOffsetMinutes = 0) {
  const time = wrapMinute(minute);
  return 0.30
    + 0.52 * gaussian(time, 9 * 60 + peakOffsetMinutes, 90)
    + 0.68 * gaussian(time, 17.5 * 60 + peakOffsetMinutes, 125)
    + 0.20 * gaussian(time, 13 * 60, 180);
}

function bandForRatio(ratio) {
  return ratio < 0.7 ? 'flowing' : ratio < 0.9 ? 'busy' : 'high';
}

/** Largest-remainder rounding preserves the proposed hourly total across classes. */
export function allocateClassVolumes(flow, classMix) {
  const totalShare = classMix.reduce((sum, entry) => sum + entry.share, 0);
  if (!Number.isFinite(flow) || flow < 0 || !classMix.length || Math.abs(totalShare - 1) > 0.00001) {
    throw new TypeError('Synthetic flow requires a nonnegative rate and normalized UVH class shares');
  }
  const allocations = classMix.map((entry) => ({ ...entry, exact: flow * entry.share }));
  let assigned = 0;
  for (const entry of allocations) {
    entry.volume = Math.floor(entry.exact);
    assigned += entry.volume;
  }
  allocations.sort((a, b) => (b.exact - b.volume) - (a.exact - a.volume));
  for (let i = 0; i < flow - assigned; i++) allocations[i % allocations.length].volume++;
  return allocations.map(({ id, label, share, volume }) => ({ id, label, share, volume }));
}

export function hasCoordinates(site) {
  return Number.isFinite(site.lat) && Number.isFinite(site.lon);
}

export function estimateJunction(site, classMix, minute) {
  if (!hasCoordinates(site)) throw new TypeError(`${site.name} needs coordinates before it can be mapped`);
  const flowPerHour = Math.round(site.synthetic_volume_per_hour * dailyDemandFactor(minute, site.peak_offset_minutes));
  const loadRatio = flowPerHour / site.assumed_capacity_per_hour;
  const band = bandForRatio(loadRatio);
  return {
    ...site,
    flow_per_hour: flowPerHour,
    load_ratio: loadRatio,
    band,
    band_label: FLOW_BANDS[band].label,
    color: FLOW_BANDS[band].color,
    class_volumes: allocateClassVolumes(flowPerHour, classMix),
  };
}

export function citySnapshot(data, minute) {
  if (data.schema_version !== 'kanpur-synthetic-traffic-v1' || data.status !== 'synthetic_demo_not_observed') {
    throw new TypeError('Expected the Kanpur synthetic-demo data contract');
  }
  const totals = Object.fromEntries(data.class_mix.map((entry) => [entry.id, 0]));
  const bands = { flowing: 0, busy: 0, high: 0 };
  let flow = 0;
  const junctions = [];
  for (const site of data.sites) {
    if (!hasCoordinates(site)) continue;
    const estimate = estimateJunction(site, data.class_mix, minute);
    junctions.push(estimate);
    flow += estimate.flow_per_hour;
    bands[estimate.band]++;
    for (const entry of estimate.class_volumes) totals[entry.id] += entry.volume;
  }
  return {
    minute: wrapMinute(minute),
    mapped: junctions.length,
    unmapped: data.sites.length - junctions.length,
    flow_per_hour: flow,
    bands,
    class_volumes: data.class_mix.map((entry) => ({ ...entry, volume: totals[entry.id] })),
    junctions,
  };
}

/** Twenty-four hourly samples plus an identical closing midnight for the profile. */
export function cityDailySeries(data) {
  return Array.from({ length: 25 }, (_, hour) => citySnapshot(data, hour * 60));
}
