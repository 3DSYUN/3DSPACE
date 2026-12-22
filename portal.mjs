// 行业门户的 3D 园区入口：明亮浅蓝紫的「元宇宙博览会」园区。
//
// 中央是发光的水晶水滴广场与流光环路，最多 5 个分类展馆（白玻璃展馆 +
// 蓝色玻璃幕墙 + 浅色屋顶）环绕广场排布，周围是树阵、花坛、灯柱与流光道路。
// 悬浮标签指向每座展馆；悬停/默认展示渐变「进入展区」卡片；点击展馆打开右侧
// 信息面板（简介、代表企业直达、进入展览馆 / 3D 展馆漫游）。
// 没有 WebGL / 数据异常时安静退出，由页面下方的分类导航兜底。
//
// ★ 换风格只改下面的 STYLE（同时调 ui.SHEET 的 .hero-* 与 .zlabel 等样式）。
import * as THREE from "/portal/assets/ktx2/build/three.module.js";

const STYLE = {
  background: 0xeef0f2,
  fog: { near: 118, far: 230 },
  // 五座展馆的光晕/入口点缀色（蓝紫为主，与页面 .zlabel / .hero-card 渐变一致）
  palette: ["#4d7dff", "#7b67ff", "#4d9bff", "#8a6bff", "#5a8bff"],
  camera: { fov: 26, phi: 0.9, initPhi: 1.02, initTheta: 0.45, minR: 20, maxScale: 1.3,
            selectPhi: 0.82, minPhi: 0.42, maxPhi: 1.36, focusSpan: 28 },
  shadow: { desktop: 1536, mobile: 1024 },
  trees: { desktop: 30, mobile: 20 },
  motion: { hoverLerp: 8, roamSpeed: 0.12, dragTheta: 0.0055, dragPhi: 0.0045 },
  pixelRatio: { mobile: 1.25, desktop: 1.5 },
};

const T = THREE;
const BG = STYLE.background;
const LAYOUT = [
  { x: -17, z: 10, rot: 0.38, hit: [15, 7.5, 11], entrance: 5.7, kind: "enterprise" },
  { x: 17, z: 11, rot: -0.1, hit: [22, 5.4, 9], entrance: 5.2, kind: "product" },
  { x: -20, z: -9, rot: 0.5, hit: [15, 8, 10.5], entrance: 4.8, kind: "tech" },
  { x: 20, z: -9, rot: -0.5, hit: [16, 7.4, 11.5], entrance: 5.4, kind: "app" },
  { x: 0, z: -19, rot: 0, hit: [15.5, 6, 9.5], entrance: 5.0, kind: "event" },
];
const PL = { x: 0, z: -2 };

// ★ 渲染效果图 + 写实贴图（资源在 runtime/ktx2/portal-tex/，任何一张加载失败都自动回退为原画面）
const TEX = {
  base: "/portal/assets/ktx2/portal-tex/",
  hero: "campus-hero.jpg", facade: "facade-glass.jpg", tree: "tree-a.png", shrub: "shrub-a.png",
  wall: "wall-panel.jpg", roof: "roof-membrane.jpg",
  wallTile: 3.2, roofTile: 7, wallTint: 0xeee9e0, roofTint: 0xd3d8dd,
};
// 默认视角显示与效果图一致的渲染画面；以下坐标是效果图（1536×1024）上的像素位置，
// 顺序与 LAYOUT 一致：0 前左多面屋顶馆 / 1 前右天窗长馆 / 2 后左叠层馆 / 3 后右退台绿化馆 / 4 后中拱顶馆
const POSTER = {
  w: 1536, h: 1024,
  label: [[392, 405], [1135, 470], [428, 118], [762, 66], [1162, 140]],
  entrance: [[447, 665], [904, 654], [490, 338], [762, 250], [1046, 360]],
  drop: [762, 488],
  poly: [
    [[140, 480], [400, 395], [600, 440], [655, 560], [600, 745], [200, 760], [150, 700]],
    [[840, 470], [1425, 470], [1432, 690], [1300, 735], [870, 735], [840, 640]],
    [[195, 250], [330, 118], [520, 108], [560, 200], [560, 330], [470, 392], [300, 400], [195, 320]],
    [[590, 170], [640, 90], [762, 62], [882, 90], [936, 170], [936, 282], [590, 282]],
    [[960, 250], [1060, 138], [1262, 138], [1332, 250], [1322, 410], [1180, 422], [960, 332]],
  ],
};
const GREENS = ["#78b86f", "#8cc87c", "#6aaa69", "#9ad489", "#7fbd77"];
const FLOWERS = ["#9b7cf0", "#b79cff", "#7f6be6", "#d7c8ff"];

const hero = document.getElementById("hero");
const host = document.getElementById("portal3d");
const hint = document.getElementById("heroHint");
const note = document.getElementById("heroNote");
const payload = document.getElementById("portalData");

function fail() {
  if (hero) hero.classList.add("failed");
  if (note) note.hidden = false;
  if (hint) hint.hidden = true;
  for (const id of ["heroCard", "heroInfo", "heroCtrls", "heroLabels", "heroHint"]) {
    const node = document.getElementById(id);
    if (node) node.hidden = true;
  }
  for (const node of document.querySelectorAll(".zlabel, .hero-droptag, .hero-overview")) node.remove();
  if (host) host.innerHTML = "";
}

function webgl() {
  try {
    const probe = document.createElement("canvas");
    return !!(window.WebGLRenderingContext && (probe.getContext("webgl2") || probe.getContext("webgl")));
  } catch (error) {
    return false;
  }
}

let data = null;
try {
  data = JSON.parse((payload && payload.textContent) || "{}");
} catch (error) {
  data = null;
}
const categories = data && Array.isArray(data.categories) ? data.categories : [];
const shown = categories.slice(0, LAYOUT.length);
/* 英文模式下由页面（portal.py）通过 portalData.text 传入；缺省用下面的中文 */
const L10N = (data && data.text) || {};
const tx = (key, fallback) => (L10N && L10N[key]) || fallback;
const txf = (tpl, vars) => (tpl || "").replace(/\{(\w+)\}/g,
  (m, k) => (vars && vars[k] != null ? String(vars[k]) : m));

const overviewCfg = (data && data.overview) || { enabled: true, title: tx("overviewDefault", "展区总览") };
const sloganCfg = (data && data.slogan) || { enabled: true, text: tx("sloganDefault", "每一家企业，都值得被看见") };

if (!hero || !host || !shown.length || !webgl()) {
  fail();
} else {
  try {
    start();
  } catch (error) {
    console.error(error);
    fail();
  }
}

function start() {
  const small = matchMedia("(max-width: 760px)").matches;
  const zonesData = shown;
  const zoneCount = zonesData.length;

  // ------------------------------------------------------------ 渲染器/场景 -
  const renderer = new T.WebGLRenderer({ antialias: !small, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,
                                  small ? STYLE.pixelRatio.mobile : STYLE.pixelRatio.desktop));
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = T.PCFSoftShadowMap;
  if ("outputColorSpace" in renderer) renderer.outputColorSpace = T.SRGBColorSpace;
  renderer.toneMapping = T.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.95;
  host.appendChild(renderer.domElement);

  const scene = new T.Scene();
  scene.background = new T.Color(BG);
  scene.fog = new T.Fog(BG, STYLE.fog.near, STYLE.fog.far);
  const camera = new T.PerspectiveCamera(STYLE.camera.fov, 1, 10, 600);

  // 柔和环境反射：让白墙、玻璃幕墙与水晶水滴有清透的蓝紫反光
  (function environment() {
    const es = new T.Scene();
    const geo = new T.SphereGeometry(50, 32, 16);
    const colors = [];
    const pos = geo.attributes.position;
    const top = new T.Color("#9cc8f2");
    const mid = new T.Color("#f4f7fb");
    const bot = new T.Color("#b9bec6");
    for (let i = 0; i < pos.count; i++) {
      const y = pos.getY(i) / 50;
      const c = y > 0 ? mid.clone().lerp(top, y) : mid.clone().lerp(bot, -y);
      colors.push(c.r, c.g, c.b);
    }
    geo.setAttribute("color", new T.Float32BufferAttribute(colors, 3));
    es.add(new T.Mesh(geo, new T.MeshBasicMaterial({ vertexColors: true, side: T.BackSide })));
    const soft = (w, h, d, x, y, z, color) => {
      const m = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshBasicMaterial({ color }));
      m.position.set(x, y, z);
      es.add(m);
    };
    soft(30, 1, 14, -10, 30, 10, 0xffffff);
    soft(1, 18, 34, 36, 10, 0, 0xcfe2ff);
    soft(26, 12, 1, 0, 10, -36, 0xe6efff);
    soft(1, 14, 20, -36, 12, 6, 0xffffff);
    soft(20, 10, 1, 22, 8, 32, 0xdfe4ff);
    const pmrem = new T.PMREMGenerator(renderer);
    scene.environment = pmrem.fromScene(es, 0.04).texture;
  })();

  scene.add(new T.HemisphereLight(0xeef4ff, 0xb8b4aa, 0.6));
  // 左上方斜射的暖色日光：拉出树木与建筑向右下的长投影（与效果图一致）
  const sun = new T.DirectionalLight(0xfff0d8, 3.3);
  sun.position.set(-46, 52, -8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(small ? STYLE.shadow.mobile : STYLE.shadow.desktop,
                         small ? STYLE.shadow.mobile : STYLE.shadow.desktop);
  {
    const cam = sun.shadow.camera;
    cam.left = -58; cam.right = 58; cam.top = 50; cam.bottom = -50; cam.near = 10; cam.far = 170;
  }
  sun.shadow.bias = -0.0004;
  sun.shadow.normalBias = 0.05;
  scene.add(sun);
  const fill = new T.DirectionalLight(0xd6e6ff, 0.55);
  fill.position.set(30, 20, -20);
  scene.add(fill);

  // ------------------------------------------------------------ 工具函数 -
  function rng(seed) {
    let s = seed >>> 0;
    return function () {
      s = (s + 0x6D2B79F5) >>> 0;
      let t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function cv(w, h) {
    const c = document.createElement("canvas");
    c.width = w; c.height = h;
    return c;
  }
  function mkTex(c, repeat) {
    const t = new T.CanvasTexture(c);
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    t.wrapS = t.wrapT = T.RepeatWrapping;
    t.anisotropy = 8;
    if (repeat) t.repeat.set(repeat[0], repeat[1]);
    return t;
  }
  function radialTex(inner, outer, stop) {
    const c = cv(256, 256);
    const x = c.getContext("2d");
    const g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
    g.addColorStop(0, inner);
    if (stop) g.addColorStop(stop, inner);
    g.addColorStop(1, outer);
    x.fillStyle = g;
    x.fillRect(0, 0, 256, 256);
    const t = new T.CanvasTexture(c);
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    return t;
  }
  function polyShape(pts) {
    const s = new T.Shape();
    pts.forEach((p, i) => (i ? s.lineTo(p[0], -p[1]) : s.moveTo(p[0], -p[1])));
    s.closePath();
    return s;
  }
  function rrShape(w, d, r) {
    const s = new T.Shape(), x = -w / 2, y = -d / 2;
    r = Math.min(r, w / 2 - 0.001, d / 2 - 0.001);
    s.moveTo(x + r, y);
    s.lineTo(x + w - r, y);
    s.quadraticCurveTo(x + w, y, x + w, y + r);
    s.lineTo(x + w, y + d - r);
    s.quadraticCurveTo(x + w, y + d, x + w - r, y + d);
    s.lineTo(x + r, y + d);
    s.quadraticCurveTo(x, y + d, x, y + d - r);
    s.lineTo(x, y + r);
    s.quadraticCurveTo(x, y, x + r, y);
    return s;
  }
  function rectPts(w, d, cx, cz) {
    cx = cx || 0; cz = cz || 0;
    return [[cx - w / 2, cz - d / 2], [cx + w / 2, cz - d / 2], [cx + w / 2, cz + d / 2], [cx - w / 2, cz + d / 2]];
  }
  function scalePts(pts, k, ox, oz) {
    return pts.map((p) => [p[0] * k + (ox || 0), p[1] * k + (oz || 0)]);
  }
  // 世界单位 UV：侧面沿水平切线、竖直方向以几何底部为 0；顶面用 xz
  function uvWorld(geo) {
    geo.computeBoundingBox();
    const minY = geo.boundingBox.min.y;
    const p = geo.attributes.position, n = geo.attributes.normal, uv = geo.attributes.uv;
    for (let i = 0; i < p.count; i++) {
      const nx = n.getX(i), ny = n.getY(i), nz = n.getZ(i);
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
      if (Math.abs(ny) > 0.7) uv.setXY(i, x, z);
      else {
        const l = Math.hypot(nx, nz) || 1;
        uv.setXY(i, (x * -nz + z * nx) / l, y - minY);
      }
    }
    uv.needsUpdate = true;
    return geo;
  }
  function extrudeGeo(shape, h, bevel) {
    bevel = bevel === undefined ? 0.07 : bevel;
    const bt = Math.min(bevel, h / 3);
    const g = new T.ExtrudeGeometry(shape, {
      depth: Math.max(0.001, h - 2 * bt), bevelEnabled: bt > 0.001, bevelThickness: bt,
      bevelSize: bt, bevelSegments: 2, curveSegments: 12,
    });
    g.rotateX(-Math.PI / 2);
    g.translate(0, bt, 0);
    return uvWorld(g);
  }
  // 放样：底面多边形 → 顶面多边形（用于斜面墙体）
  function loftGeo(bot, top, h) {
    const N = bot.length, pos = [];
    let cx = 0, cz = 0;
    bot.forEach((p) => { cx += p[0]; cz += p[1]; });
    cx /= N; cz /= N;
    const tri = (a, b, c, up) => {
      const ux = b[0] - a[0], uy = b[1] - a[1], uz = b[2] - a[2];
      const vx = c[0] - a[0], vy = c[1] - a[1], vz = c[2] - a[2];
      const nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
      let ok;
      if (up) ok = ny >= 0;
      else {
        const mx = (a[0] + b[0] + c[0]) / 3 - cx, mz = (a[2] + b[2] + c[2]) / 3 - cz;
        ok = nx * mx + nz * mz >= 0;
      }
      if (ok) pos.push(...a, ...b, ...c);
      else pos.push(...a, ...c, ...b);
    };
    for (let i = 0; i < N; i++) {
      const j = (i + 1) % N;
      const b0 = [bot[i][0], 0, bot[i][1]], b1 = [bot[j][0], 0, bot[j][1]];
      const t1 = [top[j][0], h, top[j][1]], t0 = [top[i][0], h, top[i][1]];
      tri(b0, b1, t1, false);
      tri(b0, t1, t0, false);
    }
    const idx = T.ShapeUtils.triangulateShape(top.map((p) => new T.Vector2(p[0], p[1])), []);
    idx.forEach((f) => tri([top[f[0]][0], h, top[f[0]][1]], [top[f[1]][0], h, top[f[1]][1]],
                           [top[f[2]][0], h, top[f[2]][1]], true));
    const g = new T.BufferGeometry();
    g.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
    g.setAttribute("uv", new T.Float32BufferAttribute(new Float32Array(pos.length / 3 * 2), 2));
    g.computeVertexNormals();
    return uvWorld(g);
  }
  function add(parent, geo, mat, x, y, z, shadow) {
    const m = new T.Mesh(geo, mat);
    m.position.set(x, y, z);
    m.castShadow = shadow !== false;
    m.receiveShadow = true;
    parent.add(m);
    return m;
  }
  function bx(parent, w, h, d, x, y, z, mat, shadow) {
    const g = new T.BoxGeometry(w, h, d);
    g.translate(0, h / 2, 0);
    uvWorld(g);
    return add(parent, g, mat, x, y, z, shadow);
  }
  function slab(parent, w, d, h, x, y, z, mat, r, bevel) {
    return add(parent, extrudeGeo(rrShape(w, d, r === undefined ? 0.3 : r), h, bevel), mat, x, y, z);
  }
  function layer(parent, pts, y, h, mat, bevel) {
    return add(parent, extrudeGeo(polyShape(pts), h, bevel === undefined ? 0 : bevel), mat, 0, y, 0);
  }
  function loft(parent, bot, top, y, h, mat) {
    return add(parent, loftGeo(bot, top, h), mat, 0, y, 0);
  }
  function tube(parent, pts, r, mat) {
    const path = new T.CurvePath();
    for (let i = 0; i < pts.length - 1; i++) {
      path.add(new T.LineCurve3(new T.Vector3(...pts[i]), new T.Vector3(...pts[i + 1])));
    }
    const m = new T.Mesh(new T.TubeGeometry(path, pts.length * 8, r, 6, false), mat);
    parent.add(m);
    return m;
  }

  // ------------------------------------------------------------ 程序贴图 -
  const wallTex = (function () {
    const c = cv(512, 512), x = c.getContext("2d"), r = rng(3);
    const g = x.createLinearGradient(0, 0, 0, 512);
    g.addColorStop(0, "#fafcff");
    g.addColorStop(1, "#eef3fc");
    x.fillStyle = g;
    x.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
      x.fillStyle = "rgba(120,140,200," + (r() * 0.045).toFixed(3) + ")";
      x.fillRect(i * 128, j * 128, 128, 128);
    }
    for (let i = 0; i < 4; i++) {
      x.fillStyle = "rgba(150,167,214,.5)";
      x.fillRect(i * 128 - 1, 0, 2, 512);
      x.fillRect(0, i * 128 - 1, 512, 2);
      x.fillStyle = "rgba(255,255,255,.95)";
      x.fillRect(i * 128 + 1, 0, 1.5, 512);
      x.fillRect(0, i * 128 + 1, 512, 1.5);
    }
    return mkTex(c, [0.25, 0.25]);
  })();
  const groundTex = (function () {
    const c = cv(512, 512), x = c.getContext("2d"), r = rng(9);
    x.fillStyle = "#dfe1e4";
    x.fillRect(0, 0, 512, 512);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 4; j++) {
      x.fillStyle = "rgba(" + (r() > 0.5 ? "255,255,255" : "110,115,122") + "," + (r() * 0.08).toFixed(3) + ")";
      x.fillRect(i * 128, j * 128, 128, 128);
    }
    x.fillStyle = "rgba(170,174,180,.6)";
    for (let i = 0; i < 4; i++) { x.fillRect(i * 128 - 1, 0, 2, 512); x.fillRect(0, i * 128 - 1, 512, 2); }
    x.fillStyle = "rgba(255,255,255,.72)";
    for (let i = 0; i < 4; i++) { x.fillRect(i * 128 + 1, 0, 1.5, 512); x.fillRect(0, i * 128 + 1, 512, 1.5); }
    return mkTex(c, [26, 21]);
  })();
  const grassTex = (function () {
    const c = cv(256, 256), x = c.getContext("2d"), r = rng(21);
    x.fillStyle = "#74b567";
    x.fillRect(0, 0, 256, 256);
    for (let i = 0; i < 2600; i++) {
      x.strokeStyle = r() > 0.5 ? "rgba(160,220,120,.55)" : "rgba(40,110,60,.45)";
      x.lineWidth = 1;
      const px = r() * 256, py = r() * 256;
      x.beginPath();
      x.moveTo(px, py);
      x.lineTo(px + (r() - 0.5) * 5, py - 3 - r() * 6);
      x.stroke();
    }
    return mkTex(c, [0.35, 0.35]);
  })();
  // 玻璃幕墙：天空蓝渐变 + 白色竖框横梁 + 室内展台/水滴光斑，2:1
  const glassBase = (function () {
    const Wd = 1024, Ht = 512, c = cv(Wd, Ht), x = c.getContext("2d"), r = rng(11);
    const g = x.createLinearGradient(0, 0, 0, Ht);
    g.addColorStop(0, "#2f86ee");
    g.addColorStop(0.5, "#63b6f8");
    g.addColorStop(0.78, "#9bd6ff");
    g.addColorStop(1, "#cde9ff");
    x.fillStyle = g;
    x.fillRect(0, 0, Wd, Ht);
    x.fillStyle = "rgba(255,255,255,.42)";
    for (let i = 0; i < 8; i++) x.fillRect(48 + i * 122, 38, 64, 7);
    x.fillStyle = "rgba(255,255,255,.3)";
    x.fillRect(0, Ht * 0.8, Wd, Ht * 0.2);
    const base = Ht * 0.84;
    [95, 275, 470, 650, 830, 975].forEach((sx, i) => {
      x.fillStyle = "rgba(255,255,255,.95)";
      x.fillRect(sx - 38, base - 42, 76, 42);
      x.fillStyle = "rgba(110,190,255,.65)";
      x.fillRect(sx - 38, base - 42, 76, 5);
      if (i % 3 === 0) {
        x.fillStyle = "rgba(225,247,255,.96)";
        x.fillRect(sx - 25, base - 110, 50, 62);
        x.strokeStyle = "rgba(60,170,255,.92)";
        x.lineWidth = 3;
        x.strokeRect(sx - 25, base - 110, 50, 62);
        x.fillStyle = "rgba(40,150,245,.92)";
        x.beginPath(); x.ellipse(sx, base - 78, 12, 16, 0, 0, Math.PI * 2); x.fill();
      } else if (i % 3 === 1) {
        const gg = x.createRadialGradient(sx, base - 92, 2, sx, base - 92, 46);
        gg.addColorStop(0, "rgba(255,255,255,1)");
        gg.addColorStop(0.4, "rgba(160,232,255,.85)");
        gg.addColorStop(1, "rgba(150,230,255,0)");
        x.fillStyle = gg;
        x.fillRect(sx - 52, base - 144, 104, 104);
        x.fillStyle = "rgba(255,255,255,.96)";
        x.beginPath(); x.ellipse(sx, base - 92, 13, 17, 0, 0, Math.PI * 2); x.fill();
      } else {
        const gg = x.createLinearGradient(sx, base - 190, sx, base - 48);
        gg.addColorStop(0, "rgba(170,240,255,.15)");
        gg.addColorStop(1, "rgba(170,240,255,.85)");
        x.fillStyle = gg;
        x.fillRect(sx - 30, base - 190, 60, 142);
        x.strokeStyle = "rgba(255,255,255,.95)";
        x.lineWidth = 2.5;
        x.strokeRect(sx - 30, base - 190, 60, 142);
        x.fillStyle = "rgba(255,255,255,.9)";
        for (let k = 0; k < 4; k++) x.fillRect(sx - 20, base - 172 + k * 20, 26 + r() * 12, 4);
      }
    });
    // 斜向玻璃反光
    x.fillStyle = "rgba(255,255,255,.18)";
    [[120, 0, 330, 0, 170, Ht, -40, Ht], [520, 0, 700, 0, 540, Ht, 360, Ht],
     [860, 0, 990, 0, 900, Ht, 770, Ht]].forEach((a) => {
      x.beginPath(); x.moveTo(a[0], a[1]); x.lineTo(a[2], a[3]); x.lineTo(a[4], a[5]);
      x.lineTo(a[6], a[7]); x.closePath(); x.fill();
    });
    x.fillStyle = "rgba(255,255,255,.96)";
    for (let i = 0; i <= 4; i++) x.fillRect(i * Wd / 4 - 3.5, 0, 7, Ht);
    x.fillStyle = "rgba(255,255,255,.98)";
    x.fillRect(0, 0, Wd, 10);
    x.fillRect(0, Ht - 14, Wd, 14);
    x.fillStyle = "rgba(60,120,200,.35)";
    x.fillRect(0, 10, Wd, 3);
    return mkTex(c, [1, 1]);
  })();
  const AO_TEX = (function () {
    const c = cv(256, 256), x = c.getContext("2d");
    x.shadowColor = "rgba(70,90,160,.6)";
    x.shadowBlur = 34;
    x.shadowOffsetX = 1000;
    x.fillStyle = "#000";
    x.fillRect(58 - 1000, 58, 140, 140);
    const t = new T.CanvasTexture(c);
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    return t;
  })();
  const TREE_AO = radialTex("rgba(60,90,150,.5)", "rgba(60,90,150,0)", 0.1);
  const glowTex = radialTex("rgba(110,150,255,.85)", "rgba(110,150,255,0)");
  const flowTex = (function () {
    const c = cv(256, 16), x = c.getContext("2d");
    const g = x.createLinearGradient(0, 0, 256, 0);
    g.addColorStop(0, "rgba(150,225,255,0)");
    g.addColorStop(0.5, "rgba(150,225,255,.95)");
    g.addColorStop(1, "rgba(150,225,255,0)");
    x.fillStyle = g;
    x.fillRect(0, 0, 256, 16);
    const t = new T.CanvasTexture(c);
    t.wrapS = t.wrapT = T.RepeatWrapping;
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    return t;
  })();

  // ------------------------------------------------------------ 材质 -
  const M = {
    wall: new T.MeshStandardMaterial({ map: wallTex, roughness: 0.52, metalness: 0.03, envMapIntensity: 0.35 }),
    roof: new T.MeshStandardMaterial({ color: 0xf0f4ff, roughness: 0.5, envMapIntensity: 0.55 }),
    base: new T.MeshStandardMaterial({ color: 0xdfe7fa, roughness: 0.58, envMapIntensity: 0.4 }),
    grassTop: new T.MeshStandardMaterial({ map: grassTex, color: 0xffffff, roughness: 0.95 }),
    door: new T.MeshStandardMaterial({ color: 0xd8f3ff, emissive: 0x6fcfff, emissiveIntensity: 0.85,
                                       roughness: 0.2, envMapIntensity: 1 }),
    sky: new T.MeshStandardMaterial({ color: 0x86c4fb, emissive: 0x4aa0f0, emissiveIntensity: 0.4,
                                      roughness: 0.15, envMapIntensity: 1.2 }),
    purple: new T.MeshStandardMaterial({ color: 0xcfd6dd, metalness: 0.9, roughness: 0.25 }),
    lamp: new T.MeshStandardMaterial({ color: 0x8a9cc4, roughness: 0.5, metalness: 0.3 }),
    lampLight: new T.MeshBasicMaterial({ color: 0xfff4d8 }),
  };
  const glassCache = {};
  function glass(h) {
    const k = h.toFixed(2);
    if (glassCache[k]) return glassCache[k];
    const t = glassBase.clone();
    t.needsUpdate = true;
    t.wrapS = t.wrapT = T.RepeatWrapping;
    t.repeat.set(1 / (h * 2), 1 / h);
    const m = new T.MeshStandardMaterial({ map: t, emissiveMap: t, emissive: 0x5a95ff, emissiveIntensity: 0.2,
                                           roughness: 0.18, metalness: 0.08, envMapIntensity: 0.8, color: 0xcfe2ff });
    glassCache[k] = m;
    return m;
  }

  const root = new T.Group();
  scene.add(root);

  // ------------------------------------------------------------ 地面与淡出 -
  (function ground() {
    const geo = new T.PlaneGeometry(200, 160);
    const m = new T.Mesh(geo, new T.MeshStandardMaterial({ map: groundTex, roughness: 0.78, envMapIntensity: 0.3 }));
    m.rotation.x = -Math.PI / 2;
    m.receiveShadow = true;
    root.add(m);
    // 边缘淡出到背景色，让园区像浮在浅蓝紫背景上
    const c = cv(512, 512), x = c.getContext("2d");
    const g = x.createRadialGradient(256, 256, 0, 256, 256, 256);
    g.addColorStop(0, "rgba(238,240,242,0)");
    g.addColorStop(0.46, "rgba(238,240,242,0)");
    g.addColorStop(0.6, "rgba(238,240,242,.55)");
    g.addColorStop(0.72, "rgba(238,240,242,1)");
    g.addColorStop(1, "rgba(238,240,242,1)");
    x.fillStyle = g;
    x.fillRect(0, 0, 512, 512);
    const t = new T.CanvasTexture(c);
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    const fade = new T.Mesh(new T.PlaneGeometry(200, 160),
      new T.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, toneMapped: false }));
    fade.rotation.x = -Math.PI / 2;
    fade.position.y = 0.03;
    fade.renderOrder = 5;
    root.add(fade);
  })();

  // ------------------------------------------------------------ 植物登记 -
  const treeList = [], pendingShrub = [];
  function regShrub(obj, x, y, z, s) { pendingShrub.push({ o: obj, x, y, z, s, t: 0 }); }
  function regFlower(obj, x, y, z, s, c) { pendingShrub.push({ o: obj, x, y, z, s, t: 1, c }); }
  function planterBox(parent, x, z, w, d, y, rot, seed, dense) {
    const g = new T.Group();
    g.position.set(x, y, z);
    g.rotation.y = rot || 0;
    parent.add(g);
    slab(g, w + 0.5, d + 0.5, 0.34, 0, 0, 0, M.wall, 0.35, 0.06);
    slab(g, w + 0.1, d + 0.1, 0.12, 0, 0.3, 0, M.grassTop, 0.3, 0.02);
    const r = rng(seed || 5), n = Math.max(4, Math.round(w * d * (dense || 1.6)));
    for (let i = 0; i < n; i++) {
      const px = (r() - 0.5) * (w - 0.3), pz = (r() - 0.5) * (d - 0.3);
      if (r() > 0.42) regShrub(g, px, 0.5, pz, 0.5 + r() * 0.45);
      else regFlower(g, px, 0.55, pz, 0.7 + r() * 0.7, Math.floor(r() * 4));
    }
    return g;
  }

  // ------------------------------------------------------------ 中央广场 -
  const waterU = { uTime: { value: 0 } };
  const dropAnim = { root: null, rings: [], minis: [], pts: null };
  (function plaza() {
    const plaza = new T.Group();
    plaza.position.set(PL.x, 0, PL.z);
    root.add(plaza);
    const cyl = (r, h, y, mat, seg) => {
      const m = new T.Mesh(new T.CylinderGeometry(r, r, h, seg || 96), mat);
      m.position.y = y + h / 2;
      m.castShadow = m.receiveShadow = true;
      plaza.add(m);
      return m;
    };
    const tileMat = new T.MeshStandardMaterial({ map: groundTex.clone(), color: 0xf4f8ff, roughness: 0.6,
                                                  envMapIntensity: 0.4 });
    tileMat.map.needsUpdate = true;
    tileMat.map.repeat.set(1.6, 1.6);
    cyl(9.8, 0.14, 0, tileMat);
    cyl(7.6, 0.08, 0.14, new T.MeshStandardMaterial({ color: 0xd6e6fb, roughness: 0.55 }));
    const ringMat = (c, o) => new T.MeshBasicMaterial({ color: c, transparent: true, opacity: o,
                                                       side: T.DoubleSide, depthWrite: false });
    [[9.2, 9.36, 0.95, 0x7fdcff], [7.5, 7.62, 0.8, 0x9fe6ff], [6.0, 6.1, 0.8, 0x8f9bff]].forEach((a, i) => {
      const r = new T.Mesh(new T.RingGeometry(a[0], a[1], 128), ringMat(a[3], a[2]));
      r.rotation.x = -Math.PI / 2;
      r.position.y = 0.235 + i * 0.01;
      plaza.add(r);
    });
    for (let i = 0; i < 3; i++) {
      const r = 9.8 + 0.5 + i * 0.5;
      const m = new T.Mesh(new T.CylinderGeometry(r, r, 0.14, 64, 1, false, Math.PI - 0.46, 0.92), M.base);
      m.position.y = 0.14 - i * 0.045;
      m.receiveShadow = true;
      plaza.add(m);
    }
    // 弧形花池
    const gaps = [-1.87, -0.97, 0, 0.93, 1.87, Math.PI], half = 0.26;
    const sorted = gaps.slice().sort((a, b) => a - b), segs = [];
    for (let i = 0; i < sorted.length - 1; i++) segs.push([sorted[i] + half, sorted[i + 1] - half]);
    segs.push([-Math.PI + half, sorted[0] - half]);
    segs.forEach((sg, si) => {
      const mk = (R0, R1, a0, a1) => {
        const pts = [], N = Math.max(6, Math.ceil((a1 - a0) / 0.06));
        for (let k = 0; k <= N; k++) { const t = a0 + (a1 - a0) * k / N; pts.push([R1 * Math.sin(t), R1 * Math.cos(t)]); }
        for (let k = N; k >= 0; k--) { const t = a0 + (a1 - a0) * k / N; pts.push([R0 * Math.sin(t), R0 * Math.cos(t)]); }
        return pts;
      };
      add(plaza, extrudeGeo(polyShape(mk(6.7, 7.6, sg[0], sg[1])), 0.7, 0.07), M.wall, 0, 0.14, 0);
      add(plaza, extrudeGeo(polyShape(mk(6.9, 7.4, sg[0] + 0.015, sg[1] - 0.015)), 0.14, 0.02),
          M.grassTop, 0, 0.8, 0);
      const len = (sg[1] - sg[0]) * 7.1, cnt = Math.floor(len / 0.8), r = rng(si * 17 + 3);
      for (let k = 0; k <= cnt; k++) {
        const t = sg[0] + (sg[1] - sg[0]) * (k + 0.5) / (cnt + 1);
        const px = 7.15 * Math.sin(t), pz = 7.15 * Math.cos(t);
        if (r() > 0.4) regShrub(plaza, px + (r() - 0.5) * 0.2, 0.95, pz + (r() - 0.5) * 0.2, 0.6 + r() * 0.35);
        regFlower(plaza, px + (r() - 0.5) * 0.4, 1.0, pz + (r() - 0.5) * 0.4, 0.8 + r() * 0.7, Math.floor(r() * 4));
        if (r() > 0.3) regFlower(plaza, px + (r() - 0.5) * 0.4, 1.0, pz + (r() - 0.5) * 0.4, 0.7 + r() * 0.6, Math.floor(r() * 4));
      }
    });
    // 水池底座
    cyl(5.0, 0.6, 0.14, M.wall, 96);
    const rim = new T.Mesh(new T.TorusGeometry(4.55, 0.24, 14, 128), M.wall);
    rim.rotation.x = Math.PI / 2;
    rim.position.y = 0.74;
    rim.castShadow = true;
    plaza.add(rim);
    const waterMat = new T.ShaderMaterial({
      uniforms: waterU,
      vertexShader: "varying vec2 vUv;void main(){vUv=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
      fragmentShader: "uniform float uTime;varying vec2 vUv;void main(){vec2 p=vUv-.5;float r=length(p)*2.;" +
        "vec3 c1=vec3(.70,.93,1.),c2=vec3(.28,.66,.97);vec3 col=mix(c1,c2,smoothstep(0.,1.,r));" +
        "float a=sin(r*46.-uTime*2.4)*.5+.5;a*=smoothstep(1.,.12,r);float b=sin(r*24.-uTime*1.4+1.)*.5+.5;b*=smoothstep(1.,.3,r);" +
        "float w=sin(p.x*18.+uTime*1.2)*sin(p.y*16.-uTime*1.0)*.5+.5;" +
        "col+=vec3(.55,.9,1.)*(a*.2+b*.12+w*.06);col+=vec3(.7,.95,1.)*smoothstep(.6,0.,r)*.28;" +
        "col=mix(col,vec3(.96,.99,1.),smoothstep(.93,1.,r));gl_FragColor=vec4(col,1.);}",
    });
    const water = new T.Mesh(new T.CircleGeometry(4.35, 96), waterMat);
    water.rotation.x = -Math.PI / 2;
    water.position.y = 0.745;
    plaza.add(water);
    // 大水珠（水展主题核心，也作为行业门户的「灵感水晶」）
    const D = new T.Group();
    D.position.set(0, 5.4, 0);
    plaza.add(D);
    dropAnim.root = D;
    const R = 3.0, H = 3.7;
    function dropGeo(r, h) {
      const pts = [], N = 96;
      for (let i = 0; i <= N; i++) {
        const t = (1 - i / N) * Math.PI;
        const x = Math.sin(t) * Math.sin(t / 2);
        pts.push(new T.Vector2(Math.max(x, 0.0001) * r, Math.cos(t) * h));
      }
      return new T.LatheGeometry(pts, 72);
    }
    const dg = dropGeo(R, H);
    const vsh = "varying vec3 vN;varying vec3 vV;varying vec3 vP;void main(){vec4 mv=modelViewMatrix*vec4(position,1.);" +
      "vN=normalize(normalMatrix*normal);vV=-mv.xyz;vP=position;gl_Position=projectionMatrix*mv;}";
    const dropU = { uTime: waterU.uTime };
    const backMat = new T.ShaderMaterial({
      uniforms: dropU, transparent: true, depthWrite: false, side: T.BackSide, vertexShader: vsh,
      fragmentShader: "uniform float uTime;varying vec3 vN;varying vec3 vV;varying vec3 vP;void main(){vec3 n=normalize(vN),v=normalize(vV);" +
        "float ndv=abs(dot(n,v));float g=clamp((vP.y+3.7)/7.4,0.,1.);" +
        "vec3 col=mix(vec3(.16,.52,.95),vec3(.55,.86,1.),g);col=mix(col,vec3(.82,.96,1.),pow(1.-ndv,3.)*.6);" +
        "float c=sin(vP.y*4.-uTime*1.2+vP.x*2.5)*.5+.5;col+=vec3(.15,.2,.2)*c*.4;gl_FragColor=vec4(col,.46+(1.-ndv)*.16);}",
    });
    const frontMat = new T.ShaderMaterial({
      uniforms: dropU, transparent: true, depthWrite: false, side: T.FrontSide, vertexShader: vsh,
      fragmentShader: "uniform float uTime;varying vec3 vN;varying vec3 vV;varying vec3 vP;void main(){vec3 n=normalize(vN),v=normalize(vV);" +
        "float ndv=clamp(dot(n,v),0.,1.);float fr=pow(1.-ndv,2.3);float g=clamp((vP.y+3.7)/7.4,0.,1.);" +
        "float sp=pow(max(dot(n,normalize(normalize(vec3(-.55,.75,.5))+v)),0.),70.);" +
        "float sp2=pow(max(dot(n,normalize(normalize(vec3(.65,.25,.6))+v)),0.),45.)*.55;" +
        "float sp3=pow(max(dot(n,normalize(normalize(vec3(-.2,-.8,.5))+v)),0.),30.)*.35;" +
        "vec3 tint=mix(vec3(.30,.68,.98),vec3(.66,.92,1.),g);" +
        "vec3 col=mix(tint,vec3(.9,.98,1.),fr*.85)+vec3(1.)*(sp*1.3+sp2+sp3);" +
        "col=mix(col,vec3(.72,.62,1.),pow(fr,3.)*.28);" +
        "float c=sin(vP.y*5.-uTime*1.5+vP.x*3.)*.5+.5;" +
        "float a=.10+fr*.66+sp+sp2*.8+sp3*.6+c*.025;gl_FragColor=vec4(col,clamp(a,0.,1.));}",
    });
    const back = new T.Mesh(dg, backMat); back.renderOrder = 10; D.add(back);
    const shell = new T.Mesh(dg, frontMat); shell.renderOrder = 12; D.add(shell);
    const core = new T.Mesh(dropGeo(R * 0.36, H * 0.36), new T.MeshBasicMaterial({ color: 0xbff2ff }));
    core.position.y = -0.9; D.add(core);
    const core2 = new T.Mesh(dropGeo(R * 0.18, H * 0.18), new T.MeshBasicMaterial({ color: 0xffffff }));
    core2.position.y = -0.9; D.add(core2);
    const halo = new T.Sprite(new T.SpriteMaterial({
      map: radialTex("rgba(120,215,255,.8)", "rgba(120,215,255,0)"), transparent: true, depthWrite: false,
      blending: T.AdditiveBlending, opacity: 0.55,
    }));
    halo.scale.set(12, 12, 1);
    halo.position.y = -0.3;
    D.add(halo);
    const ringM1 = new T.MeshBasicMaterial({ color: 0xeaf6fb, transparent: true, opacity: 0.9 });
    const ringM2 = new T.MeshBasicMaterial({ color: 0xdfe8ee, transparent: true, opacity: 0.9 });
    [[3.9, 0.035, ringM1, [1.25, 0, 0.35]], [3.4, 0.03, ringM2, [1.0, 0, -0.5]]].forEach((a) => {
      const t = new T.Mesh(new T.TorusGeometry(a[0], a[1], 8, 160), a[2]);
      t.rotation.set(...a[3]);
      D.add(t);
      dropAnim.rings.push(t);
    });
    const mg = dropGeo(0.5, 0.72);
    const mm = new T.MeshPhysicalMaterial({ color: 0xcdeeff, metalness: 0, roughness: 0.04, transparent: true,
                                            opacity: 0.78, clearcoat: 1, envMapIntensity: 2.2, emissive: 0x4fb8ff,
                                            emissiveIntensity: 0.25 });
    for (let i = 0; i < 5; i++) {
      const s = new T.Mesh(mg, mm);
      s.userData = { a: i / 5 * Math.PI * 2, r: 4.5 + (i % 2) * 0.5, y: -1.8 + i * 1.15, sp: 0.35 + i * 0.05,
                     sc: 0.7 + ((i * 3) % 4) * 0.18 };
      D.add(s);
      dropAnim.minis.push(s);
    }
    // 气泡 / 水汽粒子
    const N = small ? 36 : 70, pos = new Float32Array(N * 3), meta = [];
    for (let i = 0; i < N; i++) {
      meta.push({ a: Math.random() * 6.28, r: 3.2 + Math.random() * 1.6, y: Math.random(),
                  sp: 0.06 + Math.random() * 0.08, w: (Math.random() - 0.5) * 0.8 });
    }
    const pg = new T.BufferGeometry();
    pg.setAttribute("position", new T.BufferAttribute(pos, 3));
    const pts = new T.Points(pg, new T.PointsMaterial({
      size: 0.5, map: radialTex("rgba(255,255,255,1)", "rgba(160,230,255,0)"), transparent: true,
      depthWrite: false, blending: T.AdditiveBlending, color: 0xbdeeff, opacity: 0.9, sizeAttenuation: true,
    }));
    pts.frustumCulled = false;
    plaza.add(pts);
    dropAnim.pts = { mesh: pts, meta, pos };
    const glowG = new T.Mesh(new T.CircleGeometry(7, 64), new T.MeshBasicMaterial({
      map: radialTex("rgba(110,210,255,.6)", "rgba(110,210,255,0)"), transparent: true, depthWrite: false,
      blending: T.AdditiveBlending,
    }));
    glowG.rotation.x = -Math.PI / 2;
    glowG.position.y = 0.27;
    plaza.add(glowG);
    const pl = new T.PointLight(0x7fd8ff, 16, 18, 2);
    pl.position.set(0, 3.2, 0);
    plaza.add(pl);
  })();

  // ------------------------------------------------------------ 展馆搭建 -
  const zones = [];
  function glowMat(Z, color) {
    const m = new T.MeshBasicMaterial({ color });
    Z.glows.push({ m, base: new T.Color(color) });
    return m;
  }
  function archGlow(g, Z, cx, y0, y1, w, z, rad) {
    const hw = w / 2, c = 0.55;
    tube(g, [[cx - hw, y0, z], [cx - hw, y1 - c, z], [cx - hw + c, y1, z], [cx + hw - c, y1, z],
             [cx + hw, y1 - c, z], [cx + hw, y0, z]], rad || 0.09, glowMat(Z, 0x4fd6ff));
  }
  function entranceRing(g, Z, x, z, y) {
    const r = new T.Mesh(new T.RingGeometry(0.6, 0.78, 48), glowMat(Z, 0x7fe9ff));
    r.rotation.x = -Math.PI / 2;
    r.position.set(x, y, z);
    g.add(r);
    const d = new T.Mesh(new T.CircleGeometry(0.58, 48), new T.MeshBasicMaterial({
      color: 0xbff6ff, transparent: true, opacity: 0.7, depthWrite: false }));
    d.rotation.x = -Math.PI / 2;
    d.position.set(x, y + 0.01, z);
    g.add(d);
  }
  function exhibitOut(g, Z, x, y, z, type) {
    bx(g, 0.9, 0.5, 0.9, x, y, z, M.wall);
    const mat = new T.MeshPhysicalMaterial({ color: 0xcfeaff, emissive: 0x59c1ff, emissiveIntensity: 0.5,
                                             roughness: 0.15, metalness: 0.2 });
    const m = type === 1 ? new T.Mesh(new T.SphereGeometry(0.38, 20, 16), mat)
      : type === 2 ? new T.Mesh(new T.OctahedronGeometry(0.42), mat)
        : new T.Mesh(new T.BoxGeometry(0.6, 0.6, 0.6), mat);
    m.position.set(x, y + 0.95, z);
    m.castShadow = true;
    g.add(m);
    (Z.spinners = Z.spinners || []).push(m);
  }
  function roofBox(g, w, h, d, x, y, z) { bx(g, w, h, d, x, y, z, M.roof); }

  const BUILD = {
    enterprise(Z) {
      const g = Z.inner;
      slab(g, 15.8, 12, 0.4, 0, 0, 0, M.base, 1.0);
      const F = [[-6.4, -3.9], [4.8, -3.9], [6.6, -2.0], [6.6, 2.6], [4.4, 4.3], [-4.8, 4.3], [-6.4, 2.7]];
      layer(g, F, 0.4, 2.5, glass(2.5));
      for (let x = -4.4; x <= 4.5; x += 1.55) bx(g, 0.12, 2.5, 0.14, x, 0.4, 4.34, M.wall);
      const U = [[-7.3, -4.5], [5.7, -4.5], [7.5, -2.3], [7.5, 2.5], [4.7, 5.1], [-3.6, 5.1], [-7.3, 2.3]];
      layer(g, U, 2.9, 0.7, M.wall, 0.05);
      layer(g, scalePts(U, 0.93), 3.6, 1.4, glass(1.4));
      loft(g, scalePts(U, 1.0), scalePts(U, 0.97), 5.0, 0.45, M.wall);
      loft(g, scalePts(U, 0.97), scalePts(U, 0.82, 0, -0.2), 5.45, 1.0, M.wall);
      const P = [[-4.3, -3], [3.3, -3], [4.9, -1.4], [4.9, 1.4], [3, 2.6], [-3.8, 2.6]];
      loft(g, scalePts(P, 1, 0, -0.3), scalePts(P, 0.78, 0.3, -0.3), 6.45, 0.9, M.wall);
      roofBox(g, 1.6, 0.5, 1, -2.2, 7.35, -1.6);
      roofBox(g, 1.1, 0.4, 0.9, 1.0, 7.35, -0.6);
      bx(g, 3.4, 2.4, 0.12, 0, 0.4, 4.4, M.door, false);
      archGlow(g, Z, 0, 0.42, 3.05, 3.8, 4.5);
      bx(g, 5.6, 0.08, 0.12, -3.6, 2.82, 5.0, M.purple, false);
      entranceRing(g, Z, 0, 5.2, 0.42);
      slab(g, 4.2, 1.1, 0.12, 0, 0.4, 5.35, M.wall, 0.2, 0.03);
      planterBox(g, -6.9, 5.6, 3.6, 2.0, 0, 0, 11);
      planterBox(g, 6.4, 5.3, 3.0, 1.8, 0, 0.1, 12);
      Z.roofY = 8.0;
      Z.entranceLocal = new T.Vector3(0, 1.4, Z.entrance + 0.6);
    },
    product(Z) {
      const g = Z.inner;
      slab(g, 22.6, 9.4, 0.4, 0, 0, 0, M.base, 1.0);
      bx(g, 19.4, 3.5, 6.4, 0, 0.4, -0.2, glass(3.5));
      for (let x = -9.4; x <= 9.5; x += 1.94) bx(g, 0.14, 3.5, 0.16, x, 0.4, 3.02, M.wall);
      slab(g, 21, 8, 0.45, 0, 3.9, -0.1, M.wall, 0.5, 0.08);
      slab(g, 19.4, 6.6, 0.16, 0, 4.35, -0.1, M.roof, 0.4, 0.03);
      [-1.7, 0, 1.7].forEach((z) => bx(g, 16.5, 0.07, 0.8, 0.8, 4.5, -0.1 + z, M.sky, false));
      roofBox(g, 1.4, 0.5, 1, 8.2, 4.5, -2.3);
      roofBox(g, 1.2, 0.4, 0.9, -3.4, 4.5, 2.0);
      slab(g, 5.0, 3, 0.3, -7.4, 3.2, 4.4, M.wall, 0.3, 0.05);
      bx(g, 0.18, 2.8, 0.18, -9.6, 0.4, 5.6, M.wall);
      bx(g, 0.18, 2.8, 0.18, -5.2, 0.4, 5.6, M.wall);
      bx(g, 3.8, 2.4, 0.1, -7.4, 0.4, 3.12, M.door, false);
      archGlow(g, Z, -7.4, 0.42, 3.0, 4.0, 5.9, 0.07);
      bx(g, 5.4, 0.08, 0.12, 4.4, 3.52, 3.1, M.purple, false);
      slab(g, 5.6, 1.5, 0.12, -7.4, 0.4, 6.2, M.wall, 0.2, 0.03);
      entranceRing(g, Z, -7.4, 7.0, 0.42);
      exhibitOut(g, Z, -1.2, 0.4, 5.6, 1);
      exhibitOut(g, Z, 3.0, 0.4, 5.8, 2);
      planterBox(g, 8.4, 5.9, 6.0, 1.7, 0, 0, 21);
      planterBox(g, -11.0, 3.2, 1.8, 3.2, 0, 0, 22);
      planterBox(g, -1.8, -5.2, 5.0, 1.4, 0, 0, 23);
      Z.roofY = 5.4;
      Z.entranceLocal = new T.Vector3(-7.4, 1.4, Z.entrance + 1.4);
    },
    tech(Z) {
      const g = Z.inner;
      slab(g, 15, 10.8, 0.4, 0, 0, 0, M.base, 1.0);
      bx(g, 10.4, 2.6, 6.8, -1.2, 0.4, -0.4, glass(2.6));
      for (let x = -6; x <= 3.8; x += 1.7) bx(g, 0.14, 2.6, 0.16, x, 0.4, 3.0, M.wall);
      slab(g, 12.2, 7, 2.5, 1.5, 3.0, -0.4, M.wall, 0.5, 0.08);
      bx(g, 9.0, 1.3, 0.1, 1.2, 3.6, 3.12, glass(1.3), false);
      bx(g, 0.1, 1.3, 4.8, 7.64, 3.6, -0.4, glass(1.3), false);
      slab(g, 7.2, 4.8, 1.7, 3.0, 5.5, -0.5, M.wall, 0.4, 0.08);
      bx(g, 5.0, 0.9, 0.1, 2.6, 6.0, 1.95, glass(0.9), false);
      slab(g, 7.8, 5.4, 0.25, 3.0, 7.2, -0.5, M.roof, 0.4, 0.04);
      roofBox(g, 1.4, 0.5, 1, 1.4, 7.45, -1.6);
      slab(g, 4.6, 3.2, 1.1, -5.6, 0.4, 3.6, M.wall, 0.4, 0.06);
      bx(g, 3.4, 0.7, 0.1, -5.6, 0.9, 5.22, glass(0.7), false);
      bx(g, 3.2, 2.2, 0.1, -1.2, 0.4, 3.1, M.door, false);
      archGlow(g, Z, -1.2, 0.45, 2.7, 3.4, 3.2, 0.07);
      bx(g, 5.6, 0.08, 0.12, -2.6, 2.95, 3.2, M.purple, false);
      entranceRing(g, Z, -1.2, 4.5, 0.42);
      const mk = (r, y) => {
        const t = new T.Mesh(new T.TorusGeometry(r, 0.05, 10, 64), glowMat(Z, 0x68e4ff));
        t.position.set(4.3, y, 3.8);
        t.rotation.x = Math.PI / 2;
        g.add(t);
        return t;
      };
      Z.rings = [mk(1.1, 1.5), mk(0.8, 1.1)];
      bx(g, 0.9, 0.3, 0.9, 4.3, 0.4, 3.8, M.wall);
      planterBox(g, 6.0, 4.3, 3.0, 2.0, 0, 0, 31);
      planterBox(g, -6.6, -4.3, 3.0, 1.8, 0, 0, 32);
      Z.roofY = 8.0;
      Z.entranceLocal = new T.Vector3(-1.2, 1.2, 4.6);
    },
    app(Z) {
      const g = Z.inner;
      slab(g, 16, 11.8, 0.4, 0, 0, 0, M.base, 1.0);
      const B1 = [[-7.2, -4.8], [7.2, -4.8], [7.2, 4.6], [-7.2, 4.6]];
      const T1 = [[-6.2, -4.2], [6.2, -4.2], [6.2, 4.6], [-6.2, 4.6]];
      loft(g, B1, T1, 0.4, 2.3, M.wall);
      bx(g, 6.6, 1.5, 0.1, 0, 0.8, 4.66, glass(1.5), false);
      bx(g, 5.4, 0.08, 0.12, 0, 0.55, 4.72, glowMat(Z, 0x4fd6ff), false);
      bx(g, 7.6, 0.08, 0.12, -2.2, 2.8, 4.72, M.purple, false);
      const B2 = rectPts(11, 7.2, 0, -0.3), T2 = rectPts(9.6, 6.4, 0, -0.3);
      loft(g, B2, T2, 2.7, 1.9, M.wall);
      bx(g, 8, 0.9, 0.1, 0, 3.35, 3.35, glass(0.9), false);
      loft(g, scalePts(B2, 0.62, 0, -0.1), scalePts(T2, 0.62, 0, -0.1), 4.6, 1.6, M.wall);
      bx(g, 5, 0.7, 0.1, 0, 5.1, 2.3, glass(0.7), false);
      slab(g, 8.6, 5.4, 0.25, 0, 6.2, -0.4, M.roof, 0.4, 0.04);
      bx(g, 11.6, 0.18, 1.6, 0, 2.7, 3.5, M.grassTop, false);
      bx(g, 9.4, 0.18, 1.4, 0, 4.6, 2.8, M.grassTop, false);
      for (let i = 0; i < 9; i++) {
        regShrub(g, -5.2 + i * 1.3, 2.95, 3.5 + (i % 2) * 0.3, 0.6 + (i % 3) * 0.15);
        regFlower(g, -5.2 + i * 1.3 + 0.4, 2.95, 3.6, 1, i % 4);
      }
      for (let i = 0; i < 7; i++) {
        regShrub(g, -4 + i * 1.3, 4.85, 2.8, 0.55);
        regFlower(g, -3.6 + i * 1.3, 4.85, 2.9, 1, i % 4);
      }
      entranceRing(g, Z, 0, 5.8, 0.42);
      exhibitOut(g, Z, -2.2, 0.4, 6.0, 2);
      planterBox(g, -8.6, 3.8, 2.6, 3.0, 0, 0, 41);
      planterBox(g, 8.6, 3.8, 2.6, 3.0, 0, 0, 42);
      Z.roofY = 7.0;
      Z.entranceLocal = new T.Vector3(0, 1.3, Z.entrance + 0.6);
    },
    event(Z) {
      const g = Z.inner;
      slab(g, 16, 10.6, 0.4, 0, 0, 0, M.base, 1.0);
      const arch = (R, hole) => {
        const s = new T.Shape();
        s.moveTo(-R, 0);
        s.absarc(0, 0, R, Math.PI, 0, true);
        if (hole) { s.lineTo(hole, 0); s.absarc(0, 0, hole, 0, Math.PI, false); }
        else s.lineTo(-R, 0);
        return s;
      };
      const SY = 0.68;
      const sh = new T.Mesh(new T.ExtrudeGeometry(arch(6.7), {
        depth: 7.8, bevelEnabled: true, bevelThickness: 0.1, bevelSize: 0.1, bevelSegments: 2, curveSegments: 48,
      }), M.wall);
      sh.scale.y = SY;
      sh.position.set(0, 0.4, -4.2);
      sh.castShadow = sh.receiveShadow = true;
      g.add(sh);
      const fr = new T.Mesh(new T.ExtrudeGeometry(arch(6.95, 5.8), {
        depth: 0.7, bevelEnabled: false, curveSegments: 48,
      }), M.roof);
      fr.scale.y = SY;
      fr.position.set(0, 0.4, 3.5);
      fr.castShadow = true;
      g.add(fr);
      for (let z = -3.0; z <= 1.8; z += 1.6) {
        const rib = new T.Mesh(new T.ExtrudeGeometry(arch(6.8, 6.3), {
          depth: 0.24, bevelEnabled: false, curveSegments: 48,
        }), M.roof);
        rib.scale.y = SY;
        rib.position.set(0, 0.4, z);
        rib.castShadow = true;
        g.add(rib);
      }
      const gs = new T.Shape();
      gs.moveTo(-5.85, 0);
      gs.absarc(0, 0, 5.85, Math.PI, 0, true);
      gs.closePath();
      const gg = new T.ShapeGeometry(gs, 48);
      {
        const p = gg.attributes.position, uv = gg.attributes.uv;
        for (let i = 0; i < p.count; i++) uv.setXY(i, p.getX(i), p.getY(i) * SY);
      }
      const front = new T.Mesh(gg, glass(3.0));
      front.scale.y = SY;
      front.position.set(0, 0.4, 4.0);
      g.add(front);
      for (let x = -5.2; x <= 5.3; x += 1.3) {
        const h = Math.sqrt(Math.max(0, 5.85 * 5.85 - x * x)) * SY;
        bx(g, 0.12, h, 0.16, x, 0.4, 4.06, M.wall);
      }
      bx(g, 3.6, 2.0, 0.1, 0, 0.4, 4.12, M.door, false);
      bx(g, 0.14, 2.0, 0.2, -1.85, 0.4, 4.16, M.wall);
      bx(g, 0.14, 2.0, 0.2, 1.85, 0.4, 4.16, M.wall);
      bx(g, 3.84, 0.16, 0.22, 0, 2.4, 4.16, M.wall);
      archGlow(g, Z, 0, 0.45, 2.2, 4.6, 4.5, 0.07);
      const mk = (r, y, s) => {
        const t = new T.Mesh(new T.TorusGeometry(r, 0.05, 10, 80), glowMat(Z, 0x7fe9ff));
        t.rotation.x = Math.PI / 2;
        t.position.set(0, y, 3.0);
        t.scale.set(1, 1, s);
        g.add(t);
        return t;
      };
      Z.rings = [mk(1.9, 2.6, 0.5), mk(1.5, 2.1, 0.5)];
      entranceRing(g, Z, 0, 5.4, 0.42);
      slab(g, 4.2, 1.2, 0.12, 0, 0.4, 5.0, M.wall, 0.2, 0.03);
      planterBox(g, -6.4, 3.9, 3.0, 2.8, 0, 0, 51);
      planterBox(g, 6.4, 3.9, 3.0, 2.8, 0, 0, 52);
      Z.roofY = 5.3;
      Z.entranceLocal = new T.Vector3(0, 1.3, Z.entrance + 0.5);
    },
  };

  zonesData.forEach((cat, i) => {
    const L = LAYOUT[i];
    const Z = {
      index: i, cat, x: L.x, z: L.z, rot: L.rot, kind: L.kind, entrance: L.entrance,
      glows: [], rings: [], hover: 0, group: new T.Group(), inner: new T.Group(),
    };
    Z.group.position.set(Z.x, 0, Z.z);
    Z.group.rotation.y = Z.rot;
    Z.group.scale.setScalar(1.12);
    Z.group.add(Z.inner);
    root.add(Z.group);
    zones.push(Z);
    BUILD[L.kind](Z);
    const hm = new T.Mesh(new T.BoxGeometry(L.hit[0], L.hit[1], L.hit[2]),
                          new T.MeshBasicMaterial({ visible: false }));
    hm.position.y = L.hit[1] / 2;
    hm.userData.zone = i;
    Z.inner.add(hm);
    Z.hitMesh = hm;
    const gp = new T.Mesh(new T.PlaneGeometry(L.hit[0] * 1.7, L.hit[2] * 1.7),
      new T.MeshBasicMaterial({ map: glowTex, transparent: true, opacity: 0, depthWrite: false,
                                blending: T.AdditiveBlending }));
    gp.rotation.x = -Math.PI / 2;
    gp.position.set(L.x, 0.06, L.z);
    gp.rotation.z = -L.rot;
    root.add(gp);
    Z.glowPlane = gp;
    const ao = new T.Mesh(new T.PlaneGeometry(L.hit[0] * 1.6, L.hit[2] * 1.7),
      new T.MeshBasicMaterial({ map: AO_TEX, transparent: true, depthWrite: false, polygonOffset: true,
                                polygonOffsetFactor: -2 }));
    ao.rotation.x = -Math.PI / 2;
    ao.rotation.z = -L.rot;
    ao.position.set(L.x, 0.04, L.z + 0.4);
    root.add(ao);
  });
  root.updateMatrixWorld(true);
  zones.forEach((Z) => {
    Z.entranceWorld = Z.entranceLocal.clone();
    Z.inner.localToWorld(Z.entranceWorld);
    Z.labelWorld = new T.Vector3(0, Z.roofY + 0.9, 0);
    Z.inner.localToWorld(Z.labelWorld);
  });

  // ------------------------------------------------------------ 流光道路 -
  const pathCurves = [], flowTexs = [];
  function ribbon(curve, width, y, repeatLen) {
    const len = curve.getLength(), N = Math.max(30, Math.floor(len * 2.5));
    const pos = [], uv = [], idx = [];
    for (let i = 0; i <= N; i++) {
      const t = i / N, p = curve.getPointAt(t), tan = curve.getTangentAt(t);
      const nx = -tan.z, nz = tan.x, l = Math.hypot(nx, nz) || 1;
      const hx = nx / l * width / 2, hz = nz / l * width / 2;
      pos.push(p.x + hx, y, p.z + hz, p.x - hx, y, p.z - hz);
      const u = repeatLen ? t * len / repeatLen : 0;
      uv.push(u, 0, u, 1);
      if (i < N) {
        const a = 2 * i;
        idx.push(a, a + 1, a + 2, a + 1, a + 3, a + 2);
      }
    }
    const g = new T.BufferGeometry();
    g.setAttribute("position", new T.Float32BufferAttribute(pos, 3));
    g.setAttribute("uv", new T.Float32BufferAttribute(uv, 2));
    g.setIndex(idx);
    g.computeVertexNormals();
    return g;
  }
  function offsetCurve(c, o) {
    const pts = c.getSpacedPoints(60).map((p, i, arr) => {
      const n = arr[Math.min(i + 1, arr.length - 1)].clone().sub(arr[Math.max(i - 1, 0)]);
      const l = Math.hypot(n.x, n.z) || 1;
      return new T.Vector3(p.x - n.z / l * o, 0, p.z + n.x / l * o);
    });
    return new T.CatmullRomCurve3(pts);
  }
  (function paths() {
    const startsAngles = [-0.97, 0.93, -1.87, 1.87, Math.PI];
    const starts = [];
    for (let i = 0; i < zoneCount; i++) {
      const a = startsAngles[i];
      starts.push(new T.Vector3(PL.x + Math.sin(a) * 9.8, 0, PL.z + Math.cos(a) * 9.8));
    }
    const list = [];
    zones.forEach((Z, i) => {
      const s = starts[i], e = new T.Vector3(Z.entranceWorld.x, 0, Z.entranceWorld.z + 1.2);
      const mid = s.clone().lerp(e, 0.5), d = e.clone().sub(s);
      const perp = new T.Vector3(-d.z, 0, d.x).normalize();
      const bend = [1, -1, 1, -1, 0][i] * d.length() * 0.14;
      list.push(new T.CatmullRomCurve3([
        s, s.clone().lerp(e, 0.3).addScaledVector(perp, bend * 0.7),
        mid.clone().addScaledVector(perp, bend),
        s.clone().lerp(e, 0.78).addScaledVector(perp, bend * 0.4), e,
      ]));
    });
    list.push(new T.CatmullRomCurve3([
      new T.Vector3(PL.x, 0, PL.z + 9.8), new T.Vector3(1, 0, 15),
      new T.Vector3(-1, 0, 21), new T.Vector3(0, 0, 27),
    ]));
    const baseMat = new T.MeshStandardMaterial({ color: 0xcddffb, roughness: 0.55, envMapIntensity: 0.45,
                                                 side: T.DoubleSide });
    const innerMat = new T.MeshStandardMaterial({ color: 0xe0ecff, roughness: 0.5, envMapIntensity: 0.45,
                                                  side: T.DoubleSide });
    const edgeMat = new T.MeshBasicMaterial({ color: 0x8fd8ff, side: T.DoubleSide, toneMapped: false });
    list.forEach((c) => {
      pathCurves.push(c);
      const b = new T.Mesh(ribbon(c, 3.6, 0.05, 0), baseMat);
      b.receiveShadow = true;
      root.add(b);
      const b2 = new T.Mesh(ribbon(c, 2.6, 0.06, 0), innerMat);
      b2.receiveShadow = true;
      root.add(b2);
      [-1.8, 1.8].forEach((o) => root.add(new T.Mesh(ribbon(offsetCurve(c, o), 0.14, 0.075, 0), edgeMat)));
      const ft = flowTex.clone();
      ft.needsUpdate = true;
      const fm = new T.MeshBasicMaterial({ map: ft, transparent: true, depthWrite: false, side: T.DoubleSide });
      root.add(new T.Mesh(ribbon(c, 0.5, 0.09, 7), fm));
      flowTexs.push(ft);
    });
    zones.forEach((Z) => {
      const pad = new T.Mesh(new T.CylinderGeometry(3.4, 3.4, 0.07, 64), baseMat);
      pad.position.set(Z.entranceWorld.x, 0.04, Z.entranceWorld.z + 0.9);
      pad.receiveShadow = true;
      root.add(pad);
    });
  })();

  // ------------------------------------------------------------ 灯柱 -
  (function lamps() {
    const spots = [];
    pathCurves.forEach((c) => {
      const N = Math.floor(c.getLength() / 9);
      for (let k = 1; k <= N; k++) {
        const t = k / (N + 1), p = c.getPointAt(t), tan = c.getTangentAt(t);
        const side = (k % 2 ? 1 : -1) * 2.5;
        spots.push([p.x - tan.z * side, p.z + tan.x * side]);
      }
    });
    if (!spots.length) return;
    const post = new T.InstancedMesh(new T.CylinderGeometry(0.06, 0.08, 1.2, 8).translate(0, 0.6, 0),
                                     M.lamp, spots.length);
    const bulb = new T.InstancedMesh(new T.SphereGeometry(0.17, 12, 10), M.lampLight, spots.length);
    const d = new T.Object3D();
    spots.forEach((s, i) => {
      d.position.set(s[0], 0.05, s[1]);
      d.updateMatrix();
      post.setMatrixAt(i, d.matrix);
      d.position.set(s[0], 1.28, s[1]);
      d.updateMatrix();
      bulb.setMatrixAt(i, d.matrix);
    });
    post.castShadow = true;
    root.add(post, bulb);
  })();

  // ------------------------------------------------------------ 树木/花坛 -
  (function treesLayout() {
    const r = rng(20261);
    const avoid = [[PL.x, PL.z, 13.4], [-17, 10, 12.5], [-14.4, 17, 8], [17, 11, 15.5], [9.5, 17, 7],
                   [-20, -9, 12.5], [-16, -3, 6], [20, -9, 12.5], [16, -3, 6], [0, -19, 12], [0, -12, 5],
                   [-24, -1, 4], [24, -1, 4]];
    const sample = [];
    pathCurves.forEach((c) => c.getSpacedPoints(60).forEach((p) => sample.push(p)));
    const placed = [];
    function ok(x, z, rad) {
      if (Math.pow(Math.abs(x) / 36, 2.6) + Math.pow(Math.abs(z) / 28, 2.6) > 1) return false;
      for (const a of avoid) if (Math.hypot(x - a[0], z - a[1]) < a[2] + rad * 0.3) return false;
      for (const p of sample) if (Math.hypot(x - p.x, z - p.z) < 3.1 + rad * 0.5) return false;
      for (const p of placed) if (Math.hypot(x - p[0], z - p[1]) < p[2] + rad + 0.6) return false;
      return true;
    }
    const goal = small ? STYLE.trees.mobile : STYLE.trees.desktop;
    let tries = 0;
    while (treeList.length < goal && tries < 8000) {
      tries++;
      const x = (r() * 2 - 1) * 36, z = (r() * 2 - 1) * 28, s = 0.55 + r() * 0.35;
      if (!ok(x, z, s * 1.5)) continue;
      placed.push([x, z, s * 1.5]);
      treeList.push({ x, z, s, r: r() * 6.28, k: r() > 0.7 ? 1 : 0 });
    }
    let k = 0;
    tries = 0;
    while (k < 9 && tries < 3000) {
      tries++;
      const x = (r() * 2 - 1) * 33, z = (r() * 2 - 1) * 25;
      if (!ok(x, z, 2.2)) continue;
      placed.push([x, z, 2.2]);
      k++;
      planterBox(root, x, z, 2.6 + r() * 1.4, 1.6 + r() * 1.0, 0, r() * 3, 60 + k);
    }
  })();

  function blobGeo(r, cx, cy, cz, seed, detail) {
    const g = new T.IcosahedronGeometry(r, detail === undefined ? 1 : detail);
    const p = g.attributes.position;
    for (let i = 0; i < p.count; i++) {
      const x = p.getX(i), y = p.getY(i), z = p.getZ(i);
      const hh = Math.sin(x * 12.9898 + y * 78.233 + z * 37.719 + seed * 3.1) * 43758.5453;
      const h = hh - Math.floor(hh);
      const f = 1 + (h - 0.5) * 0.3, l = Math.hypot(x, y, z) || 1;
      const nx = x / l, ny = y / l, nz = z / l;
      p.setXYZ(i, cx + nx * r * f, cy + ny * r * f * (ny < 0 ? 0.78 : 1), cz + nz * r * f);
    }
    g.computeVertexNormals();
    return g;
  }
  function mergeGeos(list) {
    let n = 0;
    list.forEach((g) => { n += g.attributes.position.count; });
    const pos = new Float32Array(n * 3), nor = new Float32Array(n * 3);
    let o = 0;
    list.forEach((g) => {
      pos.set(g.attributes.position.array, o * 3);
      nor.set(g.attributes.normal.array, o * 3);
      o += g.attributes.position.count;
    });
    const m = new T.BufferGeometry();
    m.setAttribute("position", new T.BufferAttribute(pos, 3));
    m.setAttribute("normal", new T.BufferAttribute(nor, 3));
    return m;
  }
  function buildPlants() {
    root.updateMatrixWorld(true);
    const v = new T.Vector3();
    const shrubList = [], flowerList = [];
    pendingShrub.forEach((p) => {
      v.set(p.x, p.y, p.z);
      p.o.localToWorld(v);
      const sc = p.o.matrixWorld.getMaxScaleOnAxis();
      (p.t ? flowerList : shrubList).push({ x: v.x, y: v.y, z: v.z, s: p.s * sc, c: p.c || 0, src: p });
    });
    const dummy = new T.Object3D(), col = new T.Color();
    plantRefs.shrubList = shrubList;
    plantRefs.flowerList = flowerList;
    if (treeList.length) {
      const trunk = new T.InstancedMesh(
        new T.CylinderGeometry(0.15, 0.26, 2.4, 7).translate(0, 1.2, 0),
        new T.MeshStandardMaterial({ color: 0x9d8a74, roughness: 0.82 }), treeList.length);
      const canopyGeo = mergeGeos([
        blobGeo(1.7, 0, 3.9, 0, 1), blobGeo(1.25, 1.35, 3.3, 0.5, 2), blobGeo(1.2, -1.25, 3.5, -0.4, 3),
        blobGeo(1.1, 0.3, 3.2, -1.3, 4), blobGeo(1.05, -0.5, 3.0, 1.2, 5), blobGeo(1.0, 0.9, 4.6, -0.4, 6),
        blobGeo(0.95, -0.9, 4.7, 0.5, 7), blobGeo(0.85, 0.1, 5.4, 0.1, 8),
      ]);
      const canopy = new T.InstancedMesh(canopyGeo,
        new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.86, envMapIntensity: 0.35 }), treeList.length);
      const ao = new T.InstancedMesh(new T.PlaneGeometry(1, 1).rotateX(-Math.PI / 2),
        new T.MeshBasicMaterial({ map: TREE_AO, transparent: true, depthWrite: false, polygonOffset: true,
                                  polygonOffsetFactor: -2 }), treeList.length);
      treeList.forEach((t, i) => {
        dummy.position.set(t.x, 0, t.z);
        dummy.rotation.set(0, t.r, 0);
        dummy.scale.setScalar(t.s);
        dummy.updateMatrix();
        trunk.setMatrixAt(i, dummy.matrix);
        dummy.scale.set(t.s, t.s * (0.95 + 0.15 * ((i * 7) % 3) / 2), t.s);
        dummy.updateMatrix();
        canopy.setMatrixAt(i, dummy.matrix);
        col.set(GREENS[i % GREENS.length]);
        canopy.setColorAt(i, col);
        dummy.position.set(t.x, 0.05, t.z);
        dummy.rotation.set(0, 0, 0);
        dummy.scale.setScalar(t.s * 4.6);
        dummy.updateMatrix();
        ao.setMatrixAt(i, dummy.matrix);
      });
      trunk.castShadow = true;
      canopy.castShadow = true;
      plantRefs.trunk = trunk;
      plantRefs.canopy = canopy;
      canopy.receiveShadow = true;
      if (canopy.instanceColor) canopy.instanceColor.needsUpdate = true;
      root.add(trunk, canopy, ao);
    }
    if (shrubList.length) {
      const im = new T.InstancedMesh(blobGeo(0.62, 0, 0.32, 0, 4),
        new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9 }), shrubList.length);
      shrubList.forEach((s, i) => {
        dummy.position.set(s.x, s.y, s.z);
        dummy.rotation.set(0, i * 1.7, 0);
        dummy.scale.set(s.s * 1.5, s.s * 1.1, s.s * 1.5);
        dummy.updateMatrix();
        im.setMatrixAt(i, dummy.matrix);
        col.set(GREENS[(i + 1) % GREENS.length]).multiplyScalar(0.9 + ((i * 37) % 10) / 50);
        im.setColorAt(i, col);
      });
      im.castShadow = true;
      im.receiveShadow = true;
      if (im.instanceColor) im.instanceColor.needsUpdate = true;
      plantRefs.shrub = im;
      root.add(im);
    }
    if (flowerList.length) {
      const im = new T.InstancedMesh(new T.IcosahedronGeometry(0.22, 1),
        new T.MeshStandardMaterial({ color: 0xffffff, roughness: 0.6 }), flowerList.length);
      flowerList.forEach((s, i) => {
        dummy.position.set(s.x, s.y + 0.12, s.z);
        dummy.rotation.set(0, i, 0);
        dummy.scale.set(s.s * 1.1, s.s * 0.95, s.s * 1.1);
        dummy.updateMatrix();
        im.setMatrixAt(i, dummy.matrix);
        col.set(FLOWERS[s.c % FLOWERS.length]);
        im.setColorAt(i, col);
      });
      if (im.instanceColor) im.instanceColor.needsUpdate = true;
      plantRefs.flower = im;
      root.add(im);
    }
  }
  const plantRefs = { trunk: null, canopy: null, shrub: null, flower: null, shrubList: [], flowerList: [] };
  buildPlants();

  // ------------------------------------------------------------ 写实贴图 -
  // 只换「外观」：玻璃幕墙=渲染级立面贴图，白墙=铝板贴图，屋顶=卷材贴图，树木/花池=照片级贴片。
  // 点击热区、标签、卡片、相机等全部不动；任一贴图加载失败都静默保持原样。
  function loadTex(name) {
    return fetch(TEX.base + name, { credentials: "same-origin" })
      .then((r) => { if (!r.ok) throw new Error(name); return r.blob(); })
      .then((b) => new Promise((ok, bad) => {
        const img = new Image();
        img.onload = () => ok(img);
        img.onerror = () => bad(new Error(name));
        img.src = URL.createObjectURL(b);
      }));
  }
  function toTex(img) {
    const t = new T.Texture(img);
    if ("colorSpace" in t) t.colorSpace = T.SRGBColorSpace;
    t.anisotropy = Math.min(8, renderer.capabilities.getMaxAnisotropy());
    t.needsUpdate = true;
    t.userData.aspect = img.naturalHeight / img.naturalWidth;
    return t;
  }
  function tiled(t, sx, sy) {
    const c = t.clone();
    c.needsUpdate = true;
    c.wrapS = c.wrapT = T.RepeatWrapping;
    c.repeat.set(sx, sy);
    return c;
  }
  Promise.all([TEX.facade, TEX.tree, TEX.shrub, TEX.wall, TEX.roof].map((n) => loadTex(n).then(toTex)))
    .then(([fac, tree, shrub, wallT, roofT]) => {
      const ZERO = new T.Matrix4().makeScale(0, 0, 0);
      // 1) 玻璃幕墙
      Object.keys(glassCache).forEach((k) => {
        const h = Number(k), m = glassCache[k], t = tiled(fac, 1 / (h * 1.5), 1 / h);
        m.map = t;
        m.emissiveMap = t;
        m.emissive.set(0xffffff);
        m.emissiveIntensity = 0.24;
        m.color.set(0xffffff);
        m.roughness = 0.06;
        m.envMapIntensity = 0.55;
        m.needsUpdate = true;
      });
      // 2) 白墙 / 屋顶（侧面=铝板，朝上的面=屋面卷材）
      const wallM = new T.MeshPhysicalMaterial({ map: tiled(wallT, 1 / TEX.wallTile, 1 / TEX.wallTile), color: TEX.wallTint,
                                                 roughness: 0.42, clearcoat: 0.25, clearcoatRoughness: 0.4, envMapIntensity: 0.55 });
      const roofM = new T.MeshStandardMaterial({ map: tiled(roofT, 1 / TEX.roofTile, 1 / TEX.roofTile), color: TEX.roofTint,
                                                 roughness: 0.7, envMapIntensity: 0.5 });
      const hits = new Set(zones.map((Z) => Z.hitMesh));
      zones.forEach((Z) => Z.inner.traverse((o) => {
        if (!o.isMesh || hits.has(o) || (o.material !== M.wall && o.material !== M.roof)) return;
        const g = o.geometry, isRoof = o.material === M.roof;
        if (g.type === "BoxGeometry" && g.groups.length === 6) o.material = [wallM, wallM, roofM, roofM, wallM, wallM];
        else if (g.type === "ExtrudeGeometry" && g.groups.length >= 2) o.material = [roofM, isRoof ? roofM : wallM];
        else o.material = isRoof ? roofM : wallM;
      }));
      // 3) 树：低模树冠只留投影，叠照片级树贴片（贴片始终面向镜头）
      [plantRefs.canopy, plantRefs.trunk].forEach((m) => {
        if (!m) return;
        m.material = m.material.clone();
        m.material.colorWrite = false;
        m.material.depthWrite = false;
      });
      treeList.forEach((t, i) => {
        const sp = new T.Sprite(new T.SpriteMaterial({ map: tree, alphaTest: 0.45, transparent: false }));
        const Hh = 6.4 * t.s / 0.75;
        sp.center.set(0.5, 0.02);
        sp.scale.set(Hh / tree.userData.aspect, Hh, 1);
        sp.position.set(t.x, 0, t.z);
        const k = 0.88 + ((i * 37) % 10) / 55;
        sp.material.color.setRGB(k, k, k * 0.96);
        root.add(sp);
      });
      // 4) 花池灌木/花：照片级灌木贴片（挂在原父节点上，悬停抬升时一起动）
      const shrubMat = new T.SpriteMaterial({ map: shrub, alphaTest: 0.45, transparent: false });
      const addShrub = (p, W) => {
        const sp = new T.Sprite(shrubMat);
        sp.center.set(0.5, 0.12);
        sp.scale.set(W, W * shrub.userData.aspect, 1);
        sp.position.set(p.x, p.y - 0.18, p.z);
        p.o.add(sp);
      };
      if (plantRefs.shrub) plantRefs.shrub.visible = false;
      if (plantRefs.flower) plantRefs.flower.visible = false;
      plantRefs.shrubList.forEach((s) => addShrub(s.src, 2.7 * s.src.s));
      plantRefs.flowerList.forEach((s, i) => { if (i % 2 === 0) addShrub(s.src, 1.5 * Math.min(1.2, s.src.s)); });
      void ZERO;
    })
    .catch((error) => { console.warn("portal textures skipped:", error && error.message); });

  // ------------------------------------------------------------ DOM 叠层 -
  const $ = (id) => document.getElementById(id);
  const labelsBox = $("heroLabels");
  const zcard = $("heroCard");
  const cardTitle = $("heroCardTitle");
  const cardSub = $("heroCardSub");
  const info = $("heroInfo");
  const infoEye = $("heroInfoEye");
  const infoName = $("heroInfoName");
  const infoDesc = $("heroInfoDesc");
  const infoList = $("heroInfoList");
  const infoGo = $("heroInfoGo");
  const infoClose = $("heroInfoClose");
  const ctrls = $("heroCtrls");
  const btnHome = $("heroHome");
  const btnRoam = $("heroRoam");
  const btnIn = $("heroIn");
  const btnOut = $("heroOut");
  const btnOverview = $("heroOverview");

  const labelEls = zones.map((Z, i) => {
    const e = document.createElement("div");
    e.className = "zlabel";
    e.setAttribute("role", "button");
    e.setAttribute("tabindex", "0");
    e.setAttribute("aria-label", txf(tx("viewAria", "查看{cat}展馆"), { cat: Z.cat.name }));
    e.innerHTML = '<div class="zl-card"><i></i><span></span></div><div class="zl-stem"></div><div class="zl-dot"></div>';
    e.querySelector("span").textContent = Z.cat.name;
    e.style.transform = "translate(-999px,-999px)";
    e.addEventListener("pointerenter", (ev) => { if (ev.pointerType !== "touch") setHover(i); });
    e.addEventListener("pointerleave", () => { if (state.hover === i) setHover(-1); });
    e.addEventListener("click", (ev) => { ev.stopPropagation(); select(i); });
    e.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(i); }
    });
    labelsBox.appendChild(e);
    return e;
  });
  const labelW = labelEls.map((n) => n.offsetWidth || 120);

  // 中央水滴下的标语胶囊（标题/文案与开关由后台「首页栏目」配置）
  let dropTag = null;
  if (sloganCfg.enabled !== false && sloganCfg.text) {
    dropTag = document.createElement("div");
    dropTag.className = "hero-droptag";
    dropTag.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
      'stroke-linejoin="round"><path d="M12 3c3 4.2 6 7.4 6 11a6 6 0 0 1-12 0c0-3.6 3-6.8 6-11z"/></svg>' +
      "<span></span>";
    dropTag.querySelector("span").textContent = sloganCfg.text;
    hero.appendChild(dropTag);
  }

  // 展区总览面板：优先复用服务端渲染的 DOM（登录时已默认展开）；没有时按配置创建。
  let ovPanel = document.getElementById("heroOverviewPanel");
  if (!ovPanel && overviewCfg.enabled !== false) {
    ovPanel = document.createElement("div");
    ovPanel.className = "hero-overview";
    ovPanel.id = "heroOverviewPanel";
    ovPanel.hidden = true;
    const head = document.createElement("div");
    head.className = "hero-ov-head";
    const title = document.createElement("b");
    title.textContent = overviewCfg.title || tx("overviewDefault", "展区总览");
    const close = document.createElement("button");
    close.type = "button";
    close.className = "hero-x";
    close.setAttribute("aria-label", tx("close", "关闭"));
    close.textContent = "✕";
    head.append(title, close);
    const sub = document.createElement("p");
    sub.className = "hero-ov-sub";
    sub.textContent = txf(tx("countPavilions", "共 {n} 个分类展馆 · 点击进入"), { n: categories.length });
    const list = document.createElement("div");
    list.className = "hero-ov-list";
    categories.forEach((cat, idx) => {
      const row = document.createElement("div");
      row.className = "hero-ov-row";
      const dot = document.createElement("i");
      dot.style.background = STYLE.palette[idx % STYLE.palette.length];
      const txt = document.createElement("div");
      const nm = document.createElement("b");
      nm.textContent = cat.name;
      const meta = document.createElement("small");
      meta.textContent = txf(tx("count", "{n} 家公开企业"), { n: cat.count || 0 });
      txt.append(nm, meta);
      const links = document.createElement("span");
      links.className = "hero-ov-links";
      const a = document.createElement("a");
      a.href = cat.url;
      a.textContent = tx("pavilion", "展览馆");
      links.appendChild(a);
      if (cat.tour_url) {
        const t = document.createElement("a");
        t.href = cat.tour_url;
        t.textContent = tx("tour", "3D 漫游");
        links.appendChild(t);
      }
      row.append(dot, txt, links);
      list.appendChild(row);
    });
    ovPanel.append(head, sub, list);
    hero.appendChild(ovPanel);
  }
  if (ovPanel) {
    const ovClose = ovPanel.querySelector(".hero-ov-head .hero-x");
    if (ovClose) ovClose.addEventListener("click", () => hideOverview());
    ovPanel.querySelectorAll(".hero-ov-row").forEach((row, idx) => {
      if (idx >= zones.length) return;
      row.addEventListener("pointerenter", () => setHover(idx));
      row.addEventListener("pointerleave", () => { if (state.hover === idx) setHover(-1); });
    });
  }

  function openOverviewPanel() { if (ovPanel) ovPanel.hidden = false; }
  function hideOverview() { if (ovPanel) ovPanel.hidden = true; }

  // ------------------------------------------------------------ 状态与交互 -
  const state = { hover: -1, sel: -1, roam: false, roamPause: false, running: true };
  const cam = { theta: 0, phi: STYLE.camera.phi, r: 90, tx: 0, tz: 0 };
  const goal = { theta: 0, phi: STYLE.camera.phi, r: 90, tx: 0, tz: 0 };
  let W = hero.clientWidth || 1, H = hero.clientHeight || 1;

  // ------------------------------------------------------------ 效果图画面层 -
  // 默认（总览）视角直接显示渲染效果图，标签/卡片/悬停/点击映射到图上对应建筑；
  // 一旦旋转、缩放、平移、漫游或选中展馆，就淡出到可自由操作的 3D 场景；回到总览时再淡入。
  const poster = { el: null, img: null, hl: null, ready: false, a: 0, box: { x: 0, y: 0, s: 1 }, holding: false };
  (function buildPoster() {
    const wrap = document.createElement("div");
    wrap.className = "hero-poster";
    wrap.setAttribute("aria-hidden", "true");
    wrap.style.cssText = "position:absolute;inset:0;pointer-events:none;opacity:0;overflow:hidden;" +
      "background:#eef0f2;z-index:1;will-change:opacity";
    const bg = document.createElement("div");
    bg.style.cssText = "position:absolute;inset:-40px;background-size:cover;background-position:center;" +
      "filter:blur(40px) saturate(.35) brightness(1.12);opacity:.45";
    const img = document.createElement("img");
    img.alt = "";
    img.decoding = "async";
    img.style.cssText = "position:absolute;left:0;top:0;transform-origin:0 0;max-width:none;" +
      "-webkit-mask-image:radial-gradient(ellipse 54% 56% at 50% 50%,#000 78%,transparent 100%);" +
      "mask-image:radial-gradient(ellipse 54% 56% at 50% 50%,#000 78%,transparent 100%)";
    const hl = document.createElement("canvas");
    hl.style.cssText = "position:absolute;inset:0;width:100%;height:100%";
    wrap.append(bg, img, hl);
    host.appendChild(wrap);
    poster.el = wrap; poster.img = img; poster.hl = hl; poster.bg = bg;
    loadTex(TEX.hero).then((im) => {
      img.src = im.src;
      bg.style.backgroundImage = `url("${im.src}")`;
      poster.ready = true;
      layoutPoster();
      if (atHome(goal)) { poster.a = 1; poster.el.style.opacity = "1"; }
    }).catch(() => { wrap.remove(); poster.el = null; });
  })();
  function layoutPoster() {
    if (!poster.el) return;
    const narrow = W / H < 1.1;
    const s = narrow ? W / (POSTER.w * 0.86) : Math.min(H * 0.93 / POSTER.h, W / (POSTER.w * 0.72));
    const x = (W - POSTER.w * s) / 2, y = (H - POSTER.h * s) / 2 + (narrow ? 0 : H * 0.035);
    poster.box = { x, y, s };
    poster.img.style.width = POSTER.w + "px";
    poster.img.style.height = POSTER.h + "px";
    poster.img.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) scale(${s.toFixed(5)})`;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    poster.hl.width = Math.round(W * dpr);
    poster.hl.height = Math.round(H * dpr);
    drawHighlight(true);
  }
  function posterXY(pt) { const b = poster.box; return { x: b.x + pt[0] * b.s, y: b.y + pt[1] * b.s, z: 0 }; }
  function posterOn() { return poster.ready && poster.a > 0.5; }
  function inPoly(px, py, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
      if ((yi > py) !== (yj > py) && px < (xj - xi) * (py - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  function posterPick(cx, cy) {
    const r = host.getBoundingClientRect(), b = poster.box;
    const ix = (cx - r.left - b.x) / b.s, iy = (cy - r.top - b.y) / b.s;
    for (let i = 0; i < zones.length && i < POSTER.poly.length; i++) if (inPoly(ix, iy, POSTER.poly[i])) return i;
    return -1;
  }
  let hlKey = "";
  function drawHighlight(force) {
    if (!poster.hl) return;
    const i = state.hover >= 0 ? state.hover : state.sel;
    const key = i + "|" + W + "|" + H;
    if (!force && key === hlKey) return;
    hlKey = key;
    const c = poster.hl.getContext("2d"), k = poster.hl.width / W;
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, poster.hl.width, poster.hl.height);
    if (i < 0 || !POSTER.poly[i]) return;
    c.setTransform(k, 0, 0, k, 0, 0);
    c.beginPath();
    POSTER.poly[i].forEach((pt, n) => { const p = posterXY(pt); if (n) c.lineTo(p.x, p.y); else c.moveTo(p.x, p.y); });
    c.closePath();
    c.fillStyle = "rgba(120,200,255,.14)";
    c.fill();
    c.shadowColor = "rgba(90,180,255,.9)";
    c.shadowBlur = 18;
    c.strokeStyle = "rgba(170,225,255,.95)";
    c.lineWidth = 2.5;
    c.stroke();
  }
  function atHome(o) {
    const tw = Math.PI * 2, th = ((o.theta % tw) + tw) % tw, dth = Math.min(th, tw - th);
    return state.sel < 0 && !state.roam && dth < 0.03 && Math.abs(o.phi - STYLE.camera.phi) < 0.03 &&
      Math.abs(o.r / fitR() - 1) < 0.05 && Math.abs(o.tx) < 0.6 && Math.abs(o.tz - 1) < 0.6;
  }
  function updatePoster(dt) {
    if (!poster.el || !poster.ready) return;
    const want = !poster.holding && atHome(goal) && atHome(cam) ? 1 : 0;
    const speed = want ? 4 : 6;
    poster.a += (want - poster.a) * (1 - Math.exp(-dt * speed));
    if (Math.abs(want - poster.a) < 0.003) poster.a = want;
    poster.el.style.opacity = poster.a.toFixed(3);
    if (poster.a > 0) drawHighlight(false);
  }

  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
  function fitR() {
    const fov = camera.fov * Math.PI / 180, vh = Math.tan(fov / 2), hh = vh * (W / H);
    const narrow = W / H < 0.95;
    return Math.max((narrow ? 20 : 40) / hh, (narrow ? 20 : 27) / vh);
  }
  function focusR() {
    const vh = Math.tan(camera.fov * Math.PI / 360);
    const aspect = W / H;
    return Math.min(fitR() * 0.86, Math.max(50, STYLE.camera.focusSpan / (2 * vh * aspect)));
  }

  function setHover(i) {
    if (state.hover === i) return;
    state.hover = i;
    host.style.cursor = i >= 0 ? "pointer" : "grab";
    updateCard();
  }
  function updateCard() {
    let idx = state.sel >= 0 ? -1 : (state.hover >= 0 ? state.hover : 0);
    if (idx < 0 || !zones[idx]) {
      zcard.classList.add("off");
      zcard.dataset.idx = "";
      return;
    }
    const cat = zones[idx].cat;
    cardTitle.textContent = txf(tx("enterCard", "进入{cat}展馆"), { cat: cat.name });
    cardSub.textContent = txf(tx("count", "{n} 家公开企业"), { n: cat.count || 0 });
    zcard.dataset.idx = String(idx);
    zcard.classList.remove("off");
  }
  function fillInfo(i) {
    const cat = zones[i].cat;
    infoEye.textContent = txf(tx("zone", "展区 {i} / {n}"),
  { i: String(i + 1).padStart(2, "0"), n: String(zones.length).padStart(2, "0") });
    infoName.textContent = cat.name;
    infoDesc.textContent = txf(tx("desc", "{cat} 展馆，汇聚 {n} 家已公开发布的企业。"),
  { cat: cat.name, n: cat.count || 0 }) +
      (cat.tour_url ? tx("descTour", "已开通 3D 展馆漫游，可第一人称走进企业展位。")
                : tx("descNoTour", "可进入分类展览馆筛选企业、直达线上展厅。"));
    infoList.innerHTML = "";
    if (Array.isArray(cat.companies) && cat.companies.length) {
      cat.companies.forEach((c) => {
        const a = document.createElement("a");
        a.className = "hero-item";
        a.href = c.url;
        const nm = document.createElement("span");
        nm.textContent = c.name;
        const ar = document.createElement("span");
        ar.textContent = "→";
        a.append(nm, ar);
        infoList.appendChild(a);
      });
    } else {
      const p = document.createElement("p");
      p.className = "hero-empty";
      p.textContent = tx("empty", "暂时还没有公开企业，进入展览馆查看详情。");
      infoList.appendChild(p);
    }
    infoGo.innerHTML = "";
    const go = document.createElement("a");
    go.className = "hero-go";
    go.href = cat.url;
    go.textContent = txf(tx("go", "进入{cat}展览馆 →"), { cat: cat.name });
    infoGo.appendChild(go);
    if (cat.tour_url) {
      const tour = document.createElement("a");
      tour.className = "hero-go ghost";
      tour.href = cat.tour_url;
      tour.textContent = tx("tourLong", "3D 展馆漫游");
      infoGo.appendChild(tour);
    }
  }
  function openInfo() { info.classList.add("show"); }
  function closeInfo() { info.classList.remove("show"); }

  function overview() {
    state.sel = -1;
    goal.theta = 0;
    goal.phi = STYLE.camera.phi;
    goal.r = fitR();
    goal.tx = 0;
    goal.tz = 1;
    closeInfo();
    updateCard();
  }
  function select(i) {
    if (i < 0) { overview(); return; }
    state.sel = i;
    if (state.roam) {
      state.roam = false;
      if (btnRoam) btnRoam.classList.remove("on");
    }
    const Z = zones[i];
    goal.tx = Z.x;
    goal.tz = Z.z;
    goal.r = focusR();
    goal.phi = STYLE.camera.selectPhi;
    goal.theta = Z.rot * 0.8;
    fillInfo(i);
    openInfo();
    updateCard();
    hideOverview();
  }

  if (zcard) {
    zcard.addEventListener("pointerenter", (ev) => {
      if (ev.pointerType !== "touch" && zcard.dataset.idx !== "") setHover(Number(zcard.dataset.idx));
    });
    zcard.addEventListener("pointerleave", () => {
      if (state.sel < 0 && state.hover >= 0) setHover(-1);
    });
    zcard.addEventListener("click", () => {
      if (zcard.dataset.idx === "") return;
      const Z = zones[Number(zcard.dataset.idx)];
      if (Z) location.href = Z.cat.url;
    });
  }
  if (infoClose) infoClose.addEventListener("click", () => overview());
  if (btnHome) btnHome.addEventListener("click", () => { hideOverview(); overview(); });
  if (btnRoam) {
    btnRoam.addEventListener("click", () => {
      state.roam = !state.roam;
      btnRoam.classList.toggle("on", state.roam);
      if (state.roam && state.sel >= 0) { hideOverview(); overview(); }
    });
  }
  if (btnIn) btnIn.addEventListener("click", () => { goal.r = Math.max(STYLE.camera.minR, goal.r * 0.82); });
  if (btnOut) {
    btnOut.addEventListener("click", () => { goal.r = Math.min(fitR() * STYLE.camera.maxScale, goal.r * 1.22); });
  }
  if (btnOverview && ovPanel) {
    btnOverview.addEventListener("click", () => {
      if (ovPanel.hidden) { hideOverview(); overview(); openOverviewPanel(); }
      else hideOverview();
    });
  }
  addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") { hideOverview(); overview(); }
  });

  // 画布指针：拖动旋转、右键/Shift 平移、滚轮/双指缩放、点击展馆进入详情
  const el = host;
  const ptrs = new Map();
  let dragInfo = null, pinch0 = 0;
  const raycaster = new T.Raycaster();
  const mouse = new T.Vector2();
  const hitMeshes = zones.map((z) => z.hitMesh);

  function pick(cx, cy) {
    if (posterOn()) return posterPick(cx, cy);
    const box = el.getBoundingClientRect();
    if (!box.width || !box.height) return -1;
    mouse.set((cx - box.left) / box.width * 2 - 1, -((cy - box.top) / box.height) * 2 + 1);
    raycaster.setFromCamera(mouse, camera);
    const hit = raycaster.intersectObjects(hitMeshes, false);
    return hit.length ? hit[0].object.userData.zone : -1;
  }
  el.addEventListener("contextmenu", (ev) => ev.preventDefault());
  el.addEventListener("pointerdown", (ev) => {
    if (ev.pointerType === "mouse" && ev.button === 2) { /* 右键平移 */ }
    try { el.setPointerCapture(ev.pointerId); } catch (error) {}
    ptrs.set(ev.pointerId, { x: ev.clientX, y: ev.clientY });
    dragInfo = { x: ev.clientX, y: ev.clientY, moved: 0,
                 pan: ev.button === 2 || ev.button === 1 || ev.shiftKey };
    if (ptrs.size === 2) {
      const a = [...ptrs.values()];
      pinch0 = Math.hypot(a[0].x - a[1].x, a[0].y - a[1].y);
    }
    state.roamPause = true;
    el.style.cursor = "grabbing";
  });
  el.addEventListener("pointermove", (ev) => {
    const p = ptrs.get(ev.pointerId);
    if (!p) {
      if (ev.pointerType !== "touch") {
        const i = pick(ev.clientX, ev.clientY);
        if (i !== state.hover) setHover(i);
      }
      return;
    }
    const dx = ev.clientX - p.x, dy = ev.clientY - p.y;
    p.x = ev.clientX;
    p.y = ev.clientY;
    if (ptrs.size === 2) {
      const a = [...ptrs.values()], d = Math.hypot(a[0].x - a[1].x, a[0].y - a[1].y);
      if (pinch0) goal.r = clamp(goal.r * pinch0 / d, STYLE.camera.minR, fitR() * STYLE.camera.maxScale);
      pinch0 = d;
      if (dragInfo) dragInfo.moved = 99;
      return;
    }
    if (!dragInfo) return;
    dragInfo.moved += Math.abs(dx) + Math.abs(dy);
    if (dragInfo.moved >= 6) poster.holding = true;
    if (dragInfo.pan) {
      const k = goal.r * 0.0014, ct = Math.cos(goal.theta), st = Math.sin(goal.theta);
      goal.tx = clamp(goal.tx - (dx * ct - dy * st * 1.4) * k, -24, 24);
      goal.tz = clamp(goal.tz - (dx * -st - dy * ct * 1.4) * k, -20, 20);
    } else {
      goal.theta -= dx * STYLE.motion.dragTheta;
      goal.phi = clamp(goal.phi - dy * STYLE.motion.dragPhi, STYLE.camera.minPhi, STYLE.camera.maxPhi);
    }
  });
  function endPtr(ev) {
    const had = ptrs.has(ev.pointerId);
    ptrs.delete(ev.pointerId);
    if (had && dragInfo && dragInfo.moved < 6 && ptrs.size === 0) {
      const i = pick(ev.clientX, ev.clientY);
      if (i >= 0) select(i);
      else if (state.sel >= 0) overview();
    }
    if (ptrs.size === 0) {
      dragInfo = null;
      poster.holding = false;
      el.style.cursor = state.hover >= 0 ? "pointer" : "grab";
    }
    setTimeout(() => { state.roamPause = false; }, 1200);
  }
  el.addEventListener("pointerup", endPtr);
  el.addEventListener("pointercancel", endPtr);
  el.addEventListener("pointerleave", () => {
    if (!ptrs.size && !document.querySelector(".zlabel:hover,.hero-card:hover")) setHover(-1);
  });
  el.addEventListener("wheel", (ev) => {
    ev.preventDefault();
    goal.r = clamp(goal.r * (1 + ev.deltaY * 0.0011), STYLE.camera.minR, fitR() * STYLE.camera.maxScale);
  }, { passive: false });

  // ------------------------------------------------------------ 尺寸与渲染 -
  function resize() {
    W = hero.clientWidth || 1;
    H = hero.clientHeight || 1;
    renderer.setSize(W, H, false);
    camera.aspect = W / H;
    camera.updateProjectionMatrix();
    labelEls.forEach((n, i) => { labelW[i] = n.offsetWidth || labelW[i] || 120; });
    layoutPoster();
    if (state.sel < 0) goal.r = fitR();
  }
  addEventListener("resize", resize);
  if (window.ResizeObserver) new ResizeObserver(resize).observe(hero);
  resize();
  cam.r = goal.r = fitR() * 1.12;
  cam.phi = goal.phi = STYLE.camera.initPhi;
  cam.theta = goal.theta = STYLE.camera.initTheta;
  cam.tz = goal.tz = 1;
  overview();
  // 有效果图画面时直接从总览视角开始（不做开场飞入），保证首屏就是效果图
  if (poster.el) Object.assign(cam, goal);
  // 登录后默认展开右侧「展区总览」（超级管理员在后台可停用该栏目）。
  if (overviewCfg.enabled !== false && (overviewCfg.open || (data && data.signedIn))) {
    openOverviewPanel();
  }

  const v3 = new T.Vector3(), WHITE = new T.Color(0xffffff);
  function project(v) {
    v3.copy(v).project(camera);
    return { x: (v3.x * 0.5 + 0.5) * W, y: (-v3.y * 0.5 + 0.5) * H, z: v3.z };
  }

  let last = performance.now(), time = 0, onScreen = true;
  // ★ 自适应清晰度：持续测帧耗时，掉帧就自动降低渲染分辨率（最低 0.75 倍），流畅后再逐步回升
  const perf = { base: renderer.getPixelRatio(), ratio: renderer.getPixelRatio(), acc: 0, n: 0, cool: 0 };
  function adaptQuality(ms) {
    perf.acc += ms; perf.n++;
    if (perf.n < 45) return;
    const avg = perf.acc / perf.n;
    perf.acc = 0; perf.n = 0;
    if (perf.cool > 0) { perf.cool--; return; }
    let next = perf.ratio;
    if (avg > 24) next = Math.max(0.75, perf.ratio - 0.25);
    else if (avg < 13 && perf.ratio < perf.base) next = Math.min(perf.base, perf.ratio + 0.25);
    if (next !== perf.ratio) {
      perf.ratio = next;
      perf.cool = 2;
      renderer.setPixelRatio(next);
      const c = renderer.domElement;
      renderer.setSize(c.clientWidth || 1, c.clientHeight || 1, false);
    }
  }

  if (window.IntersectionObserver) {
    new IntersectionObserver((entries) => { onScreen = entries[0].isIntersecting; }).observe(hero);
  }

  function update(dt) {
    time += dt;
    updatePoster(dt);
    if (state.roam && !state.roamPause && state.sel < 0) goal.theta += dt * STYLE.motion.roamSpeed;
    const k = 1 - Math.exp(-dt * 5);
    cam.theta += (goal.theta - cam.theta) * k;
    cam.phi += (goal.phi - cam.phi) * k;
    cam.r += (goal.r - cam.r) * k;
    cam.tx += (goal.tx - cam.tx) * k;
    cam.tz += (goal.tz - cam.tz) * k;
    const sp = Math.sin(cam.phi);
    camera.position.set(cam.tx + cam.r * sp * Math.sin(cam.theta), cam.r * Math.cos(cam.phi),
                        cam.tz + cam.r * sp * Math.cos(cam.theta));
    camera.lookAt(cam.tx, 0, cam.tz);

    // 中央水滴与广场
    waterU.uTime.value = time;
    const D = dropAnim.root;
    D.position.y = 5.4 + Math.sin(time * 1.1) * 0.18;
    D.rotation.y += dt * 0.25;
    const br = 1 + Math.sin(time * 1.6) * 0.012;
    D.scale.set(br, 1 / br, br);
    dropAnim.rings.forEach((r, i) => { r.rotation.z += dt * (0.35 + i * 0.25); });
    dropAnim.minis.forEach((m) => {
      const u = m.userData;
      u.a += dt * u.sp;
      m.position.set(Math.cos(u.a) * u.r, u.y + Math.sin(time * 1.3 + u.a * 2) * 0.25, Math.sin(u.a) * u.r);
      m.scale.setScalar(u.sc);
      m.rotation.y = -u.a;
    });
    {
      const P = dropAnim.pts;
      for (let i = 0; i < P.meta.length; i++) {
        const m = P.meta[i];
        m.y += dt * m.sp;
        if (m.y > 1) m.y -= 1;
        m.a += dt * m.w * 0.3;
        P.pos[i * 3] = Math.cos(m.a) * m.r * (0.85 + 0.15 * Math.sin(m.y * 6.28));
        P.pos[i * 3 + 1] = 0.9 + m.y * 7.2;
        P.pos[i * 3 + 2] = Math.sin(m.a) * m.r * (0.85 + 0.15 * Math.sin(m.y * 6.28));
      }
      P.mesh.geometry.attributes.position.needsUpdate = true;
    }
    flowTexs.forEach((t, i) => { t.offset.x = -((time * 0.35 + i * 0.2) % 1); });
    zones.forEach((Z, i) => {
      const target = (state.hover === i ? 1 : 0) || (state.sel === i ? 0.8 : 0);
      Z.hover += (target - Z.hover) * (1 - Math.exp(-dt * STYLE.motion.hoverLerp));
      Z.group.position.y = Z.hover * 0.45;
      Z.glowPlane.material.opacity = Z.hover * 0.75;
      Z.glows.forEach((g) => { g.m.color.copy(g.base).lerp(WHITE, Z.hover * 0.45); });
      Z.rings.forEach((r, j) => { r.rotation.z += dt * (0.6 + j * 0.4); });
      (Z.spinners || []).forEach((m) => { m.rotation.y += dt * 1.1; m.rotation.x += dt * 0.4; });
    });
  }

  // 标签/卡片位置：效果图画面与 3D 投影按淡入淡出程度平滑过渡
  function mixP(p3, pt) {
    if (!poster.ready || poster.a <= 0 || !pt) return p3;
    const q = posterXY(pt), a = poster.a;
    return { x: p3.x + (q.x - p3.x) * a, y: p3.y + (q.y - p3.y) * a, z: a > 0.5 ? 0 : p3.z };
  }
  function overlays() {
    const narrow = W < 560;
    zones.forEach((Z, i) => {
      const w = Z.labelWorld.clone();
      w.y += Z.group.position.y;
      const p = mixP(project(w), POSTER.label[i]);
      const node = labelEls[i];
      const half = (labelW[i] || 120) / 2 + 6;
      const lx = clamp(p.x, half, Math.max(half, W - half));
      const ly = Math.max(p.y, 66);
      node.style.visibility = p.z < 1 ? "visible" : "hidden";
      node.style.transform = `translate(${lx.toFixed(1)}px,${ly.toFixed(1)}px) translate(-50%,-100%)`;
      node.classList.toggle("hot", state.hover === i || state.sel === i);
      node.classList.toggle("dim", state.sel >= 0 && state.sel !== i);
    });
    const idx = zcard && zcard.dataset.idx !== "" ? Number(zcard.dataset.idx) : -1;
    if (idx >= 0 && zones[idx]) {
      if (narrow) {
        zcard.style.transform = `translate(${(W / 2).toFixed(1)}px,${(H - 68).toFixed(1)}px) translate(-50%,-100%)`;
      } else {
        const Z = zones[idx];
        const w = Z.entranceWorld.clone();
        w.y += Z.group.position.y + 1.2;
        const p = mixP(project(w), POSTER.entrance[idx]);
        const cx = clamp(p.x, 130, Math.max(130, W - 130));
        const cy = clamp(p.y, 110, H - 74);
        zcard.style.transform = `translate(${cx.toFixed(1)}px,${cy.toFixed(1)}px) translate(-50%,-135%)`;
      }
    }
    if (dropTag) {
      const p = mixP(project(new T.Vector3(PL.x, 0.8, PL.z + 6.4)), POSTER.drop);
      const dx = clamp(p.x, 100, Math.max(100, W - 100));
      const dy = clamp(p.y, 80, H - 90);
      dropTag.style.transform = `translate(${dx.toFixed(1)}px,${dy.toFixed(1)}px) translate(-50%,-50%)`;
      dropTag.style.opacity = state.sel >= 0 ? "0" : "1";
    }
  }

  function frame(now) {
    if (!state.running) return;
    requestAnimationFrame(frame);
    if (!onScreen || document.hidden) { last = now; return; }
    const dt = Math.max(0, Math.min(0.05, (now - last) / 1000));
    last = now;
    update(dt);
    // 总览效果图完全盖住画面时，不必渲染后面的 3D 园区
    if (!(poster.ready && poster.a >= 1)) {
      renderer.render(scene, camera);
      adaptQuality(dt * 1000);
    }
    overlays();
  }
  update(0.016);
  renderer.render(scene, camera);
  overlays();
  requestAnimationFrame(frame);

  window.__portal = {
    select, overview, zones, cam, goal,
    settle() { Object.assign(cam, goal); },
    look(theta, phi, r, tx, tz) {
      Object.assign(goal, { theta, phi, r, tx, tz });
      Object.assign(cam, goal);
    },
  };
}


