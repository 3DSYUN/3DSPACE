// node --test test_architecture.js
const test=require("node:test"),assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"),{join}=require("node:path");
const read=name=>readFileSync(join(__dirname,name),"utf8");
const architecture=read("arc_geometry.js")+"\n"+read("architecture.js"),html=read("runtime\\scene.html");
function section(start,end){
  const i=html.indexOf(start),j=html.indexOf(end,i+start.length);
  assert.ok(i>=0&&j>i,`Missing renderer section: ${start}`);
  return html.slice(i,j);
}
const lib=section('  var Ph="160"',"window.THREE=Object.freeze(");
const makeModel=new Function(architecture+";return v2ArchitectureModel")();
const config={rooms:[
  {points:[[20,-3],[32,-3],[32,5],[27,5],[27,1],[20,1]]},
  {points:[[32,-2],[36,-2],[36,4],[32,4]]}
],doors:[{a:[32,.05],b:[32,.95]},{a:[29,5],b:[31,5]}]};
const model=makeModel(config);
test("standalone grille blocks traversal but not the route around its end",()=>{
  const grille={a:[28,2],b:[30,2],height:2};
  const layout=makeModel({...config,grilles:[grille]});
  assert.ok(!layout.clear(29,2));assert.ok(layout.clear(30.5,2));
  const step=.1,mask=layout.gridMask(50,30,27,1,step);
  assert.equal(mask[10*50+20],0);assert.equal(mask[10*50+35],1);
  assert.throws(()=>makeModel({...config,grilles:[{...grille,b:[37,2]}]}),/房间内部/);
});
test("offset concave rooms, split shared wall, door clearance and exterior porch",()=>{
  assert.deepEqual(model.bounds,{x0:20,x1:36,z0:-3,z1:6.2});
  assert.equal(model.porches.length,1);
  const box={min:{x:-1,z:-1},max:{x:1,z:1}};
  assert.ok(model.fits(29,2,.4,box));assert.ok(!model.fits(27.5,2,0,box));
  assert.ok(!model.fits(32,2,0,box));
  for(const [x,z,ok] of [[24,3,false],[28,3,true],[32,3,false],[32,.5,true],[32,.1,false],[30,5.6,true],[30,6.21,false]])
    assert.equal(model.clear(x,z),ok,`${x},${z}`);
  const step=.15,w=107,h=62,mask=model.gridMask(w,h,20,-3,step);
  for(let i=0;i<mask.length;i++)
    assert.equal(!!mask[i],model.clear(20+(i%w+.5)*step,-3+(Math.floor(i/w)+.5)*step));
});

test("renderer grid routes through a shared door, not a closed partition or concave void",()=>{
  const grid=section("    let C = 0.15","    // ---------- 展品兴趣点");
  function navigation(plan){
    return new Function("v2Plan","window","self",lib+`
      const qe=12,Ye=7,hn=new Xe(),Di=[],S={collide:true},clamp=(v,l,h)=>Math.max(l,Math.min(v,h));
      function buildPOI(){} function buildMap(){}
      function safeRoute(x,z,path){for(const [a,b] of path){if(!los(x,z,a,b))return false;x=a;z=b}return true}
      ${grid}
      function mount(){const stand=new Xe(),slot=new Xe();stand.userData.code="C1";stand.position.set(34,0,2);
        const mesh=new We(new _t(1,1,1));mesh.position.y=.9;
        hn.add(stand);Di.push(stand);stand.add(slot);slot.add(mesh);slot.userData.exhibit=mesh;
        buildGrid()}
      buildGrid();return {walkable,los,findPath,G,S,mount};`)(plan,{},{});
  }
  const nav=navigation(model);
  assert.ok(nav.walkable(34,3));assert.ok(!nav.walkable(24,3));
  assert.ok(!nav.los(29,3,34,3));assert.ok(nav.los(29,.5,34,.5));
  const path=nav.findPath(29,3,34,3);assert.ok(path?.length>1);
  assert.ok(nav.los(30,4,30,5.7));
  const sealed=navigation(makeModel({...config,doors:config.doors.slice(1)}));
  assert.equal(sealed.findPath(29,3,34,3),null);
  assert.ok(nav.los(33,2,35,2));nav.mount();assert.ok(!nav.los(33,2,35,2));
  nav.S.collide=false;assert.ok(!nav.los(29,3,34,3));assert.ok(!nav.walkable(24,3));
  const legacy=navigation(undefined);assert.ok(legacy.walkable(0,0));assert.ok(!legacy.walkable(34,3));
});

test("bundled Three.js triangulates the concave slab and renders opposite shared-wall faces",()=>{
  const draw=new Function("config","window","self",lib+`
    const hn=new Xe(),Yn={},wr=[],Di=[],qn=4.2,Ma="cad",V={matte:new Hn()},xa=new Hn(),_m=new Hn();
    for(const c of ["A1","A2","A3","A4"]){const group=new Xe();Yn[c]=[group];hn.add(group)}
    const Em=new We(),id=new We();Yn.A1[0].add(Em);Yn.A3[0].add(id);
    const preset=new Hn(),vM=()=>preset,wall=Yn.A2[0];wall.userData.overrides={matte:"wood"};
    ${section("function Bc(i)","  function ad(i)")}
    let v2Plan;function mi(){}function rebuildCad(){}function Rs(){}
    ${architecture}
    const state=v2Architecture({config,mode:"live"}),floor=Yn.A1[0];
    function floorAt(x,z){return new rc(new T(x,2,z),new T(0,-1,0)).intersectObjects(floor.children,false).length>0}
    function wallAt(x,z,sign){return new rc(new T(x,1,z),new T(sign,0,0),0,1.5).intersectObjects(Yn.A2[0].children,false).length>0}
    const materialRestored=wall.children.every(m=>m.material===preset);
    Ta(wall,"matte",null);const materialCleared=wall.children.every(m=>m.material===V.matte);
    return {snapshot:state.snapshot(),floors:floor.children.length,floorAt,wallAt,original:Em.parent===floor,materialRestored,materialCleared};
  `);
  const d=draw({architecture:config},{},{});
  assert.deepEqual(d.snapshot,config);assert.equal(d.original,false);assert.equal(d.floors,3);
  assert.ok(d.floorAt(30,3));assert.ok(!d.floorAt(24,3));assert.ok(d.floorAt(30,5.7));
  assert.ok(d.wallAt(31,3,1));assert.ok(d.wallAt(33,3,-1));assert.ok(!d.wallAt(31,.5,1));
  assert.ok(d.materialRestored&&d.materialCleared);
  const old=draw({},{},{});assert.equal(old.snapshot,undefined);assert.equal(old.original,true);
});

test("CAD camera, map frame and fallback drawing use translated plan coordinates",()=>{
  const frame=new Function("v2Plan","window","self",lib+`
    {const b=v2Plan.bounds,v2Bounds=()=>b,roomBounds=v2Bounds,plan=()=>v2Plan;
    const innerWidth=900,innerHeight=600,devicePixelRatio=1,Be=new Ft(),yt=new li(),Ge={target:new T(),mouseButtons:{},touches:{},update(){}};
    let Ma,Wt=false,Zt,At,Pm=false,Qt,Rt,Ts=[],gi="view",Tc=true,st=new Bn(),td=new Bo(0xffffff),hn=new Xe(),ts=new Xe(),Ac=new Bn(),Im=new Pn(),Di=[],wa={children:[]};
    const classList={add(){},remove(){},toggle(){}},dim={},W=k=>k==="cadDimensions"?dim:{classList};
    const lines=[],g={fillRect(){},beginPath(){},moveTo(x,z){this.p=[x,z]},lineTo(x,z){lines.push([...this.p,x,z])},stroke(){}};
    const document={body:{classList},querySelectorAll:()=>[],createElement:()=>({getContext:()=>g})};
    function Na(){}function rd(){}function setMapSize(){}const G={inst:[]};
    ${section("  function BM(){","  /* ============================================================")}
    ${section("function Cc(i,e)","  var Ku=")}
    ${section("    const PAD =","    // 用应用")}
    ${section("    function fallbackPlan(","    function planImage(")}
    ${section("    function buildMap()","    function setMapSize()")}
    Rs("cad");buildMap();const cv=fallbackPlan(240);
    const x2world=x=>x/cv.width*2*MAP.hw+MAP.cx-MAP.hw,z2world=z=>z/cv.height*2*MAP.hd+MAP.cz-MAP.hd;
    return {center:[Ge.target.x,Ge.target.z],left:yt.left,right:yt.right,label:dim.textContent,map:[MAP.cx,MAP.cz],
      lines:lines.map(([x,z,a,b])=>[x2world(x),z2world(z),x2world(a),z2world(b)]),cadLines:Ac.children.map(o=>o.geometry.attributes.position.count)};}
  `)(model,{},{});
  for(const [x,z] of [frame.center,frame.map])assert.ok(Math.hypot(x-28,z-1.6)<1e-8);
  assert.ok(frame.left<=-8&&frame.right>=8);assert.equal(frame.label,"16 × 9.2 m");
  assert.ok(frame.cadLines.includes(model.barriers.length*2));
  assert.ok(frame.lines.some(([x,z,a,b])=>Math.abs(x-32)<1e-8&&Math.abs(a-32)<1e-8&&Math.abs(z-.95)<1e-8&&Math.abs(b-4)<1e-8));
});
