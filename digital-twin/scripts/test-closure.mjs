import assert from 'node:assert/strict';
import { closureScenario, block } from '../src/controllers/ClosureScenario.js';
assert.deepEqual(block[0][0],block[1][0]);
assert.deepEqual(block[0].at(-1),block[1].at(-1));
for (let n=0;n<970;n++) {
  for (let cap=200;cap<=600;cap+=25) {
    for (const closed of [true,false]) {
      const s = closureScenario(n,closed,cap);
      assert.equal(s.servedAlternate+s.servedDirect+s.unserved,s.demand);
      assert.equal(s.servedDirect,closed?0:s.direct);
      assert.ok(s.servedAlternate<=cap);
      assert.equal(s.diverted+s.unserved,closed?s.direct:0);
    }
  }
}
assert.equal(closureScenario(888,true,350).unserved,94);
assert.equal(closureScenario(888,true,500).unserved,0);
assert.throws(()=>closureScenario(888,true,100));
console.log('Closure capacity, baseline and conservation checks passed');
