const test=require("node:test"),assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"),{join}=require("node:path");
const read=p=>readFileSync(join(__dirname,p),"utf8");
const runtime=read("runtime\\scene.html");
function section(a,b){
  const i=runtime.indexOf(a),j=runtime.indexOf(b,i+a.length);
  assert.ok(i>=0&&j>i);return runtime.slice(i,j);
}
test("Logo can rotate in free mode, resnap and undo without losing its free pose",()=>{
  const fixture=new Function("window","self",
    section('  var Ph="160"',"window.THREE=Object.freeze(")+
    read("architecture.js")+`
    const o=new Xe(),Rt=o,sd=new Set(["B2"]),Ba=[],toggle={},gi="edit",ns=()=>true;
    o.userData.code="B2";o.add(new We(new _t(4,2,.1)));o.position.set(1,0,1);
    const v2Plan=v2ArchitectureModel({rooms:[{points:[[-5,-4],[5,-4],[5,4],[-5,4]]}],doors:[]});
    const W=k=>k==="logoWallSnap"?toggle:k==="delBtn"?{}:null,Pa=()=>{},mi=()=>{},rebuildCad=()=>{},jt=()=>{};
    ${section("  function bindCloneBtns(","  function Ar(")}
    ${section("  function v2WallMounted(","  function v2PlacePoster(")}
    ${section("  function ed(i)","  addEventListener(")}
    function Ar(){}
    ${section("  function $m()","function sS()")}
    bindCloneBtns(o);return {o,switchTo:s=>toggle.onchange({target:{checked:s}}),ed,undo:$m};`)({},{});
  const {o,switchTo,ed,undo}=fixture;
  ed(15);assert.equal(o.rotation.y,0);
  switchTo(false);ed(15);assert.ok(Math.abs(o.rotation.y+Math.PI/12)<1e-8);
  switchTo(true);assert.equal(o.userData.freeLogo,false);
  assert.ok(o.position.distanceTo({x:1,y:0,z:1})>1);
  undo();assert.equal(o.userData.freeLogo,true);assert.deepEqual(o.position.toArray(),[1,0,1]);
  assert.ok(Math.abs(o.rotation.y+Math.PI/12)<1e-8);
});
