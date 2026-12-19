// V3 lighting + realism. Runs inside the RC5 renderer closure (st=scene, Ve=renderer, qn=ceiling height).
// Pure helpers first (unit-tested in Node), renderer-bound code below them.

const V3_DEFAULTS={quality:"clean",floor:"keep",reflect:.8,gloss:.08,metal:1.2,wallFade:true,wallOpacity:.2,tileU:1,tileV:1,tileRotation:0,grilleVisible:true,grilleGlow:1,planar:false,dynamicShadows:false,materialOverrides:{},
  lights:{on:true,level:1,cct:4000,spacing:3,main:false}};

function v3Clone(o){return JSON.parse(JSON.stringify(o))}
function v3Merge(base,patch){
  const out=v3Clone(base);
  for(const [k,v] of Object.entries(patch||{})){
    if(v&&typeof v==="object"&&!Array.isArray(v)&&out[k]&&typeof out[k]==="object")out[k]={...out[k],...v};
    else out[k]=v;
  }
  return out;
}

// Grid of ceiling fixtures inside a polygon: spacing in metres, at least `inset` from every wall.
// Always returns at least one point for any room with an interior point.
function v3DownlightGrid(points,spacing=3,inset=.8){
  const inside=(x,z)=>{let yes=false;for(let i=0,j=points.length-1;i<points.length;j=i++){const a=points[i],b=points[j];
    if((a[1]>z)!==(b[1]>z)&&x<(b[0]-a[0])*(z-a[1])/(b[1]-a[1])+a[0])yes=!yes}return yes};
  const wallDist=(x,z)=>{let d=Infinity;for(let i=0;i<points.length;i++){const a=points[i],b=points[(i+1)%points.length];
    const dx=b[0]-a[0],dz=b[1]-a[1],L=dx*dx+dz*dz,t=L?Math.max(0,Math.min(1,((x-a[0])*dx+(z-a[1])*dz)/L)):0;
    d=Math.min(d,Math.hypot(x-a[0]-t*dx,z-a[1]-t*dz))}return d};
  const xs=points.map(p=>p[0]),zs=points.map(p=>p[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),z0=Math.min(...zs),z1=Math.max(...zs);
  const nx=Math.max(1,Math.round((x1-x0)/spacing)),nz=Math.max(1,Math.round((z1-z0)/spacing));
  const out=[];
  for(let i=0;i<nx;i++)for(let j=0;j<nz;j++){
    const x=x0+(i+.5)*(x1-x0)/nx,z=z0+(j+.5)*(z1-z0)/nz;
    if(inside(x,z)&&wallDist(x,z)>=inset)out.push([x,z]);
  }
  if(!out.length){ // Narrow or odd room: take the most interior sample.
    let best=null,bd=0;
    for(let i=0;i<=20;i++)for(let j=0;j<=20;j++){
      const x=x0+(x1-x0)*i/20,z=z0+(z1-z0)*j/20;
      if(!inside(x,z))continue;const d=wallDist(x,z);if(d>bd){bd=d;best=[x,z]}
    }
    if(best)out.push(best);
  }
  return out;
}

// Approximate black-body colour (Tanner Helland), returns linear-ish 0..1 RGB.
function v3Kelvin(k){
  const t=Math.max(1000,Math.min(40000,k))/100;
  const r=t<=66?255:329.698727446*Math.pow(t-60,-.1332047592);
  const g=t<=66?99.4708025861*Math.log(t)-161.1195681661:288.1221695283*Math.pow(t-60,-.0755148492);
  const b=t>=66?255:t<=19?0:138.5177312231*Math.log(t-10)-305.0447927307;
  return [r,g,b].map(v=>Math.max(0,Math.min(255,v))/255);
}

function v4ValidOverrides(o){
  return !!o&&typeof o==='object'&&!Array.isArray(o)&&Object.keys(o).length<=512&&Object.entries(o).every(([k,v])=>/^m[0-9a-f]{8}$/.test(k)&&['mirror','glass','steel','copper','aluminum','plastic','paint','matte'].includes(v));
}
function v4MeshKey(mesh){
  const parts=[];for(let o=mesh;o&&o.parent;o=o.parent){const siblings=o.parent.children;parts.push([o.name||'',o.type||'',siblings.indexOf(o),o.geometry?.attributes?.position?.count||0]);}
  let h=2166136261;for(const c of JSON.stringify(parts)){h=Math.imul(h^c.charCodeAt(0),16777619)}return 'm'+(h>>>0).toString(16).padStart(8,'0');
}
function v3Validate(c){
  const num=(v,lo,hi)=>typeof v==="number"&&Number.isFinite(v)&&v>=lo&&v<=hi;
  if(!c||typeof c!=="object"||Array.isArray(c))return false;
  if(c.quality!==undefined&&!["clean","real","auto"].includes(c.quality))return false;
  if(c.floor!==undefined&&!["keep","marble_white","marble_dark","terrazzo"].includes(c.floor))return false;
  if(c.reflect!==undefined&&!num(c.reflect,0,2))return false;
  if(c.gloss!==undefined&&!num(c.gloss,.02,1))return false;
  if(c.metal!==undefined&&!num(c.metal,0,2))return false;
  if(c.wallFade!==undefined&&typeof c.wallFade!=="boolean")return false;
  if(c.wallOpacity!==undefined&&!num(c.wallOpacity,.1,.8))return false;
  for(const k of ["tileU","tileV"])if(c[k]!==undefined&&!num(c[k],.1,10))return false;
  if(c.tileRotation!==undefined&&!num(c.tileRotation,-180,180))return false;
  if(c.grilleVisible!==undefined&&typeof c.grilleVisible!=="boolean")return false;
  if(c.grilleGlow!==undefined&&!num(c.grilleGlow,0,2))return false;
  for(const k of ["planar","dynamicShadows"])if(c[k]!==undefined&&typeof c[k]!=="boolean")return false;
  if(c.materialOverrides!==undefined&&!v4ValidOverrides(c.materialOverrides))return false;
  const l=c.lights;
  if(l!==undefined){
    if(!l||typeof l!=="object"||Array.isArray(l))return false;
    if(l.on!==undefined&&typeof l.on!=="boolean")return false;
    if(l.main!==undefined&&typeof l.main!=="boolean")return false;
    if(l.level!==undefined&&!num(l.level,0,2))return false;
    if(l.cct!==undefined&&!num(l.cct,2700,6500))return false;
    if(l.spacing!==undefined&&!num(l.spacing,2,6))return false;
  }
  return true;
}

if(typeof module!=="undefined"&&module.exports)module.exports={v3DownlightGrid,v3Kelvin,v3Validate,v3Merge,V3_DEFAULTS,v4GuideMerge,v4ValidOverrides,v4MeshKey};

/* ---------------- renderer-bound part ---------------- */
var v3State=v3Clone(V3_DEFAULTS),v3Saved,v3Rooms=null,v3LocalQuality=null;
const v3Tier=()=>{const coarse=matchMedia("(pointer:coarse)").matches;return coarse?(innerWidth<650?"mobile":"tablet"):"desktop"};
const v3LightCap={desktop:8,tablet:4,mobile:2};

// ---- ceiling lights for every added room (room 0 keeps the RC5 rig unless "main" is on) ----
var v3LightGroup=null,v3FixtureGroup=null,v3FixtureMat=null;
function v3RoomLights(outlines){
if(outlines)v3Rooms=outlines;
  if(typeof v3R!=="undefined"&&v3R.on)v3Refresh();
  if(typeof st==="undefined")return;
  if(!v3LightGroup){v3LightGroup=new Xe();v3LightGroup.name="v3_room_lights";st.add(v3LightGroup)}
  // Fixtures belong to the ceiling group so the orbit cut-away hides them with the ceiling.
  if(!v3FixtureGroup){v3FixtureGroup=new Xe();v3FixtureGroup.name="v3_room_fixtures";(typeof ts!=="undefined"?ts:st).add(v3FixtureGroup)}
  for(const o of [...v3LightGroup.children,...v3FixtureGroup.children]){o.removeFromParent();if(o.isLight)o.dispose?.()}
  const L=v3State.lights,rooms=v3Rooms||[[[-qe,-Ye],[qe,-Ye],[qe,Ye],[-qe,Ye]]];
  const [r,g,b]=v3Kelvin(L.cct);
  if(!v3FixtureMat)v3FixtureMat=Mt({name:"v3_downlight",color:16777215,emissive:16777215,emissiveIntensity:2.5});
  v3FixtureMat.emissive.setRGB(r,g,b);v3FixtureMat.emissiveIntensity=L.on?2.4*Math.max(.15,L.level):.08;
  v4ApplyGrilles();
  if(!L.on)return;
  let budget=v3LightCap[v3Tier()];
  rooms.forEach((pts,i)=>{
    if(i===0&&!L.main)return;
    const spots=v3DownlightGrid(pts,L.spacing);
    if(!spots.length)return;
    for(const [x,z] of spots){const d=new We(wM,v3FixtureMat);d.position.set(x,qn-.01,z);d.name="v3_downlight";v3FixtureGroup.add(d)}
    if(budget<=0)return;budget--;
    // One real light per room keeps the shader cost bounded; the fixtures above carry the look.
    let area=0;for(let k=0;k<pts.length;k++){const a=pts[k],c=pts[(k+1)%pts.length];area+=a[0]*c[1]-c[0]*a[1]}area=Math.abs(area)/2;
    const cx=spots.reduce((s,p)=>s+p[0],0)/spots.length,cz=spots.reduce((s,p)=>s+p[1],0)/spots.length;
    const c=spots.reduce((best,p)=>Math.hypot(p[0]-cx,p[1]-cz)<Math.hypot(best[0]-cx,best[1]-cz)?p:best,spots[0]);
    const span=Math.sqrt(area);
    const light=new pr(16777215,38*L.level*Math.min(3,Math.max(1,area/14)),span*1.6+2,2);
    light.color.setRGB(r,g,b);light.position.set(c[0],qn-.35,c[1]);light.name="v3_room_fill";
    v3LightGroup.add(light);
  });
}

// ---- realism: procedural stone, box-projected live reflections, metal/lacquer env ----
const v3R={on:false,rt:null,cam:null,floorMat:null,tex:{},mats:new Map(),floors:new Set(),
  boxMin:null,boxMax:null,probe:null,timer:0,fps:null};
// 地面材质预设：程序化生成贴图（不占下载体积）。tint 是默认颜色，m 是一块花纹的物理尺寸（米）。
const V3_FLOORS={
  keep:{n:"保留现场地面",pat:"none",tint:0,reflect:.8,gloss:.08,m:2.4},
  marble_white:{n:"白色大理石",pat:"vein",tint:0xe3e1dc,reflect:1.15,gloss:.06,m:2.4,slabs:2,vein:"rgba(110,112,122,"},
  marble_dark:{n:"深色大理石",pat:"vein",tint:0x26282c,reflect:1.15,gloss:.06,m:2.4,slabs:2,vein:"rgba(220,214,200,"},
  granite_dark:{n:"深色花岗岩",pat:"speckle",tint:0x2a2c30,reflect:1.2,gloss:.07,m:2.4,slabs:2,
    specks:["#4a4d52","#6b6f74","#8d9196","#3b3e43","#a4a8ad"]},
  terrazzo:{n:"水磨石",pat:"chips",tint:0xd3cfc6,reflect:.9,gloss:.12,m:2.4,slabs:2,
    chips:["#8f8a82","#b9b3a8","#f4f1ea","#6d7278","#c7a98a"]},
  microcement:{n:"微水泥 · 暖白",pat:"cloud",tint:0xded8d0,reflect:.75,gloss:.2,m:2.4},
  screed:{n:"水泥自流平",pat:"cloud",tint:0xb8b6b2,reflect:.7,gloss:.22,m:3.6},
  epoxy_gray:{n:"环氧地坪 · 浅灰",pat:"blob",tint:0xc9ccd0,reflect:1,gloss:.18,m:4.8},
  epoxy_blue:{n:"环氧地坪 · 深蓝",pat:"blob",tint:0x35526e,reflect:1,gloss:.18,m:4.8},
  epoxy_green:{n:"环氧地坪 · 草绿",pat:"blob",tint:0x4b6b52,reflect:1,gloss:.18,m:4.8},
  oak:{n:"浅橡木地板",pat:"plank",tint:0xcdae86,reflect:.6,gloss:.3,m:2.4,grain:"rgba(150,116,72,.5)"},
  walnut:{n:"胡桃木地板",pat:"plank",tint:0x6b4a34,reflect:.6,gloss:.28,m:2.4,grain:"rgba(48,30,18,.5)"},
  carpet_gray:{n:"展厅地毯 · 深灰",pat:"pile",tint:0x6f7377,reflect:.3,gloss:.72,m:2.4,pile:["#5d6165","#7c8085","#666a6e"]},
  carpet_blue:{n:"展厅地毯 · 蓝灰",pat:"pile",tint:0x5b6572,reflect:.3,gloss:.72,m:2.4,pile:["#4e5763","#68727f","#555f6b"]},
  polish_tile:{n:"镜面抛光砖",pat:"tile",tint:0xe6e8ea,reflect:1.6,gloss:.04,m:2.4,slabs:2,grout:"rgba(120,124,130,.5)"}
};
function v3Hex(n){return "#"+("000000"+n.toString(16)).slice(-6)}
function v3StoneTexture(kind,size){
  const key=kind+size;if(v3R.tex[key])return v3R.tex[key];
  const P=V3_FLOORS[kind]||V3_FLOORS.terrazzo;
  const rnd=ya(kind.length*37+size), base=v3Hex(P.tint);
  const tex=pi(size,size,(c,w,h)=>{
    const px=size/512, S=size;
    c.fillStyle=base;c.fillRect(0,0,w,h);
    if(P.pat==="vein"){
      c.filter="blur("+(size/700)+"px)";
      const dark=kind==="marble_dark";
      for(let k=0;k<Math.round(S/22);k++){
        let x=rnd()*w,y=rnd()*h,a=rnd()*Math.PI;
        c.strokeStyle=P.vein+(.05+rnd()*.2)+")";c.lineWidth=(.4+rnd()*2.2)*px;
        c.beginPath();c.moveTo(x,y);
        for(let j=0;j<50;j++){a+=(rnd()-.5)*.5;x+=Math.cos(a)*S/40;y+=Math.sin(a)*S/40;c.lineTo(x,y)}
        c.stroke()
      }
      c.filter="none";
    }else if(P.pat==="chips"){
      for(let k=0;k<S*1.6;k++){
        c.fillStyle=P.chips[k%P.chips.length];c.globalAlpha=.5+rnd()*.45;
        const r=px*(1+rnd()*4);
        c.beginPath();c.ellipse(rnd()*w,rnd()*h,r,r*(.5+rnd()*.5),rnd()*3,0,7);c.fill()
      }
      c.globalAlpha=1;
    }else if(P.pat==="speckle"){
      for(let k=0;k<S*3.2;k++){
        c.fillStyle=P.specks[k%P.specks.length];c.globalAlpha=.35+rnd()*.5;
        const r=px*(.6+rnd()*1.9);
        c.beginPath();c.arc(rnd()*w,rnd()*h,r,0,7);c.fill()
      }
      c.globalAlpha=1;
    }else if(P.pat==="blob"){
      for(let k=0;k<16;k++){
        const x=rnd()*w,y=rnd()*h,r=S*(.16+rnd()*.34);
        const g=c.createRadialGradient(x,y,0,x,y,r);
        const light=rnd()>.5;
        g.addColorStop(0,light?"rgba(255,255,255,.16)":"rgba(0,0,0,.13)");
        g.addColorStop(1,"rgba(0,0,0,0)");
        c.fillStyle=g;c.beginPath();c.arc(x,y,r,0,7);c.fill()
      }
      c.globalAlpha=.5;c.strokeStyle="rgba(255,255,255,.10)";c.lineWidth=px;
      for(let k=0;k<6;k++){c.beginPath();c.arc(rnd()*w,rnd()*h,S*(.2+rnd()*.5),rnd()*6,rnd()*6+1.4);c.stroke()}
      c.globalAlpha=1;
    }else if(P.pat==="cloud"){
      for(let k=0;k<26;k++){
        const x=rnd()*w,y=rnd()*h,r=S*(.1+rnd()*.26);
        const g=c.createRadialGradient(x,y,0,x,y,r);
        g.addColorStop(0,rnd()>.5?"rgba(255,255,255,.13)":"rgba(0,0,0,.1)");
        g.addColorStop(1,"rgba(0,0,0,0)");
        c.fillStyle=g;c.beginPath();c.arc(x,y,r,0,7);c.fill()
      }
      c.globalAlpha=.35;c.strokeStyle="rgba(255,255,255,.16)";c.lineWidth=px*1.6;
      for(let k=0;k<7;k++){c.beginPath();c.arc(rnd()*w,rnd()*h,S*(.25+rnd()*.5),rnd()*6,rnd()*6+.9);c.stroke()}
      c.globalAlpha=1;
      for(let k=0;k<S*.6;k++){c.fillStyle="rgba(0,0,0,.05)";c.beginPath();c.arc(rnd()*w,rnd()*h,px*(.5+rnd()),0,7);c.fill()}
    }else if(P.pat==="plank"){
      const rows=12, rh=h/rows;
      for(let r=0;r<rows;r++){
        const y=r*rh, off=(r%2?w/3:0);
        c.fillStyle="rgba(255,255,255,"+(rnd()*.05)+")";c.fillRect(0,y,w,rh);
        c.strokeStyle=P.grain;c.lineWidth=px*.8;
        for(let k=0;k<7;k++){
          const gy=y+rh*(.15+rnd()*.7);
          c.beginPath();c.moveTo(0,gy);
          for(let x=0;x<=w;x+=w/6){c.lineTo(x,gy+(rnd()-.5)*rh*.28)}
          c.stroke()
        }
        c.strokeStyle="rgba(0,0,0,.28)";c.lineWidth=px;
        c.beginPath();c.moveTo(0,y+.5);c.lineTo(w,y+.5);c.stroke();
        c.strokeStyle="rgba(0,0,0,.2)";
        c.beginPath();c.moveTo(off+.5,y);c.lineTo(off+.5,y+rh);c.stroke()
      }
    }else if(P.pat==="pile"){
      for(let k=0;k<S*5;k++){
        c.fillStyle=P.pile[k%P.pile.length];c.globalAlpha=.4+rnd()*.5;
        c.fillRect(rnd()*w,rnd()*h,px*(1+rnd()*1.6),px*(1+rnd()*1.6))
      }
      c.globalAlpha=.12;c.strokeStyle="#000";c.lineWidth=px*3;
      for(let k=0;k<14;k++){c.beginPath();c.moveTo(rnd()*w,0);c.lineTo(rnd()*w,h);c.stroke()}
      c.globalAlpha=1;
    }else if(P.pat==="tile"){
      c.globalAlpha=.35;c.filter="blur("+(S/300)+"px)";
      for(let k=0;k<5;k++){c.strokeStyle="rgba(150,156,164,.5)";c.lineWidth=px*2;c.beginPath();c.moveTo(rnd()*w,0);c.lineTo(rnd()*w,h);c.stroke()}
      c.filter="none";c.globalAlpha=1;
      const g=c.createLinearGradient(0,h,w,0);
      g.addColorStop(0,"rgba(255,255,255,.14)");g.addColorStop(.5,"rgba(255,255,255,0)");g.addColorStop(1,"rgba(255,255,255,.12)");
      c.fillStyle=g;c.fillRect(0,0,w,h);
    }
    if(P.slabs){
      c.strokeStyle=P.grout||(kind==="marble_dark"?"rgba(0,0,0,.55)":"rgba(90,90,95,.35)");
      c.lineWidth=Math.max(1,px);
      const n=P.slabs,step=w/n;
      for(let i=1;i<n;i++){c.beginPath();c.moveTo(i*step+.5,0);c.lineTo(i*step+.5,h);c.stroke();c.beginPath();c.moveTo(0,i*step+.5);c.lineTo(w,i*step+.5);c.stroke()}
    }
  },true);
  return v3R.tex[key]=tex;
}

// 墙面材质预设：同样程序化生成，rough/metal 是该材质的默认手感（可用「光泽」滑杆再调）。
const V3_WALLS={
  theme:{n:"跟随主题（默认）",pat:"none",tint:0,rough:.92,metal:0,m:2.4},
  paint_white:{n:"乳胶漆 · 珍珠白",pat:"paint",tint:0xf2f2f0,rough:.88,metal:0,m:2.4},
  paint_warm:{n:"乳胶漆 · 暖白",pat:"paint",tint:0xefe9df,rough:.88,metal:0,m:2.4},
  paint_gray:{n:"乳胶漆 · 浅灰",pat:"paint",tint:0xd6d7d9,rough:.88,metal:0,m:2.4},
  paint_deep:{n:"乳胶漆 · 深灰",pat:"paint",tint:0x63666b,rough:.86,metal:0,m:2.4},
  paint_black:{n:"乳胶漆 · 石墨黑",pat:"paint",tint:0x2f3236,rough:.84,metal:0,m:2.4},
  art_clay:{n:"艺术涂料 · 陶土",pat:"stucco",tint:0xc9a99a,rough:.9,metal:0,m:1.6},
  art_green:{n:"艺术涂料 · 雾霾绿",pat:"stucco",tint:0x8fa39b,rough:.9,metal:0,m:1.6},
  art_blue:{n:"艺术涂料 · 灰蓝",pat:"stucco",tint:0x8d9bb0,rough:.9,metal:0,m:1.6},
  microcement:{n:"微水泥 · 暖白",pat:"micro",tint:0xded8d0,rough:.82,metal:0,m:2.4},
  wood_oak:{n:"木饰面 · 浅橡木",pat:"wood",tint:0xc9a878,rough:.62,metal:0,m:1.8},
  wood_walnut:{n:"木饰面 · 胡桃木",pat:"wood",tint:0x6a472f,rough:.6,metal:0,m:1.8},
  wood_gray:{n:"木饰面 · 灰橡",pat:"wood",tint:0x8f8779,rough:.62,metal:0,m:1.8},
  stone_white:{n:"岩板 · 雪白",pat:"stone",tint:0xececeb,rough:.5,metal:0,m:2.4},
  stone_gray:{n:"岩板 · 灰",pat:"stone",tint:0x9ea2a6,rough:.5,metal:0,m:2.4},
  terrazzo_wall:{n:"水磨石墙板",pat:"chips",tint:0xd3cfc6,rough:.66,metal:0,m:2.4},
  metal_brush:{n:"拉丝不锈钢",pat:"metal",tint:0xb9bdc2,rough:.34,metal:.85,m:1.6},
  metal_black:{n:"烤漆黑（亮）",pat:"gloss",tint:0x212327,rough:.2,metal:.25,m:2.4},
  fabric_gray:{n:"布艺软包 · 深灰",pat:"fabric",tint:0x6d7075,rough:.95,metal:0,m:1.2},
  fabric_blue:{n:"布艺软包 · 蓝灰",pat:"fabric",tint:0x5d6673,rough:.95,metal:0,m:1.2},
  brick_white:{n:"文化砖 · 白",pat:"brick",tint:0xe8e5df,rough:.9,metal:0,m:2.4},
  gloss_panel:{n:"亮面饰面板",pat:"gloss",tint:0xe4e7ea,rough:.12,metal:.05,m:2.4}
};
function v3WallTexture(kind,size){
  const key="w"+kind+size;if(v3R.tex[key])return v3R.tex[key];
  const P=V3_WALLS[kind]||V3_WALLS.paint_white,rnd=ya(kind.length*53+size),base=v3Hex(P.tint);
  const tex=pi(size,size,(c,w,h)=>{
    const px=size/512,S=size;
    c.fillStyle=base;c.fillRect(0,0,w,h);
    if(P.pat==="paint"){
      for(let k=0;k<S*.5;k++){c.fillStyle="rgba(255,255,255,.05)";c.fillRect(rnd()*w,rnd()*h,px*(2+rnd()*3),px*(2+rnd()*3))}
      for(let k=0;k<S*.35;k++){c.fillStyle="rgba(0,0,0,.045)";c.fillRect(rnd()*w,rnd()*h,px*(2+rnd()*4),px*(1+rnd()*2))}
    }else if(P.pat==="stucco"){
      for(let k=0;k<34;k++){const x=rnd()*w,y=rnd()*h,r=S*(.08+rnd()*.22),g=c.createRadialGradient(x,y,0,x,y,r);
        g.addColorStop(0,rnd()>.5?"rgba(255,255,255,.18)":"rgba(0,0,0,.16)");g.addColorStop(1,"rgba(0,0,0,0)");
        c.fillStyle=g;c.beginPath();c.arc(x,y,r,0,7);c.fill()}
      for(let k=0;k<S*2.2;k++){c.fillStyle="rgba(0,0,0,.07)";c.beginPath();c.arc(rnd()*w,rnd()*h,px*(.5+rnd()*1.2),0,7);c.fill()}
    }else if(P.pat==="micro"){
      for(let k=0;k<30;k++){const x=rnd()*w,y=rnd()*h,r=S*(.1+rnd()*.24),g=c.createRadialGradient(x,y,0,x,y,r);
        g.addColorStop(0,rnd()>.5?"rgba(255,255,255,.13)":"rgba(0,0,0,.1)");g.addColorStop(1,"rgba(0,0,0,0)");
        c.fillStyle=g;c.beginPath();c.arc(x,y,r,0,7);c.fill()}
      for(let k=0;k<S*.7;k++){c.fillStyle="rgba(0,0,0,.06)";c.beginPath();c.arc(rnd()*w,rnd()*h,px*(.6+rnd()*1.4),0,7);c.fill()}
    }else if(P.pat==="wood"){
      const cols=7,cw=w/cols;
      for(let i=0;i<cols;i++){
        c.fillStyle="rgba(255,255,255,"+(rnd()*.05)+")";c.fillRect(i*cw,0,cw,h);
        c.strokeStyle="rgba(0,0,0,.14)";c.lineWidth=px;c.beginPath();c.moveTo(i*cw+.5,0);c.lineTo(i*cw+.5,h);c.stroke();
        c.strokeStyle="rgba(0,0,0,.09)";c.lineWidth=px*.8;
        for(let k=0;k<6;k++){const gx=i*cw+cw*(.12+rnd()*.76);c.beginPath();c.moveTo(gx,0);
          for(let y=0;y<=h;y+=h/6)c.lineTo(gx+(rnd()-.5)*cw*.22,y);c.stroke()}
        c.strokeStyle="rgba(255,255,255,.06)";
        for(let k=0;k<3;k++){const gx=i*cw+cw*rnd();c.beginPath();c.moveTo(gx,0);c.lineTo(gx+(rnd()-.5)*cw*.2,h);c.stroke()}
      }
    }else if(P.pat==="stone"){
      c.filter="blur("+(size/900)+"px)";
      for(let k=0;k<Math.round(S/30);k++){
        let x=rnd()*w,y=rnd()*h,a=rnd()*Math.PI;
        c.strokeStyle="rgba(120,124,132,"+(.05+rnd()*.16)+")";c.lineWidth=(.4+rnd()*1.8)*px;
        c.beginPath();c.moveTo(x,y);
        for(let j=0;j<40;j++){a+=(rnd()-.5)*.5;x+=Math.cos(a)*S/44;y+=Math.sin(a)*S/44;c.lineTo(x,y)}
        c.stroke()}
      c.filter="none";
    }else if(P.pat==="chips"){
      const chips=["#8f8a82","#b9b3a8","#f4f1ea","#6d7278","#c7a98a"];
      for(let k=0;k<S*1.5;k++){c.fillStyle=chips[k%chips.length];c.globalAlpha=.5+rnd()*.4;
        const r=px*(1+rnd()*3.6);c.beginPath();c.ellipse(rnd()*w,rnd()*h,r,r*(.5+rnd()*.5),rnd()*3,0,7);c.fill()}
      c.globalAlpha=1;
    }else if(P.pat==="metal"){
      for(let k=0;k<S*3.4;k++){const y=rnd()*h;c.strokeStyle=rnd()>.5?"rgba(255,255,255,.1)":"rgba(0,0,0,.07)";
        c.lineWidth=px*(.4+rnd());c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke()}
    }else if(P.pat==="fabric"){
      for(let x=0;x<w;x+=px*3){c.strokeStyle="rgba(0,0,0,.08)";c.lineWidth=px;c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke()}
      for(let y=0;y<h;y+=px*3){c.strokeStyle="rgba(255,255,255,.06)";c.lineWidth=px;c.beginPath();c.moveTo(0,y);c.lineTo(w,y);c.stroke()}
      for(let k=0;k<S*2.4;k++){c.fillStyle=rnd()>.5?"rgba(0,0,0,.06)":"rgba(255,255,255,.05)";c.fillRect(rnd()*w,rnd()*h,px*2,px*2)}
    }else if(P.pat==="brick"){
      const rows=10,rh=h/rows;
      for(let r=0;r<rows;r++){
        const y=r*rh,off=(r%2?w/4:0);
        for(let x=-w/4;x<w;x+=w/2){
          c.fillStyle="rgba("+(rnd()>.5?"255,255,255,":"0,0,0,")+(rnd()*.05)+")";
          c.fillRect(x+off+px,y+px,w/2-px*2,rh-px*2);
          c.strokeStyle="rgba(255,255,255,.22)";c.lineWidth=px;c.strokeRect(x+off+px,y+px,w/2-px*2,rh-px*2)
        }
      }
      c.strokeStyle="rgba(0,0,0,.07)";c.lineWidth=px*2;
      for(let r=0;r<=rows;r++){c.beginPath();c.moveTo(0,r*rh);c.lineTo(w,r*rh);c.stroke()}
    }else if(P.pat==="gloss"){
      const g=c.createLinearGradient(0,0,0,h);
      g.addColorStop(0,"rgba(255,255,255,.16)");g.addColorStop(.45,"rgba(255,255,255,0)");g.addColorStop(1,"rgba(0,0,0,.1)");
      c.fillStyle=g;c.fillRect(0,0,w,h);
      c.globalAlpha=.25;c.strokeStyle="rgba(255,255,255,.5)";c.lineWidth=px;
      for(let k=0;k<4;k++){const y=rnd()*h;c.beginPath();c.moveTo(0,y);c.lineTo(w,y+rnd()*8);c.stroke()}
      c.globalAlpha=1;
    }
    // 轻微上下渐变，替代原有的 AO 贴图，保留一点环境遮蔽感
    const ao=c.createLinearGradient(0,0,0,h);
    ao.addColorStop(0,"rgba(255,255,255,.05)");ao.addColorStop(.6,"rgba(0,0,0,0)");ao.addColorStop(1,"rgba(0,0,0,.07)");
    c.fillStyle=ao;c.fillRect(0,0,w,h);
  },true);
  return v3R.tex[key]=tex;
}
// 墙面材质作用于三块共用墙材质：V.matte / V.matte2（墙板、弧墙）与 xm（大厅外墙）。
const v3WallOrig=new Map();
function v3ApplyWall(){
  try{
    if(typeof V==="undefined"||typeof Vc==="undefined")return;
    const s=v3State,P=V3_WALLS[s.wall]||V3_WALLS.theme;
    const theme=(Vc[Q.theme]||{}).matte||15461352;
    const size={desktop:1024,tablet:512,mobile:256}[v3Tier()]||512;
    const b=v3Bounds(),ceil=typeof qn==="number"?qn:4.2,tile=Math.max(.1,Math.min(10,s.wallTile||1));
    const rx=Math.max(.4,(b.x1-b.x0)/2.4*tile),ry=Math.max(.4,ceil/2.4*tile);
    const gloss=Math.max(0,Math.min(1,s.wallGloss||0));
    for(const m of [V.matte,V.matte2,(typeof xm!=="undefined"?xm:null)]){
      if(!m)continue;
      if(!v3WallOrig.has(m))v3WallOrig.set(m,{map:m.map,rough:m.roughness,metal:m.metalness});
      const o=v3WallOrig.get(m);
      if(P.pat==="none"){
        m.map=o.map;m.roughness=o.rough*(1-gloss*.5);m.metalness=o.metal;m.color.setHex(s.wallTint||theme)
      }else{
        m.map=v3WallTexture(s.wall,size);m.roughness=Math.max(.04,P.rough*(1-gloss*.9));m.metalness=P.metal;
        if(!s.wallTint)m.color.setHex(P.tint)
      }
      if(m.map){m.map.wrapS=m.map.wrapT=Zn;m.map.repeat.set(rx,ry);m.map.needsUpdate=true}
      m.needsUpdate=true;
    }
  }catch(e){}
}

// 玻璃展柜（C3）用的玻璃预设：透明/超白/磨砂/灰玻/茶玻/蓝玻/长虹/镜面。
const V3_GLASS={
  "default":{n:"原样（默认）",tint:0,opacity:0,rough:0,metal:0,pat:"none"},
  clear:{n:"透明玻璃",tint:0xeaf5ff,opacity:.18,rough:.04,metal:0,pat:"none"},
  ultra:{n:"超白玻璃",tint:0xf4fbff,opacity:.1,rough:.02,metal:0,pat:"none"},
  frosted:{n:"磨砂玻璃",tint:0xe6edf1,opacity:.46,rough:.6,metal:0,pat:"frost"},
  gray:{n:"灰玻",tint:0x8a939b,opacity:.42,rough:.05,metal:0,pat:"none"},
  bronze:{n:"茶玻",tint:0x8a6a4a,opacity:.42,rough:.05,metal:0,pat:"none"},
  blue:{n:"蓝玻",tint:0x5c86b0,opacity:.38,rough:.05,metal:0,pat:"none"},
  reeded:{n:"长虹玻璃",tint:0xdce6ea,opacity:.5,rough:.32,metal:0,pat:"reeded"},
  mirror:{n:"镜面玻璃",tint:0xe6ecef,opacity:.92,rough:.03,metal:.85,pat:"none"}
};
function v3GlassTexture(kind,size){
  const key="g"+kind+size;if(v3R.tex[key])return v3R.tex[key];
  const P=V3_GLASS[kind]||V3_GLASS.frosted,rnd=ya(kind.length*61+size);
  const tex=pi(size,size,(c,w,h)=>{
    const px=size/512,S=size;
    c.fillStyle="#ffffff";c.fillRect(0,0,w,h);
    if(P.pat==="frost"){
      for(let k=0;k<S*6;k++){c.fillStyle=rnd()>.5?"rgba(200,208,214,.5)":"rgba(255,255,255,.5)";
        c.fillRect(rnd()*w,rnd()*h,px*(1+rnd()*3),px*(1+rnd()*3))}
      c.globalAlpha=.2;c.filter="blur("+(size/90)+"px)";
      for(let k=0;k<24;k++){const x=rnd()*w,y=rnd()*h,r=S*(.06+rnd()*.16);
        c.fillStyle="rgba(180,190,198,.6)";c.beginPath();c.arc(x,y,r,0,7);c.fill()}
      c.filter="none";c.globalAlpha=1;
    }else if(P.pat==="reeded"){
      c.strokeStyle="rgba(176,186,194,.55)";c.lineWidth=px*3;
      for(let x=0;x<w;x+=px*14){c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke()}
      c.strokeStyle="rgba(255,255,255,.5)";c.lineWidth=px*5;
      for(let x=px*7;x<w;x+=px*14){c.beginPath();c.moveTo(x,0);c.lineTo(x,h);c.stroke()}
    }
  },true);
  return v3R.tex[key]=tex;
}
const v3GlassOrig={done:false};
function v3ApplyGlass(){
  try{
    if(typeof V==="undefined"||!V.glass)return;
    const g=V.glass,s=v3State,P=V3_GLASS[s.glass]||V3_GLASS["default"];
    if(!v3GlassOrig.done){v3GlassOrig.done=true;
      v3GlassOrig.color=g.color.getHex();v3GlassOrig.opacity=g.opacity;
      v3GlassOrig.rough=g.roughness;v3GlassOrig.metal=g.metalness;v3GlassOrig.map=g.map||null}
    const size={desktop:512,tablet:256,mobile:128}[v3Tier()]||256;
    if(P.pat==="none"||s.glass==="default"||!s.glass){g.map=null}
    else g.map=v3GlassTexture(s.glass,size);
    if(g.map){g.map.wrapS=g.map.wrapT=Zn;g.map.repeat.set(1,1);g.map.needsUpdate=true}
    const op=s.glassOpacity>0?s.glassOpacity:(P.opacity||v3GlassOrig.opacity);
    g.color.setHex(s.glassTint||P.tint||v3GlassOrig.color);
    g.opacity=Math.max(.03,Math.min(.98,op));
    g.roughness=(s.glass==="default"||!s.glass)?v3GlassOrig.rough:(P.rough||.04);
    g.metalness=(s.glass==="default"||!s.glass)?v3GlassOrig.metal:(P.metal||0);
    g.needsUpdate=true;
  }catch(e){}
}
function v3Bounds(){
  const b=typeof v2Plan!=="undefined"&&v2Plan?v2Plan.bounds:{x0:-qe,x1:qe,z0:-Ye,z1:Ye};
  return b;
}
function v3FloorMaterial(){
  if(!v3R.floorMat){
    const m=new Gn({name:"v3_floor_stone",color:16777215,roughness:.08,metalness:0,clearcoat:.55,clearcoatRoughness:.03});
    m.onBeforeCompile=sh=>{
      if(!v4Planar.matrix)v4Planar.matrix=At.projectionMatrix.clone();sh.uniforms.v4Mirror={value:null};sh.uniforms.v4MirrorWeight={value:0};sh.uniforms.v4MirrorMatrix={value:v4Planar.matrix};v4Planar.uniforms=sh.uniforms;
      sh.uniforms.v3BoxMin={value:v3R.boxMin};sh.uniforms.v3BoxMax={value:v3R.boxMax};sh.uniforms.v3Probe={value:v3R.probe};
      sh.vertexShader=sh.vertexShader.replace("#include <common>","#include <common>\nvarying vec3 v3World;")
        .replace("#include <project_vertex>","#include <project_vertex>\nv3World=(modelMatrix*vec4(transformed,1.0)).xyz;");
      // Parallax-corrected (box-projected) lookup: reflections line up with the real walls and exhibits.
      sh.fragmentShader=sh.fragmentShader.replace("#include <common>",`#include <common>
varying vec3 v3World;uniform sampler2D v4Mirror;uniform float v4MirrorWeight;uniform mat4 v4MirrorMatrix;uniform vec3 v3BoxMin;uniform vec3 v3BoxMax;uniform vec3 v3Probe;
vec3 v3Parallax(vec3 v){vec3 a=(v3BoxMax-v3World)/v,b=(v3BoxMin-v3World)/v,f=max(a,b);
  float d=min(min(f.x,f.y),f.z);return normalize(v3World+v*d-v3Probe);}`)
        .replace("#include <envmap_physical_pars_fragment>",Cb.replace(
          "reflectVec = inverseTransformDirection( reflectVec, viewMatrix );",
          "reflectVec = inverseTransformDirection( reflectVec, viewMatrix );\n\t\t\treflectVec = v3Parallax( reflectVec );"))
        .replace("#include <opaque_fragment>",`if(v4MirrorWeight>0.0){vec4 mirrorP=v4MirrorMatrix*vec4(v3World,1.0);vec2 mirrorUV=mirrorP.xy/mirrorP.w*0.5+0.5;if(mirrorP.w>0.0&&all(greaterThanEqual(mirrorUV,vec2(0.0)))&&all(lessThanEqual(mirrorUV,vec2(1.0)))){outgoingLight=mix(outgoingLight,texture2D(v4Mirror,mirrorUV).rgb,v4MirrorWeight);}}
#include <opaque_fragment>`);
    };
    m.customProgramCacheKey=()=>"v3-box-projected";
    v3R.floorMat=m;
  }
  const m=v3R.floorMat,s=v3State,tier=v3Tier(),P=V3_FLOORS[s.floor]||V3_FLOORS.terrazzo,tint=s.floorTint||0;
  m.map=s.floor==="keep"?(xa.map&&!xa.map.isCanvasTexture?xa.map:null):v3StoneTexture(s.floor,tier==="desktop"?1024:tier==="tablet"?512:256);
  if(s.floor==="keep"&&!tint)m.color.copy(xa.color).multiplyScalar(.92);
  else m.color.setHex(tint||P.tint||0xd9dcd5);
  const b=v3Bounds();
  if(m.map){m.map.wrapS=m.map.wrapT=Zn;m.map.repeat.set((b.x1-b.x0)/2.4*(s.tileU??1),(b.z1-b.z0)/2.4*(s.tileV??1));m.map.center.set(.5,.5);m.map.rotation=(s.tileRotation??0)*Math.PI/180;m.map.needsUpdate=true}
  m.roughness=Math.max(.04,s.gloss*1.6);m.clearcoatRoughness=Math.min(.4,s.gloss*.4);m.envMap=v3R.rt?.texture||null;m.envMapIntensity=s.reflect*.6;
  m.needsUpdate=true;
  return m;
}
function v3FloorMeshes(){
  const out=[];const root=Yn.A1?.[0];
  root?.traverse(o=>{if(o.isMesh&&(o.material===xa||o.material===v3R.floorMat))out.push(o)});
  if(Em?.parent&&!out.includes(Em))out.push(Em);
  return out;
}
function v3EnsureProbe(){
  if(!v3R.probe){v3R.boxMin=new T();v3R.boxMax=new T();v3R.probe=new T()}
  const size={desktop:256,tablet:128,mobile:64}[v3Tier()];
  if(v3R.rt&&v3R.rt.width===size)return;
  v3R.rt?.dispose();
  v3R.rt=new $l(size,{generateMipmaps:false});
  v3R.cam=new Kl(.05,80,v3R.rt);v3R.cam.name="v3_probe";
}
function v3Capture(){
  if(!v3R.on||!v3R.rt)return;
  const b=v3Bounds();
  v3R.boxMin.set(b.x0,-.01,b.z0);v3R.boxMax.set(b.x1,qn+.01,b.z1);
  const cx=(b.x0+b.x1)/2,cz=(b.z0+b.z1)/2;
  const probe=v2Plan?.clear?.(cx,cz,.1)!==false?[cx,cz]:(v2Plan?.spawn||[cx,cz]);
  v3R.probe.set(probe[0],1.3,probe[1]);v3R.cam.position.copy(v3R.probe);
  const hidden=[];
  for(const o of [As].filter(Boolean))if(o.visible){o.visible=false;hidden.push(o)}
  const fog=st.fog;st.fog=null;
  const fade=v3FadeEntry;if(fade&&fade.mesh.material===fade.clone)fade.mesh.material=fade.base;
  try{v3R.cam.update(Ve,st)}finally{if(fade&&fade.mesh.material===fade.base)fade.mesh.material=fade.clone;}v3R.rt.texture.needsPMREMUpdate=true;
  st.fog=fog;hidden.forEach(o=>o.visible=true);
}
// Optional material presets for display meshes. Applied only on explicit request;
// existing GLB materials remain untouched by default.
const V3_MATERIAL_PRESETS=Object.freeze({
  mirror:{metalness:1,roughness:.04,transparent:false,opacity:1,depthWrite:true},
  glass:{metalness:0,roughness:.08,transparent:true,opacity:.3,depthWrite:false,side:2},
  steel:{metalness:1,roughness:.22,transparent:false,opacity:1,depthWrite:true},
  copper:{metalness:1,roughness:.28,transparent:false,opacity:1,depthWrite:true},
  aluminum:{metalness:.85,roughness:.3,transparent:false,opacity:1,depthWrite:true},
  plastic:{metalness:0,roughness:.42,transparent:false,opacity:1,depthWrite:true},
  paint:{metalness:.15,roughness:.2,transparent:false,opacity:1,depthWrite:true},
  matte:{metalness:0,roughness:.85,transparent:false,opacity:1,depthWrite:true}
});
function v3SetMaterialPreset(mesh,preset){
  if(!mesh||!mesh.isMesh||!Object.hasOwn(V3_MATERIAL_PRESETS,preset))return false;
  const base=mesh.material;if(!base||Array.isArray(base)||!base.isMeshStandardMaterial)return false;
  // Clone per mesh to avoid changing unrelated exhibits sharing the material.
  if(!mesh.userData.v3OriginalMaterial)mesh.userData.v3OriginalMaterial=base;
  else if(mesh.material!==mesh.userData.v3OriginalMaterial)mesh.material.dispose();
  const mat=mesh.userData.v3OriginalMaterial.clone();
  Object.assign(mat,V3_MATERIAL_PRESETS[preset]);mat.name='v3_preset_'+preset;
  mat.needsUpdate=true;mesh.material=mat;
  if(v3R.on)v3Refresh();
  return true;
}
function v3RestoreMaterial(mesh){
  if(!mesh?.userData?.v3OriginalMaterial)return false;
  if(mesh.material!==mesh.userData.v3OriginalMaterial)mesh.material.dispose();
  mesh.material=mesh.userData.v3OriginalMaterial;delete mesh.userData.v3OriginalMaterial;
  if(v3R.on)v3Refresh();return true;
}
function v3Reflective(m){
  return m&&m.isMeshStandardMaterial&&!m.transparent&&m!==v3R.floorMat&&(!/^v3_/.test(m.name)||/^v3_preset_/.test(m.name))&&
    (m.metalness>=.5||m===V.gloss||m===V.gloss2||m===V.bezel||m===V.glass||/^mat_(white_gloss|graphite|black|marble)$/.test(m.name));
}
function v3ApplyMaterials(on){
  if(on){
    hn.traverse(o=>{for(const m of [].concat(o.material||[])){
      if(!v3Reflective(m)||v3R.mats.has(m))continue;
      v3R.mats.set(m,{envMap:m.envMap,envMapIntensity:m.envMapIntensity});
    }});
    const metal=v3State.metal;
    for(const [m] of v3R.mats){if(m.envMap!==v3R.rt.texture){m.envMap=v3R.rt.texture;m.needsUpdate=true}m.envMapIntensity=m.metalness>=.5?metal:Math.min(1,.55*metal)}
  }else{
    for(const [m,o] of v3R.mats){m.envMap=o.envMap;m.envMapIntensity=o.envMapIntensity;m.needsUpdate=true}
    v3R.mats.clear();
  }
}
function v3Effective(){
  const q=v3LocalQuality||v3State.quality;
  return q==="auto"?(v3Tier()==="mobile"?"clean":"real"):q;
}
function v3ApplyRealism(capture=true){
  v3ApplyWall();
  v3ApplyGlass();
  const real=v3Effective()==="real";
  v4Shadows(real&&v3State.dynamicShadows);
  if(real){
    const wasOn=v3R.on;
    v3EnsureProbe();v3R.on=true;
    const mat=v3FloorMaterial();
    for(const f of v3FloorMeshes()){if(f.material!==mat){v3R.floors.add(f);f.material=mat}}
    v3ApplyMaterials(true);
    if(capture||!wasOn)v3Capture();
  }else if(v3R.on){
    v3R.on=false;
    for(const f of v3R.floors)if(f.material===v3R.floorMat)f.material=xa;
    v3R.floors.clear();v3ApplyMaterials(false);
  }
  document.querySelectorAll("[data-v3q]").forEach(b=>b.textContent="画质："+(real?"真实":"清爽"));
  return real;
}
// Debounced re-capture after edits; never runs while the probe is off.
function v3Refresh(){
  clearTimeout(v3R.timer);
  v3R.timer=setTimeout(()=>{if(v3R.on){v3ApplyRealism()}},600);
}
// Auto mode only: fall back to clean if the device cannot hold ~24 fps.
function v3WatchFps(){
  if((v3LocalQuality||v3State.quality)!=="auto"||!v3R.on)return;
  let frames=0;const t0=performance.now();
  const tick=()=>{frames++;const dt=performance.now()-t0;
    if(dt<3000)return requestAnimationFrame(tick);
    v3R.fps=frames*1000/dt;
    if(v3R.fps<24){v3LocalQuality="clean";v3ApplyRealism();
      const s=document.getElementById("saveStatus");if(s)s.textContent="此设备帧率偏低，已自动切换为清爽画质";}
  };requestAnimationFrame(tick);
}

// Fade only the nearest architectural wall, never its exhibits or collision geometry.
let v3FadeEntry=null,v3FadeLoop=false;
function v3ClearWallFade(){
  if(!v3FadeEntry)return;
  const {mesh,base,clone}=v3FadeEntry;
  if(mesh.material===clone)mesh.material=base;
  clone.dispose();v3FadeEntry=null;
}
function v3WallFadeTick(){
  const group=Yn.A2?.[0],cam=At;
  const target=cam?.observationTarget;
  const targeted=target&&[target.x,target.y,target.z].every(Number.isFinite);
  const enter=targeted?Infinity:1.5,exit=targeted?Infinity:2.0,switchMargin=.15;
  let best=null,dist=enter,activeDistance=Infinity;
  if(v3State.wallFade&&group&&cam){
    for(const m of group.children){
      if(!m.isMesh||m.name!=="wall"||!m.visible||Array.isArray(m.material))continue;
      const g=m.geometry;if(!g.boundingBox)g.computeBoundingBox();
      // Transform the finite center-view ray into mesh local space. The
      // parameter remains a world-space distance even for scaled meshes.
      const origin=cam.position.clone();
      if(cam.getWorldPosition)cam.getWorldPosition(origin);
      if(!cam.getWorldDirection)continue;
      const forward=cam.getWorldDirection(origin.clone());
      let limit=exit;
      if(targeted){
        const tx=target.x-origin.x,ty=target.y-origin.y,tz=target.z-origin.z;
        const length=Math.hypot(tx,ty,tz);
        if(length<.001)continue;
        const x=tx/length,y=ty/length,z=tz/length;
        if(x*forward.x+y*forward.y+z*forward.z<=0)continue;
        // If a projection is available, reject targets outside the actual frustum.
        if(typeof origin.clone().project==='function'){
          const projected=origin.clone();projected.set(target.x,target.y,target.z).project(cam);
          if(Math.abs(projected.x)>1||Math.abs(projected.y)>1||projected.z< -1||projected.z>1)continue;
        }
        forward.x=x;forward.y=y;forward.z=z;limit=length-.01;
      }
      const end=origin.clone();end.x+=forward.x;end.y+=forward.y;end.z+=forward.z;
      const p=m.worldToLocal(origin),q=m.worldToLocal(end);
      const dx=q.x-p.x,dy=q.y-p.y,dz=q.z-p.z;
      const a=g.attributes.position,idx=g.index;
      let d=Infinity;
      // Double-sided Moller-Trumbore intersection; actual triangles preserve
      // door openings and curved wall shapes without bounding-box false hits.
      for(let i=0;i<(idx?idx.count:a.count);i+=3){
        const u=idx?idx.getX(i):i,v=idx?idx.getX(i+1):i+1,w=idx?idx.getX(i+2):i+2;
        const x=a.getX(u),y=a.getY(u),z=a.getZ(u);
        const ex=a.getX(v)-x,ey=a.getY(v)-y,ez=a.getZ(v)-z;
        const fx=a.getX(w)-x,fy=a.getY(w)-y,fz=a.getZ(w)-z;
        const hx=dy*fz-dz*fy,hy=dz*fx-dx*fz,hz=dx*fy-dy*fx;
        const det=ex*hx+ey*hy+ez*hz;if(Math.abs(det)<1e-9)continue;
        const tx=p.x-x,ty=p.y-y,tz=p.z-z;
        const U=(tx*hx+ty*hy+tz*hz)/det;if(U< -1e-8||U>1+1e-8)continue;
        const kx=ty*ez-tz*ey,ky=tz*ex-tx*ez,kz=tx*ey-ty*ex;
        const V=(dx*kx+dy*ky+dz*kz)/det;if(V< -1e-8||U+V>1+1e-8)continue;
        const t=(fx*kx+fy*ky+fz*kz)/det;
        if(t>=0&&t<=limit)d=Math.min(d,t);
      }
      if(m===v3FadeEntry?.mesh&&m.material===v3FadeEntry.clone)activeDistance=d;
      if(Number.isFinite(d)&&d<=enter&&(!best||d<dist)){best=m;dist=d}
    }
  }
  // Keep the active wall within the exit radius unless another eligible wall
  // is materially closer. This prevents both threshold and corner chatter.
  if(Number.isFinite(activeDistance)&&activeDistance<=exit&&(!best||best===v3FadeEntry.mesh||dist+switchMargin>=activeDistance))best=v3FadeEntry.mesh;
  if(v3FadeEntry&&(v3FadeEntry.mesh!==best||v3FadeEntry.mesh.material!==v3FadeEntry.clone)){
    const e=v3FadeEntry;
    if(e.mesh.parent&&e.mesh.material===e.clone){e.clone.opacity+=(e.base.opacity-e.clone.opacity)*.4;if(e.clone.opacity<e.base.opacity-.02)return}
    v3ClearWallFade();
  }
  if(best&&!v3FadeEntry){const base=best.material,clone=base.clone();clone.transparent=true;clone.depthWrite=false;clone.needsUpdate=true;best.material=clone;v3FadeEntry={mesh:best,base,clone}}
  if(v3FadeEntry){const e=v3FadeEntry;e.clone.opacity+=(Math.min(e.base.opacity,v3State.wallOpacity)-e.clone.opacity)*.4}
}
function v3StartWallFade(){if(v3FadeLoop)return;v3FadeLoop=true;let last=0;function tick(t){if(t-last>80){last=t;v3WallFadeTick()}requestAnimationFrame(tick)}requestAnimationFrame(tick)}
function v3Panel(){
  if(document.getElementById("v3panel"))return;
  const bar=document.getElementById("v2bar");if(!bar)return;
  const open=document.createElement("button");open.type="button";open.id="v3open";open.textContent="光影画质";bar.insertBefore(open,document.getElementById("saveStatus"));
  const p=document.createElement("section");p.id="v3panel";p.hidden=true;p.setAttribute("aria-label","光影与画质");
  p.innerHTML=`<style>#v3panel{position:fixed;z-index:3100;right:12px;top:64px;width:min(330px,94vw);max-height:calc(100vh - 90px);overflow:auto;
    background:#fff;color:#16324a;border:1px solid #c5d4de;border-radius:12px;padding:12px 14px;font:13px/1.5 system-ui;box-shadow:0 6px 24px #0003}
    #v3panel h3{margin:.4em 0 .2em;font-size:14px}#v3panel label{display:flex;justify-content:space-between;gap:8px;align-items:center;margin:4px 0}
    #v3panel input[type=range]{flex:1}#v3panel output{min-width:3.2em;text-align:right}#v3panel .seg{display:flex;gap:4px}
    #v3panel .seg button{flex:1;padding:4px;border:1px solid #9fb6c6;border-radius:6px;background:#f3f8fb;color:#16324a}
    #v3panel .seg button.on{background:#155679;color:#fff}@media(max-width:700px){#v3panel{top:auto;bottom:calc(150px + env(safe-area-inset-bottom,0px));max-height:55vh}}#v3panel small{color:#5a6d7b}@media(prefers-color-scheme:dark){#v3panel{background:#18232c;color:#e4eef5;border-color:#33485a}#v3panel .seg button{background:#22313d;color:#e4eef5}}</style>
    <header style="display:flex;justify-content:space-between;align-items:center"><strong>光影与画质</strong><button type="button" data-x>关闭</button></header>
    <h3>画质（访客默认）</h3><div class="seg" data-q><button type="button" data-v="clean">清爽</button><button type="button" data-v="real">真实</button><button type="button" data-v="auto">自动</button></div><div class="seg" data-live><button type="button" data-live>实景</button></div><small>实景 = 真实画质 + 实时地面倒影：地面会映出展具与画面（更吃性能，手机也能用）。</small>
    <small>自动：电脑与平板用真实画质，手机用清爽；帧率低于 24 时自动降级。</small>
    <h3>墙体显示</h3><label>最近墙体自动透明<input type="checkbox" data-wallfade></label><label>墙体不透明度<input type="range" data-k="wallOpacity" min=".1" max=".8" step=".05"><output></output></label>
    <h3>真实画质</h3><small data-note hidden>编辑时已切到真实画质预览；访客默认仍按上方设置。</small>
    <label>地面反射<input type="range" data-k="reflect" min="0" max="2" step=".05"><output></output></label>
    <label>地面粗糙度<input type="range" data-k="gloss" min=".02" max=".6" step=".01"><output></output></label>
    <label>金属/烤漆反射<input type="range" data-k="metal" min="0" max="2" step=".05"><output></output></label>
    <small>地面材质与花纹大小在「部件库 → A1 地板」里改。</small>
    <label>实时地面倒影<input type="checkbox" data-v4="planar"></label><label>实时阴影<input type="checkbox" data-v4="dynamicShadows"></label>
    <details><summary>展区 PBR 材质预览</summary><select data-mesh></select><button type="button" data-mesh-refresh>刷新物体</button><select data-preset></select><button type="button" data-material-apply>应用</button><button type="button" data-material-reset>恢复</button><small>材质按当前场景结构保存</small></details>
    <button type="button" data-probe>重新采集反射</button>
    <h3>新增房间顶灯</h3>
    <label>开启<input type="checkbox" data-l="on"></label>
    <label>亮度<input type="range" data-l="level" min="0" max="2" step=".05"><output></output></label>
    <label>色温 K<input type="range" data-l="cct" min="2700" max="6500" step="100"><output></output></label>
    <label>灯距 m<input type="range" data-l="spacing" min="2" max="6" step=".25"><output></output></label>
    <label>主厅也补充筒灯<input type="checkbox" data-l="main"></label>
    <small>筒灯按房间形状自动排布；每个房间 1 盏实时补光（电脑最多 8 间、平板 4、手机 2），其余为发光灯具，保证帧率。</small>`;
  document.body.append(p);
  const sync=()=>{
    p.querySelector("[data-wallfade]").checked=v3State.wallFade;
    p.querySelectorAll("[data-q] button").forEach(b=>b.classList.toggle("on",b.dataset.v===v3State.quality));
    p.querySelectorAll("[data-k]").forEach(e=>{e.value=v3State[e.dataset.k];const o=e.parentElement.querySelector("output");if(o)o.textContent=(+e.value).toFixed(2)});
    p.querySelectorAll("[data-l]").forEach(e=>{const v=v3State.lights[e.dataset.l];if(e.type==="checkbox")e.checked=v;else{e.value=v;e.parentElement.querySelector("output").textContent=e.dataset.l==="cct"?v:(+v).toFixed(2)}});
    p.querySelector("[data-live] button").classList.toggle("on",!!(v3State.planar&&v3State.quality==="real"));
  };
  const change=patch=>{
    v3Saved=v3Merge(v3State,patch);v3State=v3Clone(v3Saved);
    // Light edits rebuild fixtures (probe refresh is debounced); reflection sliders only retune
    // materials, so dragging never re-renders the six-face probe on every tick.
    if(patch.lights)v3RoomLights();
    // Tuning stone/reflections is invisible in clean mode, so preview it in real mode while editing.
    const tuning=["floor","reflect","gloss","metal","tileU","tileV","tileRotation"].some(k=>k in patch);
    if("quality" in patch)v3LocalQuality=null;
    else if(tuning&&v3Effective()!=="real")v3LocalQuality="real";
    p.querySelector("[data-note]").hidden=!(v3LocalQuality==="real"&&v3State.quality!=="real");
    v3ApplyRealism("quality" in patch||"floor" in patch||(tuning&&!v3R.on));sync()};
  p.querySelector("[data-wallfade]").onchange=e=>change({wallFade:e.target.checked});
  const v4Sync=()=>p.querySelectorAll('[data-v4]').forEach(e=>e.checked=!!v3State[e.dataset.v4]);
  p.querySelectorAll('[data-v4]').forEach(e=>e.onchange=()=>change({[e.dataset.v4]:e.checked}));
  v4MaterialPanel(p);v4Sync();
  open.onclick=()=>{p.hidden=!p.hidden;sync();v4Sync()};
  p.querySelector("[data-x]").onclick=()=>p.hidden=true;
  p.querySelector("[data-probe]").onclick=()=>{v3Capture()};
  p.querySelectorAll("[data-q] button").forEach(b=>b.onclick=()=>{change({quality:b.dataset.v});v3WatchFps()});
  p.querySelector("[data-live] button").onclick=()=>{change(V3_LIVE_PRESET());v4Sync()};
  p.querySelectorAll("[data-k]").forEach(e=>e.oninput=()=>change({[e.dataset.k]:e.tagName==="SELECT"?e.value:+e.value}));
  p.querySelectorAll("[data-l]").forEach(e=>e.oninput=()=>change({lights:{[e.dataset.l]:e.type==="checkbox"?e.checked:+e.value}}));
  p.addEventListener("keydown",e=>e.stopPropagation());
}

// How much of the mirrored render is mixed into the floor. The low end keeps the default
// look unchanged (.8 reflect = .22), the high end gives the polished 实景 floor (.6).
function v4MirrorStrength(){return Math.min(.6,v3State.reflect*.3)*(1-v3State.gloss)}
// One mirrored-camera render pass, shared by all coplanar floors.
const v4Planar={matrix:null,rt:null,uniforms:null,last:0,frames:0,failed:false,cost:0};
function v4PlanarFrame(now=performance.now()){
  const m=v4Planar,u=m.uniforms;
  if(!u)return;
  u.v4MirrorWeight.value=0;
  if(!v3R.on||!v3State.planar||m.failed||!At.isPerspectiveCamera)return;
  // Phones render the mirror too (explicit opt-in), just less often than a desktop.
  const gap=v3Tier()==='desktop'?Math.max(90,m.cost*4):Math.max(150,m.cost*5);
  if(now-m.last<gap&&m.rt){u.v4MirrorWeight.value=v4MirrorStrength();return;}
  m.last=now;const floors=v3FloorMeshes();if(!floors.length)return;
  const old=Ve.getRenderTarget(),hidden=floors.map(f=>[f,f.visible]),oldShadow=Ve.shadowMap.autoUpdate,oldClip=Ve.clippingPlanes;
  const cam=At.clone(),pos=At.getWorldPosition(new T()),dir=At.getWorldDirection(new T());
  const planeY=0;if(pos.y<=planeY+.01)return;cam.position.set(pos.x,2*planeY-pos.y,pos.z);cam.up.set(0,-1,0);cam.lookAt(cam.position.clone().add(new T(dir.x,-dir.y,dir.z)));cam.updateMatrixWorld(true);
  const width=v3Tier()==='desktop'?512:256,height=Math.max(128,Math.round(width/At.aspect));
  try{if(!m.rt||m.rt.width!==width||m.rt.height!==height){m.rt?.dispose();m.rt=new gn(width,height)}
    m.matrix.multiplyMatrices(cam.projectionMatrix,cam.matrixWorldInverse);
    for(const [f] of hidden)f.visible=false;
    Ve.shadowMap.autoUpdate=false;
    // Clip below-floor objects using the native world-space plane.
    Ve.clippingPlanes=[...oldClip,new An(new T(0,1,0),-planeY-.005)];
    Ve.setRenderTarget(m.rt);Ve.clear();const started=performance.now();Ve.render(st,cam);m.cost=performance.now()-started;m.frames++;
    u.v4Mirror.value=m.rt.texture;u.v4MirrorWeight.value=v4MirrorStrength();
  }catch(e){m.failed=true;console.warn('Planar reflection disabled',e)}finally{Ve.clippingPlanes=oldClip;Ve.shadowMap.autoUpdate=oldShadow;Ve.setRenderTarget(old);for(const [f,v] of hidden)f.visible=v}
}
function v4Shadows(on){
  if(typeof Ut==='undefined'||!Ut.shadow)return;
  if(Ve.shadowMap.enabled===on&&Ut.castShadow===on)return;
  Ve.shadowMap.enabled=on;Ut.castShadow=on;Ut.shadow.mapSize.set(v3Tier()==='desktop'?1024:512,v3Tier()==='desktop'?1024:512);Ut.shadow.map?.dispose();Ut.shadow.map=null;
  st.traverse(o=>{if(o.isMesh)for(const m of [].concat(o.material||[]))m.needsUpdate=true});
}
function v4RestoreSavedMaterials(){
  const overrides=v3State.materialOverrides||{};
  if(!Object.keys(overrides).length)return;
  st.traverse(o=>{if(!o.isMesh||!o.material?.isMeshStandardMaterial)return;const preset=overrides[v4MeshKey(o)];if(preset&&o.userData.v4Applied!==preset){if(v3SetMaterialPreset(o,preset))o.userData.v4Applied=preset}});
}
function v4SaveMeshPreset(mesh,preset){
  if(!mesh)return;const key=v4MeshKey(mesh),next={...v3State.materialOverrides};
  if(preset){if(!v3SetMaterialPreset(mesh,preset))return;next[key]=preset;mesh.userData.v4Applied=preset;}else{v3RestoreMaterial(mesh);delete next[key];delete mesh.userData.v4Applied;}
  v3State.materialOverrides=next;v3Saved=v3Clone(v3State);
}
function v4MaterialPanel(p){
  const select=p.querySelector('[data-mesh]'),preset=p.querySelector('[data-preset]');let meshes=[];
  const labels={mirror:'镜面金属',glass:'玻璃',steel:'钢',copper:'铜',aluminum:'铝',plastic:'塑料',paint:'烤漆',matte:'磨砂'};
  for(const k of Object.keys(V3_MATERIAL_PRESETS)){const o=document.createElement('option');o.value=k;o.textContent=labels[k]||k;preset.append(o)}
  const refresh=()=>{meshes=[];select.replaceChildren();const floors=new Set(v3FloorMeshes());st.traverse(o=>{if(o.isMesh&&o.visible&&o.material?.isMeshStandardMaterial&&!o.userData.editorOnly&&!o.userData.pickProxy&&o.name!=='wall'&&!floors.has(o)){meshes.push(o);const el=document.createElement('option');el.value=meshes.length-1;el.textContent=(o.name||o.material.name||'Mesh')+' #'+meshes.length;select.append(el)}})};
  p.querySelector('[data-mesh-refresh]').onclick=refresh;p.querySelector('[data-material-apply]').onclick=()=>v4SaveMeshPreset(meshes[Number(select.value)],preset.value);p.querySelector('[data-material-reset]').onclick=()=>v4SaveMeshPreset(meshes[Number(select.value)],null);refresh();
}
// V4 guide controls: visitor adjustments are local; only edit mode exports settings.
// 实景：真实画质 + 实时地面倒影，地面映出展具与画面。
function V3_LIVE_PRESET(){return {quality:'real',planar:true,reflect:2,gloss:.05}}
function v4GuideMerge(state,patch){
  const next=v3Merge(state,patch);
  if(!v3Validate(next))throw new RangeError('Invalid guide settings');
  return next;
}
function v4ApplyGrilles(){
  if(typeof st==='undefined')return;
  st.traverse(m=>{if(m.name==='grille_partition')m.visible=v3State.grilleVisible!==false});
  if(typeof bi==='function')bi();
}
function v4GuidePanel(mode){
  if(document.getElementById('v4GuideSettings'))return;
  const host=document.getElementById('panel');if(!host)return;
  const box=document.createElement('details');box.id='v4GuideSettings';
  box.style.cssText='padding:8px;max-height:40vh;overflow:auto;border-top:1px solid #a9bac8';
  box.innerHTML=`<summary style="cursor:pointer;font-weight:600">导览灯光 / 格栅</summary>
  <div style="display:grid;gap:8px;padding-top:8px">
  <label><input type="checkbox" data-g="on"> 新增房间顶灯</label>
  <label><input type="checkbox" data-g="main"> 主厅补光</label>
  <label>亮度 <output></output><input style="width:100%" type="range" data-g="level" min="0" max="2" step=".1"></label>
  <label>色温 K <output></output><input style="width:100%" type="range" data-g="cct" min="2700" max="6500" step="100"></label>
  <label>灯距 m <output></output><input style="width:100%" type="range" data-g="spacing" min="2" max="6" step=".5"></label>
  <label><input type="checkbox" data-g="grilleVisible"> 显示独立格栅</label>
  <label>格栅背光 <output></output><input style="width:100%" type="range" data-g="grilleGlow" min="0" max="2" step=".1"></label>
  <button type="button" data-greset>恢复本次初始设置</button><small data-gstatus aria-live="polite"></small></div>`;
  host.insertBefore(box,document.getElementById('list'));
  const initial=v3Clone(v3State),local=mode!=='edit';
  const sync=()=>{box.querySelectorAll('[data-g]').forEach(e=>{const k=e.dataset.g,v=k.startsWith('grille')?v3State[k]:v3State.lights[k];if(e.type==='checkbox')e.checked=v;else{e.value=v;e.parentElement.querySelector('output').textContent=v}})};
  const apply=patch=>{v3State=v4GuideMerge(v3State,patch);if(!local)v3Saved=v3Clone(v3State);if(patch.lights)v3RoomLights();else{v4ApplyGrilles();if(v3R.on)v3Refresh()}sync();box.querySelector('[data-gstatus]').textContent=local?'仅本次浏览':'已预览，请保存草稿'};
  box.querySelectorAll('[data-g]').forEach(e=>e.addEventListener('change',()=>{const k=e.dataset.g,v=e.type==='checkbox'?e.checked:Number(e.value);apply(k.startsWith('grille')?{[k]:v}:{lights:{[k]:v}})}));
  box.querySelector('[data-greset]').onclick=()=>apply({lights:initial.lights,grilleVisible:initial.grilleVisible,grilleGlow:initial.grilleGlow});
  box.addEventListener('toggle',sync);box.addEventListener('keydown',e=>e.stopPropagation());sync();
}
// Classes for the KTX2 loader bridge module (see scene.py KTX2_THREE).
if(typeof window!=="undefined"&&typeof lr!=="undefined")window.__V3_THREE=Object.freeze({CompressedTexture:lr,DataTexture:ch,Data3DTexture:Yl,FileLoader:Ki,Loader:ti});
if(typeof window!=="undefined")window.ShowroomV3={
  // Called once by scene.js after the building is drawn.
  init(saved,mode){
    if(saved&&v3Validate(saved)){v3Saved=v3Clone(saved);v3State=v3Merge(V3_DEFAULTS,saved)}
    v3RoomLights();
    v3StartWallFade();
    v4GuidePanel(mode);
    if(mode==="edit")v3Panel();
    else{
      const bar=document.getElementById("v2bar"),out=document.getElementById("saveStatus");
      if(bar&&!document.querySelector("[data-v3q]")){
        const b=document.createElement("button");b.type="button";b.dataset.v3q="";bar.insertBefore(b,out);
        b.onclick=()=>{v3LocalQuality=v3Effective()==="real"?"clean":"real";v3ApplyRealism()};
      }
    }
    // Let the first frame paint before building textures and the reflection probe.
    const start=()=>{v4RestoreSavedMaterials();v3ApplyRealism();v3WatchFps()};
    (window.requestIdleCallback||setTimeout)(start,{timeout:800});
    if(mode==="edit")addEventListener("pointerup",()=>{if(v3R.on)v3Refresh()});
  },
  config:()=>v3Saved===undefined?undefined:v3Clone(v3Saved),
  state:()=>({...v3Clone(v3State),effective:v3Effective(),tier:v3Tier(),fps:v3R.fps,local:v3LocalQuality,lights:v3LightGroup?v3LightGroup.children.filter(o=>o.isLight).length:0,
    fixtures:v3FixtureGroup?v3FixtureGroup.children.length:0}),
  set(patch){v3Saved=v3Merge(v3State,patch);v3State=v3Clone(v3Saved);v3RoomLights();return v3ApplyRealism()},
  view(q){v3LocalQuality=q;return v3ApplyRealism()},
  floors:()=>Object.entries(V3_FLOORS).map(([k,v])=>({key:k,name:v.n,tint:v.tint,m:v.m,pattern:v.pat!=='none'})),
  walls:()=>Object.entries(V3_WALLS).map(([k,v])=>({key:k,name:v.n,tint:v.tint,m:v.m,pattern:v.pat!=='none'})),
  glasses:()=>Object.entries(V3_GLASS).map(([k,v])=>({key:k,name:v.n,tint:v.tint,opacity:v.opacity})),
  glassPreset:kind=>{const v=V3_GLASS[kind];return v?{key:kind,name:v.n,tint:v.tint,opacity:v.opacity,rough:v.rough,metal:v.metal}:null},
  applyGlass:v3ApplyGlass,
  wallSample:(kind,px)=>{try{const t=v3WallTexture(V3_WALLS[kind]?kind:'paint_white',px||72);return t.image&&t.image.toDataURL?t.image.toDataURL('image/png'):null}catch(e){return null}},
  wallPreset:kind=>{const v=V3_WALLS[kind];return v?{key:kind,name:v.n,tint:v.tint,m:v.m,rough:v.rough,metal:v.metal}:null},
  applyWall:v3ApplyWall,
  floorSample:(kind,px)=>{try{const t=v3StoneTexture(V3_FLOORS[kind]?kind:'terrazzo',px||72);return t.image&&t.image.toDataURL?t.image.toDataURL('image/png'):null}catch(e){return null}},
  floorPreset:kind=>{const v=V3_FLOORS[kind];return v?{key:kind,name:v.n,tint:v.tint,m:v.m,reflect:v.reflect,gloss:v.gloss}:null},
  materialPresets:()=>Object.keys(V3_MATERIAL_PRESETS),
  applyMaterial:v3SetMaterialPreset,restoreMaterial:v3RestoreMaterial,
  refresh(){v4RestoreSavedMaterials();v3RoomLights();v3ApplyWall();v3ApplyGlass();if(v3R.on)v3Refresh()}
};
