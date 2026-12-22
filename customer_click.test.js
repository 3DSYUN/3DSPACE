const test = require("node:test"), assert = require("node:assert/strict");
const { readFileSync } = require("node:fs"), { join } = require("node:path");
const runtime = readFileSync(join(__dirname, "runtime", "scene.html"), "utf8");

const match = runtime.match(/function customerMedia\(i\)\{[\s\S]*?\n  \}/);
assert.ok(match, "runtime/scene.html 应包含 customerMedia");
const customerMedia = new Function("kc", "ad", `return (${match[0]})`)(
  (o) => o.exhibit || null,
  (o) => o.surfaces || []
);

test("LOCKED customer mode only treats image/model/video/screen objects as clickable", () => {
  assert.equal(customerMedia(null), false);
  assert.equal(customerMedia({}), false);
  assert.equal(customerMedia({ userData: { code: "B1" }, surfaces: [{ name: "desk_body", userData: {} }] }), false);
  assert.equal(customerMedia({ userData: { code: "D2" }, surfaces: [{ name: "poster_surface", userData: {} }] }), false);
  // 2D 图片 / 3D 模型展品
  assert.equal(customerMedia({ exhibit: { kind: "model" }, surfaces: [] }), true);
  // 沙盘模型
  assert.equal(customerMedia({ userData: { code: "F6" }, surfaces: [{ name: "sign_surface", userData: {} }] }), true);
  // 有画面的墙面 / 灯箱 / Logo 墙
  assert.equal(customerMedia({ userData: { code: "D1" }, surfaces: [{ name: "poster_surface", userData: { img: {} } }] }), true);
  const logo = { surfaces: [{ name: "logo_surface", userData: { img: {} } }] };
  logo.userData = { code: "B2" };
  assert.equal(customerMedia(logo), true);
  // 有视频的物体
  assert.equal(customerMedia({ userData: { code: "D4" }, surfaces: [{ name: "custom_surface", userData: { video: {} } }] }), true);
  // 屏幕即使还没挂视频也可点（点击响应由屏幕 overlay 处理）
  assert.equal(customerMedia({ userData: { code: "D4" }, surfaces: [{ name: "screen_surface", userData: {} }] }), true);
});

test("LOCKED customer mode hides the object card and selection outline", () => {
  assert.ok(runtime.includes("body.locked #card{display:none!important}"));
  assert.ok(/function jt\(\)\{\s*if\(LOCKED\)\{Sn\.hidden=!0,Sn\.innerHTML="";return\}/.test(runtime));
  assert.ok(runtime.includes("Qt=(!LOCKED&&"));
});
