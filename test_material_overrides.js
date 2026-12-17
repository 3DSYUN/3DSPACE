const test=require('node:test'),a=require('node:assert/strict'),{v4ValidOverrides,v4MeshKey,v3Validate}=require('./v3_render.js');
test('valid persisted material selection',()=>{a.ok(v4ValidOverrides({m12345678:'glass'}));a.ok(v3Validate({materialOverrides:{m12345678:'steel'}}))});
test('invalid entries rejected',()=>{for(const v of [null,[],{bad:'steel'},{m12345678:'unknown'},{m12345678:3}])a.equal(v4ValidOverrides(v),false)});
test('same hierarchy deterministic; sibling meshes separate',()=>{const make=()=>{const p={children:[]};p.children=[0,1].map(()=>({parent:p,name:'panel',type:'Mesh',geometry:{attributes:{position:{count:12}}}}));return p.children};const x=make(),y=make();a.equal(v4MeshKey(x[0]),v4MeshKey(y[0]));a.notEqual(v4MeshKey(x[0]),v4MeshKey(x[1]))});
