// 门户主题：浅色 / 深色 / 跟随系统。尽早执行以避免首屏闪白。
// 由 /portal/theme.js 提供；CSP 只允许同源脚本，所以独立成文件。
(function () {
  var KEY = "portal-theme";
  var order = ["light", "dark", "auto"];
  var EN = (document.documentElement.lang || "").toLowerCase().indexOf("en") === 0;
  var labels = EN
    ? { light: "Light", dark: "Dark", auto: "Follow system" }
    : { light: "浅色", dark: "深色", auto: "跟随系统" };
  var media = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

  function stored() {
    try {
      var v = localStorage.getItem(KEY);
      return order.indexOf(v) >= 0 ? v : "auto";
    } catch (e) {
      return "auto";
    }
  }

  function resolve(mode) {
    if (mode === "light" || mode === "dark") return mode;
    return media && media.matches ? "dark" : "light";
  }

  function apply(mode) {
    var real = resolve(mode);
    document.documentElement.setAttribute("data-theme", real);
    document.documentElement.style.colorScheme = real;
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", real === "dark" ? "#0b0b0f" : "#f3f3f6");
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-label", EN ? ("Theme: " + labels[mode] + " (click to switch)")
        : ("主题：" + labels[mode] + "（点击切换）"));
      btn.setAttribute("title", EN ? ("Theme: " + labels[mode]) : ("主题：" + labels[mode]));
      var label = btn.querySelector(".theme-label");
      if (label) label.textContent = labels[mode];
    });
  }

  function set(mode) {
    try { localStorage.setItem(KEY, mode); } catch (e) {}
    apply(mode);
  }

  function cycle() {
    var next = order[(order.indexOf(stored()) + 1) % order.length];
    set(next);
  }

  apply(stored());
  if (media && media.addEventListener) {
    media.addEventListener("change", function () { if (stored() === "auto") apply("auto"); });
  }
  document.addEventListener("click", function (ev) {
    var btn = ev.target.closest && ev.target.closest("[data-theme-toggle]");
    if (btn) { ev.preventDefault(); cycle(); }
  });
  // 品牌 Logo 自带一次性描边动画：每 20 秒重播一次（尊重“减少动态效果”）。
  function replayBrand() {
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    document.querySelectorAll(".hero-brand img").forEach(function (img) {
      var base = (img.getAttribute("src") || "").split("?")[0];
      if (base) img.setAttribute("src", base + "?t=" + Date.now());
    });
  }
  setInterval(replayBrand, 20000);
  document.addEventListener("DOMContentLoaded", function () {
    // 首次载入已播放；这里只保证按钮标签在 DOM 就绪后也同步。
    apply(stored());
  });
  window.PortalTheme = { get: stored, set: set, cycle: cycle, resolved: resolve, replayBrand: replayBrand };
})();
