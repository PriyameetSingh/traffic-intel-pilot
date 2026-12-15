export const arms = ['Rave 3', 'Chunni Ganj', 'Rajeev Petrol Pump'];
export const directions = ['entry', 'exit'];

export function summarize(rows, start, minutes) {
  const end = start + minutes * 60000;
  const selected = rows.filter(r => Date.parse(r.start) >= start && Date.parse(r.start) < end);
  return arms.flatMap(arm => directions.map(movement => {
    const bins = selected.filter(r => r.arm === arm && r.movement === movement)
      .sort((a,b) => Date.parse(a.start) - Date.parse(b.start));
    if (bins.length !== minutes / 5 || bins.some((b,i) => Date.parse(b.start) !== start + i * 300000))
      throw Error('Missing or duplicate flow interval');
    return {arm, movement, ...combine(bins)};
  }));
}

export function combine(rows) {
  let count = 0, excluded = 0, pcu = 0, partial = false;
  const classes = {};
  for (const r of rows) {
    if (!Number.isInteger(r.count) || r.count < 0 || r.pcu == null || !Number.isFinite(Number(r.pcu)) ||
        !Number.isInteger(r.excluded) || r.excluded < 0 || r.excluded > r.count ||
        Object.values(r.classes).reduce((s,n) => s+n, 0) !== r.count) throw Error('Invalid flow data');
    count += r.count;
    excluded += r.excluded;
    pcu += Number(r.pcu);
    partial ||= Boolean(r.lostMs || r.partial);
    for (const [label,n] of Object.entries(r.classes)) classes[label] = (classes[label] || 0) + n;
  }
  return {count, excluded, pcu, partial, classes};
}
