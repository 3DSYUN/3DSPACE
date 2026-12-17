// 行业门户的 3D 门厅：按分类数程序化排布展览馆，点击进入分类。
// 不依赖任何建模资源；没有 WebGL 时保持安静，由页面下方的分类列表兜底。
// 需要 /portal/asset/… 白名单里的 three.module.js（见 portal.py PUBLIC_PREFIXES）。
import * as THREE from "/portal/assets/ktx2/build/three.module.js";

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

let categories = [];
try {
  categories = (JSON.parse(payload.textContent || "{}").categories || []).slice(0, 24);
} catch (error) {
  categories = [];
}
if (!host || !categories.length || !webgl()) {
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
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, small ? 1.5 : 2));
  if ("outputColorSpace" in renderer) renderer.outputColorSpace = THREE.SRGBColorSpace;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.05;
  host.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0a1420);
  scene.fog = new THREE.Fog(0x0a1420, 18, 46);

  const camera = new THREE.PerspectiveCamera(small ? 60 : 46, 1, 0.1, 200);
  const world = new THREE.Group();
  scene.add(world);

  scene.add(new THREE.HemisphereLight(0xbcd6ea, 0x0a1420, 1.15));
  const key = new THREE.DirectionalLight(0xffffff, 1.15);
  key.position.set(6, 12, 8);
  scene.add(key);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(200, 200),
    new THREE.MeshStandardMaterial({ color: 0x16283a, roughness: 0.42, metalness: 0.55 }));
  floor.rotation.x = -Math.PI / 2;
  world.add(floor);

  const grid = new THREE.GridHelper(80, 40, 0x1f4b6b, 0x14324a);
  grid.material.transparent = true;
  grid.material.opacity = 0.55;
  world.add(grid);

  const gates = [];

  function plate(text, color) {
    const canvas = document.createElement("canvas");
    canvas.width = 512;
    canvas.height = 128;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = color;
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.fillStyle = "#ffffff";
    ctx.font = 'bold 62px "Noto Sans SC", system-ui, -apple-system, "Segoe UI", sans-serif';
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    let label = text;
    while (label.length > 1 && ctx.measureText(label).width > canvas.width - 40) {
      label = label.slice(0, -1);
    }
    ctx.fillText(label, canvas.width / 2, canvas.height / 2 + 2);
    const texture = new THREE.CanvasTexture(canvas);
    if ("colorSpace" in texture) texture.colorSpace = THREE.SRGBColorSpace;
    texture.anisotropy = 4;
    return texture;
  }

  categories.forEach((item, index) => {
    const theme = new THREE.Color(/^#[0-9a-fA-F]{3,6}$/.test(item.theme || "") ? item.theme : "#155679");
    const gate = new THREE.Group();
    const frame = new THREE.MeshStandardMaterial({
      color: theme, roughness: 0.3, metalness: 0.7,
      emissive: theme.clone().multiplyScalar(0.22),
    });
    const pillar = new THREE.BoxGeometry(0.5, 3.4, 0.5);
    for (const dx of [-1.5, 1.5]) {
      const side = new THREE.Mesh(pillar, frame);
      side.position.set(dx, 1.7, 0);
      gate.add(side);
    }
    const lintel = new THREE.Mesh(new THREE.BoxGeometry(3.5, 0.5, 0.5), frame);
    lintel.position.set(0, 3.65, 0);
    gate.add(lintel);

    const sign = new THREE.Mesh(
      new THREE.PlaneGeometry(3.3, 0.83),
      new THREE.MeshBasicMaterial({ map: plate(item.name, "#" + theme.getHexString()) }));
    sign.position.set(0, 4.45, 0);
    gate.add(sign);

    const pad = new THREE.Mesh(new THREE.CircleGeometry(2.1, 40),
      new THREE.MeshStandardMaterial({
        color: theme, roughness: 0.25, metalness: 0.6,
        emissive: theme.clone().multiplyScalar(0.3), transparent: true, opacity: 0.9,
      }));
    pad.rotation.x = -Math.PI / 2;
    pad.position.y = 0.01;
    gate.add(pad);

    if (index < 8) {
      const glow = new THREE.PointLight(theme, 12, 11, 2);
      glow.position.set(0, 3.2, 0);
      gate.add(glow);
    }

    // 环形排布：每圈最多 8 座，超出后向外扩圈。
    const perRing = 8;
    const ring = Math.floor(index / perRing);
    const slot = index % perRing;
    const radius = 6 + ring * 6.5;
    const count = Math.min(perRing, categories.length - ring * perRing);
    const angle = (slot / count) * Math.PI * 2 + ring * 0.4;
    gate.position.set(Math.sin(angle) * radius, 0, Math.cos(angle) * radius);
    gate.rotation.y = angle + Math.PI;
    gate.userData = { slug: item.slug, index, base: gate.position.y, phase: index * 0.7 };
    world.add(gate);
    gates.push(gate);
  });

  const ONE = new THREE.Vector3(1, 1, 1);
  const BIG = new THREE.Vector3(1.09, 1.09, 1.09);

  const target = new THREE.Vector3(0, 1.6, 0);
  let yaw = 0.5, pitch = 0.22, zoom = 1, spin = 0.045;
  let dragging = false, moved = 0, lastX = 0, lastY = 0;
  const pointers = new Map();
  let pinch = 0;
  const ray = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  let hovered = null;

  function resize() {
    const width = hero.clientWidth || 1;
    const height = hero.clientHeight || 1;
    renderer.setSize(width, height, false);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  }
  addEventListener("resize", resize);
  resize();

  function place() {
    const distance = (small ? 20 : 17) * zoom;
    camera.position.set(
      target.x + Math.sin(yaw) * Math.cos(pitch) * distance,
      target.y + Math.sin(pitch) * distance,
      target.z + Math.cos(yaw) * Math.cos(pitch) * distance);
    camera.lookAt(target);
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
    if (pointers.has(event.pointerId)) {
      pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    }
    if (dragging && pointers.size === 1) {
      yaw -= (event.clientX - lastX) * 0.006;
      pitch = Math.max(0.03, Math.min(0.85, pitch + (event.clientY - lastY) * 0.004));
      moved += Math.abs(event.clientX - lastX) + Math.abs(event.clientY - lastY);
      lastX = event.clientX;
      lastY = event.clientY;
    } else if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      const distance = Math.hypot(a.x - b.x, a.y - b.y);
      if (pinch) zoom = Math.max(0.55, Math.min(2.4, zoom * (pinch / distance)));
      pinch = distance;
      moved += 10;
    } else {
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
      // 单击（没有拖动）才进入分类，避免旋转时误触。
      if (moved < 8) {
        const group = pick(event);
        if (group && group.userData.slug) location.href = "/portal/c/" + group.userData.slug;
      }
    }
  }
  host.addEventListener("pointerup", release);
  host.addEventListener("pointercancel", release);
  host.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoom = Math.max(0.55, Math.min(2.4, zoom * (event.deltaY > 0 ? 1.08 : 0.92)));
  }, { passive: false });

  host.style.cursor = "grab";
  const clock = new THREE.Clock();

  function scaled(event) {
    const box = host.getBoundingClientRect();
    pointer.set(((event.clientX - box.left) / box.width) * 2 - 1,
                -((event.clientY - box.top) / box.height) * 2 + 1);
  }

  function pick(event) {
    scaled(event);
    ray.setFromCamera(pointer, camera);
    const hit = ray.intersectObjects(gates, true)[0];
    return hit ? hit.object.parent : null;
  }

  function frame() {
    const t = clock.getElapsedTime();
    if (!dragging) yaw += spin * 0.016;
    for (const gate of gates) {
      gate.scale.lerp(gate === hovered ? BIG : ONE, 0.15);
      gate.position.y = gate.userData.base + Math.sin(t * 0.9 + gate.userData.phase) * 0.06;
    }
    place();
    renderer.render(scene, camera);
    requestAnimationFrame(frame);
  }
  frame();
}
