// node --test test_v3.js — smooth arc walls, grille finishes, room lighting helpers.
const test=require("node:test"),assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"),{join}=require("node:path");
const read=name=>readFileSync(join(__dirname,name),"utf8");
const html=read("runtime\\scene.html");
const architecture=read("arc_geometry.js")+"\n"+read("architecture.js");
const {v3DownlightGrid,v3Kelvin,v3Validate,v3Merge,V3_DEFAULTS}=require("./v3_render.js");
function section(start,end){
  const i=html.indexOf(start),j=html.indexOf(end,i+start.length);
  assert.ok(i>=0&&j>i,`Missing renderer section: ${start}`);
  return html.slice(i,j);
}
const lib=section('  var Ph="160"',"window.THREE=Object.freeze(");

// 12 × 10 room, convex corner (12,0) rounded outward with r=4 → centre (8,4).
const square=[[0,0],[12,0],[12,10],[0,10]];
const plan={rooms:[{points:square,corners:[{i:1,radius:4,side:"out"}]}],doors:[{a:[5,10],b:[7,10]}],
  grilles:[{a:[2,5],b:[4,5],height:2,finish:"walnut"},{a:[2,7],b:[4,7],height:2}]};

const draw=new Function("raw","window","self",lib+`
  const hn=new Xe(),Yn={},wr=[],Di=[],qn=4.2,Ma="cad",V={matte:new Hn(),fixture:new Hn({name:"downlight"})},xa=new Hn(),_m=new Hn();
  for(const c of ["A1","A2","A3","A4"]){const group=new Xe();Yn[c]=[group];hn.add(group)}
  const Em=new We(),id=new We();Yn.A1[0].add(Em);Yn.A3[0].add(id);
  const presets={},vM=(id)=>presets[id]||=new Hn({name:"mat_"+id});
  ${section("function Bc(i)","  function ad(i)")}
  let v2Plan;function mi(){}function rebuildCad(){}function Rs(){}
  let lit=null;function v3RoomLights(o){lit=o}
  ${architecture}
  const config=v2BakeCorners(raw);
  v2Architecture({config:{architecture:config},mode:"live"});
  const walls=Yn.A2[0].children,floor=Yn.A1[0];
  const hitFloor=(x,z)=>new rc(new T(x,2,z),new T(0,-1,0)).intersectObjects(floor.children,false).length>0;
  const hitWall=(o,d)=>new rc(new T(o[0],1,o[1]),new T(d[0],0,d[1]).normalize()).intersectObjects(walls,false)[0];
  return {walls,hitFloor,hitWall,lit,config,V,presets,model:v2Plan,T:V3_WALL_T};
`);

test("curved wall is a smooth strip on the true circle, facing the room",()=>{
  const d=draw(plan,{},{}),curved=d.walls.filter(m=>m.userData.curved),T=d.T;
  assert.ok(curved.length>=2,"curved segments rendered");
  const seen=new Map();
  for(const m of curved){
    const p=m.geometry.attributes.position,n=m.geometry.attributes.normal;
    const inner=[];
    for(let i=0;i<p.count;i++){
      // Room-facing vertices: on r=4 with a normal pointing at the centre (outer shell, top and ends skipped).
      const x=p.getX(i),z=p.getZ(i),r=Math.hypot(x-8,z-4);
      assert.ok(Math.abs(r-4)<1e-5||Math.abs(r-4-T)<1e-5,"vertex on inner or outer circle");
      // Inner face only: radial normal (end caps use the chord direction, top cap points up).
      if(Math.abs(r-4)>1e-5||-(n.getX(i)*(x-8)+n.getZ(i)*(z-4))/r<.9999)continue;
      inner.push(i);
      // Radial normal pointing back to the centre (room side of an outward-rounded corner).
      const nx=n.getX(i),nz=n.getZ(i);
      assert.ok(Math.abs(Math.hypot(nx,nz)-1)<1e-5);
      assert.ok(Math.abs(nx-(8-x)/4)<1e-5&&Math.abs(nz-(4-z)/4)<1e-5);
      const key=`${x.toFixed(6)},${p.getY(i).toFixed(3)},${z.toFixed(6)}`;
      if(seen.has(key))assert.deepEqual(seen.get(key),[nx,nz],"seam normals identical → no visible crease");
      seen.set(key,[nx,nz]);
        }
        // ≤ 2° between neighbouring inner columns.
        const angles=[...new Set(inner.map(i=>Math.atan2(p.getZ(i)-4,p.getX(i)-8).toFixed(9)))].map(Number).sort((a,b)=>a-b);
        assert.ok(angles.length>=3);
        for(let k=1;k<angles.length;k++)assert.ok(angles[k]-angles[k-1]<=Math.PI/90+1e-5);
      }
  // Front faces are visible from inside (raycaster honours FrontSide).
  const dir=[Math.SQRT1_2,-Math.SQRT1_2],hit=d.hitWall([8,4],dir);
  assert.ok(hit?.object.userData.curved,"ray from inside hits the curved wall");
  assert.ok(Math.abs(hit.distance-4)<1e-4,"hit lies on the true radius, not a chord");
});

test("floor and ceiling follow the true arc (no sliver between chord and wall)",()=>{
  const d=draw(plan,{},{}),pts=d.config.rooms[0].points;
  // Midpoint of a baked chord, then 1 mm inside the true arc on the same ray.
  const i=pts.findIndex(p=>Math.abs(Math.hypot(p[0]-8,p[1]-4)-4)<1e-6&&p[0]>8.1&&p[1]<3.9);
  const a=pts[i],b=pts[i+1],m=[(a[0]+b[0])/2,(a[1]+b[1])/2],u=[(m[0]-8),(m[1]-4)],L=Math.hypot(...u);
  const q=[8+u[0]/L*3.999,4+u[1]/L*3.999];
  assert.ok(Math.hypot(q[0]-8,q[1]-4)>L,"probe point lies beyond the chord");
  assert.ok(d.hitFloor(...q),"floor covers the region between chord and arc");
  assert.ok(d.lit&&d.lit[0].length>pts.length,"lighting receives the densified outline");
});

test("grille finish maps to PBR preset, legacy keeps glow",()=>{
  const d=draw(plan,{},{});
  const grilles=d.walls.filter(m=>m.name==="grille_partition");
  assert.equal(grilles.length,2);
  assert.equal(grilles[0].material,d.presets.walnut);
  assert.equal(grilles[1].material,d.V.fixture);
  assert.throws(()=>d.model&&draw({...plan,grilles:[{a:[2,5],b:[4,5],height:2,finish:"gold"}]},{},{}),/格栅材质/);
});

test("downlight grid stays inside L-shaped room, clear of walls, scales with spacing",()=>{
  const L=[[0,0],[10,0],[10,4],[4,4],[4,10],[0,10]],inset=.8;
  const inside=(x,z)=>{let y=false;for(let i=0,j=L.length-1;i<L.length;j=i++){const a=L[i],b=L[j];if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])y=!y}return y};
  for(const spacing of [2,3,4]){
    const g=v3DownlightGrid(L,spacing,inset);
    assert.ok(g.length>0);
    for(const [x,z] of g){
      assert.ok(inside(x,z),`${x},${z} inside`);
      assert.ok(!(x>4+1e-9&&z>4+1e-9),"not in the notch");
    }
  }
  assert.ok(v3DownlightGrid(L,2).length>v3DownlightGrid(L,4).length);
  const thin=v3DownlightGrid([[0,0],[6,0],[6,1.2],[0,1.2]],3);
  assert.equal(thin.length,1,"narrow corridor still gets one fixture");
  assert.ok(thin[0][1]>.3&&thin[0][1]<.9);
});

test("colour temperature, settings validation and merge",()=>{
  const warm=v3Kelvin(2700),cool=v3Kelvin(6500);
  assert.ok(warm[0]>warm[2]+.3,"2700 K is orange");
  assert.ok(Math.abs(cool[0]-cool[2])<.08,"6500 K is near white");
  assert.ok(v3Validate({quality:"real",floor:"marble_dark",reflect:1,lights:{on:true,cct:3000}}));
  for(const bad of [{quality:"ultra"},{floor:"gold"},{reflect:5},{gloss:0},{lights:{cct:9000}},{lights:{on:"yes"}},{lights:[]}])
    assert.equal(v3Validate(bad),false,JSON.stringify(bad));
  const m=v3Merge(V3_DEFAULTS,{lights:{level:1.5}});
  assert.equal(m.lights.level,1.5);assert.equal(m.lights.cct,V3_DEFAULTS.lights.cct);
  assert.equal(V3_DEFAULTS.lights.level,1,"defaults not mutated");
});

// ---------- V3.2 wall thickness ----------
function boxOf(walls){
  const out=[];
  for(const m of walls.filter(m=>m.name==="wall")){
    const p=m.geometry.attributes.position,b=[Infinity,Infinity,-Infinity,-Infinity];
    for(let i=0;i<p.count;i++){b[0]=Math.min(b[0],p.getX(i));b[1]=Math.min(b[1],p.getZ(i));b[2]=Math.max(b[2],p.getX(i));b[3]=Math.max(b[3],p.getZ(i))}
    out.push({m,b});
  }
  return out;
}
test("exterior walls are solid, grow outward and keep the room-facing face on the plan line",()=>{
  const two={rooms:[{points:[[0,0],[8,0],[8,6],[0,6]]},{points:[[8,0],[12,0],[12,6],[8,6]]}],
    doors:[{a:[3,0],b:[5,0]},{a:[8,2],b:[8,3.4]}]};
  const d=draw(two,{},{}),T=d.T;
  assert.ok(T>=.08&&T<=.2,"a little thickness");
  // Ray from inside room 1 toward -z hits the inner face exactly on z=0 (unchanged from planes).
  const hit=d.hitWall([1.5,3],[0,-1]);
  assert.ok(Math.abs(hit.distance-3)<1e-6,"inner face on the line");
  // Ray from outside toward +z hits the outer face T before the line.
  const out=d.hitWall([1.5,-2],[0,1]);
  assert.ok(Math.abs(out.distance-(2-T))<1e-6,"outer face offset by T");
  // Every wall mesh is a closed-looking solid with a top cap at the ceiling height.
  for(const {m} of boxOf(d.walls)){
    const n=m.geometry.attributes.normal,p=m.geometry.attributes.position;let top=0;
    for(let i=0;i<n.count;i++)if(n.getY(i)>.99&&Math.abs(p.getY(i)-4.2)<1e-5)top++;
    assert.ok(top>=6,"top cap present");
  }
});
test("outer corners are mitred without gaps; door jambs are square",()=>{
  const d=draw({rooms:[{points:[[0,0],[8,0],[8,6],[0,6]]}],doors:[{a:[3,0],b:[5,0]}]},{},{}),T=d.T;
  const pts=[];
  for(const {m} of boxOf(d.walls)){const p=m.geometry.attributes.position;for(let i=0;i<p.count;i++)pts.push([p.getX(i),p.getZ(i)])}
  const has=(x,z)=>pts.some(q=>Math.abs(q[0]-x)<1e-6&&Math.abs(q[1]-z)<1e-6);
  for(const [x,z] of [[-T,-T],[8+T,-T],[8+T,6+T],[-T,6+T]])assert.ok(has(x,z),`mitred corner ${x},${z}`);
  for(const [x,z] of [[3,-T],[5,-T],[3,0],[5,0]])assert.ok(has(x,z),`square jamb ${x},${z}`);
  assert.ok(!pts.some(q=>q[0]>3+1e-6&&q[0]<5-1e-6&&q[1]<1e-6),"nothing inside the door opening");
});
test("shared walls are centred, posters snap to the face",()=>{
  const two={rooms:[{points:[[0,0],[8,0],[8,6],[0,6]]},{points:[[8,0],[12,0],[12,6],[8,6]]}],doors:[{a:[8,2],b:[8,3.4]}]};
  const d=draw(two,{},{}),T=d.T;
  const left=d.hitWall([6,5],[1,0]),right=d.hitWall([10,5],[-1,0]);
  assert.ok(Math.abs(left.distance-(2-T/2))<1e-6&&Math.abs(right.distance-(2-T/2))<1e-6);
  const p=d.model.snapPoster(7.5,5,.5,.01);
  assert.ok(Math.abs(p.x-(8-T/2-.01))<1e-9,"poster on the shared wall face");
  const q=d.model.snapPoster(4,.3,.5,.01);
  assert.ok(Math.abs(q.z-.01)<1e-9,"exterior wall snapping unchanged");
});
