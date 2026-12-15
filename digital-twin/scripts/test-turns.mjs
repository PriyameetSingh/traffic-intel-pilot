import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {JSDOM} from 'jsdom';
import {movement, solve, scenarios} from '../src/controllers/TurnScenarios.js';
import {summarize} from '../src/controllers/ApproachFlows.js';
import {turnPanel} from '../src/ui/TurnPanel.js';

const data=JSON.parse(readFileSync(new URL('../public/data/traffic/allenganj/flows.json',import.meta.url)));
const start=Date.parse(data.rows[0].start);
assert.deepEqual([movement(0,1),movement(0,2),movement(1,2)],['Left','Right','Through']);
assert.equal(solve([4,1,1],[6,0,0],.5),null);
assert.equal(solve([4,1,1],[1,2,1],.5),null);
assert.throws(()=>solve([1,1,1],[1,1,1],2));
for(const minutes of [5,15,30])for(let m=0;m<30;m+=minutes){
  const t=start+m*60000;
  const rows=summarize(data.rows,t,minutes);
  const sum=arr=>arr.reduce((s,r)=>s+r.count,0);
  const totals=cells=>[0,1,2].map(j=>sum(cells.filter(c=>c.j===j)));
  for(const fraction of [0,.25,.5,.75,1]){
    const cells=scenarios(data.rows,t,minutes,fraction);
    assert.equal(cells.length,6);
    assert.deepEqual(totals(cells),totals(scenarios(data.rows,t,minutes,0)));
    cells.forEach(c=>assert.ok(c.i!==c.j && c.count>=c.low && c.count<=c.high && c.low>=0));
    for(let i=0;i<3;i++){
      assert.equal(sum(cells.filter(c=>c.i===i)),rows[2*i].count);
      assert.ok(totals(cells)[i]<=rows[2*i+1].count);
    }
  }
}
globalThis.document=new JSDOM('<main><section data-turns></section></main>').window.document;
const q=s=>document.querySelector(s);
let highlight;
const render=turnPanel(q('main'),data,(...args)=>{highlight=args;});
render({start,minutes:30,rows:summarize(data.rows,start,30)});
assert.match(q('[data-audit]').textContent,/1471.*1778/);
assert.equal(document.querySelectorAll('td button').length,6);
assert.match(q('td button').textContent,/N\/A/);
q('[data-model]').click();
assert.deepEqual(highlight,[0,1,true]);
assert.match(q('[data-detail]').textContent,/148 modeled/);
q('input').value='100';
q('input').oninput();
assert.match(q('[data-detail]').textContent,/275 modeled/);
q('[data-evidence]').click();
assert.deepEqual(highlight,[0,1,false]);
console.log('Turn matrix, all time windows, scenario limits and evidence switching passed.');
