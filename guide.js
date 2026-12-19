// Digital guide: badge settings in the enterprise admin (badge image goes to the media library).
(() => {
  const inputs = document.querySelectorAll("[data-badge-upload]");
  for (const input of inputs) {
    const form = input.closest("form"); if (!form) continue;
    const hidden = form.querySelector('input[name="badge"]');
    const status = form.querySelector("[data-guide-status]");
    const clear = form.querySelector("[data-guide-clear]");
    input.addEventListener("change", async () => {
      const file = input.files && input.files[0];
      if (!file || !hidden) return;
      status.textContent = "正在上传…";
      try {
        const r = await fetch("/library/upload", {
          method: "POST",
          headers: { "X-Filename": encodeURIComponent(file.name) },
          body: file
        });
        if (!r.ok) throw new Error("HTTP " + r.status);
        const data = await r.json();
        hidden.value = String(data.id || "");
        status.textContent = "已上传：" + file.name + "（点保存后生效）";
      } catch (e) {
        hidden.value = "";
        status.textContent = "上传失败：" + (e && e.message ? e.message : e);
      }
    });
    if (clear && hidden) clear.addEventListener("click", () => {
      hidden.value = "0";
      status.textContent = "保存后改用展厅 Logo";
    });
  }
})();
