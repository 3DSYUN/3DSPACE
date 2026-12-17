// Loaded by the V2 server inside the renderer closure. World units are metres.
const V3_GRILLE_FINISHES=["glow","white","oak","walnut","black","alu","champagne","graphite"];
const V3_GRILLE_PRESET={white:"white_gloss",oak:"oak",walnut:"walnut",black:"black",alu:"alu",champagne:"champagne",graphite:"graphite"};
// V3.2 wall thickness (metres). Room-facing faces stay on the plan line so posters, collision,
// snapping and the CAD plan keep their coordinates; exterior walls grow outward, shared walls
// are centred on the line.
const V3_WALL_T=.12;
// Solid wall between two polylines. inner[i]/outer[i] are matching plan points, normals[i] is the
// room-facing normal at inner[i]. Faces: inner (smooth normals), outer, top cap, both end caps.
function v3WallPrism(inner,outer,normals,height){
  const pos=[],nor=[],uv=[];
  const P=(q,y)=>[q[0],y,q[1]];
  function tri(a,b,c,na,nb,nc,want,ua,ub,uc){
    const e1=[b[0]-a[0],b[1]-a[1],b[2]-a[2]],e2=[c[0]-a[0],c[1]-a[1],c[2]-a[2]];
    const n=[e1[1]*e2[2]-e1[2]*e2[1],e1[2]*e2[0]-e1[0]*e2[2],e1[0]*e2[1]-e1[1]*e2[0]];
    if(n[0]*want[0]+n[1]*want[1]+n[2]*want[2]<0){[b,c]=[c,b];[nb,nc]=[nc,nb];[ub,uc]=[uc,ub]}
    pos.push(...a,...b,...c);nor.push(...na,...nb,...nc);uv.push(...ua,...ub,...uc);
  }
  function quad(a,b,c,d,na,nb,nc,nd,want,ua=[0,0],ub=[1,0],uc=[1,1],ud=[0,1]){
    tri(a,b,c,na,nb,nc,want,ua,ub,uc);tri(a,c,d,na,nc,nd,want,ua,uc,ud);
  }
  const n=inner.length-1,N=i=>[normals[i][0],0,normals[i][1]],M=i=>[-normals[i][0],0,-normals[i][1]],up=[0,1,0];
  for(let i=0;i<n;i++){
    const u0=i/n,u1=(i+1)/n,w=[(normals[i][0]+normals[i+1][0])/2,0,(normals[i][1]+normals[i+1][1])/2];
    quad(P(inner[i],0),P(inner[i+1],0),P(inner[i+1],height),P(inner[i],height),N(i),N(i+1),N(i+1),N(i),w,[u0,0],[u1,0],[u1,1],[u0,1]);
    quad(P(outer[i],0),P(outer[i+1],0),P(outer[i+1],height),P(outer[i],height),M(i),M(i+1),M(i+1),M(i),[-w[0],0,-w[2]],[u0,0],[u1,0],[u1,1],[u0,1]);
    quad(P(inner[i],height),P(inner[i+1],height),P(outer[i+1],height),P(outer[i],height),up,up,up,up,up);
  }
  for(const [i,j] of [[0,1],[n,n-1]]){
    const d=[inner[i][0]-inner[j][0],inner[i][1]-inner[j][1]],L=Math.hypot(...d)||1,e=[d[0]/L,0,d[1]/L];
    quad(P(inner[i],0),P(outer[i],0),P(outer[i],height),P(inner[i],height),e,e,e,e,e);
  }
  const g=new xt();
  g.setAttribute("position",new rt(pos,3));g.setAttribute("normal",new rt(nor,3));g.setAttribute("uv",new rt(uv,2));
  g.computeBoundingBox();g.computeBoundingSphere();
  return g;
}
// Curved wall: true circle in 1° steps, radial room-facing normals, thickness away from the room.
function v3ArcWallGeometry(w,height,thick=V3_WALL_T){
  const {center,radius,tangent,normal,angle}=w.arc;
  const t0=angle(w.a[0]-center[0],w.a[1]-center[1]),t1=angle(w.b[0]-center[0],w.b[1]-center[1]);
  const n=Math.max(2,Math.ceil(Math.abs(t1-t0)/(Math.PI/180)));
  const dir=t=>[Math.cos(t)*normal[0]+Math.sin(t)*tangent[0],Math.cos(t)*normal[1]+Math.sin(t)*tangent[1]];
  const m=dir((t0+t1)/2),side=Math.sign(m[0]*w.nx+m[1]*w.nz)||1;
  const inner=[],outer=[],normals=[];
  for(let j=0;j<=n;j++){
    const u=dir(t0+(t1-t0)*j/n),q=[center[0]+radius*u[0],center[1]+radius*u[1]];
    inner.push(q);normals.push([side*u[0],side*u[1]]);outer.push([q[0]-side*u[0]*thick,q[1]-side*u[1]*thick]);
  }
  return v3WallPrism(inner,outer,normals,height);
}
// Outer corner of an exterior straight wall at endpoint p: mitre with a straight exterior neighbour,
// otherwise a square end (door jambs, tangent arcs, collinear splits).
function v3WallCorner(w,p,neighbours,thick){
  const off=[p[0]-w.nx*thick,p[1]-w.nz*thick];
  const o=neighbours.find(v=>v!==w);
  if(!o||o.arc)return off;
  const d1=[w.b[0]-w.a[0],w.b[1]-w.a[1]],d2=[o.b[0]-o.a[0],o.b[1]-o.a[1]];
  const l1=Math.hypot(...d1),l2=Math.hypot(...d2),c=(d1[0]*d2[1]-d1[1]*d2[0])/(l1*l2);
  if(Math.abs(c)<Math.sin(Math.PI/180))return off;
  const q=[p[0]-o.nx*thick,p[1]-o.nz*thick];
  // off + s*d1 = q + r*d2
  const s=((q[0]-off[0])*d2[1]-(q[1]-off[1])*d2[0])/(d1[0]*d2[1]-d1[1]*d2[0]);
  const x=[off[0]+s*d1[0],off[1]+s*d1[1]];
  return Math.hypot(x[0]-p[0],x[1]-p[1])>4*thick?off:x;
}
function v2ArchitectureModel(config) {
  const eps=1e-6, fail=msg=>{throw Error(msg)}, point=p=>Array.isArray(p)&&p.length===2&&p.every(v=>Number.isFinite(v)&&Math.abs(v)<=1000);
  const len=(a,b)=>Math.hypot(b[0]-a[0],b[1]-a[1]);
  const at=(a,b,t)=>[a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t];
  const cross=(a,b,p)=>(b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]);
  const param=(a,b,p)=>((p[0]-a[0])*(b[0]-a[0])+(p[1]-a[1])*(b[1]-a[1]))/len(a,b)**2;
  const on=(a,b,p)=>Math.abs(cross(a,b,p))<=eps*len(a,b)&&param(a,b,p)>=-eps&&param(a,b,p)<=1+eps;
  const area=p=>p.reduce((s,a,i)=>s+cross([0,0],a,p[(i+1)%p.length]),0)/2;
  const inside=(p,x,z)=>{
    let yes=false;
    for(let i=0,j=p.length-1;i<p.length;j=i++){const a=p[i],b=p[j];if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])yes=!yes}
    return yes;
  };
  const {rooms,doors}=config;
  if(!Array.isArray(rooms)||!rooms.length||rooms.length>32||!Array.isArray(doors)||doors.length>256)fail("房间或门洞数量无效");
  const edges=[],areas=[],adj=rooms.map(()=>new Set());
  for(const [r,{points:p}] of rooms.entries()){
    if(!Array.isArray(p)||p.length<3||p.length>128||!p.every(point))fail("房间顶点无效（坐标范围 ±1000 米）");
    const s=area(p);
    if(Math.abs(s)<eps)fail("房间面积不能为零");
    areas.push(s);
    p.forEach((a,i)=>{const b=p[(i+1)%p.length];if(len(a,b)<eps)fail("顶点不能重合");edges.push({a,b,r,i,cuts:[0,1]})});
  }
  if(edges.length>2048)fail("顶点总数超过 2048");
  const bbox=(a,b,c,d)=>Math.max(a[0],b[0])+eps>=Math.min(c[0],d[0])&&Math.min(a[0],b[0])-eps<=Math.max(c[0],d[0])&&Math.max(a[1],b[1])+eps>=Math.min(c[1],d[1])&&Math.min(a[1],b[1])-eps<=Math.max(c[1],d[1]);
  function overlap(a,b,c,d){
    if(Math.abs(cross(a,b,c))>eps*len(a,b)||Math.abs(cross(a,b,d))>eps*len(a,b))return false;
    const u=param(a,b,c),v=param(a,b,d);
    return Math.min(1,Math.max(u,v))-Math.max(0,Math.min(u,v))>eps;
  }
  for(let i=0;i<edges.length;i++){
    const e=edges[i],{a,b}=e;
    for(let j=i+1;j<edges.length;j++){
      const f=edges[j],{a:c,b:d}=f;
      if(!bbox(a,b,c,d))continue;
      const coll=overlap(a,b,c,d);
      if(e.r===f.r){
        const n=rooms[e.r].points.length;
        if(!coll&&((e.i+1)%n===f.i||(f.i+1)%n===e.i))continue;
        if(coll||on(a,b,c)||on(a,b,d)||on(c,d,a)||on(c,d,b))fail("房间边界不能自交或折返");
      }else if(coll){
        const sameDir=(b[0]-a[0])*(d[0]-c[0])+(b[1]-a[1])*(d[1]-c[1])>0;
        if(sameDir===(areas[e.r]*areas[f.r]>0))fail("房间内部不能重叠");
        adj[e.r].add(f.r);adj[f.r].add(e.r);
      }
      if(cross(a,b,c)*cross(a,b,d)<-(eps**2)&&cross(c,d,a)*cross(c,d,b)<-(eps**2))fail("墙线不能相交");
      if(e.r!==f.r){
        for(const p of [c,d])if(on(a,b,p))e.cuts.push(param(a,b,p));
        for(const p of [a,b])if(on(c,d,p))f.cuts.push(param(c,d,p));
      }
    }
  }
  const seen=new Set([0]);for(const r of seen)for(const n of adj[r])seen.add(n);
  if(seen.size!==rooms.length)fail("新增房间必须与已有房间共用一段墙");
  for(let i=0;i<doors.length;i++){
    const {a,b}=doors[i];
    if(!point(a)||!point(b)||len(a,b)<.9-eps||!edges.some(e=>on(e.a,e.b,a)&&on(e.a,e.b,b)))fail("门洞须在同一墙段上，净宽至少 0.9 米");
    if(doors.slice(0,i).some(d=>overlap(a,b,d.a,d.b)))fail("门洞不能重叠");
    for(const e of edges)for(const p of [a,b])if(on(e.a,e.b,p))e.cuts.push(param(e.a,e.b,p));
  }
  const walls=[],porches=[],entrances=[],units=new Map();
  const unitKey=(a,b)=>[a,b].map(p=>p.map(x=>Math.round(x/eps)).join(",")).sort().join(";");
  for(const e of edges){
    const cuts=e.cuts.map(t=>Math.max(0,Math.min(1,t))).sort((a,b)=>a-b);
    for(let i=1;i<cuts.length;i++){
      const a=at(e.a,e.b,cuts[i-1]),b=at(e.a,e.b,cuts[i]),L=len(a,b);
      if(L<eps)continue;
      const m=at(a,b,.5);
      for(let j=0;j<rooms.length;j++)if(j!==e.r&&inside(rooms[j].points,...m)&&!rooms[j].points.some((p,k,P)=>on(p,P[(k+1)%P.length],m)))fail("房间内部不能重叠");
      const key=unitKey(a,b);
      if(units.has(key)){units.get(key).shared=true;continue}
      const sign=Math.sign(areas[e.r]),nx=-(b[1]-a[1])/L*sign,nz=(b[0]-a[0])/L*sign;
      units.set(key,{a,b,nx,nz,door:doors.some(d=>on(d.a,d.b,m)),shared:false});
    }
  }
  for(const w of units.values()){
    if(!w.door)walls.push(w);
    else if(!w.shared){
      const {a,b,nx,nz}=w;
      entrances.push(w);
      porches.push([a,b,[b[0]-nx*1.2,b[1]-nz*1.2],[a[0]-nx*1.2,a[1]-nz*1.2]]);
    }
  }
  const polygons=[...rooms.map(r=>r.points),...porches],all=polygons.flat();
  const xs=all.map(p=>p[0]),zs=all.map(p=>p[1]),bounds={x0:Math.min(...xs),x1:Math.max(...xs),z0:Math.min(...zs),z1:Math.max(...zs)};
  function snapWall(x,z,half,back,segments=walls){
    let best=null,dist=Infinity;
    for(const {a,b,nx,nz,shared} of segments){
      const L=len(a,b);if(L<2*half)continue;
      const p=at(a,b,Math.max(half/L,Math.min(1-half/L,param(a,b,[x,z]))));
      const side=shared&&((x-p[0])*nx+(z-p[1])*nz<0)?-1:1;
      const face=back+(shared?V3_WALL_T/2:0),xx=p[0]+nx*side*face,zz=p[1]+nz*side*face,d=Math.hypot(xx-x,zz-z);
      if(d<dist){dist=d;best=[xx,zz,Math.atan2(nx*side,nz*side)]}
    }
    return best;
  }
  const posterArcs=[],curvedWalls=new Set();
  for(const {points,basePoints,corners} of rooms){
    if(!Array.isArray(basePoints)||!basePoints.every(point)||!Array.isArray(corners))continue;
    const winding=Math.sign(area(basePoints));
    for(const spec of corners){
      if(!spec||!Number.isInteger(spec.i)||!basePoints[spec.i]||
        !Number.isFinite(spec.radius)||spec.radius<=0||!["in","out"].includes(spec.side))continue;
      const {radius,side}=spec;
      let frame;
      try{frame=v2CornerFrame(basePoints,spec,winding)}catch{continue} // Stale edit data; use the baked walls.
      const {a,b,half,tangent,normal,mid}=frame;
      const first=points.findIndex(p=>len(p,a)<=eps),last=points.findIndex(p=>len(p,b)<=eps);
      if(first<0||last<=first)continue;
      const center=mid.map((v,i)=>v-radius*Math.cos(half)*normal[i]);
      const angle=(x,z)=>Math.atan2(x*tangent[0]+z*tangent[1],x*normal[0]+z*normal[1]);
      const angles=points.slice(first,last+1).map(([x,z])=>angle(x-center[0],z-center[1]));
      // Only trust metadata that still describes the visible, ordered baked outline.
      if(angles.some((t,j)=>Math.abs(len(points[first+j],center)-radius)>eps||
        (j&&t<=angles[j-1])))continue;
      let run=null;
      for(let i=first;i<last;i++){
        const w=units.get(unitKey(points[i],points[i+1]));
        if(!w||w.door||w.shared){run=null;continue}
        const lo=angles[i-first],hi=angles[i-first+1];
        if(!run){run={lo,hi,radius,tangent,normal,center,angle,radial:side==="in"?1:-1,sag:0};posterArcs.push(run)}
        run.hi=hi;
        // An inward-facing chord cuts inside the ideal circle. Stand off by its
        // actual sagitta (including older/coarser bakes), not a fixed epsilon.
        run.sag=Math.max(run.sag,2*radius*Math.sin((hi-lo)/4)**2);
        curvedWalls.add(w);
        // V3: rendering uses the true circle, not the saved chord.
        w.arc={center,radius,tangent,normal,angle};
      }
    }
  }
  const posterFlats=walls.filter(w=>!curvedWalls.has(w));
  // V3: interior points of the true arc between two consecutive outline vertices (2° steps).
  function arcSamples(a,b,step=Math.PI/180){
    const w=units.get(unitKey(a,b));
    if(!w||!w.arc)return [];
    const {center,radius,tangent,normal,angle}=w.arc;
    const t0=angle(a[0]-center[0],a[1]-center[1]),t1=angle(b[0]-center[0],b[1]-center[1]);
    const n=Math.max(1,Math.ceil(Math.abs(t1-t0)/step)),out=[];
    for(let j=1;j<n;j++){
      const t=t0+(t1-t0)*j/n,c=Math.cos(t),s=Math.sin(t);
      out.push([center[0]+radius*(c*normal[0]+s*tangent[0]),center[1]+radius*(c*normal[1]+s*tangent[1])]);
    }
    return out;
  }
  const smoothOutline=p=>p.flatMap((a,i)=>[a,...arcSamples(a,p[(i+1)%p.length])]);
  function snapPoster(x,z,half,back){
    if(![x,z,half,back].every(Number.isFinite)||half<0||back<0)return null;
    const flat=snapWall(x,z,half,back,posterFlats);
    let best=flat?{x:flat[0],z:flat[1],rot:flat[2],bend:null}:null;
    let dist=flat?Math.hypot(flat[0]-x,flat[1]-z):Infinity;
    for(const {lo,hi,center,tangent,normal,radial,radius,sag,angle} of posterArcs){
      const r=radius+radial*back-(radial<0?sag:0);
      if(r<=0||2*half>r*(hi-lo)+1e-12)continue;
      const t=Math.max(lo+half/r,Math.min(hi-half/r,angle(x-center[0],z-center[1])));
      const c=Math.cos(t),s=Math.sin(t),ux=c*normal[0]+s*tangent[0],uz=c*normal[1]+s*tangent[1];
      const xx=center[0]+r*ux,zz=center[1]+r*uz,d=Math.hypot(xx-x,zz-z);
      if(d<dist){dist=d;best={x:xx,z:zz,rot:Math.atan2(radial*ux,radial*uz),bend:-radial/r}}
    }
    return best;
  }
  const barriers=[...walls,...porches.flatMap(p=>p.slice(1).map((a,i)=>({a,b:p[(i+2)%4]})))];
  const grilles=config.grilles===undefined?[]:config.grilles;
  if(!Array.isArray(grilles)||grilles.length>64)fail("每套模板最多 64 个格栅隔断");
  for(const g of grilles){
    if(g&&g.finish!==undefined&&!V3_GRILLE_FINISHES.includes(g.finish))fail("格栅材质无效");
    if(!g||!point(g.a)||!point(g.b)||len(g.a,g.b)<.3-eps||len(g.a,g.b)>20+eps||!Number.isFinite(g.height)||g.height<.3||g.height>4.2)fail("格栅长度须为 0.3–20 米，高度须为 0.3–4.2 米");
    const {a,b}=g;
    if(!rooms.some(({points:p})=>inside(p,...a)&&inside(p,...b)&&p.every((c,i)=>{
      const d=p[(i+1)%p.length];return !(on(c,d,a)||on(c,d,b)||on(a,b,c)||on(a,b,d)||
        (cross(a,b,c)*cross(a,b,d)<0&&cross(c,d,a)*cross(c,d,b)<0));
    })))fail("独立格栅须完整放在房间内部，不能穿墙或挡在门洞线上");
    barriers.push({a,b});
  }
  const contains=(x,z)=>polygons.some(p=>inside(p,x,z));
  function nearSegment(x,z,a,b,r){
    const dx=b[0]-a[0],dz=b[1]-a[1],t=Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/(dx*dx+dz*dz)));
    return (x-a[0]-t*dx)**2+(z-a[1]-t*dz)**2<r*r;
  }
  function clear(x,z,r=.3){return contains(x,z)&&!barriers.some(({a,b})=>nearSegment(x,z,a,b,r))}
  // Sample cell centres exactly; antialiased canvas seams can close a narrow shared door.
  function gridMask(w,h,x0,z0,step,r=.3){
    const mask=new Uint8Array(w*h),col=x=>Math.ceil((x-x0)/step-.5);
    for(let row=0;row<h;row++){
      const z=z0+(row+.5)*step,off=row*w;
      for(const poly of polygons){
        const cuts=[];
        for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>z)!==(b[1]>z))cuts.push(a[0]+(z-a[1])*(b[0]-a[0])/(b[1]-a[1]))}
        cuts.sort((a,b)=>a-b);
        for(let i=0;i<cuts.length;i+=2)mask.fill(1,off+Math.max(0,col(cuts[i])),off+Math.min(w,col(cuts[i+1])));
      }
      for(const {a,b} of barriers){
        if(z<Math.min(a[1],b[1])-r||z>Math.max(a[1],b[1])+r)continue;
        const dz=b[1]-a[1],xAt=v=>a[0]+(b[0]-a[0])*Math.max(0,Math.min(1,(v-a[1])/dz));
        const x=dz?xAt(z-r):a[0],y=dz?xAt(z+r):b[0];
        for(let k=Math.max(0,col(Math.min(x,y)-r));k<w&&k<=col(Math.max(x,y)+r);k++)
          if(nearSegment(x0+(k+.5)*step,z,a,b,r))mask[off+k]=0;
      }
    }
    return mask;
  }
  const door=entrances[0],spawn=door?at(door.a,door.b,.5):rooms[0].points[0].slice();
  if(door){spawn[0]+=door.nx*.45;spawn[1]+=door.nz*.45}
  if(!clear(...spawn)){
    for(const {a,b,nx,nz} of walls){
      const p=at(a,b,.5);p[0]+=.45*nx;p[1]+=.45*nz;
      if(clear(...p)){[spawn[0],spawn[1]]=p;break}
    }
  }
  function fits(x,z,rotation,box){
    const c=Math.cos(rotation),s=Math.sin(rotation);
    const corners=[[box.min.x,box.min.z],[box.max.x,box.min.z],[box.max.x,box.max.z],[box.min.x,box.max.z]]
      .map(([u,v])=>[x+c*u+s*v,z-s*u+c*v]);
    if(!corners.every(p=>contains(...p)))return false;
    // Clip each wall to the open footprint; checking only the corners misses a concave notch.
    for(const {a,b} of barriers){
      const ax=(a[0]-x)*c-(a[1]-z)*s,az=(a[0]-x)*s+(a[1]-z)*c;
      const dx=(b[0]-a[0])*c-(b[1]-a[1])*s,dz=(b[0]-a[0])*s+(b[1]-a[1])*c;
      let lo=0,hi=1;
      for(const [p,d,min,max] of [[ax,dx,box.min.x+eps,box.max.x-eps],[az,dz,box.min.z+eps,box.max.z-eps]]){
        if(Math.abs(d)<eps){if(p<min||p>max){hi=-1;break}}
        else{const u=(min-p)/d,v=(max-p)/d;lo=Math.max(lo,Math.min(u,v));hi=Math.min(hi,Math.max(u,v))}
      }
      if(lo<=hi)return false;
    }
    return true;
  }
  return {edges,areas,walls,porches,entrances,barriers,bounds,spawn,at,on,param,inside,snapWall,snapPoster,gridMask,contains,clear,fits,arcSamples,smoothOutline};
}

function v2Architecture(hall) {
  const copy=obj=>JSON.parse(JSON.stringify(obj));
  const initial={rooms:[{points:[[-12,-7],[12,-7],[12,7],[-12,7]]}],doors:[{a:[-3.6,7],b:[3.6,7]}]};
  let config=copy(hall.config.architecture||initial),source=v2UnbakeCorners(config),explicit=!!hall.config.architecture,model=v2ArchitectureModel(config);
  const generated=[];
  function drawShell(){
    const floor=Yn.A1?.[0],wall=Yn.A2?.[0],ceiling=Yn.A3?.[0];
    v2Plan=model;
    for(const mesh of generated){mesh.removeFromParent();mesh.geometry.dispose();const i=wr.indexOf(mesh);if(i>=0)wr.splice(i,1)}
    generated.length=0;
    for(const m of [Em,id,...(wall?.children||[])])if(m.parent){
      m.traverse(n=>{const i=wr.indexOf(n);if(i>=0)wr.splice(i,1)});m.removeFromParent();
    }
    function mesh(parent,g,mat){
      const m=new We(g,mat);parent.add(m);m.receiveShadow=true;generated.push(m);wr.push(m);return m;
    }
    function slab(points,parent,roof){
      const shape=new vs();
      points.forEach(([x,z],i)=>shape[i?"lineTo":"moveTo"](x,roof?z:-z));shape.closePath();
      const g=new Jo(shape).rotateX(roof?Math.PI/2:-Math.PI/2);
      const pos=g.attributes.position,uv=g.attributes.uv,b=model.bounds;
      for(let i=0;i<uv.count;i++)uv.setXY(i,(pos.getX(i)-b.x0)/(b.x1-b.x0),(b.z1-pos.getZ(i))/(b.z1-b.z0));
      const m=mesh(parent,g,roof?_m:xa);if(roof)m.position.y=qn;
    }
    const outlines=config.rooms.map(({points})=>model.smoothOutline(points));
    for(const points of outlines){if(floor)slab(points,floor,false);if(ceiling)slab(points,ceiling,true)}
    if(floor)for(const p of model.porches)slab(p,floor,false);
    const portal=Yn.A4?.[0],entry=model.entrances[0];
    if(portal){
      portal.visible=!!entry;
      if(entry){
        const {a,b,nx,nz}=entry;
        portal.position.set((a[0]+b[0])/2,0,(a[1]+b[1])/2);
        portal.rotation.y=Math.atan2(-nx,-nz);
        portal.scale.x=Math.hypot(a[0]-b[0],a[1]-b[1])/6;
      }
    }
    const T=V3_WALL_T,ends=new Map(),pk=p=>p.map(v=>Math.round(v*1e4)).join(",");
    for(const w of model.walls)if(!w.shared)for(const p of [w.a,w.b])(ends.get(pk(p))||ends.set(pk(p),[]).get(pk(p))).push(w);
    if(wall)for(const w of model.walls){
      const {a,b,nx,nz,shared}=w;
      let g;
      if(w.arc&&!shared)g=v3ArcWallGeometry(w,qn,T);
      else if(shared){
        const h=T/2,n=[nx,nz];
        g=v3WallPrism([[a[0]+nx*h,a[1]+nz*h],[b[0]+nx*h,b[1]+nz*h]],[[a[0]-nx*h,a[1]-nz*h],[b[0]-nx*h,b[1]-nz*h]],[n,n],qn);
      }else{
        const n=[nx,nz];
        g=v3WallPrism([a,b],[v3WallCorner(w,a,ends.get(pk(a)),T),v3WallCorner(w,b,ends.get(pk(b)),T)],[n,n],qn);
      }
      const m=mesh(wall,g,V.matte);
      m.name="wall";m.userData.slot="matte";
      if(w.arc&&!shared)m.userData.curved=true;
    }
    if(wall?.userData.overrides?.matte)Ta(wall,"matte",wall.userData.overrides.matte);
    if(wall)for(const {a,b,height:h,finish} of config.grilles||[]){
      const length=Math.hypot(b[0]-a[0],b[1]-a[1]),count=Math.ceil(length/.16),parts=[];
      for(let i=0;i<=count;i++)parts.push(new _t(.05,h,.07).translate((length-.05)*(i/count-.5),h/2,0));
      for(const y of [.04,h-.04])parts.push(new _t(length,.06,.07).translate(0,y,0));
      const preset=V3_GRILLE_PRESET[finish];
      const m=mesh(wall,xc(parts),preset&&typeof vM==="function"?vM(preset,0):V.fixture);
      parts.forEach(g=>g.dispose());m.name="grille_partition";m.castShadow=true;
      m.rotation.y=-Math.atan2(b[1]-a[1],b[0]-a[0]);m.position.set((a[0]+b[0])/2,0,(a[1]+b[1])/2);
    }
    if(typeof v3RoomLights==="function")v3RoomLights(outlines);
    for(const obj of Di)if(obj.userData.code==='D2')v2PlacePoster(obj);
    // Wall-mounted items saved against a thin wall: move them onto the face of a (now solid) shared wall.
    if(typeof v2WallMounted==="function")for(const obj of Di){
      if(obj.userData.code==='D2'||!v2WallMounted(obj))continue;
      const lb=v2FlatBounds(obj),snap=model.snapWall(obj.position.x,obj.position.z,Math.max(-lb.min.x,lb.max.x),.004-lb.min.z);
      if(!snap)continue;
      const moved=Math.hypot(snap[0]-obj.position.x,snap[1]-obj.position.z),turn=Math.cos(snap[2]-obj.rotation.y);
      if(moved>1e-6&&moved<V3_WALL_T&&turn>.999){obj.position.x=snap[0];obj.position.z=snap[1]}
    }
    for(const obj of Di)Pa(obj);
    hn.updateMatrixWorld(true);mi();rebuildCad();Rs(Ma);
  }
  if(explicit)drawShell();
  if(hall.templateDesign===true&&hall.mode==="edit")v2ArchitectureEditor({
    config:()=>source,model:()=>model,
    set(next){const baked=v2BakeCorners(next),checked=v2ArchitectureModel(baked);model=checked;config=baked;source=next;explicit=true;drawShell()}
  });
  return {snapshot:()=>explicit?copy(config):undefined};
}

function v2ArchitectureEditor(api) {
  const bar=W("v2bar"),open=document.createElement("button"),dlg=document.createElement("dialog");
  open.id="architectureDesign";open.type="button";open.textContent="建筑平面";bar.insertBefore(open,document.getElementById("saveStatus"));
  dlg.id="architectureCad";dlg.setAttribute("aria-label","建筑平面设计");
  dlg.innerHTML=`<style>
    #architectureCad{width:min(920px,94vw);max-width:96vw;padding:16px;border:1px solid #b3c9d6;border-radius:12px;color:#183748;background:#f9fcff;box-sizing:border-box;font:14px/1.5 system-ui}
    #architectureCad::backdrop{background:#152b3f80}#architectureCad header,#architectureCad .tools{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
    #architectureCad header{justify-content:space-between}#architectureCad header strong{font-size:18px}#architectureCad button,#architectureCad input{font:inherit}
    #architectureCad input{width:5em}#architectureCad svg{background:white;border:1px solid #acc1cd;width:100%;height:min(53vh,480px);touch-action:none;display:block;margin:8px 0}
    #architectureCad [data-kind]{cursor:grab}#architectureCad output{display:block;color:#1c536b;min-height:1.6em}
    #architectureCad .tools button{padding:3px 8px}#architectureCad p{margin:5px 0}
  </style><header><strong>建筑平面设计</strong><button type="button" data-do="close">完成 · 返回 3D</button></header>
  <p>拖动圆点改变顶点，拖动墙线可平移墙段。点击墙线选择操作位置；绿色虚线表示可通行的门洞。</p>
  <svg aria-label="建筑平面图"></svg><div class="tools">
  <button data-do="insert">插入顶点</button><button data-do="remove">删除顶点</button>
  <label>房间深度 <input data-value="depth" type="number" step=".1" min="1" max="100" value="4"> m</label><button data-do="room">向外新增房间</button>
  <label>门宽 <input data-value="width" type="number" step=".1" min=".9" max="100" value="1.4"> m</label><button data-do="door">开门洞</button>
  <button data-do="undoor">移除门洞</button><button data-do="undo">撤销</button></div>
  <div class="tools"><strong>墙角</strong><label>半径 <input data-value="radius" type="number" step="any" min=".05" max="100" value="1"> m</label>
  <button data-do="in">向内弧</button><button data-do="out">向外弧</button><button data-do="square">恢复直角</button></div>
  <div class="tools"><strong>独立格栅</strong><label>长 <input data-value="length" type="number" min=".3" max="20" step=".1" value="2"> m</label>
  <label>高 <input data-value="height" type="number" min=".3" max="4.2" step=".1" value="2"> m</label><label>方向 <input data-value="angle" type="number" step="any" value="0"> °</label>
  <label>材质 <select data-finish><option value="glow">发光白（原样）</option><option value="white">白色烤漆</option><option value="oak">浅橡木</option><option value="walnut">胡桃木</option><option value="black">哑光黑</option><option value="graphite">石墨灰</option><option value="alu">拉丝铝</option><option value="champagne">香槟金</option></select></label><button data-do="addGrille">放置格栅</button><button data-do="resizeGrille">应用尺寸和方向</button><button data-do="delGrille">删除格栅</button></div><output aria-live="polite"></output>`;
  document.body.append(dlg);
  const svg=dlg.querySelector("svg"),msg=dlg.querySelector("output"),history=[];
  const clone=v=>JSON.parse(JSON.stringify(v)), NS="http://www.w3.org/2000/svg";
  let sel={kind:"wall",r:0,i:0,t:.5},drag=null,range,unit,placing=false;
  const field=k=>dlg.querySelector(`[data-value="${k}"]`);
  const value=k=>{const el=field(k);if(!el.checkValidity()||!Number.isFinite(el.valueAsNumber))throw Error("请填写有效尺寸或角度");return el.valueAsNumber};
  function grilleAt([x,z]){
    const ang=value("angle")*Math.PI/180,len=value("length")/2,dx=len*Math.cos(ang),dz=len*Math.sin(ang);
    const finish=dlg.querySelector("[data-finish]").value;
      return {a:[x-dx,z-dz],b:[x+dx,z+dz],height:value("height"),...(finish==="glow"?{}:{finish})};
  }
  const status=s=>{msg.textContent=s},same=(p,q)=>Math.hypot(p[0]-q[0],p[1]-q[1])<1e-6;
  const currentEdge=(cfg=api.config())=>{
    const p=cfg.rooms[sel.r]?.points||[];
    return [p[sel.i],p[(sel.i+1)%p.length]];
  };
  function node(tag,attrs,text){
    const n=document.createElementNS(NS,tag);
    for(const [k,v] of Object.entries(attrs))n.setAttribute(k,v);
    if(text)n.textContent=text;svg.append(n);return n;
  }
  function draw(cfg=api.config(),fit=true){
    const baked=v2BakeCorners(cfg);
    svg.replaceChildren();
    if(fit||!range){
      const pts=cfg.rooms.flatMap(r=>r.points),xs=pts.map(p=>p[0]),zs=pts.map(p=>p[1]);
      const x=Math.min(...xs),z=Math.min(...zs),w=Math.max(...xs)-x,h=Math.max(...zs)-z,pad=Math.max(2,Math.max(w,h)*.15);
      range=[x-pad,z-pad,w+2*pad,h+2*pad];svg.setAttribute("viewBox",range.join(" "));
    }
    unit=Math.max(range[2]/Math.max(svg.clientWidth,1),range[3]/Math.max(svg.clientHeight,1));
    baked.rooms.forEach(({points:p},r)=>{
      node("polygon",{points:p.map(q=>q.join(",")).join(" "),fill:r===sel.r?"#dceef8":"#eff5f5",stroke:"#24475c","stroke-width":2*unit});
    });
    cfg.rooms.forEach(({points:p},r)=>{
      const outline=baked.rooms[r].points,signed=outline.reduce((s,a,i)=>s+a[0]*outline[(i+1)%outline.length][1]-outline[(i+1)%outline.length][0]*a[1],0)/2;
      const c=p.reduce((s,a)=>[s[0]+a[0]/p.length,s[1]+a[1]/p.length],[0,0]);
      node("text",{x:c[0],y:c[1],fill:"#25495e","font-size":13*unit,"text-anchor":"middle","pointer-events":"none"},`房间 ${r+1} · ${Math.abs(signed).toFixed(1)} m²`);
      p.forEach((a,i)=>{
        const b=p[(i+1)%p.length],active=sel.kind==="wall"&&sel.r===r&&sel.i===i;
        const coords={x1:a[0],y1:a[1],x2:b[0],y2:b[1]};
        if(active)node("line",{...coords,stroke:"#e27418","stroke-width":3*unit,"stroke-dasharray":`${4*unit} ${3*unit}`});
        node("line",{...coords,stroke:"transparent","stroke-width":14*unit,"data-kind":"wall","data-r":r,"data-i":i});
      });
    });
    cfg.doors.forEach(({a,b},i)=>{
      const attrs={x1:a[0],y1:a[1],x2:b[0],y2:b[1]};
      node("line",{...attrs,stroke:"#fff","stroke-width":7*unit});
      node("line",{...attrs,stroke:sel.kind==="door"&&sel.i===i?"#e27418":"#08775d","stroke-width":3*unit,"stroke-dasharray":`${5*unit} ${2*unit}`});
      node("line",{...attrs,stroke:"transparent","stroke-width":14*unit,"data-kind":"door","data-r":0,"data-i":i});
    });
    cfg.rooms.forEach(({points:p},r)=>p.forEach(([x,z],i)=>node("circle",{cx:x,cy:z,r:5*unit,fill:sel.kind==="vertex"&&sel.r===r&&sel.i===i?"#e27418":"white",stroke:"#24475c","stroke-width":1.5*unit,"data-kind":"vertex","data-r":r,"data-i":i})));
    for(const [i,{a,b}] of (cfg.grilles||[]).entries()){
      const coords={x1:a[0],y1:a[1],x2:b[0],y2:b[1]};
      const selected=["grille","grilleAngle"].includes(sel.kind)&&sel.i===i;
      node("line",{...coords,stroke:selected?"#e27418":"#765234","stroke-width":6*unit,"stroke-dasharray":`${3*unit} ${unit}`});
      node("line",{...coords,stroke:"transparent","stroke-width":14*unit,"data-kind":"grille","data-i":i,"data-r":0});
      if(selected)node("circle",{cx:b[0],cy:b[1],r:5*unit,fill:"#19856a","data-kind":"grilleAngle","data-i":i,"data-r":0});
    }
    const vertex=["radius","vertex"].includes(sel.kind),corner=vertex&&cfg.rooms[sel.r]?.corners?.find(k=>k.i===sel.i);
    if(corner){
      const p=cfg.rooms[sel.r].points,a=p[sel.i],b=p[(sel.i+1)%p.length],L=Math.hypot(b[0]-a[0],b[1]-a[1]);
      const q=api.model().at(a,b,corner.radius/L);
      node("circle",{cx:q[0],cy:q[1],r:6*unit,fill:"#19856a","data-kind":"radius","data-i":sel.i,"data-r":sel.r});
    }
    const grille=["grille","grilleAngle"].includes(sel.kind);
    for(const [key,allowed] of Object.entries({in:vertex,out:vertex,square:!!corner,resizeGrille:grille,delGrille:grille,insert:sel.kind==="wall",remove:sel.kind==="vertex",door:sel.kind==="wall",room:sel.kind==="wall",undoor:sel.kind==="door",undo:!!history.length}))dlg.querySelector(`[data-do="${key}"]`).disabled=!allowed;
  }
  function commit(cfg){
    const prev=api.config();api.set(cfg);history.push(prev);if(history.length>30)history.shift();draw();status("已更新 3D、CAD 与漫游边界。");
  }
  function world(e){
    const p=svg.createSVGPoint();p.x=e.clientX;p.y=e.clientY;const q=p.matrixTransform(svg.getScreenCTM().inverse());return [q.x,q.y];
  }
  function moved(p){
    const cfg=clone(drag.cfg),old=drag.cfg,{at,on,param}=api.model(),[a,b]=currentEdge(old);
    let dx=p[0]-drag.start[0],dz=p[1]-drag.start[1];
    if(sel.kind==="grille"){const g=cfg.grilles[sel.i];for(const v of [g.a,g.b]){v[0]+=dx;v[1]+=dz}return cfg}
    if(sel.kind==="grilleAngle"){
      const g=cfg.grilles[sel.i],center=at(g.a,g.b,.5),half=Math.hypot(g.b[0]-g.a[0],g.b[1]-g.a[1])/2;
      const angle=Math.atan2(p[1]-center[1],p[0]-center[0]),x=half*Math.cos(angle),z=half*Math.sin(angle);
      g.a=[center[0]-x,center[1]-z];g.b=[center[0]+x,center[1]+z];field("angle").value=+(angle*180/Math.PI).toFixed(2);return cfg;
    }
    if(sel.kind==="radius"){const radius=Math.min(100,Math.max(.05,Math.round(Math.hypot(p[0]-a[0],p[1]-a[1])*100)/100));cfg.rooms[sel.r].corners.find(k=>k.i===sel.i).radius=radius;field("radius").value=radius;return cfg}
    if(sel.kind==="wall"){
      const L=Math.hypot(b[0]-a[0],b[1]-a[1]),nx=-(b[1]-a[1])/L,nz=(b[0]-a[0])/L,d=Math.round((dx*nx+dz*nz)*10)/10;
      dx=nx*d;dz=nz*d;
    }else{dx=Math.round(dx*10)/10;dz=Math.round(dz*10)/10}
    for(const room of cfg.rooms)for(const v of room.points)if(same(v,a)||(sel.kind==="wall"&&on(a,b,v))){v[0]+=dx;v[1]+=dz}
    for(const [j,door] of old.doors.entries()){
      const e=old.rooms.flatMap(({points},r)=>points.map((a,i)=>({a,b:points[(i+1)%points.length],r,i}))).find(e=>on(e.a,e.b,door.a)&&on(e.a,e.b,door.b));
      const pp=cfg.rooms[e.r].points;
      cfg.doors[j]={a:at(pp[e.i],pp[(e.i+1)%pp.length],param(e.a,e.b,door.a)),b:at(pp[e.i],pp[(e.i+1)%pp.length],param(e.a,e.b,door.b))};
    }
    return cfg;
  }
  svg.addEventListener("pointerdown",e=>{
    if(placing&&e.button===0){
      try{const cfg=clone(api.config());(cfg.grilles||=[]).push(grilleAt(world(e)));commit(cfg);placing=false;sel={kind:"grille",r:0,i:cfg.grilles.length-1};draw()}
      catch(err){status(err.message)}return;
    }
    const el=e.target.closest("[data-kind]");if(!el||drag||e.button!==0)return;
    const pos=world(e);sel={kind:el.dataset.kind,r:+el.dataset.r,i:+el.dataset.i,t:.5};
    if(sel.kind==="wall")sel.t=Math.max(0,Math.min(1,api.model().param(...currentEdge(),pos)));
    if(sel.kind==="grille"){const {a,b,height,finish}=api.config().grilles[sel.i];dlg.querySelector("[data-finish]").value=finish||"glow";field("length").value=+Math.hypot(b[0]-a[0],b[1]-a[1]).toFixed(4);field("height").value=height;field("angle").value=+(Math.atan2(b[1]-a[1],b[0]-a[0])*180/Math.PI).toFixed(3)}
    if(sel.kind==="vertex"||sel.kind==="radius"){const c=api.config().rooms[sel.r].corners?.find(c=>c.i===sel.i);if(c)field("radius").value=c.radius}
    if(sel.kind!=="door"){drag={id:e.pointerId,cfg:api.config(),start:pos,px:e.clientX,py:e.clientY};svg.setPointerCapture(e.pointerId)}
    status(["grille","grilleAngle"].includes(sel.kind)?"拖格栅线移动，拖绿色端点旋转；也可输入尺寸和方向":sel.kind==="door"?`门洞 ${sel.i+1}`:sel.kind==="radius"?"拖动绿色控制点调整半径":`房间 ${sel.r+1} · ${sel.kind==="wall"?"墙段":"顶点"} ${sel.i+1}`);draw(api.config(),false);
  });
  svg.addEventListener("pointermove",e=>{
    if(!drag||drag.id!==e.pointerId||Math.hypot(e.clientX-drag.px,e.clientY-drag.py)<3)return;
    try{drag.next=moved(world(e));draw(drag.next,false)}catch(err){status(err.message)}
  });
  svg.addEventListener("pointerup",e=>{
    if(!drag||drag.id!==e.pointerId)return;const next=drag.next;drag=null;
    if(next)try{commit(next)}catch(err){draw();status(err.message)}
  });
  svg.addEventListener("pointercancel",()=>{drag=null;draw()});
  dlg.addEventListener("keydown",e=>e.stopPropagation());
  dlg.querySelector("[data-finish]").addEventListener("change",e=>{
    if(!["grille","grilleAngle"].includes(sel.kind))return;
    try{const cfg=clone(api.config()),g=cfg.grilles[sel.i];
      if(e.target.value==="glow")delete g.finish;else g.finish=e.target.value;
      commit(cfg);status("格栅材质已更新。");}catch(err){status(err.message)}
  });
  open.onclick=()=>{if(window.ShowroomRoam?.active)window.ShowroomRoam.exit(true);dlg.showModal();draw();status("选择墙段或顶点开始设计。")};
  dlg.addEventListener("click",e=>{
    const action=e.target.dataset.do;if(!action)return;
    const cfg=clone(api.config()),{at,on,areas}=api.model();
    try{
      if(action==="addGrille"){placing=!placing;status(placing?"点击房间内部放置格栅；再点一次放置按钮可取消":"已取消放置");return}
      placing=false;
      if(action==="close"){dlg.close();return}
      if(action==="undo"){api.set(history[history.length-1]);history.pop();sel={kind:"wall",r:0,i:0,t:.5};draw();status("已撤销上一步");return}
      if(action==="undoor"){cfg.doors.splice(sel.i,1);sel={kind:"wall",r:0,i:0,t:.5};commit(cfg);return}
      if(action==="delGrille"){cfg.grilles.splice(sel.i,1);sel={kind:"wall",r:0,i:0,t:.5};commit(cfg);return}
      if(action==="resizeGrille"){const {a,b}=cfg.grilles[sel.i];cfg.grilles[sel.i]=grilleAt(at(a,b,.5));commit(cfg);return}
      if(["in","out","square"].includes(action)){
        const room=cfg.rooms[sel.r];room.corners=(room.corners||[]).filter(c=>c.i!==sel.i);
        if(action!=="square")room.corners.push({i:sel.i,radius:value("radius"),side:action});
        if(!room.corners.length)delete room.corners;
        commit(cfg);return;
      }
      const [a,b]=currentEdge(cfg),p=cfg.rooms[sel.r].points,L=Math.hypot(b[0]-a[0],b[1]-a[1]);
      if(action==="insert"){
        const v=at(a,b,sel.t);
        for(const room of cfg.rooms){const pp=room.points;for(let i=pp.length-1;i>=0;i--)if(on(pp[i],pp[(i+1)%pp.length],v)&&!same(v,pp[i])&&!same(v,pp[(i+1)%pp.length])){pp.splice(i+1,0,[...v]);for(const c of room.corners||[])if(c.i>i)c.i++}}
      }else if(action==="remove"){
        for(const room of cfg.rooms){const idx=room.points.findIndex(q=>same(q,a));if(idx<0)continue;room.points.splice(idx,1);if(room.corners)room.corners=room.corners.filter(c=>c.i!==idx).map(c=>({...c,i:c.i>idx?c.i-1:c.i}))}
      }else if(action==="door"){
        const f=value("width")/(2*L);if(f>.5)throw Error("门宽超过墙长");
        const t=Math.max(f,Math.min(1-f,sel.t));cfg.doors.push({a:at(a,b,t-f),b:at(a,b,t+f)});
      }else if(action==="room"){
        const d=value("depth")*Math.sign(areas[sel.r]),dx=(b[1]-a[1])/L*d,dz=-(b[0]-a[0])/L*d;
        cfg.rooms.push({points:[b,a,[a[0]+dx,a[1]+dz],[b[0]+dx,b[1]+dz]]});
        if(!cfg.doors.some(g=>on(a,b,g.a)&&on(a,b,g.b))){
          if(L<.9)throw Error("共墙长度不足 0.9 米，无法创建通道");
          const f=Math.min(1.4,L*.9)/2/L,w=Math.max(f,.45/L);cfg.doors.push({a:at(a,b,.5-w),b:at(a,b,.5+w)});
        }
      }
      commit(cfg);
      if(action==="remove"){sel.i=0;sel.kind="wall";sel.t=.5;draw()}
    }catch(err){status(err.message);draw()}
  });
}
