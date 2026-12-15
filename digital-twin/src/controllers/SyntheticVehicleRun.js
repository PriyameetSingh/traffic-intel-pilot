export const LOOP_MS = 120_000;

const SPEED_MPS = { bicycle: 4, motorcycle: 10, auto: 7, car: 9, truck: 7, bus: 7 };

function makeSamples(points, classIndex, speed) {
  const samples = [[0, -points[0][0], points[0][1], 0, 0, 1, classIndex]];
  let time = 0;
  for (let i = 1; i < points.length; i++) {
    const [fromX, fromZ] = points[i - 1];
    const [x, z] = points[i];
    const duration = Math.hypot(x - fromX, z - fromZ) * 1000 / speed;
    if (duration === 0) continue;
    const steps = Math.ceil(duration / 500);
    for (let step = 1; step <= steps; step++) {
      const progress = step / steps;
      samples.push([time + duration * progress, -(fromX + (x - fromX) * progress), fromZ + (z - fromZ) * progress, 0, 0, 1, classIndex]);
    }
    time += duration;
  }
  return samples;
}

/** Build a periodic illustrative run using the same renderer as local UVH replays. */
export function makeSyntheticVehicleRun(estimate, paths, classMix, origin) {
  const run = { pole: { lng: origin.lon, lat: origin.lat }, classes: classMix.map(({ id }) => id), tracks: [] };
  if (!paths.length || estimate.flow_per_hour <= 0) return run;
  const count = Math.max(1, Math.round(estimate.flow_per_hour * LOOP_MS / 3_600_000));
  for (let vehicle = 0; vehicle < count; vehicle++) {
    let draw = ((vehicle * 0.61803398875 + estimate.phase) % 1 + 1) % 1;
    const selected = classMix.findIndex(({ share }) => (draw -= share) < 0);
    const classIndex = selected < 0 ? classMix.length - 1 : selected;
    const path = paths[vehicle % paths.length];
    const samples = makeSamples(path, classIndex, SPEED_MPS[run.classes[classIndex]] ?? 8);
    const start = (vehicle + 0.5) * LOOP_MS / count;
    const starts = [start];
    if (start + samples.at(-1)[0] >= LOOP_MS) starts.push(start - LOOP_MS);
    for (const offset of starts) {
      run.tracks.push({ tid: run.tracks.length + 1, samples: samples.map(([time, ...sample]) => [time + offset, ...sample]) });
    }
  }
  return run;
}
