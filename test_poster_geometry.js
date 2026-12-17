// node --test test_poster_geometry.js
const test=require("node:test"), assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"),{join}=require("node:path");
const read=f=>readFileSync(join(__dirname,f),"utf8"), html=read("runtime\\scene.html");
function section(a,b){
  const i=html.indexOf(a), j=html.indexOf(b,i+a.length);
  assert.ok(i>=0&&j>i,a);return html.slice(i,j);
}
// Real RC5 constructors, edge helpers, upload routine and bundled Three r160.
const env=new Function("window","self",section('  var Ph="160"',"window.THREE=Object.freeze(")+`
  const V={gloss:new Hn(),trim:new Hn()}, As=new Pn(),Nc={},ts={},id={};
  const Mt=p=>new Hn(p),ku=()=>new kt(),posterTexSize=(w,h)=>[w,h];
  const pi=(w,h,draw)=>{draw({fillRect(){},drawImage(){}});return new kt({width:w,height:h})};
  ${section("function ve(","  function nm(")}
  ${section("var bn=","  function SM(")}
  ${section("function Es(","  function wc(")}
  ${section("function IM(","  function Kc(")}
  ${section("function $c(","  function Fm(")}
  const factory={${section("D2(P={}){",",D3(P={})")}};
  ${read("poster_geometry.js")}
  function make(w,h){const o=factory.D2({w,h});o.userData.code="D2";IM(o);return o}
  return {make,bend:v2BendPoster,upload:$c,Vec:T,Group:Xe,Raycaster:rc,Edges:ur};
`)({},{});
const {make,bend,Vec,Raycaster}=env;
const close=(a,b,tol=2e-6)=>assert.ok(Math.abs(a-b)<tol,`${a} vs ${b}`);
const near=(a,b,t)=>{close(a.x,b.x,t);close(a.y,b.y,t);close(a.z,b.z,t)};
function warped(p,k){
  const a=k*p.x,r=1/k;
  return new Vec((r-p.z)*Math.sin(a),p.y,r+(p.z-r)*Math.cos(a));
}
function vertices(g){
  const p=g.attributes.position;return Array.from({length:p.count},(_,i)=>new Vec().fromBufferAttribute(p,i));
}
test("signed arc, beveled frame, rail, CAD and picking agree in a rotated room",()=>{
  const o=make(), frame=o.getObjectByName("frame"), rail=o.getObjectByName("accent_line"), image=o.getObjectByName("poster_surface");
  o.rotation.y=.73;o.position.set(-11,1.7,-3.6);o.updateMatrixWorld(true);
  for(const k of [.9,-.9]){
    assert.ok(bend(o,k));
    const mat=image.material,g=image.geometry,uv=g.attributes.uv;
    const ps=vertices(g);
    assert.ok(new Set(ps.map(p=>p.x.toFixed(5))).size>10);
    ps.forEach((v,i)=>{
      const x=(uv.getX(i)-.5)*1.6,y=(uv.getY(i)-.5)*.9;
      near(v.add(image.position),warped(new Vec(x,y,.041),k));
      near(new Vec().fromBufferAttribute(g.attributes.normal,i),new Vec(-Math.sin(k*x),0,Math.cos(k*x)));
    });
    for(const mesh of [frame,rail,image]){
      const geom=mesh.geometry;assert.ok(geom.boundingBox && geom.boundingSphere.radius>0);
      for(const p of vertices(geom))assert.ok(geom.boundingBox.containsPoint(p));
      if(mesh===image)continue;
      const edges=new env.Edges(geom.userData.outline||geom,28);
      for(const eg of [mesh.children[0].geometry,edges]){
        const vs=vertices(eg);assert.ok(vs.length>24);
        const w=mesh===frame?.84:.82,z=mesh===frame?.04:.045;
        const target=warped(new Vec(w,mesh.position.y,z),k);
        assert.ok(vs.some(v=>Math.abs(v.x-target.x)<2e-5 && Math.abs(v.z+mesh.position.z-target.z)<2e-5));
      }
      edges.dispose();
    }
    for(const x of [-.73,0,.51]){
      const p=warped(new Vec(x,.08,.041),k), n=new Vec(-Math.sin(k*x),0,Math.cos(k*x));
      const ray=new Raycaster(o.localToWorld(p.clone().add(n)),n.negate().transformDirection(o.matrixWorld));
      const [hit]=ray.intersectObject(o,true);
      assert.equal(hit?.object,image);near(o.worldToLocal(hit.point),p,.0006);
      close(hit.uv.x,x/1.6+.5,.0006);
    }
    image.userData.img={naturalWidth:512,naturalHeight:256};env.upload(image);
    assert.equal(image.material,mat);assert.equal(mat.map.image.width,2048);assert.equal(mat.map.image.height,1152);
    const uploaded=mat.map;assert.ok(bend(o,0));assert.equal(mat.map,uploaded);
  }
});
test("nested affine child coordinates, shared source, idempotence, exact restore and disposal",()=>{
  const o=make(),image=o.getObjectByName("poster_surface"),other=make().getObjectByName("poster_surface");
  const parent=new env.Group();o.add(parent);parent.add(image);
  parent.rotation.set(.05,.4,.1);parent.scale.set(.85,1.2,.9);parent.position.set(.1,.3,.2);image.rotation.y=.13;
  o.updateMatrixWorld(true);const src=image.geometry;
  other.geometry=src;
  const original=src.attributes.position.array.slice(),k=.7,frame=o.getObjectByName("frame");
  const sourceGeoms=[];o.traverse(m=>{if(m.geometry)sourceGeoms.push([m,m.geometry])});
  assert.ok(bend(o,k));
  const ig=image.geometry, pos=vertices(ig),uv=ig.attributes.uv;
  pos.forEach((p,i)=>{
    const orig=new Vec((uv.getX(i)-.5)*1.6,(uv.getY(i)-.5)*.9,0);
    near(image.localToWorld(p),warped(image.localToWorld(orig),k));
  });
  const disposed=[], owned=sourceGeoms.map(([m])=>m.geometry).concat(frame.geometry.userData.outline);
  owned.forEach(g=>g.addEventListener("dispose",()=>disposed.push(g)));
  assert.equal(bend(o,k),false);assert.equal(image.geometry,ig);
  const expected=ig.attributes.position.array.slice();bend(o,-k);
  assert.equal(disposed.length,owned.length);bend(o,k);
  assert.deepEqual(image.geometry.attributes.position.array,expected);
  parent.position.x+=.1;assert.ok(bend(o,k));assert.notDeepEqual(image.geometry.attributes.position.array,expected);
  assert.ok(bend(o,null));sourceGeoms.forEach(([m,g])=>assert.equal(m.geometry,g));
  assert.equal(other.geometry,src);assert.deepEqual(src.attributes.position.array,original);
  assert.equal(bend(o,0),false);
});
test("fresh resize meshes with existing upload bend at their own dimensions",()=>{
  const o=make(), old=o.getObjectByName("poster_surface");
  old.userData.img={naturalWidth:320,naturalHeight:240};
  bend(o,.6);env.upload(old);bend(o,0);o.clear();
  for(const m of [...make(3,1).children])o.add(m);
  const image=o.getObjectByName("poster_surface"),source=image.geometry;
  image.userData.img=old.userData.img;env.upload(image);const tex=image.material.map;
  bend(o,.6);assert.equal(image.geometry.parameters.width,3);assert.equal(image.material.map,tex);
  close(image.geometry.boundingBox.max.x,warped(new Vec(1.5,0,.041),.6).x);
  bend(o,0);assert.equal(image.geometry,source);
});
