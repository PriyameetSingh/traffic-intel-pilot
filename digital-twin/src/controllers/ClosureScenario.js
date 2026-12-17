// Scene metres in the built-in Kanpur projection. Both alternatives have
// identical endpoints on a local block west of the Allenganj camera pole.
export const block = [
  [[772,3918],[804,3884]],
  [[772,3918],[788,3933],[819,3896],[804,3884]],
];

export function closureScenario(hourly, closed, capacity, bypass = false) {
  if (![hourly,capacity].every(n => Number.isSafeInteger(n) && n >= 0)) throw Error('Invalid scenario input');
  const demand = Math.round(hourly * .5);
  const main = Math.round(demand * .6);
  const direct = bypass ? demand-main : main;
  const alternate = demand - direct;
  if (capacity < alternate) throw Error('Capacity must accommodate the baseline');
  const diverted = closed ? Math.min(direct, capacity-alternate) : 0;
  return {
    demand, direct, alternate, diverted, capacity,
    servedDirect: closed ? 0 : direct,
    servedAlternate: alternate + diverted,
    unserved: closed ? direct-diverted : 0,
  };
}

// Sensitivity example only. Assign each diverted passage once and show
// how that would change two other junctions' independently modeled loads.
export function nearbyImpact(diverted, estimates) {
  if (estimates.length !== 2 || !Number.isSafeInteger(diverted) || diverted < 0)
    throw Error('Expected two neighbors and a non-negative diversion');
  return estimates.map(({name,flow_per_hour}, i) => {
    const extra = i ? Math.floor(diverted/2) : Math.ceil(diverted/2);
    return {name, before:flow_per_hour, after:flow_per_hour+extra, extra};
  });
}
