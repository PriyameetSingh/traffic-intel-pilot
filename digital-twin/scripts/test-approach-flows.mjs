import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { combine, summarize } from '../src/controllers/ApproachFlows.js';

const {rows} = JSON.parse(readFileSync(new URL('../public/data/traffic/allenganj/flows.json', import.meta.url)));
const start = Date.parse('2026-12-09T13:00:00+05:30');
const full = summarize(rows,start,30);
for(const [direction,vehicles,pcu,excluded] of [['entry',1471,1078.3,67],['exit',1778,1341.3,27]]) {
  const totals = combine(full.filter(r=>r.movement===direction));
  assert.equal(totals.count,vehicles);
  assert.equal(totals.pcu.toFixed(1),String(pcu));
  assert.equal(totals.excluded,excluded);
  assert.ok(totals.partial);
}
for(const length of [5,15]){
  const bins=[];
  for(let i=0;i<30;i+=length) bins.push(...summarize(rows,start+i*60000,length));
  for(const r of full){
    const aggregate=combine(bins.filter(b=>b.arm===r.arm && b.movement===r.movement));
    assert.equal(aggregate.count,r.count);
    assert.deepEqual(aggregate.classes,r.classes);
    assert.equal(aggregate.pcu.toFixed(1),r.pcu.toFixed(1));
  }
}
assert.throws(()=>summarize(rows.slice(1),start,30));
assert.throws(()=>summarize([...rows,rows[0]],start,30));
assert.throws(()=>combine([{...rows[0],pcu:null}]));
console.log('All nine time windows reconcile across six directional gates.');
