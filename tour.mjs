// 分类的 3D 展馆漫游（付费亮点，按企业套餐的 `tour` 功能开放展位）。
//
// 第一人称走在展馆大道上：两侧是企业的 3D 展位（招牌含 Logo、名称、地区/展厅数），
// 点击展位进入企业主页。键盘 W/S 前后、A/D 转向，拖动转向，也可按屏幕按钮或自动漫游。
// 没有 WebGL 时安静退出，由页面下方的「漫游展位企业」列表兜底。
//
// 与门户入口同一套「白天博览会」浅色方向：换风格只改下面的 STYLE 与本文件的画布配色。
import * as THREE from "/portal/assets/ktx2/build/three.module.js";

const STYLE = {
  sky: 0xe6ecfa,
  fog: { near: 26, far: 118 },
  ground: { color: "#f4f7ff", line: "#cfdcfb", tile: 1.4, width: 13.6 },
  aisle: { width: 3.6, lighten: 0.86 },
  booth: { front: 2.85, depth: 2.9, length: 3.8, gap: 1.15, signW: 3.5, signH: 1.16, signY: 3.02,
           sideH: 1.0 },
  camera: { fov: 68, fovSmall: 88, near: 0.08, far: 170, eye: 1.62, startZ: 7.9, maxZ: 8.1, pitch: -0.02 },
  arch: { z: 2.7, height: 3.68, beamH: 1.2, beamW: 5.6, postX: 2.68, postH: 3.1 },
  bounds: { x: 1.82, padAtEnd: 2.2 },
  motion: { speed: 3.6, turn: 1.8, autoSpeed: 2.4, dragX: 0.0034, dragY: 0.0026, pitchMin: -0.5, pitchMax: 0.58 },
  look: { hoverScale: 1.035 },
  pixelRatio: { mobile: 1.25, desktop: 1.5 },
};

const TEX_BASE = "/portal/assets/ktx2/portal-tex/";
const FONT = '"Microsoft YaHei","PingFang SC","Noto Sans SC","WenQuanYi Micro Hei",system-ui,sans-serif';
const HINT_TEXT = "点击进入企业 →";

/* 界面文案：英文模式下由页面（portal.py）通过 tourData.text 传入；缺省用上面的中文 */
let TEXT = {};
const T = (key, fallback) => (TEXT && TEXT[key]) || fallback;
const fmt = (tpl, vars) => (tpl || "").replace(/\{(\w+)\}/g,
  (m, k) => (vars && vars[k] != null ? String(vars[k]) : m));

const host = document.getElementById("tour3d");
const note = document.getElementById("tourNote");
const hint = document.getElementById("tourHint");
const controls = document.getElementById("tourControls");
const menu = document.getElementById("tourMenu");
const autoBtn = document.getElementById("tourAuto");
const payloadEl = document.getElementById("tourData");

let data = null;
try {
  data = JSON.parse((payloadEl && payloadEl.textContent) || "{}");
  TEXT = (data && data.text) || {};
} catch (error) {
  data = null;
}
const booths = data && Array.isArray(data.booths) ? data.booths.slice(0, 64) : [];

function fail() {
  if (note) note.hidden = false;
  if (hint) hint.hidden = true;
  if (controls) controls.hidden = true;
  if (menu) menu.hidden = true;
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

if (!host || !data || !data.category || !booths.length || !webgl()) {
  fail();
} else {
  try {
    start();
  } catch (error) {
    console.error(error);
    fail();
  }
}

// ------------------------------------------------------------------ 画布纹理 -

function roundPath(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function fitFont(ctx, text, weight, start, min, maxWidth) {
  let size = start;
  while (size > min) {
    ctx.font = `${weight} ${size}px ${FONT}`;
    if (ctx.measureText(text).width <= maxWidth) break;
    size -= 2;
  }
  ctx.font = `${weight} ${size}px ${FONT}`;
  return size;
}

function drawContain(ctx, img, x, y, w, h, pad) {
  const iw = img.naturalWidth || img.width || 1;
  const ih = img.naturalHeight || img.height || 1;
  const scale = Math.min((w - pad * 2) / iw, (h - pad * 2) / ih);
  const dw = iw * scale;
  const dh = ih * scale;
  ctx.drawImage(img, x + (w - dw) / 2, y + (h - dh) / 2, dw, dh);
}

function start() {
  const small = matchMedia("(max-width: 760px)").matches;
  // 参考水展厅 3D 的浅蓝紫配色：白玻璃结构 + 蓝紫渐变，分类主题色只作小面积点缀
  const PALETTE = ["#4d7dff", "#7b67ff", "#4d9bff", "#8a6bff", "#5a8bff"];
  const base = new THREE.Color(0x6f8fff);
  const white = new THREE.Color(0xffffff);
  const pale = (t) => "#" + base.clone().lerp(white, t).getHexString();
  const accent = "#4d7dff";
  const B = STYLE.booth;
  const spacing = B.length + B.gap;
  const rows = Math.ceil(booths.length / 2);
  const lastZ = -(rows - 1) * spacing;
  const endZ = lastZ - B.length / 2 - 4.4;
  const minZ = lastZ - STYLE.bounds.padAtEnd;

  // ------------------------------------------------------------ 渲染器/相机 -
  const renderer = new THREE.WebGLRenderer({ antialias: !small, alpha: false, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,
                                  small ? STYLE.pixelRatio.mobile : STYLE.pixelRatio.desktop));
  if ("outputColorSpace" in renderer) renderer.outputColorSpace = THREE.SRGBColorSpace;
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(STYLE.sky);
  scene.fog = new THREE.Fog(STYLE.sky, STYLE.fog.near, STYLE.fog.far);

  const camera = new THREE.PerspectiveCamera(small ? STYLE.camera.fovSmall : STYLE.camera.fov,
                                             1, STYLE.camera.near, STYLE.camera.far);
  camera.rotation.order = "YXZ";

  // ================================================================ 渲染质感 =
  // 参考 Designer (19)：工业厂房式展厅——深灰网架顶棚 + 线形灯带 + 轨道射灯，抛光浅灰地面倒映展位，
  // 深蓝金属门头 + 发光灯箱（水波 + 玻璃水滴），白色展墙、电视、玻璃展柜、不锈钢设备、绿植与悬挂水滴。
  // 门头/主题墙/电视/灯箱直接使用从效果图上裁切的贴图（runtime/ktx2/portal-tex/hall-*.jpg）。
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.0;
  scene.background.set(0xe6e8eb);
  scene.fog.color.set(0xe6e8eb);
  scene.fog.near = 30;
  scene.fog.far = 140;

  (function environment() {
    const es = new THREE.Scene();
    es.background = new THREE.Color(0x9aa1aa);
    const room = new THREE.Mesh(new THREE.BoxGeometry(40, 14, 60),
      new THREE.MeshBasicMaterial({ color: 0xc9ced4, side: THREE.BackSide }));
    room.position.y = 6;
    es.add(room);
    const bright = new THREE.MeshBasicMaterial({ color: 0xffffff });
    for (const x of [-7, -3.5, 3.5, 7]) {
      const s = new THREE.Mesh(new THREE.BoxGeometry(0.6, 0.2, 50), bright);
      s.position.set(x, 12.8, 0);
      es.add(s);
    }
    const win = new THREE.Mesh(new THREE.BoxGeometry(0.2, 8, 40), new THREE.MeshBasicMaterial({ color: 0xeaf6ff }));
    win.position.set(19.8, 6, 0);
    es.add(win);
    const pm = new THREE.PMREMGenerator(renderer);
    scene.environment = pm.fromScene(es, 0.02).texture;
  })();

  scene.add(new THREE.HemisphereLight(0xffffff, 0xb9bcc2, 0.9));
  const key = new THREE.DirectionalLight(0xfff4e4, 1.4);
  key.position.set(7, 15, 8);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xdbe8ff, 0.5);
  fill.position.set(-6, 8, -10);
  scene.add(fill);

  function canvasTexture(w, h, draw) {
    const canvas = document.createElement("canvas");
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext("2d");
    draw(ctx, canvas);
    const texture = new THREE.CanvasTexture(canvas);
    if ("colorSpace" in texture) texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());
    texture.userData.redraw = (fn) => { fn(ctx, canvas); texture.needsUpdate = true; };
    return texture;
  }
  const floorMaterial = new Map();
  function material(hex, roughness = 0.8, metalness = 0.03) {
    const token = `${hex}|${roughness}|${metalness}`;
    if (!floorMaterial.has(token)) {
      floorMaterial.set(token, new THREE.MeshStandardMaterial({ color: hex, roughness, metalness }));
    }
    return floorMaterial.get(token);
  }
  void material;

  // 效果图裁切贴图（异步；失败时保持程序绘制的画面）
  const IMG = {};
  function loadImg(name) {
    return fetch(TEX_BASE + name, { credentials: "same-origin" })
      .then((r) => { if (!r.ok) throw new Error(name); return r.blob(); })
      .then((b) => new Promise((ok, bad) => {
        const img = new Image();
        img.onload = () => ok(img);
        img.onerror = () => bad(new Error(name));
        img.src = URL.createObjectURL(b);
      }));
  }

  // ------------------------------------------------------------ 公共材质 -
  const NAVY = 0x1f3c78;
  const MAT = {
    navy: new THREE.MeshStandardMaterial({ color: NAVY, metalness: 0.55, roughness: 0.3 }),
    white: new THREE.MeshStandardMaterial({ color: 0xf2f3f4, roughness: 0.35 }),
    wallGrey: new THREE.MeshStandardMaterial({ color: 0xdfe1e4, roughness: 0.7 }),
    steel: new THREE.MeshStandardMaterial({ color: 0xdfe3e8, metalness: 1, roughness: 0.18 }),
    darkSteel: new THREE.MeshStandardMaterial({ color: 0x8a9099, metalness: 0.9, roughness: 0.3 }),
    blueCap: new THREE.MeshStandardMaterial({ color: 0x1f5fb0, metalness: 0.4, roughness: 0.3 }),
    glass: new THREE.MeshStandardMaterial({ color: 0xeaf6fb, roughness: 0.05, metalness: 0.1, transparent: true, opacity: 0.2,
                                            envMapIntensity: 1.6, depthWrite: false }),
    waterGlass: new THREE.MeshStandardMaterial({ color: 0x9fe0f5, roughness: 0.05, transparent: true, opacity: 0.55,
                                                 envMapIntensity: 1.4, emissive: 0x2a9fd0, emissiveIntensity: 0.25 }),
    ceiling: new THREE.MeshStandardMaterial({ color: 0x3c4148, roughness: 0.8 }),
    truss: new THREE.MeshStandardMaterial({ color: 0x5b6169, metalness: 0.6, roughness: 0.45 }),
    led: new THREE.MeshBasicMaterial({ color: 0xffffff, toneMapped: false }),
    black: new THREE.MeshStandardMaterial({ color: 0x15181c, metalness: 0.5, roughness: 0.35 }),
    leaf: new THREE.MeshStandardMaterial({ color: 0x3f8a3a, roughness: 0.7 }),
    pot: new THREE.MeshStandardMaterial({ color: 0xf2f2f0, roughness: 0.55 }),
  };

  // ------------------------------------------------------------ 画布贴图 -
  function waves(ctx, W, H, y0, amp, alpha) {
    for (let k = 0; k < 6; k++) {
      const g = ctx.createLinearGradient(0, y0 - amp, 0, H);
      g.addColorStop(0, `rgba(120,200,235,${(alpha * (0.5 + k * 0.1)).toFixed(3)})`);
      g.addColorStop(1, `rgba(40,130,200,${(alpha * 0.8).toFixed(3)})`);
      ctx.fillStyle = g;
      ctx.beginPath();
      ctx.moveTo(0, H);
      for (let x = 0; x <= W; x += 8) {
        ctx.lineTo(x, y0 + k * amp * 0.18 + Math.sin(x / W * Math.PI * (1.4 + k * 0.25) + k * 0.9) * amp - (x / W) * amp * 0.8);
      }
      ctx.lineTo(W, H);
      ctx.closePath();
      ctx.fill();
    }
  }
  const screenTex = [0, 1].map((k) => canvasTexture(512, 288, (x) => {
    const g = x.createLinearGradient(0, 0, 0, 288);
    g.addColorStop(0, k ? "#7fb6e8" : "#5aa4e6"); g.addColorStop(1, "#dfeef8");
    x.fillStyle = g; x.fillRect(0, 0, 512, 288);
    x.fillStyle = "#2f86c4"; x.beginPath(); x.ellipse(256, 210, 220, 54, 0, 0, Math.PI * 2); x.fill();
  }));
  const lightboxTex = canvasTexture(512, 640, (x) => {
    x.fillStyle = "#f7fbfe"; x.fillRect(0, 0, 512, 640);
    waves(x, 512, 640, 470, 60, 0.3);
  });

  // ------------------------------------------------------------------ 地面 -
  const world = new THREE.Group();     // 地面以上的一切；镜像一份做抛光地面倒影
  scene.add(world);
  const HALL = { x: 11.5, h: 7.6 };
  const floorMinZ = endZ - 2.2;
  const floorMaxZ = STYLE.camera.startZ + 5.5;
  const floorLen = floorMaxZ - floorMinZ;
  const floorCenterZ = (floorMinZ + floorMaxZ) / 2;
  const floorTexture = canvasTexture(1024, 1024, (ctx) => {
    let seed = 7;
    const rnd = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    ctx.fillStyle = "#b9bdc2";
    ctx.fillRect(0, 0, 1024, 1024);
    for (let i = 0; i < 2; i++) for (let j = 0; j < 2; j++) {
      const v = 184 + Math.floor(rnd() * 14);
      ctx.fillStyle = `rgb(${v},${v + 2},${v + 5})`;
      ctx.fillRect(i * 512 + 2, j * 512 + 2, 508, 508);
      for (let k = 0; k < 60; k++) {
        ctx.fillStyle = `rgba(${rnd() > 0.5 ? "255,255,255" : "90,95,100"},${(rnd() * 0.06).toFixed(3)})`;
        ctx.beginPath();
        ctx.arc(i * 512 + rnd() * 512, j * 512 + rnd() * 512, 10 + rnd() * 50, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  });
  floorTexture.wrapS = floorTexture.wrapT = THREE.RepeatWrapping;
  floorTexture.repeat.set(HALL.x * 2 / 3, floorLen / 3);
  const useMirror = false;   // 倒影需整场景再画一遍，为保流畅已关闭；地面靠环境反射保持光泽
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(HALL.x * 2, floorLen),
    new THREE.MeshStandardMaterial({ map: floorTexture, roughness: 0.2, metalness: 0.05,
                                     envMapIntensity: 1.1, transparent: useMirror, opacity: useMirror ? 0.88 : 1 }));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, 0, floorCenterZ);
  floor.renderOrder = 2;
  scene.add(floor);
  const rippleTex = canvasTexture(512, 512, (x) => {
    const g = x.createRadialGradient(256, 256, 0, 256, 256, 256);
    g.addColorStop(0, "rgba(170,225,255,.7)");
    g.addColorStop(1, "rgba(170,225,255,0)");
    x.fillStyle = g; x.fillRect(0, 0, 512, 512);
    x.strokeStyle = "rgba(255,255,255,.55)";
    for (let i = 1; i < 9; i++) { x.lineWidth = 3 - i * 0.25; x.beginPath(); x.arc(256, 256, i * 27, 0, Math.PI * 2); x.stroke(); }
  });
  const ripple = new THREE.Mesh(new THREE.PlaneGeometry(4.4, 2.6), new THREE.MeshBasicMaterial({
    map: rippleTex, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, opacity: 0.8 }));
  ripple.rotation.x = -Math.PI / 2;
  ripple.position.set(0, 0.015, endZ + 2.8);
  ripple.renderOrder = 3;
  scene.add(ripple);

  // 低成本"假倒影"：门柱与主题墙在抛光地面上的倒影用几张渐变贴片代替（不再整场景重画）
  function fakeReflection(color, w, len, x, z, alpha) {
    const t = canvasTexture(8, 128, (c) => {
      const g = c.createLinearGradient(0, 0, 0, 128);
      g.addColorStop(0, `rgba(${color},${alpha})`);
      g.addColorStop(1, `rgba(${color},0)`);
      c.fillStyle = g; c.fillRect(0, 0, 8, 128);
    });
    const m = new THREE.Mesh(new THREE.PlaneGeometry(w, len),
      new THREE.MeshBasicMaterial({ map: t, transparent: true, depthWrite: false, toneMapped: false }));
    m.rotation.x = -Math.PI / 2;
    m.position.set(x, 0.012, z + len / 2);
    m.renderOrder = 3;
    scene.add(m);
  }
  for (const side of [-1, 1]) fakeReflection("31,60,120", 0.5, 1.3, side * (STYLE.arch.postX + 0.2), STYLE.arch.z + 0.3, 0.3);
  fakeReflection("150,200,235", 10.4, 3.2, 0, endZ + 0.05, 0.35);
  fakeReflection("255,255,255", 11, 2.4, 0, endZ + 0.05, 0.25);

  // ------------------------------------------------------------ 小工具 -
  const box = (parent, w, h, d, x, y, z, mat) => {
    const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), mat);
    m.position.set(x, y, z);
    parent.add(m);
    return m;
  };
  const cyl = (parent, r, h, x, y, z, mat, seg = 24, rx = 0, rz = 0) => {
    const m = new THREE.Mesh(new THREE.CylinderGeometry(r, r, h, seg), mat);
    m.position.set(x, y, z);
    m.rotation.set(rx, 0, rz);
    parent.add(m);
    return m;
  };
  function dropGeo(r, h) {
    const pts = [];
    for (let i = 0; i <= 48; i++) {
      const t = (1 - i / 48) * Math.PI;
      pts.push(new THREE.Vector2(Math.max(Math.sin(t) * Math.sin(t / 2), 0.0001) * r, Math.cos(t) * h));
    }
    return new THREE.LatheGeometry(pts, 28);
  }
  const DROP_MAT = new THREE.MeshStandardMaterial({ color: 0xd9f3ff, roughness: 0.02, metalness: 0.2, transparent: true, opacity: 0.5,
                                                    envMapIntensity: 2.6, emissive: 0x5fc3ee,
                                                    emissiveIntensity: 0.12, side: THREE.DoubleSide, depthWrite: false });
  function glassDrop(parent, x, y, z, s) {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    g.scale.setScalar(s);
    const shell = new THREE.Mesh(dropGeo(0.42, 0.55), DROP_MAT);
    shell.renderOrder = 6;
    g.add(shell);
    const core = new THREE.Mesh(dropGeo(0.2, 0.26), new THREE.MeshBasicMaterial({
      color: 0xbdeeff, transparent: true, opacity: 0.55, depthWrite: false }));
    core.position.y = -0.22;
    g.add(core);
    g.userData.spin = { y, t: (x * 7.3) % 6 };
    parent.add(g);
    return g;
  }
  function plant(parent, x, z, s = 1) {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    g.scale.setScalar(s);
    cyl(g, 0.24, 0.5, 0, 0.25, 0, MAT.pot, 20);
    for (let i = 0; i < 10; i++) {
      const a = i / 10 * Math.PI * 2, l = 0.55 + (i % 3) * 0.12;
      const leaf = new THREE.Mesh(new THREE.SphereGeometry(0.11, 8, 6), MAT.leaf);
      leaf.scale.set(0.9, 0.35, 3.2);
      leaf.position.set(Math.cos(a) * 0.25, 0.75 + (i % 4) * 0.12, Math.sin(a) * 0.25);
      leaf.lookAt(Math.cos(a) * l * 2, 1.4 + (i % 3) * 0.2, Math.sin(a) * l * 2);
      g.add(leaf);
    }
    parent.add(g);
  }
  function equipment(parent, x, y, z, type, along) {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    if (along) g.rotation.y = Math.PI / 2;
    if (type === 0) {
      for (let i = 0; i < 3; i++) {
        cyl(g, 0.09, 1.1, 0, 0.14 + i * 0.2, 0, MAT.steel, 20, 0, Math.PI / 2);
        cyl(g, 0.1, 0.06, -0.56, 0.14 + i * 0.2, 0, MAT.blueCap, 20, 0, Math.PI / 2);
        cyl(g, 0.1, 0.06, 0.56, 0.14 + i * 0.2, 0, MAT.blueCap, 20, 0, Math.PI / 2);
      }
    } else if (type === 1) {
      cyl(g, 0.16, 0.8, -0.22, 0.4, 0, MAT.waterGlass, 24);
      cyl(g, 0.17, 0.06, -0.22, 0.83, 0, MAT.steel, 24);
      cyl(g, 0.13, 0.95, 0.22, 0.48, 0, MAT.steel, 24);
      cyl(g, 0.14, 0.05, 0.22, 0.97, 0, MAT.blueCap, 24);
      cyl(g, 0.03, 0.44, 0, 0.6, 0, MAT.darkSteel, 12, 0, Math.PI / 2);
    } else {
      for (let i = 0; i < 3; i++) cyl(g, 0.08, 0.7, -0.3 + i * 0.3, 0.35, 0, MAT.steel, 18);
      cyl(g, 0.03, 0.8, 0, 0.62, 0, MAT.darkSteel, 10, 0, Math.PI / 2);
      for (let i = 0; i < 3; i++) cyl(g, 0.05, 0.08, -0.3 + i * 0.3, 0.74, 0, MAT.blueCap, 14);
    }
    parent.add(g);
  }
  function kiosk(parent, x, z, facing) {
    const g = new THREE.Group();
    g.position.set(x, 0, z);
    g.rotation.y = facing;
    box(g, 0.08, 1.0, 0.08, 0, 0.5, 0, MAT.steel);
    box(g, 0.34, 0.04, 0.3, 0, 0.02, 0, MAT.steel);
    const head = new THREE.Group();
    head.position.set(0, 1.05, 0);
    head.rotation.x = -0.6;
    box(head, 0.44, 0.3, 0.04, 0, 0, 0, MAT.black);
    const sc = new THREE.Mesh(new THREE.PlaneGeometry(0.4, 0.26), new THREE.MeshBasicMaterial({ map: screenTex[0] }));
    sc.position.z = 0.022;
    head.add(sc);
    g.add(head);
    parent.add(g);
  }
  function tv(parent, x, y, z, ry, w, tex) {
    const g = new THREE.Group();
    g.position.set(x, y, z);
    g.rotation.y = ry;
    box(g, w + 0.08, w * 0.5625 + 0.08, 0.06, 0, 0, 0, MAT.black);
    const sc = new THREE.Mesh(new THREE.PlaneGeometry(w, w * 0.5625), new THREE.MeshBasicMaterial({ map: tex, toneMapped: false }));
    sc.position.z = 0.032;
    g.add(sc);
    parent.add(g);
  }
  function showcase(parent, x, z, w, d, type, along) {
    box(parent, w, 0.9, d, x, 0.45, z, MAT.white);
    box(parent, w - 0.04, 0.02, d - 0.04, x, 0.91, z, MAT.led);
    box(parent, w, 0.9, d, x, 1.36, z, MAT.glass).renderOrder = 5;
    equipment(parent, x, 0.92, z, type, along);
  }

  // ------------------------------------------------------------ 展厅外壳 -
  (function hall() {
    const zFront = floorMaxZ, zBack = floorMinZ, len = zFront - zBack, cz = (zFront + zBack) / 2;
    const ceil = new THREE.Mesh(new THREE.PlaneGeometry(HALL.x * 2, len), MAT.ceiling);
    ceil.rotation.x = Math.PI / 2;
    ceil.position.set(0, HALL.h + 0.6, cz);
    world.add(ceil);
    for (let x = -HALL.x + 1; x <= HALL.x - 1; x += 2) box(world, 0.08, 0.5, len, x, HALL.h + 0.3, cz, MAT.truss);
    for (let z = zBack; z <= zFront; z += 2) box(world, HALL.x * 2, 0.06, 0.06, 0, HALL.h, z, MAT.truss);
    for (const x of [-7.5, -3.6, 3.6, 7.5]) box(world, 0.16, 0.06, len - 1, x, HALL.h - 0.05, cz, MAT.led);
    for (const x of [-5.4, 5.4]) {
      box(world, 0.06, 0.06, len - 2, x, HALL.h - 0.25, cz, MAT.black);
      for (let z = zBack + 2; z < zFront - 1; z += 3.6) cyl(world, 0.08, 0.24, x, HALL.h - 0.42, z, MAT.black, 12, 0, x < 0 ? -0.5 : 0.5);
    }
    box(world, 0.3, HALL.h + 0.6, len, -HALL.x, (HALL.h + 0.6) / 2, cz, MAT.wallGrey);
    const outside = canvasTexture(1024, 512, (x) => {
      const g = x.createLinearGradient(0, 0, 0, 512);
      g.addColorStop(0, "#cfe6f6"); g.addColorStop(1, "#eef6fb");
      x.fillStyle = g; x.fillRect(0, 0, 1024, 512);
      let seed = 3;
      const r = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
      for (let i = 0; i < 90; i++) {
        x.fillStyle = `rgba(${60 + r() * 40},${120 + r() * 50},${60 + r() * 30},.85)`;
        x.beginPath(); x.arc(r() * 1024, 260 + r() * 200, 30 + r() * 60, 0, Math.PI * 2); x.fill();
      }
      x.fillStyle = "#b9bfc4"; x.fillRect(0, 470, 1024, 42);
    });
    outside.wrapS = THREE.RepeatWrapping;
    outside.repeat.set(len / 20, 1);
    const view = new THREE.Mesh(new THREE.PlaneGeometry(len, HALL.h + 0.6), new THREE.MeshBasicMaterial({ map: outside }));
    view.rotation.y = -Math.PI / 2;
    view.position.set(HALL.x + 1.5, (HALL.h + 0.6) / 2, cz);
    world.add(view);
    for (let z = zBack; z <= zFront; z += 2.2) box(world, 0.16, HALL.h + 0.6, 0.12, HALL.x, (HALL.h + 0.6) / 2, z, MAT.darkSteel);
    for (const y of [0.05, 3.2, HALL.h + 0.5]) box(world, 0.16, 0.12, len, HALL.x, y, cz, MAT.darkSteel);
    box(world, HALL.x * 2, HALL.h + 0.6, 0.3, 0, (HALL.h + 0.6) / 2, zFront, MAT.wallGrey);
    box(world, HALL.x * 2, HALL.h + 0.6, 0.3, 0, (HALL.h + 0.6) / 2, zBack, MAT.wallGrey);
  })();

  // 门头两侧的白色展墙（电视、玻璃展柜、绿植）
  for (const side of [-1, 1]) {
    const g = new THREE.Group();
    world.add(g);
    const x = side * 8.6, z = STYLE.arch.z - 0.6;
    box(g, 4.6, 3.9, 0.3, x, 1.95, z - 1.2, MAT.white);
    box(g, 4.6, 0.04, 0.3, x, 0.03, z - 1.2, MAT.led);
    box(g, 0.3, 3.9, 3.2, x + side * 2.3, 1.95, z + 0.2, MAT.white);
    tv(g, x, 2.35, z - 1.03, 0, 2.3, screenTex[side < 0 ? 0 : 1]);
    showcase(g, x - side * 0.5, z - 0.6, 1.9, 0.7, side < 0 ? 0 : 1);
    plant(g, x - side * 1.95, z - 0.45, 1.0);
    box(g, 4.4, 0.04, 0.04, x, 3.9, z - 1.03, MAT.led);
  }

  // ------------------------------------------------------------ 入口门头 -
  const archZ = STYLE.arch.z;
  const AW = STYLE.arch.beamW + 0.7, AH = STYLE.arch.height;
  for (const side of [-1, 1]) {
    box(world, 0.5, AH + 0.55, 0.62, side * (STYLE.arch.postX + 0.2), (AH + 0.55) / 2, archZ, MAT.navy);
  }
  box(world, AW, STYLE.arch.beamH + 0.3, 0.62, 0, AH + 0.05, archZ, MAT.navy);
  // 灯箱：效果图裁切的底图（水波 + 玻璃水滴）+ 程序写入的分类名
  function drawArch(ctx, canvas, bg) {
    const W = canvas.width, H = canvas.height;
    if (bg) ctx.drawImage(bg, 0, 0, W, H);
    else {
      const g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, "#ffffff"); g.addColorStop(1, "#eef5fa");
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      waves(ctx, W, H, H * 0.75, H * 0.12, 0.22);
    }
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.fillStyle = "#1b3a72";
    fitFont(ctx, data.category.name, 900, Math.round(H * 0.44), 40, W * 0.62);
    ctx.fillText(data.category.name, W * 0.064, H * 0.47, W * 0.62);
    ctx.fillStyle = "#4f6488";
    ctx.font = `500 ${Math.round(H * 0.075)}px ${FONT}`;
    ctx.fillText(fmt(T("count", "共 {n} 家企业展位 · 点击展位进入企业主页"), { n: data.total || booths.length }),
                 W * 0.066, H * 0.82, W * 0.5);
  }
  const archTex = canvasTexture(1590, 320, (ctx, c) => drawArch(ctx, c, null));
  const archSign = new THREE.Mesh(new THREE.PlaneGeometry(AW - 0.36, STYLE.arch.beamH - 0.06),
    new THREE.MeshBasicMaterial({ map: archTex, toneMapped: false }));
  archSign.position.set(0, AH + 0.05, archZ + 0.315);
  world.add(archSign);
  const archDrop = glassDrop(world, AW / 2 - 0.9, AH + 0.1, archZ + 0.55, 0.95);
  box(world, AW - 0.2, 0.04, 0.04, 0, AH - 0.62, archZ + 0.32, MAT.led);

  // ---------------------------------------------------------------- 展位 -
  const geo = {
    platform: new THREE.BoxGeometry(B.depth, 0.08, B.length),
    back: new THREE.BoxGeometry(0.16, 3.3, B.length),
    lightbox: new THREE.PlaneGeometry(B.length - 0.3, 0.85),
    post: new THREE.BoxGeometry(0.16, 3.3, 0.16),
    header: new THREE.BoxGeometry(0.2, 1.24, B.length),
    glassSide: new THREE.BoxGeometry(B.depth - 0.2, 2.2, 0.03),
    sign: new THREE.PlaneGeometry(B.signW, B.signH),
  };

  function signTexture(info, color) {
    const ink = "#" + color.getHexString();
    const DESIGN_W = 1024, DESIGN_H = 340;
    const cw = small ? 768 : DESIGN_W, ch = small ? 255 : DESIGN_H;
    const canvas = document.createElement("canvas");
    canvas.width = cw;
    canvas.height = ch;
    const ctx = canvas.getContext("2d");
    ctx.setTransform(cw / DESIGN_W, 0, 0, ch / DESIGN_H, 0, 0);
    let logo = null;

    function initial() {
      return Array.from(String(info.name || "?").trim())[0] || "?";
    }

    function draw() {
      ctx.clearRect(0, 0, DESIGN_W, DESIGN_H);
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, DESIGN_W, DESIGN_H);
      const sg = ctx.createLinearGradient(0, 20, 0, DESIGN_H);
      sg.addColorStop(0, "rgba(240,245,255,0)");
      sg.addColorStop(1, "rgba(222,232,252,.55)");
      ctx.fillStyle = sg;
      ctx.fillRect(0, 20, DESIGN_W, DESIGN_H - 20);
      const top = ctx.createLinearGradient(0, 0, DESIGN_W, 0);
      top.addColorStop(0, "#1d3a78");
      top.addColorStop(1, "#2f74c0");
      ctx.fillStyle = top;
      ctx.fillRect(0, 0, DESIGN_W, 20);
      ctx.fillStyle = "#d7e2fb";
      ctx.fillRect(0, DESIGN_H - 2, DESIGN_W, 2);

      // 左侧 Logo 方块：上传的 Logo 或首字兜底
      const bx = 30, by = 46, bs = 248, br = 28;
      roundPath(ctx, bx, by, bs, bs, br);
      ctx.save();
      ctx.clip();
      if (logo) {
        ctx.fillStyle = "#f2f6ff";
        ctx.fillRect(bx, by, bs, bs);
        drawContain(ctx, logo, bx, by, bs, bs, 18);
      } else {
        ctx.fillStyle = ink;
        ctx.fillRect(bx, by, bs, bs);
        ctx.fillStyle = "#ffffff";
        ctx.font = `700 138px ${FONT}`;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(initial(), bx + bs / 2, by + bs / 2 + 6);
      }
      ctx.restore();
      roundPath(ctx, bx, by, bs, bs, br);
      ctx.strokeStyle = "#d2defb";
      ctx.lineWidth = 2;
      ctx.stroke();

      // 企业名（自动缩字，长名字也不溢出）
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillStyle = "#26385f";
      fitFont(ctx, info.name || "", 700, 64, 34, 672);
      ctx.fillText(info.name || "", 312, 118, 672);

      if (info.meta) {
        ctx.fillStyle = "#5a6c90";
        ctx.font = `500 30px ${FONT}`;
        ctx.fillText(info.meta, 312, 198, 672);
      }
      ctx.fillStyle = ink;
      ctx.font = `700 28px ${FONT}`;
      ctx.fillText(T("hint", HINT_TEXT), 312, 270, 400);
    }

    draw();
    const texture = new THREE.CanvasTexture(canvas);
    if ("colorSpace" in texture) texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = Math.min(4, renderer.capabilities.getMaxAnisotropy());

    const image = new Image();
    image.decoding = "async";
    image.onload = () => {
      logo = image;
      draw();
      texture.needsUpdate = true;
    };
    image.onerror = () => {};
    if (info.logo) image.src = info.logo;
    return texture;
  }

  const booths3d = [];
  booths.forEach((info, index) => {
    const side = index % 2 === 0 ? -1 : 1;
    const row = Math.floor(index / 2);
    const z = -row * spacing;
    const tint = new THREE.Color(PALETTE[index % PALETTE.length]);
    const group = new THREE.Group();
    group.position.z = z;
    const add = (geometry, mat, x, y, zz) => {
      const mesh = new THREE.Mesh(geometry, mat);
      mesh.position.set(x, y, zz);
      group.add(mesh);
      return mesh;
    };
    const X0 = side * B.front, XB = side * (B.front + B.depth);
    add(geo.platform, MAT.white, side * (B.front + B.depth / 2), 0.04, 0);
    add(new THREE.BoxGeometry(0.02, 0.03, B.length), MAT.led, X0 + side * 0.01, 0.06, 0);
    add(geo.back, MAT.white, XB - side * 0.08, 1.65, 0);
    const lb = add(geo.lightbox, new THREE.MeshBasicMaterial({ map: lightboxTex, toneMapped: false }), XB - side * 0.17, 2.75, 0);
    lb.rotation.y = side < 0 ? Math.PI / 2 : -Math.PI / 2;
    tv(group, XB - side * 0.2, 1.65, 0.65, side < 0 ? Math.PI / 2 : -Math.PI / 2, 1.5, screenTex[index % 2]);
    for (const end of [-1, 1]) add(geo.post, MAT.navy, X0 + side * 0.08, 1.65, end * (B.length / 2 - 0.08));
    add(geo.header, MAT.navy, X0 + side * 0.1, B.signY + 0.02, 0);
    for (const end of [-1, 1]) {
      add(geo.glassSide, MAT.glass, side * (B.front + B.depth / 2), 1.18, end * (B.length / 2 - 0.05)).renderOrder = 5;
      add(new THREE.BoxGeometry(B.depth - 0.2, 0.04, 0.05), MAT.steel, side * (B.front + B.depth / 2), 2.28, end * (B.length / 2 - 0.05));
    }
    showcase(group, side * (B.front + 1.75), -0.75, 0.8, 1.6, (index + 1) % 3, true);
    equipment(group, side * (B.front + 1.0), 0.08, 0.9, index % 3, true);
    kiosk(group, side * (B.front + 0.45), 0.55, side < 0 ? -Math.PI / 2 + 0.3 : Math.PI / 2 - 0.3);
    if (index % 2 === 0 || booths.length < 3) plant(group, side * (B.front + B.depth - 0.5), -B.length / 2 + 0.45, 0.85);

    const sign = new THREE.Mesh(geo.sign, new THREE.MeshBasicMaterial({ map: signTexture(info, tint), toneMapped: false }));
    sign.position.set(side * (B.front - 0.04), B.signY, 0);
    sign.rotation.y = side < 0 ? Math.PI / 2 : -Math.PI / 2;
    group.add(sign);

    group.traverse((obj) => { if (obj.isMesh) obj.userData.booth = group; });
    group.userData = { id: info.id, url: info.url, sign, name: info.name || "" };
    world.add(group);
    booths3d.push(group);
  });

  // ------------------------------------------------------------ 尽头主题墙 -
  box(world, 11.2, 4.4, 0.3, 0, 2.2, endZ - 0.16, MAT.white);
  box(world, 11.2, 0.04, 0.3, 0, 0.03, endZ - 0.1, MAT.led);
  function drawWall(ctx, canvas, bg) {
    const W = canvas.width, H = canvas.height;
    if (bg) ctx.drawImage(bg, 0, 0, W, H);
    else {
      const g = ctx.createLinearGradient(0, 0, 0, H);
      g.addColorStop(0, "#ffffff"); g.addColorStop(1, "#f1f6fa");
      ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
      waves(ctx, W, H, H * 0.7, H * 0.14, 0.3);
    }
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";
    ctx.fillStyle = "#3a72b8";
    ctx.font = `600 ${Math.round(H * 0.045)}px ${FONT}`;
    ctx.fillText(fmt(T("wall", "{category} · 行业门户"), { category: data.category.name }), W * 0.06, H * 0.16, W * 0.8);
    ctx.fillStyle = "#1b3a72";
    fitFont(ctx, data.category.name, 900, Math.round(H * 0.2), 30, W * 0.6);
    ctx.fillText(data.category.name, W * 0.055, H * 0.38, W * 0.6);
    ctx.fillStyle = "#4f6488";
    ctx.font = `500 ${Math.round(H * 0.042)}px ${FONT}`;
    ctx.fillText(fmt(T("count", "共 {n} 家企业展位 · 点击展位进入企业主页"), { n: data.total || booths.length }), W * 0.06, H * 0.54, W * 0.85);
    ctx.fillStyle = "#7a8aa6";
    ctx.font = `500 ${Math.round(H * 0.036)}px ${FONT}`;
    ctx.fillText(T("keys", "W A S D / 方向键 · 拖动转向 · 自动漫游"), W * 0.06, H * 0.62, W * 0.85);
  }
  const wallTex = canvasTexture(1400, 575, (ctx, c) => drawWall(ctx, c, null));
  const endBoard = new THREE.Mesh(new THREE.PlaneGeometry(10.6, 4.1),
    new THREE.MeshBasicMaterial({ map: wallTex, toneMapped: false }));
  endBoard.position.set(0, 2.2, endZ + 0.01);
  world.add(endBoard);
  {
    const wire = new THREE.Mesh(new THREE.CylinderGeometry(0.006, 0.006, 3.0, 4), MAT.darkSteel);
    wire.position.set(0, HALL.h - 1.5, endZ + 2.8);
    world.add(wire);
    glassDrop(world, 0, 4.2, endZ + 2.8, 1.6);
  }
  void archDrop;

  // 效果图裁切贴图到位后替换（门头灯箱、主题墙、电视、展位灯箱）
  Promise.all(["hall-sign.jpg", "hall-wall.jpg", "hall-tv-a.jpg", "hall-tv-b.jpg", "hall-lightbox.jpg"]
    .map((n) => loadImg(n).catch(() => null))).then(([sign, wall, tvA, tvB, lbox]) => {
    if (sign) archTex.userData.redraw((ctx, c) => drawArch(ctx, c, sign));
    if (wall) wallTex.userData.redraw((ctx, c) => drawWall(ctx, c, wall));
    [tvA, tvB].forEach((im, k) => { if (im) screenTex[k].userData.redraw((ctx, c) => ctx.drawImage(im, 0, 0, c.width, c.height)); });
    if (lbox) lightboxTex.userData.redraw((ctx, c) => ctx.drawImage(lbox, 0, 0, c.width, c.height));
  });


  // ------------------------------------------------------------ 静态合批 -
  // 把同材质的静态小部件（网架、灯带、展柜、设备、展墙…）合并成一个网格，大幅减少绘制调用。
  // 招牌（悬停放大）、水滴（动画）保持独立；展位合并后仍挂在原展位组内，点击/悬停不受影响。
  function mergeStatic(rootObj, keep) {
    rootObj.updateMatrixWorld(true);
    const inv = new THREE.Matrix4().copy(rootObj.matrixWorld).invert();
    const buckets = new Map(), drop = [];
    rootObj.traverse((o) => {
      if (!o.isMesh || Array.isArray(o.material) || keep(o)) return;
      for (let n = o.parent; n && n !== rootObj; n = n.parent) if (n.userData && n.userData.spin) return;
      const g = o.geometry;
      if (!g.attributes.position || !g.attributes.normal || !g.attributes.uv) return;
      const k = o.material.uuid + "|" + o.renderOrder;
      if (!buckets.has(k)) buckets.set(k, { mat: o.material, order: o.renderOrder, list: [] });
      const m = new THREE.Matrix4().multiplyMatrices(inv, o.matrixWorld);
      buckets.get(k).list.push({ g, m });
      drop.push(o);
    });
    drop.forEach((o) => o.parent && o.parent.remove(o));
    buckets.forEach((b) => {
      let n = 0;
      const parts = b.list.map(({ g, m }) => {
        const c = (g.index ? g.toNonIndexed() : g.clone()).applyMatrix4(m);
        n += c.attributes.position.count;
        return c;
      });
      const pos = new Float32Array(n * 3), nor = new Float32Array(n * 3), uv = new Float32Array(n * 2);
      let o3 = 0, o2 = 0;
      parts.forEach((c) => {
        pos.set(c.attributes.position.array, o3);
        nor.set(c.attributes.normal.array, o3);
        uv.set(c.attributes.uv.array, o2);
        o3 += c.attributes.position.count * 3;
        o2 += c.attributes.position.count * 2;
        c.dispose();
      });
      const geom = new THREE.BufferGeometry();
      geom.setAttribute("position", new THREE.BufferAttribute(pos, 3));
      geom.setAttribute("normal", new THREE.BufferAttribute(nor, 3));
      geom.setAttribute("uv", new THREE.BufferAttribute(uv, 2));
      geom.computeBoundingSphere();
      const mesh = new THREE.Mesh(geom, b.mat);
      mesh.renderOrder = b.order;
      rootObj.add(mesh);
    });
  }
  booths3d.forEach((g) => {
    mergeStatic(g, (o) => o === g.userData.sign);
    g.traverse((obj) => { if (obj.isMesh) obj.userData.booth = g; });
  });
  {
    const boothSet = new Set(booths3d);
    const keepWorld = (o) => {
      for (let n = o; n; n = n.parent) if (boothSet.has(n)) return true;
      return o === archSign || o === endBoard;
    };
    mergeStatic(world, keepWorld);
  }

  // ------------------------------------------------------------ 抛光地面倒影 -
  const spinners = [];
  let reflection = null;
  if (useMirror) {
    const saved = new Map();
    world.traverse((o) => {
      saved.set(o, o.userData);
      o.userData = o.userData && o.userData.spin ? { spin: { ...o.userData.spin } } : {};
    });
    reflection = world.clone(true);
    saved.forEach((ud, o) => { o.userData = ud; });
    reflection.scale.y = -1;
    scene.add(reflection);
  }
  world.traverse((o) => { if (o.userData && o.userData.spin) spinners.push(o); });
  if (reflection) {
    reflection.traverse((o) => { if (o.userData && o.userData.spin) spinners.push(o); });
    const mirrored = [];
    reflection.traverse((o) => { if (o.isMesh && o.geometry === geo.sign) mirrored.push(o); });
    booths3d.forEach((g, i) => { if (mirrored[i]) g.userData.mirrorSign = mirrored[i]; });
  }
  let sceneTime = 0;
  function tick(dt) {
    sceneTime += dt;
    spinners.forEach((o) => {
      const s = o.userData.spin;
      o.rotation.y += dt * 0.4;
      o.position.y = s.y + Math.sin(sceneTime * 1.2 + s.t) * 0.06;
    });
    ripple.material.opacity = 0.65 + Math.sin(sceneTime * 1.6) * 0.15;
  }

  // ---------------------------------------------------------------- 漫游状态 -
  const state = {
    x: 0, z: STYLE.camera.startZ, yaw: 0, pitch: STYLE.camera.pitch,
    auto: false, autoTime: 0, dragging: false, pointerId: null, moved: 0,
    lastX: 0, lastY: 0, hovered: null,
  };
  const moving = { forward: false, back: false, left: false, right: false };
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();

  const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));

  // ------------------------------------------------------------ 入口效果图画面 -
  // 站在入口（初始位置、未转向、未漫游）时显示与 Designer (19) 一致的渲染画面，分类名由代码写到灯箱上；
  // 图上左右两个玻璃展位对应第 1、2 个企业展位，悬停高亮、点击进入企业主页。
  // 一旦前进/转向/拖动/自动漫游，平滑淡出到 3D 场景；「回到入口」/R 键回到起点后再淡入。
  const POSTER = {
    w: 1536, h: 1024,
    poly: [[[418, 344], [560, 392], [560, 802], [418, 832]], [[985, 392], [1135, 344], [1135, 832], [985, 802]]],
    tag: [[489, 372], [1060, 372]],
    title: { x: 425, y: 231, size: 84, maxW: 560 },
    wall: { x: 585, y: 553, size: 46, maxW: 330 },
  };
  const poster = { el: null, img: null, cv: null, ready: false, a: 0, box: { x: 0, y: 0, s: 1 } };
  (function buildPoster() {
    const wrap = document.createElement("div");
    wrap.className = "tour-poster";
    wrap.setAttribute("aria-hidden", "true");
    wrap.style.cssText = "position:absolute;inset:0;pointer-events:none;opacity:0;overflow:hidden;background:#e9ebee;z-index:1";
    const bg = document.createElement("div");
    bg.style.cssText = "position:absolute;inset:-40px;background-size:cover;background-position:center;" +
      "filter:blur(36px) saturate(.6) brightness(1.05);opacity:.7";
    const img = document.createElement("img");
    img.alt = "";
    img.style.cssText = "position:absolute;left:0;top:0;transform-origin:0 0;max-width:none;" +
      "-webkit-mask-image:linear-gradient(90deg,transparent 0,#000 7%,#000 93%,transparent 100%);" +
      "mask-image:linear-gradient(90deg,transparent 0,#000 7%,#000 93%,transparent 100%)";
    const cv = document.createElement("canvas");
    cv.style.cssText = "position:absolute;inset:0;width:100%;height:100%";
    wrap.append(bg, img, cv);
    host.appendChild(wrap);
    Object.assign(poster, { el: wrap, img, cv, bg });
    loadImg("hall-hero.jpg").then((im) => {
      img.src = im.src;
      bg.style.backgroundImage = `url("${im.src}")`;
      poster.ready = true;
      layoutPoster();
      if (atStart()) { poster.a = 1; wrap.style.opacity = "1"; }
    }).catch(() => { wrap.remove(); poster.el = null; });
  })();
  function layoutPoster() {
    if (!poster.el) return;
    const W = host.clientWidth || 1, H = host.clientHeight || 1;
    const narrow = W / H < 1.1;
    const s = narrow ? Math.max(H / POSTER.h, W / (POSTER.w * 0.62)) : Math.max(H * 1.02 / POSTER.h, W * 0.78 / POSTER.w);
    const x = (W - POSTER.w * s) / 2;
    const y = Math.min(0, Math.max(H - POSTER.h * s, H * 0.5 - 470 * s));
    poster.box = { x, y, s, W, H };
    poster.img.style.width = POSTER.w + "px";
    poster.img.style.height = POSTER.h + "px";
    poster.img.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) scale(${s.toFixed(5)})`;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    poster.cv.width = Math.round(W * dpr);
    poster.cv.height = Math.round(H * dpr);
    drawPoster();
  }
  const pxy = (pt) => ({ x: poster.box.x + pt[0] * poster.box.s, y: poster.box.y + pt[1] * poster.box.s });
  function drawPoster() {
    if (!poster.cv) return;
    const c = poster.cv.getContext("2d"), b = poster.box, k = poster.cv.width / (b.W || 1);
    c.setTransform(1, 0, 0, 1, 0, 0);
    c.clearRect(0, 0, poster.cv.width, poster.cv.height);
    c.setTransform(k, 0, 0, k, 0, 0);
    // 灯箱与主题墙上的分类名（效果图上的原字已抹去，这里按当前分类写入）
    const name = data.category.name;
    [POSTER.title, POSTER.wall].forEach((t) => {
      c.save();
      c.translate(b.x + t.x * b.s, b.y + t.y * b.s);
      c.scale(b.s, b.s);
      c.textBaseline = "middle";
      c.textAlign = "left";
      c.fillStyle = "#1b3a72";
      fitFont(c, name, 900, t.size, 24, t.maxW);
      c.shadowColor = "rgba(20,40,90,.18)";
      c.shadowBlur = 2;
      c.fillText(name, 0, 0, t.maxW);
      c.restore();
    });
    // 展位：悬停高亮 + 企业名标签
    POSTER.poly.forEach((poly, i) => {
      const g = booths3d[i];
      if (!g) return;
      const hot = state.hovered === g;
      if (hot) {
        c.beginPath();
        poly.forEach((pt, n) => { const p = pxy(pt); if (n) c.lineTo(p.x, p.y); else c.moveTo(p.x, p.y); });
        c.closePath();
        c.fillStyle = "rgba(120,200,255,.14)";
        c.fill();
        c.save();
        c.shadowColor = "rgba(90,180,255,.9)";
        c.shadowBlur = 16;
        c.strokeStyle = "rgba(170,225,255,.95)";
        c.lineWidth = 2.5;
        c.stroke();
        c.restore();
      }
      const p = pxy(POSTER.tag[i]), label = g.userData.name || "";
      if (!label) return;
      c.font = `700 ${Math.max(11, Math.round(13 * Math.min(1.3, b.s / 0.7)))}px ${FONT}`;
      const tw = Math.min(c.measureText(label).width, 260), pad = 10, h = 26;
      c.fillStyle = hot ? "rgba(29,58,120,.95)" : "rgba(255,255,255,.92)";
      roundPath(c, p.x - tw / 2 - pad, p.y - h / 2, tw + pad * 2, h, 13);
      c.fill();
      c.fillStyle = hot ? "#ffffff" : "#1b3a72";
      c.textAlign = "center";
      c.textBaseline = "middle";
      c.fillText(label, p.x, p.y + 1, 260);
    });
  }
  function inPoly(px, py, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const xi = poly[i][0], yi = poly[i][1], xj = poly[j][0], yj = poly[j][1];
      if ((yi > py) !== (yj > py) && px < (xj - xi) * (py - yi) / (yj - yi) + xi) inside = !inside;
    }
    return inside;
  }
  function posterBooth(event) {
    const r = host.getBoundingClientRect(), b = poster.box;
    const ix = (event.clientX - r.left - b.x) / b.s, iy = (event.clientY - r.top - b.y) / b.s;
    for (let i = 0; i < POSTER.poly.length; i++) if (booths3d[i] && inPoly(ix, iy, POSTER.poly[i])) return booths3d[i];
    return null;
  }
  function atStart() {
    return !state.auto && !Object.keys(moving).some((k) => moving[k]) &&
      Math.abs(state.x) < 0.02 && Math.abs(state.z - STYLE.camera.startZ) < 0.02 &&
      Math.abs(state.yaw) < 0.01 && Math.abs(state.pitch - STYLE.camera.pitch) < 0.01;
  }
  const posterOn = () => poster.ready && poster.a > 0.5;
  let posterHover = null;
  function updatePoster(dt) {
    if (!poster.el || !poster.ready) return;
    const want = atStart() ? 1 : 0;
    poster.a += (want - poster.a) * (1 - Math.exp(-dt * (want ? 4 : 7)));
    if (Math.abs(want - poster.a) < 0.003) poster.a = want;
    poster.el.style.opacity = poster.a.toFixed(3);
    if (posterHover !== state.hovered) { posterHover = state.hovered; drawPoster(); }
  }
  addEventListener("resize", layoutPoster);
  if (window.ResizeObserver) new ResizeObserver(layoutPoster).observe(host);


  function setHover(group) {
    if (state.hovered === group) return;
    if (state.hovered) {
      state.hovered.userData.sign.scale.setScalar(1);
      if (state.hovered.userData.mirrorSign) state.hovered.userData.mirrorSign.scale.setScalar(1);
    }
    state.hovered = group;
    if (group) {
      group.userData.sign.scale.setScalar(STYLE.look.hoverScale);
      if (group.userData.mirrorSign) group.userData.mirrorSign.scale.setScalar(STYLE.look.hoverScale);
    }
    host.style.cursor = state.dragging ? "grabbing" : group ? "pointer" : "grab";
  }

  function raycast(event) {
    if (posterOn()) return posterBooth(event);
    const box = host.getBoundingClientRect();
    if (!box.width || !box.height) return null;
    pointer.set(((event.clientX - box.left) / box.width) * 2 - 1,
                -((event.clientY - box.top) / box.height) * 2 + 1);
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(booths3d, true)[0];
    return hit ? hit.object.userData.booth : null;
  }

  function setAuto(on) {
    if (autoBtn) {
      autoBtn.classList.toggle("on", on);
      autoBtn.setAttribute("aria-pressed", on ? "true" : "false");
      autoBtn.setAttribute("aria-label", on ? T("autoPause", "暂停漫游") : T("auto", "自动漫游"));
      const label = autoBtn.querySelector(".tour-btn-label");
      if (label) label.textContent = on ? T("autoPause", "暂停漫游") : T("auto", "自动漫游");
    }
  }

  function stopAuto() {
    if (!state.auto) return;
    state.auto = false;
    setAuto(false);
  }

  function reset() {
    stopAuto();
    state.x = 0;
    state.z = STYLE.camera.startZ;
    state.yaw = 0;
    state.pitch = STYLE.camera.pitch;
    setHover(null);
    for (const key of Object.keys(moving)) moving[key] = false;
    document.querySelectorAll(".tour-pad .tour-btn").forEach((btn) => btn.classList.remove("on"));
  }

  host.addEventListener("contextmenu", (event) => event.preventDefault());

  // 拖动转向 / 点击展位进入企业
  host.addEventListener("pointerdown", (event) => {
    if (event.pointerType === "mouse" && event.button !== 0) return;
    if (state.pointerId !== null) return;
    state.pointerId = event.pointerId;
    state.dragging = true;
    state.moved = 0;
    state.lastX = event.clientX;
    state.lastY = event.clientY;
    stopAuto();
    try { host.setPointerCapture(event.pointerId); } catch (error) {}
    host.style.cursor = "grabbing";
  });

  host.addEventListener("pointermove", (event) => {
    if (state.dragging && event.pointerId === state.pointerId) {
      const dx = event.clientX - state.lastX;
      const dy = event.clientY - state.lastY;
      state.lastX = event.clientX;
      state.lastY = event.clientY;
      state.moved += Math.abs(dx) + Math.abs(dy);
      state.yaw -= dx * STYLE.motion.dragX;
      state.pitch = clamp(state.pitch - dy * STYLE.motion.dragY,
                          STYLE.motion.pitchMin, STYLE.motion.pitchMax);
    } else if (state.pointerId === null) {
      setHover(raycast(event));
    }
  });

  function releaseLook(event) {
    if (event.pointerId !== state.pointerId) return;
    const wasClick = event.type === "pointerup" && state.moved < 8;
    state.pointerId = null;
    state.dragging = false;
    try { host.releasePointerCapture(event.pointerId); } catch (error) {}
    if (wasClick) {
      const target = raycast(event);
      if (target && target.userData.url) {
        location.href = target.userData.url;
        return;
      }
    }
    setHover(raycast(event));
  }
  host.addEventListener("pointerup", releaseLook);
  host.addEventListener("pointercancel", (event) => {
    if (event.pointerId !== state.pointerId) return;
    state.pointerId = null;
    state.dragging = false;
    host.style.cursor = state.hovered ? "pointer" : "grab";
  });
  host.addEventListener("pointerleave", () => {
    if (!state.dragging) setHover(null);
  });

  // 键盘：W A S D / 方向键移动，R 回到入口
  const KEYS = {
    KeyW: "forward", ArrowUp: "forward", KeyS: "back", ArrowDown: "back",
    KeyA: "left", ArrowLeft: "left", KeyD: "right", ArrowRight: "right",
  };
  addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    const tag = ((event.target && event.target.tagName) || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    const dir = KEYS[event.code] || KEYS[event.key];
    if (dir) {
      moving[dir] = true;
      stopAuto();
      event.preventDefault();
    } else if (event.code === "KeyR") {
      reset();
      event.preventDefault();
    }
  });
  addEventListener("keyup", (event) => {
    const dir = KEYS[event.code] || KEYS[event.key];
    if (dir) moving[dir] = false;
  });
  addEventListener("blur", () => {
    for (const key of Object.keys(moving)) moving[key] = false;
    document.querySelectorAll(".tour-pad .tour-btn").forEach((btn) => btn.classList.remove("on"));
  });

  // 屏幕按钮（触控按住生效）
  document.querySelectorAll("[data-move],[data-turn]").forEach((btn) => {
    const key = btn.dataset.move || btn.dataset.turn;
    const set = (on) => {
      if (!(key in moving)) return;
      moving[key] = on;
      btn.classList.toggle("on", on);
      if (on) stopAuto();
    };
    btn.addEventListener("pointerdown", (event) => {
      event.preventDefault();
      try { btn.setPointerCapture(event.pointerId); } catch (error) {}
      set(true);
    });
    for (const type of ["pointerup", "pointercancel", "lostpointercapture"]) {
      btn.addEventListener(type, () => set(false));
    }
    btn.addEventListener("keydown", (event) => {
      if (event.key === " " || event.key === "Enter") {
        event.preventDefault();
        set(true);
      }
    });
    btn.addEventListener("keyup", (event) => {
      if (event.key === " " || event.key === "Enter") {
        event.preventDefault();
        set(false);
      }
    });
    btn.addEventListener("contextmenu", (event) => event.preventDefault());
  });

  if (autoBtn) {
    autoBtn.addEventListener("click", () => {
      if (state.auto) {
        stopAuto();
        return;
      }
      if (state.z <= minZ + 0.9) {
        state.x = 0;
        state.z = STYLE.camera.startZ;
        state.yaw = 0;
        state.pitch = STYLE.camera.pitch;
      }
      state.auto = true;
      state.autoTime = 0;
      setAuto(true);
    });
  }
  const resetBtn = document.querySelector('[data-tour="reset"]');
  if (resetBtn) resetBtn.addEventListener("click", reset);

  // ------------------------------------------------------------ 尺寸与渲染循环 -
  function resize() {
    const width = host.clientWidth || 1;
    const height = host.clientHeight || 1;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  if (window.ResizeObserver) new ResizeObserver(resize).observe(host);
  resize();

  host.style.cursor = "grab";
  const clock = new THREE.Clock();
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


  function frame() {
    const dt = Math.min(clock.getDelta(), 0.05);
    if (state.auto) {
      state.autoTime += dt;
      state.z -= STYLE.motion.autoSpeed * dt;
      const lookAt = Math.sin(state.autoTime * 0.8) * 0.34;
      state.yaw += (lookAt - state.yaw) * Math.min(1, dt * 1.6);
      state.pitch += (STYLE.camera.pitch - state.pitch) * Math.min(1, dt * 2);
      if (state.z <= minZ + 0.45) {
        state.z = minZ + 0.45;
        stopAuto();
      }
    } else {
      const turn = (moving.left ? 1 : 0) - (moving.right ? 1 : 0);
      state.yaw += turn * STYLE.motion.turn * dt;
      const forward = (moving.forward ? 1 : 0) - (moving.back ? 1 : 0);
      if (forward) {
        state.x += -Math.sin(state.yaw) * forward * STYLE.motion.speed * dt;
        state.z += -Math.cos(state.yaw) * forward * STYLE.motion.speed * dt;
      }
    }
    state.x = clamp(state.x, -STYLE.bounds.x, STYLE.bounds.x);
    state.z = clamp(state.z, minZ, STYLE.camera.maxZ);
    camera.position.set(state.x, STYLE.camera.eye, state.z);
    camera.rotation.set(state.pitch, state.yaw, 0, "YXZ");
    tick(dt);
    updatePoster(dt);
    // 入口效果图完全盖住画面时，不必渲染后面的 3D 场景
    if (!(poster.ready && poster.a >= 1)) {
      renderer.render(scene, camera);
      adaptQuality(dt * 1000);
    }
    requestAnimationFrame(frame);
  }
  frame();
}


