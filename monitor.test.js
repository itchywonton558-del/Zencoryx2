const assert=require('node:assert/strict');
const {price,jumps}=require('./monitor');
for(const v of ['',null,undefined,'1.1','-0.1',0]) assert.equal(price(v),null);
assert.equal(price('0.0000'),0);
assert.deepEqual(jumps([[0,.4],[10000,.5],[20000,.4],[30000,.49],[50000,.8]]),[[10000,.5],[20000,.4]]);
