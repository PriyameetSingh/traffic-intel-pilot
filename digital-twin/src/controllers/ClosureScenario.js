// Scene metres in the built-in Kanpur projection. Both alternatives have
// identical endpoints on a local block west of the Allenganj camera pole.
export const block = [
  [[772,3918],[804,3884]],
  [[772,3918],[788,3933],[819,3896],[804,3884]],
];

export function closureScenario(hourly, closed, capacity) {
  if (![hourly,capacity].every(n => Number.isSafeInteger(n) && n >= 0)) throw Error('Invalid scenario input');
  const demand = Math.round(hourly * .5);
  const direct = Math.round(demand * .6);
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
