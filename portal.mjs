// 行业门户的 3D 入口：等距（isometric）上帝视角的「展馆街区」。
//
// 模式：一行 = 一个行业，一块 tile = 一个分类。拖动平移、滚轮/双指缩放、
//       悬停抬起、点击进入该分类。没有 WebGL 时安静退出，由页面下方的分类列表兜底。
//
import * as THREE from "/portal/assets/ktx2/build/three.module.js";

// ★ 换风格只改下面的 STYLE（外加 ui.SHEET 里的 .hero 几条规则），逻辑不用动。
// 当前：明亮浅色的「白天博览会」——天空感背景、浅色地面、柔和投影、彩色体块、白底招牌。
const STYLE = {
  background: 0xe8eff6,
  fog: { color: 0xe8eff6, near: 48, far: 132 },
  ground: { color: 0xf7fafc, roughness: 0.82, metalness: 0.02 },
  grid: { size: 200, divisions: 100, color: 0xc9d9e6, cell: 0xdde8f0, opacity: 0.95 },
  tile: { width: 3.0, depth: 3.0, height: 2.1, gap: 1.5, rowGap: 4.2, hoverLift: 0.55,
          lighten: 0.10, emissive: 0.05 },
  camera: { azimuth: 45, elevation: 35.264, distance: 54, zoom: 1.0, minZoom: 0.55, maxZoom: 2.2 },
  label: { width: 512, height: 132, font: '600 58px "Noto Sans SC", system-ui, sans-serif',
           text: "#17324a", panel: "#ffffff", bar: 10, border: "rgba(23,60,90,0.16)",
           height3d: 1.6, panelWidth: 0.62 },
  tone: { mapping: "none", exposure: 1.0 },
  lights: { ambient: 1.15, key: 1.5, shadow: true, shadowSize: 2048,
            perTile: 0, perTileRange: 12 },
  motion: { hoverLerp: 0.16, idleLift: 0.05, idleSpeed: 0.8 },
  pixelRatio: { mobile: 1.5, desktop: 2 },
};

const host = document.getElementById("portal3d");
const hint = document.getElementById("heroHint");
const note = document.getElementById("heroNote");
const payload = document.getElementById("portalData");

function fail() {
  if (note) note.hidden = false;
  if (hint) hint.hidden = true;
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

let industries = [];
try {
  const data = JSON.parse((payload && payload.textContent) || "{}");
  industries = (data.industries || []).filter(row => (row.categories || []).length).slice(0, 12);
} catch (error) {
  industries = [];
}
if (!host || !industries.length || !webgl()) {
  fail();
} else {
  try {
    start();
  } catch (error) {
    fail();
  }
}

function start() {
  const small = matchMedia("(max-width: 760px)").matches;
  const hero = host.parentElement || host;
  const renderer = new THREE.WebGLRenderer({ antialias: !small, alpha: false });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1,
                                  small ? STYLE.pixelRatio.mobile : STYLE.pixelRatio.desktop));
  if ("outputColorSpace" in renderer) renderer.outputColorSpace = THREE.SRGBColorSpace;
  if (STYLE.tone.mapping === "aces") renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = STYLE.tone.exposure;
  if (STYLE.lights.shadow) {
    // 浅色场景靠阴影才有立体感；深色背景其实一直把这块遮住了。
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  }
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(STYLE.background);
  scene.fog = new THREE.Fog(STYLE.fog.color, STYLE.fog.near, STYLE.fog.far);

  // 等距视角：方位角 45°、仰角 35.264°，用正交相机让远近一样大（就是"上帝视角"的关键）
  const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 400);
  camera.zoom = STYLE.camera.zoom;
  const azimuth = THREE.MathUtils.degToRad(STYLE.camera.azimuth);
  const elevation = THREE.MathUtils.degToRad(STYLE.camera.elevation);
  const focus = new THREE.Vector3(0, 0, 0);
  const aim = new THREE.Vector3(
    Math.cos(elevation) * Math.sin(azimuth) * STYLE.camera.distance,
    Math.sin(elevation) * STYLE.camera.distance,
    Math.cos(elevation) * Math.cos(azimuth) * STYLE.camera.distance);

  const world = new THREE.Group();
  scene.add(world);

  scene.add(new THREE.HemisphereLight(0xffffff, 0xdae6f0, STYLE.lights.ambient));
  const key = new THREE.DirectionalLight(0xffffff, STYLE.lights.key);
  key.position.set(16, 28, 13);
  if (STYLE.lights.shadow) {
    key.castShadow = true;
    key.shadow.mapSize.set(STYLE.lights.shadowSize, STYLE.lights.shadowSize);
    const box = key.shadow.camera;
    box.left = -34; box.right = 34; box.top = 34; box.bottom = -34; box.near = 1; box.far = 120;
    box.updateProjectionMatrix();
    key.shadow.bias = -0.0006;
    key.shadow.normalBias = 0.02;
  }
  scene.add(key);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(STYLE.grid.size * 2, STYLE.grid.size * 2),
    new THREE.MeshStandardMaterial({ color: STYLE.ground.color, roughness: STYLE.ground.roughness,
                                     metalness: STYLE.ground.metalness }));
  floor.rotation.x = -Math.PI / 2;
  floor.receiveShadow = true;
  world.add(floor);
  const grid = new THREE.GridHelper(STYLE.grid.size, STYLE.grid.divisions,
                                    STYLE.grid.color, STYLE.grid.cell);
  grid.material.transparent = true;
  grid.material.opacity = STYLE.grid.opacity;
  world.add(grid);

  function labelTexture(text, color) {
    const canvas = document.createElement("canvas");
    canvas.width = STYLE.label.width;
    canvas.height = STYLE.label.height;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = STYLE.label.panel;                       // 白底面板：浅色场景里最清楚
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = color;                                   // 顶部色条 = 分类主题色
    ctx.fillRect(0, 0, canvas.width, STYLE.label.bar);
    ctx.strokeStyle = STYLE.label.border;
    ctx.lineWidth = 4;
    ctx.strokeRect(2, 2, canvas.width - 4, canvas.height - 4);
    ctx.fillStyle = STYLE.label.text;
    ctx.font = STYLE.label.font;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    let shown = text;
    while (shown.length > 1 && ctx.measureText(shown).width > canvas.width - 48) {
      shown = shown.slice(0, -1);
    }
    ctx.fillText(shown, canvas.width / 2, canvas.height / 2 + STYLE.label.bar / 2 + 2);
    const texture = new THREE.CanvasTexture(canvas);
    if ("colorSpace" in texture) texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
    return texture;
  }

  const { width: TW, depth: TD, height: TH, gap, rowGap } = STYLE.tile;
  const tiles = [];
  const stepX = TW + gap;
  const stepZ = TD + rowGap;

  industries.forEach((industry, row) => {
    const items = industry.categories;
    items.forEach((item, column) => {
      const valid = /^#[0-9a-fA-F]{3,6}$/.test(item.theme || "");
      const theme = new THREE.Color(valid ? item.theme : "#155679");
      const group = new THREE.Group();

      const face = theme.clone().lerp(new THREE.Color(0xffffff), STYLE.tile.lighten);
      const body = new THREE.Mesh(
        new THREE.BoxGeometry(TW, TH, TD),
        new THREE.MeshStandardMaterial({ color: face, roughness: 0.5, metalness: 0.15,
                                         emissive: face.clone().multiplyScalar(STYLE.tile.emissive) }));
      body.position.y = TH / 2;
      body.castShadow = true;
      body.receiveShadow = true;
      group.add(body);

      const band = new THREE.Mesh(
        new THREE.BoxGeometry(TW * 1.02, TH * 0.09, TD * 1.02),
        new THREE.MeshBasicMaterial({ color: theme.clone().lerp(new THREE.Color(0xffffff), 0.72),
                                      toneMapped: false }));
      band.position.y = TH * 0.2;
      group.add(band);

      const sign = new THREE.Mesh(
        new THREE.PlaneGeometry(TW * STYLE.label.panelWidth * 2.4, TD * STYLE.label.panelWidth * 0.6),
        new THREE.MeshBasicMaterial({ map: labelTexture(item.name, "#" + theme.getHexString()),
                                      toneMapped: false }));
      sign.position.set(0, STYLE.label.height3d, 0);
      sign.rotation.y = -Math.PI / 4;      // 与等距视角对齐，招牌正对镜头
      group.add(sign);

      if (STYLE.lights.perTile > 0 && tiles.length < 8) {
        const glow = new THREE.PointLight(theme, STYLE.lights.perTile, STYLE.lights.perTileRange, 2);
        glow.position.set(0, TH + 0.6, 0);
        group.add(glow);
      }

      // 一行 = 一个行业，块与块之间留出间距；整体居中
      group.position.set((column - (items.length - 1) / 2) * stepX, 0, row * stepZ);
      group.userData = { slug: item.slug, base: 0, phase: tiles.length * 0.7 };
      world.add(group);
      tiles.push(group);
    });
  });

  // 让所有行大致居中
  const rowCount = industries.length;
  const rowOffset = (rowCount - 1) * stepZ * 0.5;
  for (const tile of tiles) tile.position.z -= rowOffset;

  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let hovered = null;
  let dragging = false;
  let moved = 0;
  let lastX = 0;
  let lastY = 0;
  const pointers = new Map();
  let pinch = 0;

  function resize() {
    const width = hero.clientWidth || 1;
    const height = hero.clientHeight || 1;
    renderer.setSize(width, height, false);
    const span = small ? 26 : 22;                     // 越小视野越窄
    const aspect = width / height;
    camera.left = -span * aspect;
    camera.right = span * aspect;
    camera.top = span;
    camera.bottom = -span;
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  resize();

  function place() {
    camera.position.copy(aim);
    camera.lookAt(focus);
  }

  function toWorld(event) {
    const box = host.getBoundingClientRect();
    pointer.set(((event.clientX - box.left) / box.width) * 2 - 1,
                -((event.clientY - box.top) / box.height) * 2 + 1);
  }

  function pick(event) {
    toWorld(event);
    raycaster.setFromCamera(pointer, camera);
    const hit = raycaster.intersectObjects(tiles, true)[0];
    return hit ? hit.object.parent : null;
  }

  host.addEventListener("pointerdown", (event) => {
    host.setPointerCapture(event.pointerId);
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    dragging = true;
    moved = 0;
    lastX = event.clientX;
    lastY = event.clientY;
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = Math.hypot(a.x - b.x, a.y - b.y);
    }
  });

  host.addEventListener("pointermove", (event) => {
    if (pointers.has(event.pointerId)) pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });

    if (dragging && pointers.size === 1) {
      // 平移：屏幕位移映射到等距世界的两个轴
      const dx = event.clientX - lastX;
      const dy = event.clientY - lastY;
      const k = 0.022 / camera.zoom;
      world.position.x += (dx - dy) * k;
      world.position.z += (dx + dy) * k * 0.5;
      moved += Math.abs(dx) + Math.abs(dy);
      lastX = event.clientX;
      lastY = event.clientY;
      host.style.cursor = "grabbing";
    } else if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch) camera.zoom = THREE.MathUtils.clamp(camera.zoom * (distance / pinch),
                                                    STYLE.camera.minZoom, STYLE.camera.maxZoom);
      pinch = distance;
      moved += 10;
      camera.updateProjectionMatrix();
    } else if (!pointers.size) {
      const group = pick(event);
      if (group !== hovered) {
        hovered = group;
        host.style.cursor = group ? "pointer" : "grab";
      }
    }
  });

  function release(event) {
    pointers.delete(event.pointerId);
    if (pointers.size === 0) {
      dragging = false;
      pinch = 0;
      host.style.cursor = hovered ? "pointer" : "grab";
      if (moved < 8) {                       // 单击（没有拖动）才进入分类
        const group = pick(event);
        if (group && group.userData.slug) location.href = "/portal/c/" + group.userData.slug;
      }
    }
  }
  host.addEventListener("pointerup", release);
  host.addEventListener("pointercancel", release);
  host.addEventListener("wheel", (event) => {
    event.preventDefault();
    camera.zoom = THREE.MathUtils.clamp(camera.zoom * (event.deltaY > 0 ? 0.92 : 1.08),
                                        STYLE.camera.minZoom, STYLE.camera.maxZoom);
    camera.updateProjectionMatrix();
  }, { passive: false });

  host.style.cursor = "grab";
  const clock = new THREE.Clock();
  const lift = new THREE.Vector3(1, 1, 1);

  function frame() {
    const t = clock.getElapsedTime();
    for (const tile of tiles) {
      const near = tile === hovered;
      const target = tile.userData.base + (near ? STYLE.tile.hoverLift : 0)
        + Math.sin(t * STYLE.motion.idleSpeed + tile.userData.phase) * STYLE.motion.idleLift;
      tile.position.y += (target - tile.position.y) * STYLE.motion.hoverLerp;
      lift.setScalar(near ? 1.04 : 1);
      tile.scale.lerp(lift, STYLE.motion.hoverLerp);
    }
    place();
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  frame();
}
