// 地面材质改装入口：部件库 → A1 地板。
// 选中 A1 时在部件卡片里追加「地面材质 / 颜色微调 / 图案大小与旋转」，
// 写入 v3 配置（floor / floorTint / tileU / tileV / tileRotation），随草稿自动保存。
(function () {
  if (typeof document === "undefined") return;
  const card = document.getElementById("card");
  if (!card) return;
  const V3 = () => window.ShowroomV3;
  const st = () => { const a = V3(); try { return a && a.state ? a.state() : null } catch (e) { return null } };
  const floors = () => { const a = V3(); try { return a && a.floors ? a.floors() : [] } catch (e) { return [] } };
  const preset = (k) => { const a = V3(); try { return a && a.floorPreset ? a.floorPreset(k) : null } catch (e) { return null } };
  const esc = (t) => String(t == null ? "" : t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const hex = (n) => "#" + ("000000" + (n || 0).toString(16)).slice(-6);
  const sizeM = (s) => Math.round(2.4 / Math.max(.05, s.tileU || 1) * 10) / 10;
  const CSS = '<style>#flBox{margin-top:6px;border-top:1px solid #ececf0}'
    + '#flBox .flGrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(78px,1fr));gap:6px;margin:6px 0 2px}'
    + '#flBox .flSw{border:1px solid #dcdce4;background:#fff;border-radius:10px;padding:4px 4px 3px;cursor:pointer;'
    + 'font-size:11px;line-height:1.25;color:#1d1d1f;text-align:center;overflow:hidden}'
    + '#flBox .flSw img{display:block;width:100%;height:44px;object-fit:cover;border-radius:6px;margin-bottom:3px;background:#f2f2f5}'
    + '#flBox .flSw.on{border-color:#0071e3;box-shadow:0 0 0 2px rgba(0,113,227,.18)}'
    + '#flBox .flRow{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 2px}'
    + '#flBox input[type=color]{width:34px;height:30px;border:0;padding:0;background:none;cursor:pointer}'
    + '#flBox label{display:block;margin:8px 0 0}'
    + '#flBox .flOut{float:right;color:#1d1d1f}</style>';

  function boxHtml() {
    const s = st() || {};
    const list = floors();
    const cur = s.floor || "keep";
    return CSS
      + '<div class="mh">地面材质</div>'
      + '<div class="cs">只影响当前模板/展厅（发布后客户看到的就是它）；新模板/展厅继承基础库的默认地面。</div>'
      + '<div class="flGrid">' + list.map((f) => {
        const img = f.key === "keep" ? "" : '<img alt="" src="' + esc(sample(f.key)) + '">';
        return '<button type="button" class="flSw' + (f.key === cur ? " on" : "") + '" data-fl="' + esc(f.key) + '">'
          + img + esc(f.name) + '</button>';
      }).join("") + '</div>'
      + '<div class="flRow"><span class="cs" style="margin:0">颜色微调</span>'
      + '<input type="color" id="flTint" value="' + esc(hex(s.floorTint || ((preset(cur) || {}).tint || 0xd9dcd5))) + '">'
      + '<button type="button" class="chip" data-fltint="reset">恢复默认颜色</button></div>'
      + '<label>一块花纹大小 <output class="flOut" id="flSizeV">' + sizeM(s) + ' m</output>'
      + '<input type="range" id="flSize" min="0.4" max="8" step="0.1" value="' + sizeM(s) + '"></label>'
      + '<label>花纹旋转 <output class="flOut" id="flRotV">' + Math.round(s.tileRotation || 0) + '°</output>'
      + '<input type="range" id="flRot" min="-180" max="180" step="5" value="' + Math.round(s.tileRotation || 0) + '"></label>'
      + '<div class="cs" id="flNote">选材质会同时套用它的反射与粗糙度，可在「光影与画质」里再微调。</div>';
  }

  const samples = {};
  function sample(key) {
    if (samples[key] !== undefined) return samples[key];
    let url = null;
    try { const a = V3(); url = a && a.floorSample ? a.floorSample(key, 72) : null } catch (e) { url = null }
    return (samples[key] = url || "");
  }

  // 编辑时强制用真实画质预览，否则清爽画质下地面还是老材质，看不到改动。
  function apply(patch) {
    const a = V3(); if (!a) return;
    try { a.set(patch); a.view("real") } catch (e) { }
    sync();
  }

  function sync() {
    if (!flBox || flBox.hidden) return;
    const s = st() || {};
    flBox.querySelectorAll("[data-fl]").forEach((b) => b.classList.toggle("on", b.dataset.fl === (s.floor || "keep")));
    const t = flBox.querySelector("#flTint"), p = preset(s.floor) || {};
    if (t) t.value = hex(s.floorTint || p.tint || 0xd9dcd5);
    const sz = flBox.querySelector("#flSize"), sv = flBox.querySelector("#flSizeV");
    if (sz) { sz.value = sizeM(s); sv.textContent = sizeM(s) + " m"; }
    const rt = flBox.querySelector("#flRot"), rv = flBox.querySelector("#flRotV");
    if (rt) { rt.value = Math.round(s.tileRotation || 0); rv.textContent = Math.round(s.tileRotation || 0) + "°"; }
    const keep = (s.floor || "keep") === "keep";
    flBox.querySelectorAll("#flTint,#flSize,#flRot,[data-fltint]").forEach((e) => { e.disabled = keep });
    const note = flBox.querySelector("#flNote");
    if (note) note.textContent = keep
      ? "保留现场地面：不套用材质与花纹，可用颜色略作调整（也可直接选上面的材质）。"
      : "选材质会同时套用它的反射与粗糙度，可在「光影与画质」里再微调。";
  }

  let flBox = null;
  function inject() {
    if (card.hidden) { if (flBox) flBox.hidden = true; return }
    const ct = card.querySelector(".ct");
    const title = (ct ? ct.textContent : "").trim();
    const isFloor = /^A1\b/.test(title);
    if (!isFloor) { if (flBox && flBox.parentNode) { flBox.parentNode.removeChild(flBox); flBox = null } return }
    if (flBox && flBox.parentNode === card) { flBox.hidden = false; sync(); return }
    if (!floors().length) return;
    flBox = document.createElement("div");
    flBox.id = "flBox";
    flBox.innerHTML = boxHtml();
    card.appendChild(flBox);
    flBox.querySelectorAll("[data-fl]").forEach((b) => {
      b.addEventListener("click", () => {
        const k = b.dataset.fl, p = preset(k) || {};
        if (k === "keep") apply({ floor: k, floorTint: 0 });
        else apply({ floor: k, floorTint: 0, tileU: 2.4 / (p.m || 2.4), tileV: 2.4 / (p.m || 2.4), reflect: p.reflect, gloss: p.gloss });
      });
    });
    const tint = flBox.querySelector("#flTint");
    if (tint) tint.addEventListener("input", () => {
      try { apply({ floorTint: parseInt(tint.value.slice(1), 16) }) } catch (e) { }
    });
    flBox.querySelectorAll("[data-fltint]").forEach((b) => b.addEventListener("click", () => apply({ floorTint: 0 })));
    const sz = flBox.querySelector("#flSize");
    if (sz) sz.addEventListener("input", () => {
      const meters = Math.max(.4, parseFloat(sz.value) || 2.4), k = Math.round(2.4 / meters * 100) / 100;
      const sv = flBox.querySelector("#flSizeV"); if (sv) sv.textContent = meters + " m";
      try { apply({ tileU: k, tileV: k }) } catch (e) { }
    });
    const rt = flBox.querySelector("#flRot");
    if (rt) rt.addEventListener("input", () => {
      const v = parseInt(rt.value, 10) || 0, rv = flBox.querySelector("#flRotV"); if (rv) rv.textContent = v + "°";
      try { apply({ tileRotation: v }) } catch (e) { }
    });
    flBox.addEventListener("keydown", (e) => e.stopPropagation());
    sync();
  }

  new MutationObserver(() => { try { inject() } catch (e) { } }).observe(card, { childList: true, subtree: false });
  ["pointerup", "dblclick"].forEach((ev) => document.addEventListener(ev, () => setTimeout(() => { try { inject() } catch (e) { } }, 60), true));
  inject();
  window.ShowroomFloorPanel = { inject: inject, sync: sync, sample: sample };
})();
