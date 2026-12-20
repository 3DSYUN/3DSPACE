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
  pixelRatio: { mobile: 1.5, desktop: 2 },
};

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

  // 明亮的浅蓝紫白天博览会灯光（与门户 3D 园区同一套配色）
  scene.add(new THREE.HemisphereLight(0xf0f4ff, 0xa9b9e2, 1.55));
  const key = new THREE.DirectionalLight(0xfff6ea, 1.75);
  key.position.set(7, 15, 8);
  scene.add(key);
  const fill = new THREE.DirectionalLight(0xbcd4ff, 0.55);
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
    return texture;
  }

  // ------------------------------------------------------------------ 地面 -
  const floorMaterial = new Map();
  function material(hex, roughness = 0.8, metalness = 0.03) {
    const token = `${hex}|${roughness}|${metalness}`;
    if (!floorMaterial.has(token)) {
      floorMaterial.set(token, new THREE.MeshStandardMaterial({ color: hex, roughness, metalness }));
    }
    return floorMaterial.get(token);
  }

  const floorTexture = canvasTexture(128, 128, (ctx) => {
    ctx.fillStyle = STYLE.ground.color;
    ctx.fillRect(0, 0, 128, 128);
    ctx.strokeStyle = STYLE.ground.line;
    ctx.lineWidth = 3;
    ctx.strokeRect(1.5, 1.5, 125, 125);
  });
  floorTexture.wrapS = floorTexture.wrapT = THREE.RepeatWrapping;
  const floorMinZ = endZ - 1.8;
  const floorMaxZ = STYLE.camera.startZ + 2.6;
  const floorLen = floorMaxZ - floorMinZ;
  const floorCenterZ = (floorMinZ + floorMaxZ) / 2;
  floorTexture.repeat.set(STYLE.ground.width / STYLE.ground.tile, floorLen / STYLE.ground.tile);
  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(STYLE.ground.width, floorLen),
    new THREE.MeshStandardMaterial({ map: floorTexture, roughness: 0.9, metalness: 0.01 }));
  floor.rotation.x = -Math.PI / 2;
  floor.position.set(0, 0, floorCenterZ);
  scene.add(floor);

  const runner = new THREE.Mesh(
    new THREE.PlaneGeometry(STYLE.aisle.width, floorLen - 1.2),
    new THREE.MeshStandardMaterial({ color: pale(STYLE.aisle.lighten), roughness: 0.94, metalness: 0 }));
  runner.rotation.x = -Math.PI / 2;
  runner.position.set(0, 0.012, floorCenterZ);
  scene.add(runner);

  // ------------------------------------------------------------ 入口门头 -
  const archMat = material(pale(0.26), 0.68, 0.06);
  const archZ = STYLE.arch.z;
  for (const side of [-1, 1]) {
    const post = new THREE.Mesh(new THREE.BoxGeometry(0.24, STYLE.arch.postH, 0.26), archMat);
    post.position.set(side * STYLE.arch.postX, STYLE.arch.postH / 2, archZ);
    scene.add(post);
  }
  const beam = new THREE.Mesh(
    new THREE.BoxGeometry(STYLE.arch.beamW, STYLE.arch.beamH, 0.26), archMat);
  beam.position.set(0, STYLE.arch.height, archZ);
  scene.add(beam);
  const archSign = new THREE.Mesh(
    new THREE.PlaneGeometry(STYLE.arch.beamW - 0.24, STYLE.arch.beamH - 0.08),
    new THREE.MeshBasicMaterial({
      map: canvasTexture(1024, 228, (ctx) => {
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(0, 0, 1024, 228);
        const ag = ctx.createLinearGradient(0, 0, 1024, 0);
        ag.addColorStop(0, "#4d7dff");
        ag.addColorStop(1, "#7b67ff");
        ctx.fillStyle = ag;
        ctx.fillRect(0, 0, 1024, 16);
        ctx.textBaseline = "middle";
        ctx.textAlign = "left";
        ctx.fillStyle = accent;
        ctx.font = `700 32px ${FONT}`;
        ctx.fillText(fmt(T("sign", "{category} · 3D 展馆漫游"), { category: data.category.name }), 40, 62);
        ctx.fillStyle = "#26385f";
        fitFont(ctx, data.category.name, 700, 82, 44, 944);
        ctx.fillText(data.category.name, 40, 132, 944);
        ctx.fillStyle = "#5a6c90";
        ctx.font = `500 25px ${FONT}`;
        ctx.fillText(fmt(T("count", "共 {n} 家企业展位 · 点击展位进入企业主页"),
    { n: data.total || booths.length }), 40, 194, 944);
      }),
      toneMapped: false,
    }));
  archSign.position.set(0, STYLE.arch.height, archZ + 0.135);
  scene.add(archSign);

  // ---------------------------------------------------------------- 展位 -
  const geo = {
    platform: new THREE.BoxGeometry(B.depth, 0.14, B.length),
    back: new THREE.BoxGeometry(0.14, 3.0, B.length),
    panel: new THREE.BoxGeometry(0.04, 1.3, 2.4),
    side: new THREE.BoxGeometry(B.depth, B.sideH, 0.1),
    post: new THREE.BoxGeometry(0.14, 3.24, 0.14),
    header: new THREE.BoxGeometry(0.16, 1.2, 3.74),
    counter: new THREE.BoxGeometry(0.72, 0.95, 1.9),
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
      top.addColorStop(0, "#4d7dff");
      top.addColorStop(1, "#7b67ff");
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
    const c = (t) => "#" + tint.clone().lerp(white, t).getHexString();
    const group = new THREE.Group();
    group.position.z = z;

    const add = (geometry, color, x, y, zz) => {
      const mesh = new THREE.Mesh(geometry, material(color, 0.76, 0.04));
      mesh.position.set(x, y, zz);
      group.add(mesh);
      return mesh;
    };

    // 地台、背墙、半高侧板、门柱、招牌横梁、展台
    add(geo.platform, c(0.88), side * (B.front + B.depth / 2), 0.07, 0);
    add(geo.back, c(0.78), side * (B.front + B.depth - 0.07), 1.54, 0);
    add(geo.panel, c(0.42), side * (B.front + B.depth - 0.16), 1.85, 0);
    for (const end of [-1, 1]) {
      add(geo.side, c(0.82), side * (B.front + B.depth / 2), 0.14 + B.sideH / 2,
          end * (B.length / 2 - 0.06));
    }
    for (const end of [-1, 1]) {
      add(geo.post, c(0.62), side * (B.front + 0.06), 1.76, end * (B.length / 2 - 0.09));
    }
    add(geo.header, c(0.55), side * (B.front + 0.08), B.signY + 0.02, 0);
    add(geo.counter, c(0.86), side * 3.62, 0.615, 0);

    const sign = new THREE.Mesh(geo.sign, new THREE.MeshBasicMaterial({
      map: signTexture(info, tint), toneMapped: false,
    }));
    sign.position.set(side * (B.front - 0.04), B.signY, 0);
    sign.rotation.y = side < 0 ? Math.PI / 2 : -Math.PI / 2;
    group.add(sign);

    group.traverse((obj) => { if (obj.isMesh) obj.userData.booth = group; });
    group.userData = { id: info.id, url: info.url, sign };
    scene.add(group);
    booths3d.push(group);
  });

  // ------------------------------------------------------------ 尽头主题墙 -
  const endFrame = new THREE.Mesh(
    new THREE.BoxGeometry(10.8, 3.7, 0.24), material(pale(0.5), 0.74, 0.04));
  endFrame.position.set(0, 2.0, endZ - 0.13);
  scene.add(endFrame);
  const endBoard = new THREE.Mesh(
    new THREE.PlaneGeometry(10.4, 3.4),
    new THREE.MeshBasicMaterial({
      map: canvasTexture(1024, 334, (ctx) => {
        const g = ctx.createLinearGradient(0, 0, 1024, 334);
        g.addColorStop(0, "#ffffff");
        g.addColorStop(1, pale(0.82));
        ctx.fillStyle = g;
        ctx.fillRect(0, 0, 1024, 334);
        const bg = ctx.createLinearGradient(0, 0, 0, 334);
        bg.addColorStop(0, "#4d7dff");
        bg.addColorStop(1, "#7b67ff");
        ctx.fillStyle = bg;
        ctx.fillRect(0, 0, 26, 334);
        ctx.globalAlpha = 0.22;
        ctx.beginPath();
        ctx.arc(900, 62, 92, 0, Math.PI * 2);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(782, 278, 58, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 1;
        ctx.textBaseline = "middle";
        ctx.textAlign = "left";
        ctx.fillStyle = accent;
        ctx.font = `700 28px ${FONT}`;
        ctx.fillText(fmt(T("wall", "{category} · 行业门户"), { category: data.category.name }), 64, 60);
        ctx.fillStyle = "#26385f";
        fitFont(ctx, data.category.name, 700, 82, 44, 800);
        ctx.fillText(data.category.name, 64, 148, 800);
        ctx.fillStyle = "#3f5688";
        ctx.font = `500 29px ${FONT}`;
        ctx.fillText(fmt(T("count", "共 {n} 家企业展位 · 点击展位进入企业主页"),
    { n: data.total || booths.length }), 64, 228, 880);
        ctx.fillStyle = "#7a8bb3";
        ctx.font = `500 23px ${FONT}`;
        ctx.fillText(T("keys", "W A S D / 方向键 · 拖动转向 · 自动漫游"), 64, 284, 880);
      }),
      toneMapped: false,
    }));
  endBoard.position.set(0, 2.0, endZ + 0.01);
  scene.add(endBoard);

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

  function setHover(group) {
    if (state.hovered === group) return;
    if (state.hovered) state.hovered.userData.sign.scale.setScalar(1);
    state.hovered = group;
    if (group) group.userData.sign.scale.setScalar(STYLE.look.hoverScale);
    host.style.cursor = state.dragging ? "grabbing" : group ? "pointer" : "grab";
  }

  function raycast(event) {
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
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  frame();
}
