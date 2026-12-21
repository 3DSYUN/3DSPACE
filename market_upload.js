// 素材市场「上架」表单：直接从本地上传。上传落到自己的素材库后，自动选中该文件，
// 于是"直接上传"与原来的"从素材库选择"两条路并存。
(() => {
  const out = () => document.getElementById("mkUploadOut");
  const show = s => { const o = out(); if (o) o.textContent = s; };
  for (const input of document.querySelectorAll('input[type="file"][data-upload-target]')) {
    input.addEventListener("change", async () => {
      const f = input.files[0]; input.value = "";
      if (!f) return;
      if (f.size > 64 * 1024 * 1024) { show("上传失败：单文件上限为 64 MiB"); return; }
      const select = document.querySelector('select[name="' + input.dataset.uploadTarget + '"]');
      input.disabled = true; show("正在上传…");
      try {
        const r = await fetch("/library/upload", { method: "POST",
          headers: { "X-Filename": encodeURIComponent(f.name) }, body: f });
        if (!r.ok) throw Error(new DOMParser().parseFromString(await r.text(), "text/html")
          .querySelector("section")?.textContent || ("HTTP " + r.status));
        const j = await r.json();
        if (select) { const o = new Option(f.name, String(j.id), true, true); select.add(o); select.value = String(j.id); }
        show("已上传：" + f.name);
      } catch (e) { show("上传失败：" + e.message); }
      finally { input.disabled = false; }
    });
  }
})();
