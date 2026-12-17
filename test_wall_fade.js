'use strict';
const test=require('node:test'), assert=require('node:assert/strict'), vm=require('node:vm'), fs=require('node:fs'), path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'v3_render.js'),'utf8');
const start=source.indexOf('let v3FadeEntry=null'), end=source.indexOf('\nfunction v3StartWallFade',start);
assert.ok(start>=0 && end>start,'wall fade implementation not found');
function material(opacity=1){return {opacity,transparent:false,depthWrite:true,clone(){return {...this,dispose(){this.disposed=true}}}}}
function wall(x,mat=material(),name='wall',z=0){const v=[[x,0,z-2],[x,3,z-2],[x,3,z+2],[x,0,z-2],[x,3,z+2],[x,0,z+2]];return {name,isMesh:true,visible:true,parent:{},material:mat,geometry:{boundingBox:{min:{y:0},max:{y:3}},attributes:{position:{count:v.length,getX:i=>v[i][0],getY:i=>v[i][1],getZ:i=>v[i][2]}}},worldToLocal:p=>p}}
function setup(walls){const pos={x:0,y:1.5,z:0,clone(){return {...this}}};const c=vm.createContext({Yn:{A2:[{children:walls}]},At:{position:pos,getWorldDirection:v=>Object.assign(v,{x:1,y:0,z:0})},v3State:{wallFade:true,wallOpacity:.2}});vm.runInContext(source.slice(start,end),c);return {c,pos,tick(n=1){for(let i=0;i<n;i++)vm.runInContext('v3WallFadeTick()',c)}}}
test('WF-001 far wall untouched',()=>{const w=wall(5),m=w.material;setup([w]).tick(20);assert.equal(w.material,m)});
test('WF-002 near wall fades monotonically',()=>{const w=wall(1),s=setup([w]);let last=1;for(let i=0;i<12;i++){s.tick();assert.ok(w.material.opacity<last);last=w.material.opacity}assert.ok(Math.abs(last-.2)<.01)});
test('WF-003 leaving restores exact original and disposes clone',()=>{const w=wall(1),m=w.material,s=setup([w]);s.tick(20);const clone=w.material;s.pos.x=-4;s.tick(20);assert.equal(w.material,m);assert.equal(clone.disposed,true)});
test('WF-004 nearest only; shared material stays intact',()=>{const m=material(),a=wall(.5,m),b=wall(1,m),s=setup([b,a]);s.tick(20);assert.notEqual(a.material,m);assert.equal(b.material,m);assert.equal(m.opacity,1);assert.equal(a.material.depthWrite,false)});
test('WF-017 exhibits excluded',()=>{const a=wall(.5,material(),'poster'),m=a.material;setup([a]).tick(20);assert.equal(a.material,m)});
test('WF-039 disable restores material',()=>{const w=wall(.5),m=w.material,s=setup([w]);s.tick(20);s.c.v3State.wallFade=false;s.tick(20);assert.equal(w.material,m)});
test('WF-040 removed wall disposed',()=>{const w=wall(.5),m=w.material,s=setup([w]);s.tick();const clone=w.material;w.parent=null;s.c.Yn.A2[0].children=[];s.tick();assert.equal(w.material,m);assert.equal(clone.disposed,true)});
test('WF-022 original lower opacity preserved',()=>{const w=wall(.5,material(.1)),s=setup([w]);s.tick(20);assert.equal(w.material.opacity,.1)});
test('WF-006 switches nearest wall and restores previous',()=>{const a=wall(-1),b=wall(1),m=a.material,s=setup([a,b]);s.pos.x=-.8;s.c.At.getWorldDirection=v=>Object.assign(v,{x:-1,y:0,z:0});s.tick(20);s.pos.x=.8;s.c.At.getWorldDirection=v=>Object.assign(v,{x:1,y:0,z:0});s.tick(30);assert.equal(a.material,m);assert.ok(b.material.opacity<.21)});
test('WF-005 acceptance: hysteresis retains fade within 1.5 to 2m',()=>{const w=wall(1),s=setup([w]);s.tick(20);s.pos.x=-.7;s.tick(20);assert.ok(w.material.opacity<.25,'wall should stay faded at 1.7m')});
test('WF-010 acceptance: nearby wall behind camera stays opaque',()=>{const w=wall(-.5),m=w.material,s=setup([w]);s.c.At.getWorldDirection=v=>Object.assign(v,{x:1,y:0,z:0});s.tick(20);assert.equal(w.material,m,'wall behind camera must not fade')});
test('WF-005b repeated threshold crossings keep same clone',()=>{const w=wall(1),s=setup([w]);s.tick(20);const clone=w.material;for(let i=0;i<100;i++){s.pos.x=i%2?-.49:-.51;s.tick();assert.equal(w.material,clone)}assert.ok(clone.opacity<.21)});
test('WF-005c new walls do not fade in hysteresis band',()=>{const w=wall(1.7),m=w.material,s=setup([w]);s.tick(20);assert.equal(w.material,m)});
test('WF-005d exit boundary restores original beyond 2m',()=>{const w=wall(1),m=w.material,s=setup([w]);s.tick(20);s.pos.x=-1;s.tick(10);assert.notEqual(w.material,m);s.pos.x=-1.01;s.tick(20);assert.equal(w.material,m)});
test('WF-005e near-equal corner distances retain active wall',()=>{const a=wall(1),b=wall(1.05),s=setup([a,b]);s.pos.x=-.1;s.tick(20);const clone=a.material;for(let i=0;i<100;i++){s.pos.x=i%2?.03:-.03;s.tick();assert.equal(a.material,clone)}assert.equal(b.material.opacity,1)});
test('WF-010b nearby wall outside center ray stays opaque',()=>{const w=wall(.5,material(),'wall',3),m=w.material;setup([w]).tick(20);assert.equal(w.material,m)});
test('WF-010c looking above wall does not fade it',()=>{const w=wall(.5),m=w.material,s=setup([w]);s.c.At.getWorldDirection=v=>Object.assign(v,{x:0,y:1,z:0});s.tick(20);assert.equal(w.material,m)});
test('WF-010d rotating away restores even inside hysteresis band',()=>{const w=wall(1),m=w.material,s=setup([w]);s.tick(20);s.pos.x=-.7;s.c.At.getWorldDirection=v=>Object.assign(v,{x:-1,y:0,z:0});s.tick(20);assert.equal(w.material,m)});
test('WF-010e nearest intersected wall wins over nearer off-axis wall',()=>{const a=wall(.2,material(),'wall',2.1),b=wall(1),m=a.material,s=setup([a,b]);s.tick(20);assert.equal(a.material,m);assert.ok(b.material.opacity<.21)});
test('WF-010f indexed triangle geometry works',()=>{const w=wall(1);w.geometry.index={count:6,getX:i=>i};setup([w]).tick(20);assert.ok(w.material.opacity<.21)});
test('WF-010g doorway gap has no intersection',()=>{const a=wall(.5,material(),'wall',-2.6),b=wall(.5,material(),'wall',2.6),ma=a.material,mb=b.material;setup([a,b]).tick(20);assert.equal(a.material,ma);assert.equal(b.material,mb)});
test('WF-010h scaled local space retains world distance threshold',()=>{const w=wall(1),m=w.material;w.worldToLocal=p=>({...p,x:p.x/2});const s=setup([w]);s.tick(20);assert.equal(w.material,m);s.pos.x=.6;s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-005f crossing ray distances retain active wall within margin',()=>{const a=wall(1),b=wall(1.05);b.worldToLocal=p=>({...p,x:p.x+p.z});const s=setup([a,b]);s.tick(20);const clone=a.material;for(let i=0;i<100;i++){s.pos.z=i%2?.08:-.08;s.tick();assert.equal(a.material,clone)}s.pos.z=.3;s.tick(30);assert.ok(b.material.opacity<.21)});
// Additional acceptance cases: target metadata expresses the intended contract;
// V3.5.2 does not yet consume it. These are not browser integration tests.
test('WF-P01 peripheral wall obscures right-side exhibit at 30 degrees',()=>{const w=wall(1,material(),'wall',2.25),s=setup([w]);s.c.At.fov=60;s.c.At.aspect=1.78;s.c.At.observationTarget={x:2,y:1.5,z:1.2};s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-P02 peripheral wall obscures left-side exhibit at 30 degrees',()=>{const w=wall(1,material(),'wall',-2.25),s=setup([w]);s.c.At.fov=60;s.c.At.aspect=1.78;s.c.At.observationTarget={x:2,y:1.5,z:-1.2};s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-P03 wall outside horizontal view remains opaque',()=>{const w=wall(.5,material(),'wall',5),m=w.material,s=setup([w]);s.c.At.fov=60;s.c.At.aspect=1.78;s.tick(20);assert.equal(w.material,m)});
test('WF-P04 center opening does not fade its side walls without target',()=>{const a=wall(.8,material(),'wall',-2.5),b=wall(.8,material(),'wall',2.5),ma=a.material,mb=b.material;setup([a,b]).tick(20);assert.equal(a.material,ma);assert.equal(b.material,mb)});
test('WF-T01 centered avatar behind near wall remains visible',()=>{const w=wall(1),s=setup([w]);s.c.At.observationTarget={x:3,y:1.5,z:0};s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-T02 off-center avatar blocked by wall',()=>{const w=wall(1,material(),'wall',2.3),s=setup([w]);s.c.At.observationTarget={x:3,y:1.5,z:1.5};s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-T03 wall behind avatar must not fade',()=>{const w=wall(1.2),m=w.material,s=setup([w]);s.c.At.observationTarget={x:.8,y:1.5,z:0};s.tick(20);assert.equal(w.material,m)});
test('WF-T04 wall 2.5m from camera but before avatar must fade in follow view',()=>{const w=wall(2.5),s=setup([w]);s.c.At.observationTarget={x:4,y:1.5,z:0};s.tick(20);assert.ok(w.material.opacity<.21)});
test('WF-T05 disabling fade in follow view restores original material',()=>{const w=wall(1),m=w.material,s=setup([w]);s.c.At.observationTarget={x:3,y:1.5,z:0};s.tick(20);s.c.v3State.wallFade=false;s.tick(20);assert.equal(w.material,m)});
