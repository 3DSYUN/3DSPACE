const test=require("node:test"),assert=require("node:assert/strict");
const {readFileSync}=require("node:fs"),{join}=require("node:path");
const source=name=>readFileSync(join(__dirname,name),"utf8");
const [bake,model]=new Function(source("arc_geometry.js")+"\n"+source("architecture.js")+
  ";return [v2BakeCorners,v2ArchitectureModel]")();
const near=(a,b)=>assert.ok(Math.abs(a-b)<1e-8,`${a} != ${b}`);
const rectangle=[[0,0],[12,0],[12,12],[0,12]];

function frame(side,reversed){
  const points=reversed?[...rectangle].reverse():rectangle;
  const config=bake({rooms:[{points,corners:[{i:points.indexOf(rectangle[1]),radius:4,side}]}],doors:[]});
  const center=side==="out"?[8,4]:[12,0],radial=side==="out"?-1:1;
  const outline=config.rooms[0].points;
  const start=outline.findIndex(p=>Math.abs(Math.hypot(p[0]-center[0],p[1]-center[1])-4)<1e-8);
  const chord=Math.hypot(outline[start][0]-outline[start+1][0],outline[start][1]-outline[start+1][1]);
  const sag=4-Math.sqrt(16-chord**2/4);
  return {plan:model(config),center,radial,sag};
}

for(const side of ["in","out"])for(const reversed of [false,true]){
  test(`off-center ${side} arc, ${reversed?"CW":"CCW"} outline`,()=>{
    const {plan,center,radial,sag}=frame(side,reversed),half=.85,back=.06;
    const theta=side==="out"?-.6:2.5;
    const r=4+radial*back-(radial<0?sag:0);
    const ux=Math.cos(theta),uz=Math.sin(theta);
    const p=plan.snapPoster(center[0]+4*ux,center[1]+4*uz,half,back);
    near(p.x,center[0]+r*ux);near(p.z,center[1]+r*uz);
    near(Math.sin(p.rot),radial*ux);near(Math.cos(p.rot),radial*uz);
    near(p.bend,-radial/r);
    for(const s of [-half,half]){
      const u=Math.sin(p.bend*s)/p.bend,v=2*Math.sin(p.bend*s/2)**2/p.bend;
      const x=p.x+u*Math.cos(p.rot)+v*Math.sin(p.rot);
      const z=p.z-u*Math.sin(p.rot)+v*Math.cos(p.rot);
      near(Math.hypot(x-center[0],z-center[1]),r);
      near(Math.atan2(z-center[1],x-center[0]),theta+s*p.bend);
    }
  });
}

test("reentrant corner faces the occupied side, independently of winding",()=>{
  const outline=[[0,0],[12,0],[12,5],[5,5],[5,12],[0,12]];
  for(const points of [outline,[...outline].reverse()]){
    const config=bake({rooms:[{points,corners:[{i:points.indexOf(outline[3]),radius:2,side:"in"}]}],doors:[]});
    const u=-Math.SQRT1_2,p=model(config).snapPoster(7+2*u,7+2*u,.6,.05);
    near(p.x,7+2.05*u);near(p.z,7+2.05*u);
    near(Math.sin(p.rot),u);near(Math.cos(p.rot),u);near(p.bend,-1/2.05);
  }
});

test("stale edit metadata cannot turn a visible straight wall into a curve",()=>{
  const plan=model({rooms:[{points:rectangle,basePoints:rectangle,corners:[{i:1,radius:14,side:"out"}]}],doors:[]});
  const p=plan.snapPoster(6,.4,1,.05);
  near(p.x,6);near(p.z,.05);assert.equal(p.bend,null);
});

test("clamps each end by developed half-width; rejects an arc too short at mounting radius",()=>{
  const {plan,center,sag}=frame("out",false),back=.1,r=4-sag-back,half=.8;
  for(const [theta,limit] of [[-.1,-half/r],[-Math.PI/2+.1,-Math.PI/2+half/r]]){
    const p=plan.snapPoster(center[0]+r*Math.cos(theta),center[1]+r*Math.sin(theta),half,back);
    near(p.bend,1/r);near(Math.atan2(p.z-center[1],p.x-center[0]),limit);
  }
  const x=center[0]+r/Math.sqrt(2),z=center[1]-r/Math.sqrt(2);
  near(plan.snapPoster(x,z,r*Math.PI/4,back).bend,1/r);
  assert.equal(plan.snapPoster(x,z,r*Math.PI/4+.001,back).bend,null);
  assert.equal(plan.snapPoster(x,z,7,back),null);
});

test("straight candidates respect door and shared spans and face the query room",()=>{
  const plan=model({rooms:[{points:rectangle},{points:[[12,2],[18,2],[18,10],[12,10]]}],
    doors:[{a:[4,0],b:[6,0]}]});
  const check=(x,z,ex,ez,nx,nz)=>{
    const p=plan.snapPoster(x,z,1,.05);
    assert.equal(p.bend,null);near(p.x,ex);near(p.z,ez);
    near(Math.sin(p.rot),nx);near(Math.cos(p.rot),nz);
  };
  check(4.4,.1,3,.05,0,1);check(5.8,.1,7,.05,0,1);
  // Shared walls are solid now: the poster sits on the wall face, half a wall thickness off the line.
  check(11.9,2.4,11.89,3,-1,0);check(12.1,5,12.11,5,1,0);
});
