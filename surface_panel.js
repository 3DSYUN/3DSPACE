// 表面材质改装入口：部件库 → A1 地板 / A2 墙面模块。
// 选中 A1 或 A2 时，在部件卡片里追加材质面板（材质 / 颜色 / 花纹大小；地面另有旋转，墙面另有光泽），
// 写入 v3 配置（floor 系 与 wall 系），随草稿自动保存。
(function () {
  if (typeof document === "undefined") return;
  const card = document.getElementById("card");
  if (!card) return;
  const V3 = () => window.ShowroomV3;
  const st = () => { const a = V3(); try { return a && a.state ? a.state() : null } catch (e) { return null } };
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hex = (n) => "#" + ("000000" + (n || 0).toString(16)).slice(-6);
  const call = (fn, ...a) => { const x = V3(); try { return x && x[fn] ? x[fn](...a) : undefined } catch (e) { return undefined } };

  // 两种表面：地面（A1）与墙面（A2）
  const MODES = {
    A1: {
      id: "fl", title: "材质", label: "地面",
      list: () => call("floors") || [], sample: (k) => call("floorSample", k, 72), preset: (k) => call("floorPreset", k),
      key: "floor", tint: "floorTint", tile: "tileU", rot: "tileRotation", gloss: null,
      sizeHint: "一块花纹大小", note: "选材质会同时套用它的反射与粗糙度，可在「光影与画质」里再微调。",
      keepKey: "keep", keepNote: "保留现场地面：不套用材质与花纹，可用颜色略作调整。",
      patch: (s, k, p, tileK) => (k === "keep"
        ? { floor: k, floorTint: 0 }
        : { floor: k, floorTint: 0, tileU: tileK, tileV: tileK, reflect: p.reflect, gloss: p.gloss }),
      baseKey: "tileU"
    },
    A2: {
      id: "sf", title: "材质", label: "墙面",
      list: () => call("walls") || [], sample: (k) => call("wallSample", k, 72), preset: (k) => call("wallPreset", k),
      key: "wall", tint: "wallTint", tile: "wallTile", rot: null, gloss: "wallGloss",
      sizeHint: "一块花纹大小", note: "选材质会套用它的粗糙度/金属度；「光泽」可让它更亮（烤漆、不锈钢）。",
      keepKey: "theme", keepNote: "跟随主题：和整套风格一起变，不单独贴材质。",
      patch: (s, k, p, tileK) => (k === "theme"
        ? { wall: k, wallTint: 0 }
        : { wall: k, wallTint: 0, wallTile: tileK }),
      baseKey: "wallTile"
    }
  };

  const samples = {};
  function sample(key, mode) {
    const ck = mode.id + key;
    if (samples[ck] !== undefined) return samples[ck];
    let url = null;
    try { url = mode.sample(key) } catch (e) { url = null }
    return (samples[ck] = url || "");
  }
  const sizeM = (s, mode) => Math.round(2.4 / Math.max(.05, s[mode.baseKey] || 1) * 10) / 10;

  // 编辑时强制走真实画质预览，否则清爽画质下看不到材质变化
  function apply(patch) {
    const a = V3(); if (!a) return;
    try { a.set(patch); a.view("real"); if (a.applyWall) a.applyWall() } catch (e) { }
    sync();
  }

  const boxId = (mode) => mode.id + "Box";
  function currentMode() {
    const ct = card.querySelector(".ct");
    const title = (ct ? ct.textContent : "").trim();
    if (/^A1\b/.test(title)) return MODES.A1;
    if (/^A2\b/.test(title)) return MODES.A2;
    return null;
  }

  function boxHtml(mode) {
    const s = st() || {}, list = mode.list(), cur = s[mode.key] || mode.keepKey;
    const p = mode.preset(cur) || {};
    const css = '<style>#' + boxId(mode) + '{margin-top:6px;border-top:1px solid #ececf0}'
      + '#' + boxId(mode) + ' .sfGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(78px,1fr));gap:6px;margin:6px 0 2px}'
      + '#' + boxId(mode) + ' .sfSw{border:1px solid #dcdce4;background:#fff;border-radius:10px;padding:4px 4px 3px;cursor:pointer;'
      + 'font-size:11px;line-height:1.25;color:#1d1d1f;text-align:center;overflow:hidden}'
      + '#' + boxId(mode) + ' .sfSw img{display:block;width:100%;height:44px;object-fit:cover;border-radius:6px;margin-bottom:3px;background:#f2f2f5}'
      + '#' + boxId(mode) + ' .sfSw.on{border-color:#0071e3;box-shadow:0 0 0 2px rgba(0,113,227,.18)}'
      + '#' + boxId(mode) + ' .sfRow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 2px}'
      + '#' + boxId(mode) + ' input[type=color]{width:34px;height:30px;border:0;padding:0;background:none;cursor:pointer}'
      + '#' + boxId(mode) + ' label{display:block;margin:8px 0 0}'
      + '#' + boxId(mode) + ' .sfOut{float:right;color:#1d1d1f}</style>';
    return css
      + '<div class="mh">' + mode.label + mode.title + '</div>'
      + '<div class="cs">只影响当前模板/展厅（发布后客户看到的就是它）；新模板/展厅继承基础库的默认材质。</div>'
      + '<div class="sfGrid">' + list.map((f) => {
        const img = f.key === mode.keepKey ? "" : '<img alt="" src="' + esc(sample(f.key, mode)) + '">';
        return '<button type="button" class="sfSw' + (f.key === cur ? " on" : "") + '" data-sf="' + esc(f.key) + '">'
          + img + esc(f.name) + '</button>';
      }).join("") + '</div>'
      + '<div class="sfRow"><span class="cs" style="margin:0">颜色微调</span>'
      + '<input type="color" id="' + mode.id + 'Tint" value="' + esc(hex(s[mode.tint] || p.tint || 0xd9dcd5)) + '">'
      + '<button type="button" class="chip" data-sftint="reset">恢复默认颜色</button></div>'
      + '<label>' + mode.sizeHint + ' <output class="sfOut" id="' + mode.id + 'SizeV">' + sizeM(s, mode) + ' m</output>'
      + '<input type="range" id="' + mode.id + 'Size" min="0.4" max="8" step="0.1" value="' + sizeM(s, mode) + '"></label>'
      + (mode.rot ? '<label>花纹旋转 <output class="sfOut" id="' + mode.id + 'RotV">' + Math.round(s[mode.rot] || 0) + '°</output>'
        + '<input type="range" id="' + mode.id + 'Rot" min="-180" max="180" step="5" value="' + Math.round(s[mode.rot] || 0) + '"></label>' : "")
      + (mode.gloss ? '<label>光泽 <output class="sfOut" id="' + mode.id + 'GlossV">' + Math.round((s[mode.gloss] || 0) * 100) + '%</output>'
        + '<input type="range" id="' + mode.id + 'Gloss" min="0" max="1" step="0.05" value="' + (s[mode.gloss] || 0) + '"></label>' : "")
      + '<div class="cs" id="' + mode.id + 'Note">' + mode.note + '</div>';
  }

  let box = null, boxMode = null;
  function sync() {
    if (!box || !boxMode) return;
    const mode = boxMode, s = st() || {}, p = mode.preset(s[mode.key] || mode.keepKey) || {};
    box.querySelectorAll("[data-sf]").forEach((b) => b.classList.toggle("on", b.dataset.sf === (s[mode.key] || mode.keepKey)));
    const t = box.querySelector("#" + mode.id + "Tint");
    if (t) t.value = hex(s[mode.tint] || p.tint || 0xd9dcd5);
    const sz = box.querySelector("#" + mode.id + "Size"), sv = box.querySelector("#" + mode.id + "SizeV");
    if (sz) { sz.value = sizeM(s, mode); sv.textContent = sizeM(s, mode) + " m"; }
    if (mode.rot) {
      const rt = box.querySelector("#" + mode.id + "Rot"), rv = box.querySelector("#" + mode.id + "RotV");
      if (rt) { rt.value = Math.round(s[mode.rot] || 0); rv.textContent = Math.round(s[mode.rot] || 0) + "°"; }
    }
    if (mode.gloss) {
      const gl = box.querySelector("#" + mode.id + "Gloss"), gv = box.querySelector("#" + mode.id + "GlossV");
      if (gl) { gl.value = s[mode.gloss] || 0; gv.textContent = Math.round((s[mode.gloss] || 0) * 100) + "%"; }
    }
    const keep = (s[mode.key] || mode.keepKey) === mode.keepKey;
    box.querySelectorAll("input,button[data-sftint]").forEach((e) => {
      if (!e.hasAttribute("data-sf")) e.disabled = keep;
    });
    const note = box.querySelector("#" + mode.id + "Note");
    if (note) note.textContent = keep ? mode.keepNote : mode.note;
  }

  function build(mode) {
    box = document.createElement("div");
    box.id = boxId(mode);
    boxMode = mode;
    box.innerHTML = boxHtml(mode);
    card.appendChild(box);
    box.querySelectorAll("[data-sf]").forEach((b) => {
      b.addEventListener("click", () => {
        const k = b.dataset.sf, p = mode.preset(k) || {};
        apply(mode.patch(st() || {}, k, p, Math.round(2.4 / (p.m || 2.4) * 100) / 100));
      });
    });
    const tint = box.querySelector("#" + mode.id + "Tint");
    if (tint) tint.addEventListener("input", () => {
      try { apply({ [mode.tint]: parseInt(tint.value.slice(1), 16) }) } catch (e) { }
    });
    box.querySelectorAll("[data-sftint]").forEach((b) => b.addEventListener("click", () => apply({ [mode.tint]: 0 })));
    const sz = box.querySelector("#" + mode.id + "Size");
    if (sz) sz.addEventListener("input", () => {
      const meters = Math.max(.4, parseFloat(sz.value) || 2.4), k = Math.round(2.4 / meters * 100) / 100;
      const sv = box.querySelector("#" + mode.id + "SizeV"); if (sv) sv.textContent = meters + " m";
      try { apply({ [mode.tile]: k, ...(mode.baseKey === "tileU" ? { tileV: k } : {}) }) } catch (e) { }
    });
    if (mode.rot) {
      const rt = box.querySelector("#" + mode.id + "Rot");
      if (rt) rt.addEventListener("input", () => {
        const v = parseInt(rt.value, 10) || 0, rv = box.querySelector("#" + mode.id + "RotV");
        if (rv) rv.textContent = v + "°";
        try { apply({ [mode.rot]: v }) } catch (e) { }
      });
    }
    if (mode.gloss) {
      const gl = box.querySelector("#" + mode.id + "Gloss");
      if (gl) gl.addEventListener("input", () => {
        const v = parseFloat(gl.value) || 0, gv = box.querySelector("#" + mode.id + "GlossV");
        if (gv) gv.textContent = Math.round(v * 100) + "%";
        try { apply({ [mode.gloss]: v }) } catch (e) { }
      });
    }
    box.addEventListener("keydown", (e) => e.stopPropagation());
    sync();
  }

  function inject() {
    if (card.hidden) { if (box) box.hidden = true; return }
    const mode = currentMode();
    if (!mode) {
      if (box && box.parentNode) { box.parentNode.removeChild(box); box = null; boxMode = null }
      return
    }
    if (box && boxMode === mode && box.parentNode === card) { box.hidden = false; sync(); return }
    if (box && box.parentNode) { box.parentNode.removeChild(box); box = null; boxMode = null }
    if (!mode.list().length) return;
    build(mode);
  }

  new MutationObserver(() => { try { inject() } catch (e) { } }).observe(card, { childList: true, subtree: false });
  ["pointerup", "dblclick"].forEach((ev) => document.addEventListener(ev, () => setTimeout(() => { try { inject() } catch (e) { } }, 60), true));
  inject();
  window.ShowroomSurfacePanel = { inject: inject, sync: sync, modes: MODES };
})();
