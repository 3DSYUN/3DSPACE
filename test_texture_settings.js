const test=require('node:test'),assert=require('node:assert/strict');const {v3Validate,v3Merge,V3_DEFAULTS}=require('./v3_render.js');
test('texture defaults',()=>{assert.equal(V3_DEFAULTS.tileU,1);assert.equal(V3_DEFAULTS.tileV,1);assert.equal(V3_DEFAULTS.tileRotation,0)});
test('texture limits',()=>{for(const v of [.1,10])assert.ok(v3Validate({tileU:v,tileV:v}));for(const v of [-180,180])assert.ok(v3Validate({tileRotation:v}));for(const v of [0,10.1,NaN,Infinity,'2'])assert.equal(v3Validate({tileU:v}),false);assert.equal(v3Validate({tileRotation:181}),false)});
test('legacy settings merge',()=>{const s=v3Merge(V3_DEFAULTS,{floor:'marble_white',tileU:2});assert.equal(s.tileU,2);assert.equal(s.tileV,1);assert.equal(s.wallFade,true)});
