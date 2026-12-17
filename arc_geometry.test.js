const test = require("node:test");
const assert = require("node:assert/strict");
const {v2BakeCorners:bake, v2UnbakeCorners:unbake} = require("./arc_geometry");

const square = [[0,0],[10,0],[10,10],[0,10]];
const corner = (i=0,radius=2,side="out") => ({i,radius,side});
const cfg = (points=square,corners=[corner()]) => ({rooms:[{points,corners}],doors:[]});
const close = (x,y) => assert.ok(Math.abs(x-y)<1e-8, `${x} != ${y}`);
const distance = (a,b) => Math.hypot(a[0]-b[0],a[1]-b[1]);

test("raw/saved round trip retains metadata and isolates all copies", () => {
  const raw = cfg(), original = structuredClone(raw);
  raw.rooms[0].name = "主厅";
  raw.rooms.push({points:[[10,1],[12,1],[12,5],[10,5]]});
  const saved = bake(raw);
  assert.deepEqual(saved.rooms[1],raw.rooms[1]);
  assert.deepEqual(saved.rooms[0].basePoints,square);
  assert.deepEqual(saved.rooms[0].corners,raw.rooms[0].corners);
  assert.deepEqual(unbake(saved),raw);
  assert.deepEqual(bake(saved),saved);
  saved.rooms[0].points[0][0] = 77;
  saved.rooms[0].basePoints[0][0] = 88;
  saved.rooms[0].corners[0].radius = 99;
  assert.deepEqual(raw.rooms[0].points,original.rooms[0].points);
  assert.deepEqual(raw.rooms[0].corners,original.rooms[0].corners);
  assert.deepEqual(bake(cfg(square,[])).rooms[0],{points:square});
});

test("true radius and mirrored bulge at an oblique corner, independent of winding", () => {
  const pts = [[0,0],[8,0],[8,8],[4,4*Math.sqrt(3)]];
  for (const p of [pts,[pts[0],...pts.slice(1).reverse()]]) {
    const arc = side => bake(cfg(p,[corner(0,1.5,side)])).rooms[0].points.slice(0,-3);
    const out = arc("out"), inward = arc("in");
    // Rays enclose 60°, so the tangent circle's centre lies 3 m along the bisector.
    const centre = [3*Math.cos(Math.PI/6),1.5];
    for (const [j,v] of out.entries()) {
      close(distance(v,centre),1.5);
      const mirrorCentre = out[0].map((x,k) => x+out.at(-1)[k]-centre[k]);
      close(distance(inward[j],mirrorCentre),1.5);
    }
    close(distance(out[0],pts[0]),1.5*Math.sqrt(3));
    assert.deepEqual(inward[0],out[0]);
    assert.deepEqual(inward.at(-1),out.at(-1));
    const m = Math.floor(out.length/2);
    assert.ok(distance(out[m],pts[0]) < distance(inward[m],pts[0]));
  }
});

test("at a reentrant corner the inward bulge is the tangent circle", () => {
  const p = [[0,0],[8,0],[8,3],[3,3],[3,8],[0,8]];
  const samples = side => bake(cfg(p,[corner(3,2,side)])).rooms[0].points.slice(3,-2);
  for (const v of samples("in")) close(distance(v,[5,5]),2);
  for (const v of samples("out")) close(distance(v,[3,3]),2);
});

test("arc chord error is bounded and subdivision grows with radius", () => {
  const p = square.map(v => v.map(x => x*25));
  const samples = radius => bake(cfg(p,[corner(0,radius)])).rooms[0].points.slice(0,-3);
  const big = samples(100);
  assert.ok(big.length > samples(1).length);
  for (let j=1; j<big.length; j++) {
    const mid = big[j].map((v,k) => (v+big[j-1][k])/2);
    assert.ok(100-distance(mid,[100,100]) <= .02000001);
  }
});

test("trim checks exactly the occupied interval of doors and partial shared walls", () => {
  const p = cfg(); p.rooms.push({points:[[4,0],[4,-3],[7,-3],[7,0]]});
  p.doors.push({a:[0,3],b:[0,5]});
  assert.doesNotThrow(() => bake(p));
  p.doors[0].a = [0,2];
  assert.throws(() => bake(p),/门洞/);
  p.doors = [];
  p.rooms[0].corners = [corner(0,4)];
  assert.throws(() => bake(p),/共用墙/);
});

test("opposing trims (including closing edge) and remote wall crossings are rejected", () => {
  assert.throws(() => bake(cfg(square,[corner(0,7),corner(3,3)])),/相邻圆角/);
  assert.doesNotThrow(() => bake(cfg(square,[corner(0,6),corner(3,3)])));
  const notch = [[0,0],[6,0],[6,6],[.7,6],[.7,.3],[.5,.3],[.5,6],[0,6]];
  assert.throws(() => bake(cfg(notch)),/交叉/);
});

test("invalid descriptors, degenerate turns, extent and output vertex limits", () => {
  for (const radius of [0,-1,Infinity,NaN,"2",1e-12,10])
    assert.throws(() => bake(cfg(square,[corner(0,radius)])),/半径|圆角/);
  for (const c of [[corner(4)],[corner(1.5)],[corner(),corner()],[corner(0,2,"left")]])
    assert.throws(() => bake(cfg(square,c)),/圆角|圆弧/);
  assert.throws(() => bake(cfg([[0,0],[5,0],[10,0],[10,10]],[corner(1)])),/平直/);
  assert.throws(() => bake(cfg([[1001,0],...square.slice(1)])),/1000/);
  const p = Array.from({length:128},(_,i) =>
    [Math.cos(i*Math.PI/64)*100, Math.sin(i*Math.PI/64)*100]);
  assert.throws(() => bake(cfg(p)),/128/);
  // Keep the curved room below 128 while the whole plan has exactly 2048 raw vertices.
  const rooms = [{points:square,corners:[corner()]},
    ...Array.from({length:15},() => ({points:p})), {points:p.slice(0,124)}];
  assert.throws(() => bake({rooms,doors:[]}),/2048/);
});
