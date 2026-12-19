// 部件属性入口：部件库 → A1 地板 / A2 墙面模块 / C3 玻璃展柜。
// 选中后在部件卡片里追加材质面板（材质 / 颜色 / 花纹大小或透明度等），写入 v3 配置，随草稿自动保存。
(function () {
  if (typeof document === "undefined") return;
  const card = document.getElementById("card");
  if (!card) return;
  const V3 = () => window.ShowroomV3;
  const st = () => { const a = V3(); try { return a && a.state ? a.state() : null } catch (e) { return null } };
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hex = (n) => "#" + ("000000" + (n || 0).toString(16)).slice(-6);
  const call = (fn, ...a) => { const x = V3(); try { return x && x[fn] ? x[fn](...a) : undefined } catch (e) { return undefined } };
  const r2 = (v) => Math.round(v * 100) / 100;

  const MODES = {
    A1: {
      id: "fl", label: "地面", title: "材质", chip: "材质",
      list: () => call("floors") || [], sample: (k) => call("floorSample", k, 72), preset: (k) => call("floorPreset", k),
      key: "floor", tint: "floorTint", tile: "tileU", baseKey: "tileU",
      rot: { label: "花纹旋转", min: -180, max: 180, step: 5, unit: "°" },
      extra: null, keepKey: "keep",
      sizeHint: "一块花纹大小",
      note: "选材质会同时套用它的反射与粗糙度，可在「光影与画质」里再微调。",
      keepNote: "保留现场地面：不套用材质与花纹，可用颜色略作调整。",
      patch: (k, p, tileK) => (k === "keep"
        ? { floor: k, floorTint: 0 }
        : { floor: k, floorTint: 0, tileU: tileK, tileV: tileK, reflect: p.reflect, gloss: p.gloss })
    },
    A2: {
      id: "sf", label: "墙面", title: "材质", chip: "材质",
      list: () => call("walls") || [], sample: (k) => call("wallSample", k, 72), preset: (k) => call("wallPreset", k),
      key: "wall", tint: "wallTint", tile: "wallTile", baseKey: "wallTile",
      rot: null,
      extra: { key: "wallGloss", label: "光泽", min: 0, max: 1, step: .05, unit: "%" },
      keepKey: "theme",
      sizeHint: "一块花纹大小",
      note: "选材质会套用它的粗糙度/金属度；「光泽」可让它更亮（烤漆、不锈钢）。",
      keepNote: "跟随主题：和整套风格一起变，不单独贴材质。",
      patch: (k, p, tileK) => (k === "theme" ? { wall: k, wallTint: 0 } : { wall: k, wallTint: 0, wallTile: tileK })
    },
    C3: {
      id: "gl", label: "展柜玻璃", title: "", chip: "玻璃",
      list: () => call("glasses") || [], sample: null, preset: (k) => call("glassPreset", k),
      key: "glass", tint: "glassTint", tile: null, baseKey: null,
      rot: null,
      extra: { key: "glassOpacity", label: "透明度", min: .05, max: .95, step: .05, unit: "%" },
      keepKey: "default",
      sizeHint: null,
      note: "磨砂与长虹玻璃带真实纹理；透明度越小越透。",
      keepNote: "原样：回到系统默认的透明玻璃。",
      patch: (k) => ({ glass: k, glassTint: 0, glassOpacity: 0 })
    }
  };

  const samples = {};
  function sample(key, mode) {
    if (!mode.sample) return "";
    const ck = mode.id + key;
    if (samples[ck] !== undefined) return samples[ck];
    let url = null;
    try { url = mode.sample(key) } catch (e) { url = null }
    return (samples[ck] = url || "");
  }
  const sizeM = (s, mode) => Math.round(2.4 / Math.max(.05, s[mode.baseKey] || 1) * 10) / 10;

  function apply(patch) {
    const a = V3(); if (!a) return;
    try {
      a.set(patch);
      if (a.view) a.view("real");
      if (a.applyWall) a.applyWall();
      if (a.applyGlass) a.applyGlass();
    } catch (e) { }
    sync();
  }

  const boxId = (mode) => mode.id + "Box";
  function currentMode() {
    const ct = card.querySelector(".ct");
    const title = (ct ? ct.textContent : "").trim();
    for (const k of Object.keys(MODES)) if (new RegExp("^" + k + "\\b").test(title)) return MODES[k];
    return null;
  }

  function boxHtml(mode) {
    const s = st() || {}, list = mode.list(), cur = s[mode.key] || mode.keepKey;
    const p = mode.preset(cur) || {};
    const css = '<style>#' + boxId(mode) + '{margin-top:6px;border-top:1px solid #ececf0}'
      + '#' + boxId(mode) + ' .sfGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(78px,1fr));gap:6px;margin:6px 0 2px}'
      + '#' + boxId(mode) + ' .sfSw{border:1px solid #dcdce4;background:#fff;border-radius:10px;padding:4px 4px 3px;cursor:pointer;'
      + 'font-size:11px;line-height:1.25;color:#1d1d1f;text-align:center;overflow:hidden}'
      + '#' + boxId(mode) + ' .sfSw img,#' + boxId(mode) + ' .sfSw i{display:block;width:100%;height:44px;border-radius:6px;margin-bottom:3px;background:#f2f2f5}'
      + '#' + boxId(mode) + ' .sfSw img{object-fit:cover}'
      + '#' + boxId(mode) + ' .sfSw i{box-shadow:inset 0 0 0 1px rgba(0,0,0,.08)}'
      + '#' + boxId(mode) + ' .sfSw.on{border-color:#0071e3;box-shadow:0 0 0 2px rgba(0,113,227,.18)}'
      + '#' + boxId(mode) + ' .sfRow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 2px}'
      + '#' + boxId(mode) + ' input[type=color]{width:34px;height:30px;border:0;padding:0;background:none;cursor:pointer}'
      + '#' + boxId(mode) + ' label{display:block;margin:8px 0 0}'
      + '#' + boxId(mode) + ' .sfOut{float:right;color:#1d1d1f}</style>';
    const fmt = (mode.extra && mode.extra.unit === "%") ? ((v) => Math.round(v * 100) + "%") : ((v) => Math.round(v) + (mode.extra ? mode.extra.unit : ""));
    return css
      + '<div class="mh">' + mode.label + mode.title + '</div>'
      + '<div class="cs">只影响当前模板/展厅（发布后客户看到的就是它）。</div>'
      + '<div class="sfGrid">' + list.map((f) => {
        let vis = "";
        if (f.key !== mode.keepKey) {
          vis = mode.sample
            ? '<img alt="" src="' + esc(sample(f.key, mode)) + '">'
            : '<i style="background:' + esc(hex(f.tint || 0xdde5ea)) + ';opacity:' +
              (f.opacity ? Math.min(.95, .22 + f.opacity) : .5) + '"></i>';
        }
        return '<button type="button" class="sfSw' + (f.key === cur ? " on" : "") + '" data-sf="' + esc(f.key) + '">'
          + vis + esc(f.name) + '</button>';
      }).join("") + '</div>'
      + '<div class="sfRow"><span class="cs" style="margin:0">颜色微调</span>'
      + '<input type="color" id="' + mode.id + 'Tint" value="' + esc(hex(s[mode.tint] || p.tint || 0xd9dcd5)) + '">'
      + '<button type="button" class="chip" data-sftint="reset">恢复默认颜色</button></div>'
      + (mode.sizeHint ? '<label>' + mode.sizeHint + ' <output class="sfOut" id="' + mode.id + 'SizeV">' + sizeM(s, mode) + ' m</output>'
        + '<input type="range" id="' + mode.id + 'Size" min="0.4" max="8" step="0.1" value="' + sizeM(s, mode) + '"></label>' : "")
      + (mode.rot ? '<label>' + mode.rot.label + ' <output class="sfOut" id="' + mode.id + 'RotV">' + Math.round(s[mode.rot.key || mode.key] || 0) + mode.rot.unit + '</output>'
        + '<input type="range" id="' + mode.id + 'Rot" min="' + mode.rot.min + '" max="' + mode.rot.max + '" step="' + mode.rot.step + '" value="' + Math.round(s.tileRotation || 0) + '"></label>' : "")
      + (mode.extra ? '<label>' + mode.extra.label + ' <output class="sfOut" id="' + mode.id + 'ExtraV">' + fmt(s[mode.extra.key] || 0) + '</output>'
        + '<input type="range" id="' + mode.id + 'Extra" min="' + mode.extra.min + '" max="' + mode.extra.max + '" step="' + mode.extra.step + '" value="' + (s[mode.extra.key] || 0) + '"></label>' : "")
      + '<div class="cs" id="' + mode.id + 'Note">' + mode.note + '</div>';
  }

  let box = null, boxMode = null;
  function fmtExtra(mode, v) {
    return mode.extra && mode.extra.unit === "%" ? Math.round(v * 100) + "%" : String(v);
  }
  function sync() {
    if (!box || !boxMode) return;
    const mode = boxMode, s = st() || {}, p = mode.preset(s[mode.key] || mode.keepKey) || {};
    box.querySelectorAll("[data-sf]").forEach((b) => b.classList.toggle("on", b.dataset.sf === (s[mode.key] || mode.keepKey)));
    const t = box.querySelector("#" + mode.id + "Tint");
    if (t) t.value = hex(s[mode.tint] || p.tint || 0xd9dcd5);
    if (mode.sizeHint) {
      const sz = box.querySelector("#" + mode.id + "Size"), sv = box.querySelector("#" + mode.id + "SizeV");
      if (sz) { sz.value = sizeM(s, mode); sv.textContent = sizeM(s, mode) + " m"; }
    }
    if (mode.rot) {
      const rt = box.querySelector("#" + mode.id + "Rot"), rv = box.querySelector("#" + mode.id + "RotV");
      if (rt) { rt.value = Math.round(s.tileRotation || 0); rv.textContent = Math.round(s.tileRotation || 0) + mode.rot.unit; }
    }
    if (mode.extra) {
      const el = box.querySelector("#" + mode.id + "Extra"), ev = box.querySelector("#" + mode.id + "ExtraV");
      if (el) { el.value = s[mode.extra.key] || 0; ev.textContent = fmtExtra(mode, s[mode.extra.key] || 0); }
    }
    const keep = (s[mode.key] || mode.keepKey) === mode.keepKey;
    box.querySelectorAll("input,button[data-sftint]").forEach((e) => { if (!e.hasAttribute("data-sf")) e.disabled = keep });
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
        const tileK = mode.baseKey ? r2(2.4 / (p.m || 2.4)) : 0;
        apply(mode.patch(k, p, tileK));
      });
    });
    const tint = box.querySelector("#" + mode.id + "Tint");
    if (tint) tint.addEventListener("input", () => {
      try { apply({ [mode.tint]: parseInt(tint.value.slice(1), 16) }) } catch (e) { }
    });
    box.querySelectorAll("[data-sftint]").forEach((b) => b.addEventListener("click", () => apply({ [mode.tint]: 0 })));
    if (mode.sizeHint) {
      const sz = box.querySelector("#" + mode.id + "Size");
      if (sz) sz.addEventListener("input", () => {
        const meters = Math.max(.4, parseFloat(sz.value) || 2.4), k = r2(2.4 / meters);
        const sv = box.querySelector("#" + mode.id + "SizeV"); if (sv) sv.textContent = meters + " m";
        try { apply({ [mode.tile]: k, ...(mode.baseKey === "tileU" ? { tileV: k } : {}) }) } catch (e) { }
      });
    }
    if (mode.rot) {
      const rt = box.querySelector("#" + mode.id + "Rot");
      if (rt) rt.addEventListener("input", () => {
        const v = parseInt(rt.value, 10) || 0, rv = box.querySelector("#" + mode.id + "RotV");
        if (rv) rv.textContent = v + mode.rot.unit;
        try { apply({ tileRotation: v }) } catch (e) { }
      });
    }
    if (mode.extra) {
      const el = box.querySelector("#" + mode.id + "Extra");
      if (el) el.addEventListener("input", () => {
        const v = parseFloat(el.value) || 0, ev = box.querySelector("#" + mode.id + "ExtraV");
        if (ev) ev.textContent = fmtExtra(mode, v);
        try { apply({ [mode.extra.key]: v }) } catch (e) { }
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
    if (box && boxMode === mode && box.parentNode === card) {
      const want = boxId(mode);
      if (box.id === want) { box.hidden = false; sync(); return }
    }
    if (box && box.parentNode) { box.parentNode.removeChild(box); box = null; boxMode = null }
    if (!mode.list().length) return;
    build(mode);
  }

  new MutationObserver(() => { try { inject() } catch (e) { } }).observe(card, { childList: true, subtree: false });
  ["pointerup", "dblclick"].forEach((ev) => document.addEventListener(ev, () => setTimeout(() => { try { inject() } catch (e) { } }, 60), true));
  inject();
  window.ShowroomSurfacePanel = { inject: inject, sync: sync, modes: MODES };
})();
