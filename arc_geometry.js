// cfg is the architecture object ({rooms, doors}); coordinates and radii are metres.
function v2UnbakeCorners(cfg) {
  const copy = structuredClone(cfg);
  if (!Array.isArray(copy?.rooms) || !copy.rooms.length || copy.rooms.length > 32)
    throw Error("建筑需要 1–32 个展厅");
  for (const room of copy.rooms) {
    if (!room || typeof room !== "object") throw Error("展厅格式无效");
    if (Object.prototype.hasOwnProperty.call(room, "basePoints")) {
      room.points = room.basePoints;
      delete room.basePoints;
    }
  }
  return copy;
}

// The radius vector is normal*cos(t) + tangent*sin(t), -half <= t <= half.
function v2CornerFrame(points,{i,radius,side},winding) {
  const n=points.length,p=points[i],prev=points[(i+n-1)%n],next=points[(i+1)%n];
  const ux=p[0]-prev[0],uz=p[1]-prev[1],vx=next[0]-p[0],vz=next[1]-p[1];
  const l=Math.hypot(ux,uz),m=Math.hypot(vx,vz);
  if(Math.min(l,m)<=1e-6)throw Error("圆角两侧顶点不能重合");
  const turn=Math.atan2(Math.abs(ux*vz-uz*vx),ux*vx+uz*vz);
  if(Math.min(turn,Math.PI-turn)<1e-8)throw Error("平直或折返顶点不能设置圆角");
  const half=turn/2,trim=radius*Math.tan(half);
  if(trim>=Math.min(l,m)-1e-6)throw Error("圆角半径超出相邻墙段");
  const a=[p[0]-ux/l*trim,p[1]-uz/l*trim],b=[p[0]+vx/m*trim,p[1]+vz/m*trim];
  const dx=b[0]-a[0],dz=b[1]-a[1],d=Math.hypot(dx,dz),tangent=[dx/d,dz/d];
  const sign=winding*(side==="in"?1:-1),normal=[-tangent[1]*sign,tangent[0]*sign];
  const mid=[a[0]+dx/2,a[1]+dz/2];
  return {a,b,tangent,normal,mid,turn,half,trim};
}

function v2BakeCorners(cfg) {
  const result = v2UnbakeCorners(cfg), {rooms, doors = []} = result;
  const eps = 1e-6;
  const fail = msg => { throw Error(msg); };
  const valid = p => Array.isArray(p) && p.length === 2 &&
    [p[0], p[1]].every(x => Number.isFinite(x) && Math.abs(x) <= 1000);
  const sub = (a,b) => [a[0]-b[0], a[1]-b[1]];
  const add = (a,u,t) => [a[0]+u[0]*t, a[1]+u[1]*t];
  const cross = (a,b) => a[0]*b[1]-a[1]*b[0];
  const length = u => Math.hypot(...u);
  const edges = p => p.map((a,i) => [a,p[(i+1)%p.length]]);

  function touches(a,b,c,d) {
    for (const k of [0,1]) {
      if (Math.max(a[k],b[k])+eps < Math.min(c[k],d[k]) ||
          Math.max(c[k],d[k])+eps < Math.min(a[k],b[k])) return false;
    }
    function separated(p,q,s,t) {
      const u = sub(q,p), tol = eps*length(u);
      const x = cross(u,sub(s,p)), y = cross(u,sub(t,p));
      return (x > tol && y > tol) || (x < -tol && y < -tol);
    }
    return !separated(a,b,c,d) && !separated(c,d,a,b);
  }

  if (!Array.isArray(doors) || doors.length > 256 ||
      doors.some(d => !valid(d?.a) || !valid(d?.b))) fail("门洞列表或坐标无效");
  let total = 0;
  const outlines = rooms.map(({points:p}) => {
    if (!Array.isArray(p) || p.length < 3 || p.length > 128 || !p.every(valid))
      fail("每个展厅需要 3–128 个顶点，坐标须在 ±1000 米以内");
    total += p.length;
    return edges(p);
  });
  if (total > 2048) fail("墙段总数不能超过 2048");
  const arcs = [];
  for (const [r,room] of rooms.entries()) {
    const p = room.points, n = p.length, specs = room.corners, raw = outlines[r];
    if (specs === undefined) continue;
    if (!Array.isArray(specs) || specs.length > n) fail("圆角列表无效");
    if (!specs.length) { delete room.corners; continue; }
    const area = raw.reduce((s,[a,b]) => s+cross(sub(a,p[0]),sub(b,p[0])),0);
    if (Math.abs(area) < eps) fail("展厅面积不能为零");
    const cuts = new Map();
    let count = n;
    for (const spec of specs) {
      const {i,radius,side} = spec || {};
      if (!Number.isInteger(i) || i < 0 || i >= n || cuts.has(i)) fail("圆角顶点编号无效或重复");
      if (!Number.isFinite(radius) || radius <= 0) fail("圆角半径必须是大于零的有限数值");
      if (side !== "in" && side !== "out") fail("圆弧方向须为内侧或外侧");
      const {a,b,turn,half,trim,tangent,normal,mid}=v2CornerFrame(p,spec,Math.sign(area));
      // 2 cm maximum chord error, 15° maximum step. No silent radius or quality clamping.
      const step = Math.min(Math.PI/12, 4*Math.asin(Math.sqrt(Math.min(1,.01/radius))));
      const steps = Math.max(2,Math.ceil(turn/step));
      if ((count += steps) > 128) fail("圆弧细分后展厅超过 128 个顶点，请减小半径或减少圆角");
      if ((total += steps) > 2048) fail("圆弧细分后墙段总数超过 2048");
      if (2*radius*Math.sin(half/steps) <= eps) fail("圆角过小，细分顶点不能重合");
      // UI: 内/外指相对两切点连线向房间内/外鼓起，不受绘制方向影响。
      // 凸角的外鼓、凹角的内鼓与原墙相切；反向为同半径镜像，不再与墙相切。
      function at(t) {
        const height = 2*radius*Math.sin((half+t)/2)*Math.sin((half-t)/2);
        return add(add(mid,tangent,radius*Math.sin(t)),normal,height);
      }
      const samples = [a];
      for (let j=1; j<steps; j++) samples.push(at(half*(2*j/steps-1)));
      samples.push(b);
      if (!samples.every(valid)) fail("圆弧坐标超出 ±1000 米范围");
      cuts.set(i,{trim,samples});
      const legs = [[a,p[i]],[p[i],b]];
      for (const leg of legs) {
        if (doors.some(d => touches(...leg,d.a,d.b))) fail("圆角不能触及门洞");
        if (outlines.some((walls,k) => k !== r && walls.some(w => touches(...leg,...w))))
          fail("圆角不能触及共用墙段");
      }
    }
    const points = [], curved = [];
    for (let i=0; i<n; i++) {
      const cut = cuts.get(i), next = cuts.get((i+1)%n);
      if (cut && next && cut.trim+next.trim >= length(sub(...raw[i]))-eps)
        fail("相邻圆角在同一墙段上重叠或相接");
      if (cut) {
        for (let j=1; j<cut.samples.length; j++) curved.push(points.length+j-1);
        points.push(...cut.samples);
      } else points.push([...p[i]]);
    }
    room.basePoints = p;
    room.points = points;
    arcs.push({r,curved});
  }
  // The actual saved boundary is polygonal. Check new chords against final walls,
  // including walls introduced by another arc, not just against the two cut lengths.
  const finalWalls = rooms.map(room => edges(room.points));
  for (const {r,curved} of arcs) {
    const walls = finalWalls[r], n = walls.length;
    for (const i of curved) {
      const chord = walls[i];
      if (doors.some(d => touches(...chord,d.a,d.b))) fail("圆弧不能触及门洞");
      for (const [k,outline] of finalWalls.entries()) {
        for (const [j,wall] of outline.entries()) {
          if (r === k && (i === j || (i+1)%n === j || (j+1)%n === i)) continue;
          if (touches(...chord,...wall)) fail("圆弧不能与其他墙段交叉或相接");
        }
      }
    }
  }
  return result;
}

if (typeof module !== "undefined" && module.exports)
  module.exports = {v2BakeCorners, v2UnbakeCorners};
