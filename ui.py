"""界面层：HTML 文档外壳、整站样式表与可复用组件。

`workbench` 只负责“这一页显示什么”，不再拼接字符串和写 CSS：

- ``SHEET``    整站样式表（响应式、触控友好），由 ``/app.css`` 提供并带 ETag 缓存。
- ``sheet()``  把品牌主题色注入 ``:root`` 后的完整样式表。
- ``document()`` 完整 HTML 文档（meta、PWA、样式表、页脚）。
- 组件：``section`` / ``details`` / ``form`` / ``input_box`` / ``select`` / ``options`` /
  ``checkbox`` / ``card`` / ``grid`` / ``page_header`` / ``pill``。

约定：所有输出都经过 ``escape``，任何进入页面的用户数据都必须先转义。
"""
import html
import json
import threading


LOCK_OPEN = "\x01"
LOCK_CLOSE = "\x02"


def escape(value):
    return html.escape(str(value), quote=True)


def user_text(value):
    """企业 / 提供者自己产出的文字（公司名、简介、条目名…）：转义后加锁标记。

    整页翻译（i18n.render）会**跳过**被锁住的内容：界面词照翻，企业自己的文字原样保留，
    不会被词典串改（例如「电子行业」不会被替换成「电子Industry」）。
    """
    return LOCK_OPEN + escape(value) + LOCK_CLOSE


# --------------------------------------------------------------------------
# 样式表（移动优先；断点 560 / 700 / 820 / 1000）
# --brand 由 sheet() 注入，其余为固定设计令牌。
# 门户（body.portal）统一采用「浅蓝紫玻璃拟态」：白玻璃卡片、渐变蓝紫按钮、
# 3D 园区与圆角胶囊；工作台沿用同一套基础令牌，但主按钮仍走 --brand 白标色。
# --------------------------------------------------------------------------
SHEET = """
:root{
  --brand-ink:#fff;--bg:#eef3fb;--ink:#243764;--line:#dbe4f7;--muted:#6a7ca3;
  --radius:14px;--radius-lg:22px;--shadow:0 8px 26px #5a78be14;
  --grad:linear-gradient(110deg,#4d7dff,#7b67ff);
}
*{box-sizing:border-box}
[hidden]{display:none!important}
html{-webkit-text-size-adjust:100%}
body{
  margin:0;color:var(--ink);min-height:100vh;
  background:
    radial-gradient(1100px 460px at 8% -6%,#e0eaff 0,transparent 62%),
    radial-gradient(900px 460px at 96% 6%,#eee7ff 0,transparent 58%),
    var(--bg);
  background-repeat:no-repeat;background-attachment:fixed;
  font:16px/1.65 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans SC","PingFang SC","Microsoft YaHei",sans-serif;
}
main{
  /* 后台（平台 + 企业）主框架：几乎满宽，只留小边距；门户/登录/导览页有各自的覆盖规则。 */
  max-width:2400px;margin:0 auto;padding:20px clamp(14px,1.8vw,40px) 48px;
}
a{color:#3d5bd9}
h1,h2,h3{line-height:1.25}
h1{font-size:clamp(20px,4vw,26px);margin:0;display:flex;align-items:center;gap:10px;color:#22345f}
h2{font-size:clamp(17px,3vw,20px);margin:0 0 8px;color:#263a69}
h1 img{border-radius:8px}
h1 .brand-mark{height:34px;width:auto;max-width:min(38vw,220px);object-fit:contain;border-radius:6px;flex:none;background:transparent}
.brand-home{display:inline-flex;align-items:center;flex:none;border-radius:6px;line-height:0;text-decoration:none;transition:opacity .15s}
.brand-home:hover{opacity:.78}
.brand-home:focus-visible{outline:2px solid #0071e3;outline-offset:2px}
body.portal header.page.has-logo h1::before,body:not(.portal) header.page.has-logo h1::before{display:none}

/* 顶部栏 */
header.page{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:6px 0}
header.page form{margin:0}
header.page button{margin-top:0}

/* 区块与折叠面板 */
section,article.card,details{
  background:rgba(255,255,255,.82);border:1px solid #e1e9fa;border-radius:var(--radius);
  box-shadow:var(--shadow);
}
section{padding:16px;margin:14px 0;backdrop-filter:blur(8px)}
details{margin:14px 0;overflow:hidden}
details>summary{cursor:pointer;font-weight:700;padding:12px 16px;min-height:44px;display:flex;align-items:center}
details[open]>summary{border-bottom:1px solid var(--line)}
details>*:not(summary){margin:12px 16px}
details details>*:not(summary){margin:10px 12px}
article.card{padding:16px;margin:0;display:flex;flex-direction:column;gap:8px}
article.card>p{margin:0}

/* 自适应网格 */
.grid{display:grid;gap:14px;grid-template-columns:1fr}
.grid>details,.grid>article.card{margin:0}
@media(min-width:820px){
  .grid.cols-2{grid-template-columns:1fr 1fr}
  .grid.cols-3{grid-template-columns:repeat(3,1fr)}
}
@media(min-width:1000px){.grid.cols-4{grid-template-columns:repeat(4,1fr)}}
@media(min-width:820px) and (max-width:999px){.grid.cols-4{grid-template-columns:1fr 1fr}}   /* 平板：4 列网格降成 2 列 */

/* 表单：控件高度不小于 44px，便于触控 */
label{display:block;margin:10px 0;font-weight:600;color:#31456f}
label.check{display:flex;align-items:center;gap:8px;font-weight:600}
label.check input{width:auto;min-height:0;margin:0}
input,select,textarea,button{font:inherit;color:inherit}
input,select,textarea{
  display:block;width:100%;padding:11px 12px;background:#fff;
  border:1px solid #c9d5f0;border-radius:10px;min-height:44px;color:#22345f;
  transition:border-color .18s,box-shadow .18s;
}
input:focus,select:focus,textarea:focus{
  outline:none;border-color:#7f93ff;box-shadow:0 0 0 3px rgba(110,130,255,.16);
}
textarea{min-height:88px}
fieldset{border:1px solid var(--line);border-radius:10px;margin:10px 0;padding:10px 12px}
legend{font-weight:700;padding:0 6px}
button{
  display:inline-flex;align-items:center;justify-content:center;
  min-height:44px;padding:11px 18px;margin-top:8px;cursor:pointer;font-weight:600;
  border:1px solid var(--brand);border-radius:10px;background:var(--brand);color:var(--brand-ink);
  transition:filter .18s,transform .18s,box-shadow .18s;
}
button:hover{filter:brightness(1.08)}
button.ghost{background:#fff;color:var(--brand)}

/* 工具条与列表 */
.toolbar{display:grid;gap:12px;grid-template-columns:1fr}
@media(min-width:700px){.toolbar{grid-template-columns:repeat(2,1fr)}}
@media(min-width:1000px){.toolbar{grid-template-columns:repeat(4,1fr)}}
.toolbar label{margin:0}
.list>p{margin:8px 0}
.stack>*+*{margin-top:10px}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;background:#edf2ff;color:#4560c8;font-size:13px;font-weight:600}
.pill b{font-weight:700}
a.pill{text-decoration:none;border:1px solid #d6e0fa;transition:.18s}
a.pill:hover{border-color:#9aabff;background:#f4f7ff}

/* 概览：优先展示重要信息与主要动作 */
section.lead{border-color:#d5e0fa;box-shadow:0 6px 22px #5a78be14}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0;align-items:center}
.actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:12px 0 0}
a.btn{
  display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:11px 18px;
  border-radius:10px;background:var(--brand);color:var(--brand-ink);text-decoration:none;font-weight:600;
  border:1px solid transparent;transition:transform .18s,box-shadow .18s,filter .18s;
}
a.btn.ghost{background:#fff;color:var(--brand);border:1px solid var(--brand)}
a.btn:hover{filter:brightness(1.05)}

/* 「更多」抽屉：区分于普通折叠面板 */
details.advanced{margin:22px 0 0;border-style:dashed}
details.advanced>summary{color:var(--muted)}

/* 页脚 */
footer{
  margin:26px 0 0;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);
  font-size:14px;display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;
}
small,.muted{color:var(--muted)}
code{font:13px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:#eef3fb;
  padding:2px 6px;border-radius:6px;word-break:break-all}

@media(max-width:560px){
  main{padding-top:14px;padding-bottom:40px}
  section{padding:14px}
  h1{gap:8px}
}
@media print{footer{display:none}details{break-inside:avoid}}

/* ======================================================================
   行业门户（body.portal）：浅蓝紫玻璃拟态整站换肤
   ====================================================================== */
body.portal{min-height:100vh;background:
  radial-gradient(1200px 560px at 50% -12%,#f4f8ff 0,transparent 62%),
  radial-gradient(900px 500px at 100% 0,#e2eaff 0,transparent 58%),
  #e6ecfa;
  background-repeat:no-repeat;background-attachment:fixed;
}
body.portal main{max-width:2400px}
body.portal header.page{padding:10px 2px 4px}
body.portal header.page h1{letter-spacing:.5px}
body.portal header.page h1::before{
  content:"";width:7px;height:26px;border-radius:3px;flex:none;
  background:linear-gradient(160deg,#6f8bff,#a46bff);transform:skewX(-14deg);
  box-shadow:0 4px 10px rgba(110,130,255,.35);
}
body.portal a{color:#3d5bd9}
body.portal section,body.portal .portal-solutions{
  background:rgba(255,255,255,.72);border:1px solid #fff;border-radius:var(--radius-lg);
  padding:20px;margin:14px 0;box-shadow:0 12px 34px rgba(100,130,200,.12);backdrop-filter:blur(12px);
}
body.portal section.lead{
  background:linear-gradient(135deg,rgba(255,255,255,.92),rgba(238,243,255,.86));border-color:#dbe5fb;
}
body.portal section h2{font-size:19px;letter-spacing:.5px;color:#2a3d6e;margin-bottom:10px}
body.portal article.card{
  background:linear-gradient(150deg,#ffffff,#f6f9ff);border:1px solid #e3eafb;border-radius:18px;
  padding:18px;box-shadow:0 6px 20px rgba(110,140,205,.10);
  transition:transform .18s ease,box-shadow .18s ease,border-color .18s ease;
}
body.portal article.card:hover{
  transform:translateY(-3px);border-color:#c9d6fb;box-shadow:0 14px 34px rgba(100,130,210,.18);
}
body.portal article.card>p{margin:0;color:#4f6189}
body.portal article.card .muted{color:#6a7ca3}
body.portal a.btn{
  background:linear-gradient(110deg,#4d7dff,#7b67ff);border-color:transparent;color:#fff;
  box-shadow:0 8px 20px rgba(90,110,240,.24);border-radius:12px;
}
body.portal a.btn:hover{transform:translateY(-1px);filter:brightness(1.05);box-shadow:0 12px 26px rgba(90,110,240,.3)}
body.portal a.btn.ghost{
  background:#fff;color:#3457d5;border:1px solid #d3ddf8;box-shadow:0 4px 14px rgba(110,140,205,.12);
}
body.portal a.btn.ghost:hover{border-color:#9daeff;background:#f7f9ff}
body.portal .actions{gap:9px}
body.portal form button{
  background:linear-gradient(110deg,#4d7dff,#7b67ff);border-color:transparent;color:#fff;
  border-radius:12px;box-shadow:0 8px 20px rgba(90,110,240,.24);
}
body.portal form button:hover{filter:brightness(1.05);transform:translateY(-1px)}
body.portal .pill{background:#eef3ff;color:#4560c8;border:1px solid #dde6fb}
body.portal a.pill:hover{border-color:#9daeff}
body.portal .card-head{display:flex;align-items:center;gap:10px;min-width:0}
body.portal .card-head>div{min-width:0}
body.portal .card-head b{font-size:17px;color:#26335f;letter-spacing:.3px}
.mono{
  flex:none;width:34px;height:34px;border-radius:10px;display:grid;place-items:center;
  color:#fff;font-weight:600;font-size:15px;line-height:1;
  background:var(--mono,var(--brand));
  background:linear-gradient(140deg,var(--mono,var(--brand)),color-mix(in srgb,var(--mono,var(--brand)) 55%,#7b67ff));
  box-shadow:0 4px 12px rgba(100,120,220,.18);
}
.cat-head{display:flex;align-items:center;gap:9px;font-size:17px;color:#26385f}
.cat-head b{font-weight:700;line-height:1.35}
.cat-dot{
  display:inline-block;width:9px;height:22px;border-radius:3px;flex:none;transform:skewX(-12deg);
  background:var(--dot,var(--brand));box-shadow:0 3px 8px rgba(90,110,220,.2);
}

/* 按解决方案浏览：蓝紫胶囊 */
.portal-chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:6px}
.portal-chip{
  display:inline-flex;align-items:center;gap:8px;padding:9px 15px;border-radius:999px;
  background:rgba(255,255,255,.9);border:1px solid #d9e3fb;color:#2c3d68;text-decoration:none;
  font-weight:600;font-size:14px;box-shadow:0 5px 16px rgba(110,140,205,.12);transition:.2s;
}
.portal-chip span{color:#7c8cff;font-weight:700}
.portal-chip:hover{
  background:linear-gradient(100deg,#5a8bff,#8a6bff);border-color:transparent;color:#fff;
  transform:translateY(-2px);box-shadow:0 10px 24px rgba(100,110,245,.3);
}
.portal-chip:hover span{color:#fff}

/* 入口页（/portal）：3D 园区全幅铺满首屏，分类导航收成纤细的横向胶囊条 */
body.portal-entry{background:#e6ecfa}
body.portal-entry main{max-width:none;margin:0;padding:0}
body.portal-entry footer{
  max-width:1220px;margin:0 auto;border-top:0;
  padding:12px max(24px,env(safe-area-inset-right)) 24px max(24px,env(safe-area-inset-left));
}
.portal-dock{
  max-width:1268px;margin:10px auto 0;
  padding:0 max(24px,env(safe-area-inset-right)) 0 max(24px,env(safe-area-inset-left));
}
.dock-row{
  display:flex;align-items:center;gap:10px;min-height:50px;margin:0 0 10px;padding:6px 10px;
  background:rgba(255,255,255,.78);border:1px solid #fff;border-radius:16px;
  box-shadow:0 10px 28px rgba(100,130,200,.12);backdrop-filter:blur(12px);
}
.dock-label{
  flex:none;padding:0 4px 0 8px;font-size:13px;font-weight:700;letter-spacing:1px;
  color:#2c3d68;white-space:nowrap;
}
.cat-strip,.sol-strip{
  display:flex;align-items:center;gap:8px;flex:1;min-width:0;padding:2px;
  overflow-x:auto;scrollbar-width:none;
}
.cat-strip::-webkit-scrollbar,.sol-strip::-webkit-scrollbar{display:none}
.cat-item{
  display:inline-flex;align-items:center;flex:none;gap:2px;padding:2px;border-radius:999px;
  background:#f3f7ff;border:1px solid #e0e8fb;
}
.cat-link{
  display:inline-flex;align-items:center;gap:8px;min-height:38px;padding:4px 10px 4px 9px;
  border-radius:999px;text-decoration:none;color:#2c3d68;transition:.18s;
}
.cat-link:hover{background:#fff;color:#2c3d68}
.cat-link .cat-dot{width:5px;height:19px;border-radius:2px}
.cat-txt{display:flex;flex-direction:column;line-height:1.18;text-align:left}
.cat-txt b{font-size:13px;font-weight:700;letter-spacing:.3px;color:#26385f}
.cat-txt small{font-size:10.5px;color:#7a8bb3}
.cat-tour{
  display:inline-flex;align-items:center;min-height:32px;padding:0 10px;border-radius:999px;
  font-size:12px;font-weight:700;text-decoration:none;color:#fff;white-space:nowrap;
  background:linear-gradient(110deg,#4d7dff,#7b67ff);box-shadow:0 4px 12px rgba(90,110,240,.22);
}
.cat-tour:hover{filter:brightness(1.06)}
.dock-link{
  flex:none;display:inline-flex;align-items:center;min-height:38px;padding:0 14px;border-radius:999px;
  font-size:13px;font-weight:700;text-decoration:none;color:#fff;white-space:nowrap;
  background:linear-gradient(110deg,#4d7dff,#7b67ff);box-shadow:0 6px 16px rgba(90,110,240,.24);
}
.dock-link:hover{filter:brightness(1.05)}
body.portal .dock-link,body.portal .cat-tour{color:#fff}
body.portal .dock-link:hover,body.portal .cat-tour:hover{color:#fff}
.dock-wall{display:flex;align-items:center;justify-content:flex-end;flex:1;min-width:0;gap:8px;padding-right:4px}
/* 停用 3D 园区后的紧凑顶部栏（保留品牌与登录 / 工作台入口） */
.portal-topbar{
  display:flex;align-items:center;justify-content:space-between;gap:12px;
  padding:20px max(24px,env(safe-area-inset-right)) 14px max(24px,env(safe-area-inset-left));
  background:linear-gradient(180deg,#f6f9ff,#e6ecfa);
}
.sol-strip .portal-chip{
  flex:none;min-height:36px;padding:0 13px;font-size:13px;background:#f3f7ff;
  border-color:#e0e8fb;box-shadow:none;
}

/* Logo 墙：一屏看完一批企业 */
.wall{display:grid;gap:18px;grid-template-columns:repeat(2,1fr)}
@media(min-width:640px){.wall{grid-template-columns:repeat(3,1fr)}}
@media(min-width:1000px){.wall{grid-template-columns:repeat(4,1fr)}}
.wall-item{
  display:flex;flex-direction:column;align-items:center;gap:9px;padding:18px 16px 16px;
  background:#fff;border:1px solid #e6ebf6;border-radius:18px;
  text-decoration:none;color:inherit;text-align:center;
  box-shadow:0 4px 14px rgba(110,140,205,.07);
  transition:transform .16s ease,box-shadow .16s ease,border-color .16s ease;
}
.wall-item:hover{
  border-color:#c7d5fb;box-shadow:0 14px 34px rgba(100,130,210,.18);transform:translateY(-3px);color:inherit;
}
.wall-item:hover img{filter:none;opacity:1}
.wall-item img{
  height:88px;width:auto;min-width:88px;max-width:min(100%,200px);aspect-ratio:auto;
  object-fit:contain;border-radius:16px;
  background:#f6f8fd;border:1px solid #e8edf8;padding:8px;
  filter:grayscale(1) contrast(.96);opacity:.92;
  transition:filter .22s ease,opacity .22s ease,transform .16s ease;
}
.wall-item b{font-size:14px;font-weight:600;line-height:1.3;color:#2c3d68}
.wall-item small{color:#8394b8;font-size:11.5px;line-height:1.4}
@media(max-width:560px){
  .wall{grid-template-columns:repeat(auto-fill,minmax(104px,1fr));gap:9px}
  .wall-item{padding:10px 8px;gap:6px;border-radius:14px}
  .wall-item img{height:62px;width:auto;min-width:62px;max-width:min(100%,150px);padding:5px}
  .wall-item b{font-size:14px}
  .wall-item small{font-size:11px}
}

/* ======================================================================
   3D 展馆园区入口（.hero）：参考水展厅 3D 的浅蓝紫博览会风格
   ====================================================================== */
.hero{
  position:relative;width:100%;height:88svh;min-height:560px;overflow:hidden;
  border-radius:0;border:0;margin:0;
  background:linear-gradient(180deg,#f6f9ff 0%,#e6ecfa 55%,#dfe9fb 100%);
  box-shadow:none;
}
.hero::after{
  content:"";position:absolute;inset:0;pointer-events:none;z-index:1;
  background:radial-gradient(ellipse at 50% 46%,rgba(255,255,255,0) 55%,rgba(255,255,255,.45) 100%);
}
.hero canvas{display:block;width:100%;height:100%}
#portal3d{position:absolute;inset:0;z-index:0;touch-action:none;user-select:none;-webkit-user-select:none}
.hero.failed{min-height:280px;display:grid;place-items:center}
.hero.failed::after{display:none}
.hero.failed .hero-top{left:18px;right:18px}
.hero.failed .hero-hint,.hero.failed .hero-ctrls{display:none}

.hero-top{
  position:absolute;left:30px;right:30px;top:22px;display:flex;align-items:center;
  justify-content:space-between;gap:12px;pointer-events:none;z-index:5;
}
.hero-brand{
  display:flex;align-items:center;gap:10px;font-size:24px;font-weight:700;letter-spacing:2px;
  color:#2a3b66;user-select:none;line-height:1.2;
}
.hero-brand i{
  display:block;width:7px;height:28px;border-radius:3px;flex:none;
  background:linear-gradient(160deg,#6f8bff,#a46bff);transform:skewX(-14deg);
}
.hero-brand.logo img{display:block;height:78px;width:auto;max-width:min(62vw,560px);object-fit:contain}
.portal-brand-preview{display:block;height:44px;width:auto;max-width:100%;margin:0}
.hero-pills{display:flex;gap:8px;flex-wrap:wrap;justify-content:flex-end;pointer-events:auto}
.hero-pill{
  display:inline-flex;align-items:center;gap:8px;padding:11px 18px;min-height:44px;margin:0;
  border-radius:999px;border:1px solid #dfe7fb;background:rgba(255,255,255,.82);
  backdrop-filter:blur(10px);color:#2e4070;font-size:15px;font-weight:600;line-height:1;
  text-decoration:none;cursor:pointer;box-shadow:0 6px 24px rgba(120,150,210,.18);transition:.25s;
}
.hero-pill:hover{background:#fff;transform:translateY(-1px);color:#2e4070;filter:none}
.hero-pill svg{width:18px;height:18px}

/* 悬浮标签（zlabel）：白底圆角 + 蓝紫竖条 + 引线圆点 */
.hero-labels{position:absolute;inset:0;pointer-events:none;z-index:3;overflow:hidden}
.zlabel{
  position:absolute;left:0;top:0;display:flex;flex-direction:column;align-items:center;
  cursor:pointer;transition:opacity .3s;will-change:transform;pointer-events:auto;
  user-select:none;-webkit-user-select:none;outline:none;
}
.zlabel:focus-visible .zl-card{box-shadow:0 0 0 3px rgba(110,130,255,.45),0 8px 22px rgba(110,140,205,.25)}
.zl-card{
  display:flex;align-items:center;gap:8px;padding:8px 16px 8px 12px;border-radius:12px;
  background:rgba(255,255,255,.93);border:1px solid #e0e8fc;font-size:16px;font-weight:700;
  letter-spacing:1px;color:#2c3d68;white-space:nowrap;transition:.25s;
  box-shadow:0 8px 22px rgba(110,140,205,.25);
}
.zl-card i{
  width:5px;height:20px;border-radius:2px;flex:none;
  background:linear-gradient(160deg,#6f8bff,#a46bff);transform:skewX(-14deg);
}
.zl-stem{width:1.5px;height:26px;background:linear-gradient(#8e86ff,#6d7dff)}
.zl-dot{
  width:9px;height:9px;border-radius:50%;background:#5b7cff;border:2px solid #fff;margin-top:-1px;
  box-shadow:0 0 0 4px rgba(91,124,255,.2);
}
.zlabel:hover .zl-card,.zlabel.hot .zl-card{
  background:linear-gradient(100deg,#5a8bff,#8a6bff);color:#fff;transform:translateY(-3px);
  border-color:transparent;box-shadow:0 12px 28px rgba(105,110,240,.45);
}
.zlabel:hover .zl-card i,.zlabel.hot .zl-card i{background:#fff}
.zlabel.dim{opacity:0;pointer-events:none}

/* 渐变进入卡片（默认指向第一座展馆，悬停切换） */
.hero-card{
  position:absolute;left:0;top:0;display:flex;align-items:center;gap:12px;
  padding:11px 16px 11px 14px;border-radius:14px;border:0;margin:0;min-height:0;
  color:#fff;background:linear-gradient(110deg,#4d7dff,#7b67ff);
  box-shadow:0 14px 34px rgba(80,95,240,.42);cursor:pointer;white-space:nowrap;text-align:left;
  font-weight:700;z-index:4;user-select:none;transition:opacity .3s,box-shadow .2s,filter .2s;
}
.hero-card::after{
  content:"";position:absolute;left:34px;bottom:-7px;width:16px;height:16px;
  background:#6f72ff;transform:rotate(45deg);border-radius:3px;
}
.hero-card:hover{filter:brightness(1.05);box-shadow:0 16px 38px rgba(80,95,240,.5)}
.hero-card.off{opacity:0;pointer-events:none}
.hero-card svg.cube{width:32px;height:32px;flex:none}
.hero-card-txt{display:block}
.hero-card b{display:block;font-size:15px;letter-spacing:1px;line-height:1.35;color:#fff}
.hero-card small{display:block;margin-top:3px;font-size:12px;color:#f0f4ff;opacity:.94;font-weight:500}
.hero-card .arr{width:18px;height:18px;opacity:.9;margin-left:4px;flex:none}

/* 中央水滴下的标语胶囊 */
.hero-droptag{
  position:absolute;left:0;top:0;display:inline-flex;align-items:center;gap:7px;
  padding:7px 14px 7px 11px;border-radius:999px;background:rgba(255,255,255,.86);
  backdrop-filter:blur(8px);border:1px solid #d9e6ff;color:#2a5f93;font-size:13px;font-weight:600;
  letter-spacing:1px;box-shadow:0 8px 22px rgba(80,130,220,.22);pointer-events:none;
  white-space:nowrap;transition:opacity .4s;z-index:3;user-select:none;
}
.hero-droptag svg{width:16px;height:16px;color:#4d8dff}

/* 右侧信息面板 */
.hero-info{
  position:absolute;right:30px;top:50%;width:330px;max-width:calc(100% - 60px);max-height:76%;
  overflow:auto;padding:24px 24px 22px;border-radius:24px;color:#243764;
  background:rgba(255,255,255,.88);backdrop-filter:blur(16px);border:1px solid #fff;
  box-shadow:0 24px 60px rgba(100,130,200,.3);transform:translate(40px,-50%);opacity:0;
  pointer-events:none;transition:.45s cubic-bezier(.2,.8,.2,1);z-index:6;
}
.hero-info.show{transform:translate(0,-50%);opacity:1;pointer-events:auto}
.hero-info .hero-eyebrow{font-size:12px;letter-spacing:2.5px;color:#7b6cff;font-weight:700}
.hero-info h2{margin:6px 0 8px;font-size:26px;letter-spacing:1.5px;color:#243764;line-height:1.25}
.hero-info p{margin:0 0 14px;font-size:14px;line-height:1.7;color:#5a6c90}
.hero-x{
  position:absolute;right:14px;top:12px;width:30px;height:30px;min-height:0;margin:0;padding:0;
  border:0;border-radius:50%;background:#eef3ff;color:#5f73a8;font-size:14px;line-height:1;
  cursor:pointer;display:grid;place-items:center;box-shadow:none;font-weight:700;
}
.hero-x:hover{background:#e3ecff;filter:none}
.hero-items{display:flex;flex-direction:column;gap:8px;margin-bottom:14px}
.hero-item{
  display:flex;align-items:center;justify-content:space-between;gap:10px;padding:10px 13px;
  min-height:42px;border-radius:12px;background:#f1f6ff;border:1px solid #e1ebfc;
  color:#34497a;font-size:14px;text-decoration:none;transition:.2s;
}
.hero-item:hover{background:#e5efff;transform:translateX(3px);color:#34497a}
.hero-item span:last-child{color:#7c8cff;flex:none}
.hero-empty{font-size:13px;color:#7a8bb3;margin:0}
.hero-go-wrap{display:flex;flex-direction:column;gap:8px}
.hero-go{
  display:flex;align-items:center;justify-content:center;min-height:46px;padding:11px 14px;
  border-radius:14px;font-size:15px;font-weight:700;letter-spacing:1px;color:#fff;
  text-decoration:none;text-align:center;background:linear-gradient(100deg,#4d9bff,#7b67ff);
  box-shadow:0 10px 24px rgba(100,110,245,.35);transition:.2s;
}
body.portal .hero-go{color:#fff}
.hero-go:hover{filter:brightness(1.06);transform:translateY(-1px);color:#fff}
body.portal .hero-go:hover{color:#fff}
.hero-go.ghost{background:#f2f6ff;color:#4660d8;border:1px solid #d7e1fb;box-shadow:none}
body.portal .hero-go.ghost{color:#4660d8}
.hero-go.ghost:hover{background:#e9f0ff;color:#4660d8}
body.portal .hero-go.ghost:hover{color:#4660d8}
body.portal .hero-pill{color:#2e4070}
body.portal .hero-pill:hover{color:#2e4070}
body.portal .hero-item{color:#34497a}
body.portal .hero-item:hover{color:#30447a}
body.portal .hero-ov-row b{color:#2c3d68}
body.portal .hero-ov-links a{color:#4560c8}
body.portal .hero-ov-links a:hover{color:#fff}

/* 展区总览面板（全部行业/分类，含第 6 个以后的分类直达） */
.hero-overview{
  position:absolute;right:30px;top:82px;width:min(360px,calc(100% - 60px));
  max-height:calc(100% - 160px);overflow:auto;padding:16px 16px 14px;border-radius:20px;
  background:rgba(255,255,255,.92);backdrop-filter:blur(16px);border:1px solid #fff;
  box-shadow:0 20px 50px rgba(100,130,200,.28);z-index:7;color:#243764;
}
.hero-ov-head{display:flex;align-items:center;justify-content:space-between;gap:8px;padding-right:2px}
.hero-ov-head b{font-size:17px;letter-spacing:1px}
.hero-ov-head .hero-x{position:static;flex:none}
.hero-ov-sub{margin:4px 0 10px;font-size:12px;color:#7a8bb3}
.hero-ov-list{display:flex;flex-direction:column;gap:7px}
.hero-ov-row{
  display:flex;align-items:center;gap:10px;padding:9px 10px;border-radius:12px;
  background:#f4f7ff;border:1px solid #e3ebfc;transition:.2s;
}
.hero-ov-row:hover{background:#eaf1ff}
.hero-ov-row>i{width:5px;height:24px;border-radius:3px;flex:none;transform:skewX(-12deg)}
.hero-ov-row>div{min-width:0;flex:1;display:flex;flex-direction:column}
.hero-ov-row b{font-size:14px;color:#2c3d68;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hero-ov-row small{font-size:12px;color:#7a8bb3;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.hero-ov-links{display:flex;gap:6px;flex:none}
.hero-ov-links a{
  display:inline-flex;align-items:center;padding:5px 9px;border-radius:999px;background:#fff;
  border:1px solid #d9e3fb;color:#4560c8;font-size:12px;font-weight:600;text-decoration:none;white-space:nowrap;
}
.hero-ov-links a:hover{background:linear-gradient(100deg,#5a8bff,#8a6bff);color:#fff;border-color:transparent}

/* 底部提示、控制按钮与降级提示 */
.hero-hint{
  position:absolute;left:30px;bottom:30px;margin:0;font-size:12px;color:#7a8bb3;letter-spacing:1px;
  pointer-events:none;z-index:5;max-width:calc(100% - 380px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}
.hero-note{
  position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);
  width:min(560px,86%);margin:0;padding:14px 18px;border-radius:16px;text-align:center;
  color:#3f5588;font-weight:600;background:rgba(255,255,255,.82);border:1px solid #fff;
  box-shadow:0 12px 34px rgba(100,130,200,.16);z-index:2;
}
.hero-ctrls{position:absolute;right:30px;bottom:28px;display:flex;gap:10px;z-index:5}
.hero-cbtn{
  width:50px;height:50px;min-height:0;margin:0;padding:0;border-radius:15px;
  border:1px solid #e4ebfb;background:rgba(255,255,255,.88);backdrop-filter:blur(8px);
  display:grid;place-items:center;color:#2e4070;cursor:pointer;
  box-shadow:0 8px 22px rgba(120,150,210,.2);transition:.2s;
}
.hero-cbtn:hover{background:#fff;transform:translateY(-2px);filter:none}
.hero-cbtn.on{background:linear-gradient(120deg,#5a8bff,#8a6bff);border-color:transparent;color:#fff}
.hero-cbtn svg{width:22px;height:22px}

/* ======================================================================
   分类 3D 展馆漫游（tour）：同款全幅浅蓝紫 3D + 参考同款玻璃按钮
   ====================================================================== */
body.tour-entry{background:#e6ecfa}
body.tour-entry main{max-width:none;margin:0;padding:0}
.tour-head{
  max-width:1220px;margin:0 auto;
  padding:16px max(24px,env(safe-area-inset-right)) 8px max(24px,env(safe-area-inset-left));
}
.tour-body{
  max-width:1220px;margin:0 auto;
  padding:10px max(24px,env(safe-area-inset-right)) 36px max(24px,env(safe-area-inset-left));
}
.tour-stage{
  position:relative;width:100%;height:calc(100svh - 84px);min-height:540px;overflow:hidden;
  border-radius:0;border:0;margin:0;background:linear-gradient(180deg,#f6f9ff 0%,#e6ecfa 55%,#dfe9fb 100%);
  box-shadow:none;touch-action:none;user-select:none;-webkit-user-select:none;
}
.tour-stage::after{
  content:"";position:absolute;inset:0;pointer-events:none;z-index:1;
  background:radial-gradient(ellipse at 50% 46%,rgba(255,255,255,0) 55%,rgba(255,255,255,.45) 100%);
}
.tour-canvas{position:absolute;inset:0;z-index:0}
.tour-canvas canvas{display:block;width:100%;height:100%}
.tour-badge{
  position:absolute;left:30px;top:22px;margin:0;padding:9px 16px;border-radius:999px;
  background:rgba(255,255,255,.86);backdrop-filter:blur(10px);color:#2e4070;font-size:14px;
  font-weight:600;border:1px solid #dfe7fb;box-shadow:0 6px 22px rgba(120,150,210,.18);
  pointer-events:none;z-index:5;
}
.tour-menu{
  position:absolute;right:30px;top:20px;display:flex;gap:8px;flex-wrap:wrap;
  justify-content:flex-end;z-index:5;
}
.tour-pill{margin:0}
.tour-controls{position:absolute;right:30px;bottom:28px;display:flex;gap:10px;z-index:5}
.tour-pad{display:flex;gap:10px;pointer-events:auto}
.tour-controls .hero-cbtn{touch-action:none;user-select:none;-webkit-user-select:none}
.tour-hint{
  position:absolute;left:30px;bottom:30px;margin:0;max-width:calc(100% - 420px);
  font-size:12px;color:#7a8bb3;letter-spacing:1px;pointer-events:none;z-index:5;
  overflow:hidden;text-overflow:ellipsis;white-space:nowrap;
}

/* 触摸屏与窄屏 */
@media(max-width:760px){
  .hero{height:74svh;min-height:500px}
  .hero-top{left:14px;right:14px;top:13px}
  .hero-brand{font-size:18px;gap:8px;letter-spacing:1px}
  .hero-brand i{height:21px;width:6px}
  .hero-brand.logo img{height:54px}
  .hero-pill{padding:8px 12px;font-size:13px;min-height:36px;gap:6px}
  .hero-pill svg{width:15px;height:15px}
  .hero-hint{display:none}
  .hero-ctrls{right:12px;bottom:13px;gap:7px}
  .hero-cbtn{width:42px;height:42px;border-radius:12px}
  .hero-cbtn svg{width:19px;height:19px}
  .zl-card{font-size:12px;padding:5px 10px 5px 8px;gap:6px;border-radius:10px}
  .zl-card i{width:4px;height:15px}
  .zl-stem{height:16px}
  .zl-dot{width:7px;height:7px;border-width:1.5px}
  .hero-card{padding:8px 11px 8px 9px;gap:8px;border-radius:12px}
  .hero-card b{font-size:12px;letter-spacing:.5px}
  .hero-card small{font-size:10px}
  .hero-card svg.cube{width:24px;height:24px}
  .hero-card .arr{width:14px;height:14px}
  .hero-card::after{display:none}
  .hero-droptag{font-size:11px;padding:5px 10px 5px 8px;letter-spacing:.5px}
  .hero-info{
    right:10px;left:10px;width:auto;top:auto;bottom:64px;max-height:76%;
    padding:16px 18px 14px;border-radius:20px;transform:translate(0,36px);
    display:flex;flex-direction:column;overflow:hidden;
  }
  .hero-info.show{transform:none}
  .hero-info h2{font-size:22px;margin:4px 0 6px}
  .hero-info p{flex:none;margin-bottom:10px;font-size:13px;line-height:1.55}
  .hero-items{flex:0 1 auto;min-height:52px;overflow:auto;margin-bottom:8px;
    scrollbar-width:thin;scrollbar-color:#c6d3f5 transparent}
  .hero-go-wrap{padding-top:0;gap:6px;flex:none}
  .hero-go{min-height:42px;padding:9px 12px;font-size:14px;border-radius:12px}
  .hero-overview{right:10px;left:10px;width:auto;top:58px;max-height:calc(100% - 128px)}
  .portal-topbar{padding:14px 14px 10px}
  .portal-dock{padding:0 12px;margin-top:8px}
  .dock-row{min-height:46px;padding:5px 7px;border-radius:14px;gap:6px}
  .dock-label{padding:0 2px 0 4px;font-size:12px;letter-spacing:.5px}
  .cat-txt small{display:none}
  .cat-link{min-height:36px;padding:4px 9px 4px 8px;gap:6px}
  .cat-link .cat-dot{width:4px;height:16px}
  .cat-tour{min-height:30px;padding:0 8px;font-size:11px}
  .dock-link{min-height:34px;padding:0 11px;font-size:12px}
  .sol-strip .portal-chip{min-height:32px;padding:0 10px;font-size:12px}
  .tour-head{padding:12px max(14px,env(safe-area-inset-right)) 4px max(14px,env(safe-area-inset-left))}
  .tour-head h1{font-size:17px;gap:7px;letter-spacing:.3px}
  .tour-head h1::before{height:19px;width:5px}
  .tour-body{padding:8px max(14px,env(safe-area-inset-right)) 28px max(14px,env(safe-area-inset-left))}
  .tour-stage{height:calc(100svh - 76px);min-height:500px}
  .tour-hint{display:none}
  .tour-controls{right:12px;bottom:13px;gap:7px}
  .tour-pad{gap:7px}
  .tour-badge{left:12px;top:12px;padding:7px 11px;font-size:12px;max-width:calc(100% - 218px);
    white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
  .tour-menu{right:12px;top:12px;gap:6px}
  .tour-pill{padding:7px 10px;font-size:12px;min-height:34px}
}
@media(max-width:560px){
  body.portal section,body.portal .portal-solutions{padding:15px;border-radius:18px}
  body.portal header.page h1::before{height:21px;width:6px}
}
body.portal header.page a{min-height:44px;display:inline-flex;align-items:center}

/* ======================================================================
   门户 · 国际化黑白灰 + 亮色点缀（light / dark 双主题）
   3D 园区保持明亮，页面框架跟随主题；主题由 /portal/theme.js 设置
   html[data-theme="light|dark"]，未设置时默认浅色。
   ====================================================================== */
body.portal{
  --p-bg:#f3f3f6;--p-bg-2:#ececf1;--p-card:#ffffff;--p-card-2:#f7f7fa;
  --p-ink:#0c0c10;--p-ink-soft:#3a3a44;--p-sub:#6a6a75;--p-line:#e3e3e9;
  --p-accent:#6d5cff;--p-accent-2:#00b3a4;--p-accent-3:#ff7a59;
  --p-shadow:0 14px 34px -20px rgba(12,12,24,.35);
  background:var(--p-bg);color:var(--p-ink);
}
html[data-theme="dark"] body.portal{
  --p-bg:#0b0b0f;--p-bg-2:#101016;--p-card:#141419;--p-card-2:#1a1a21;
  --p-ink:#f4f4f7;--p-ink-soft:#d6d6de;--p-sub:#9a9aa6;--p-line:#272730;
  --p-accent:#8b7bff;--p-accent-2:#2ad4c4;--p-accent-3:#ff9478;
  --p-shadow:0 18px 40px -22px rgba(0,0,0,.75);
}
body.portal,body.portal main{transition:background-color .25s ease,color .25s ease}
body.portal a{color:var(--p-accent)}
body.portal h1,body.portal h2,body.portal h3{color:var(--p-ink)}
body.portal header.page{padding:14px 2px 12px;border-bottom:1px solid var(--p-line)}
body.portal header.page h1::before{
  background:linear-gradient(160deg,var(--p-accent),var(--p-accent-2));
  box-shadow:0 4px 12px -4px var(--p-accent);transform:none;border-radius:2px;
}
body.portal section,body.portal .portal-solutions{
  background:var(--p-card);border:1px solid var(--p-line);border-radius:16px;
  box-shadow:var(--p-shadow);backdrop-filter:none;
}
body.portal section.lead{background:var(--p-card);border-color:var(--p-line)}
body.portal section h2{color:var(--p-ink);letter-spacing:.2px}
body.portal article.card{
  background:var(--p-card);border:1px solid var(--p-line);border-radius:16px;box-shadow:var(--p-shadow);
}
body.portal article.card:hover{
  transform:translateY(-2px);border-color:color-mix(in srgb,var(--p-accent) 55%,var(--p-line));
  box-shadow:var(--p-shadow);
}
body.portal article.card>p{color:var(--p-ink-soft)}
body.portal article.card .muted,body.portal .muted,body.portal small{color:var(--p-sub)}
body.portal .card-head b{color:var(--p-ink)}
body.portal code{background:var(--p-bg-2);color:var(--p-ink)}
body.portal details{background:var(--p-card);border-color:var(--p-line)}
body.portal details[open]>summary{border-color:var(--p-line)}
body.portal label{color:var(--p-ink)}
body.portal input,body.portal select,body.portal textarea{
  background:var(--p-card);border-color:var(--p-line);color:var(--p-ink);
}
body.portal input:focus,body.portal select:focus,body.portal textarea:focus{
  border-color:var(--p-accent);box-shadow:0 0 0 3px color-mix(in srgb,var(--p-accent) 22%,transparent);
}
/* 主按钮：黑白反转；悬停用亮色点缀 */
body.portal a.btn,body.portal form button{
  background:var(--p-ink);color:var(--p-bg);border:1px solid var(--p-ink);
  border-radius:10px;box-shadow:none;filter:none;
}
body.portal a.btn:hover,body.portal form button:hover{
  background:var(--p-accent);border-color:var(--p-accent);color:#fff;filter:none;transform:none;opacity:1;
}
body.portal a.btn.ghost{
  background:transparent;color:var(--p-ink);border:1px solid var(--p-line);box-shadow:none;
}
body.portal a.btn.ghost:hover{border-color:var(--p-accent);color:var(--p-accent);background:transparent}
body.portal .pill{background:var(--p-card-2);color:var(--p-ink);border:1px solid var(--p-line)}
body.portal a.pill:hover{background:var(--p-card-2);border-color:var(--p-accent)}
body.portal .portal-chip{
  background:var(--p-card);border:1px solid var(--p-line);color:var(--p-ink);box-shadow:none;
}
body.portal .portal-chip span{color:var(--p-accent)}
body.portal .portal-chip:hover{
  background:var(--p-accent);border-color:var(--p-accent);color:#fff;transform:none;box-shadow:none;
}
body.portal .portal-chip:hover span{color:#fff}
body.portal .cat-head{color:var(--p-ink)}
body.portal footer{border-color:var(--p-line);color:var(--p-sub)}
/* Logo 墙 */
body.portal .wall-item{background:var(--p-card);border:1px solid var(--p-line);box-shadow:var(--p-shadow)}
body.portal .wall-item:hover{border-color:color-mix(in srgb,var(--p-accent) 55%,var(--p-line));transform:translateY(-2px)}
body.portal .wall-item b{color:var(--p-ink)}
body.portal .wall-item small{color:var(--p-sub)}
body.portal .wall-item img{background:var(--p-bg-2);border-color:var(--p-line)}
/* 入口下方 dock（3D 园区本身保持明亮，不跟随主题） */
body.portal .dock-row{background:var(--p-card);border:1px solid var(--p-line);box-shadow:var(--p-shadow)}
body.portal .dock-label{color:var(--p-ink-soft)}
body.portal .cat-item{background:var(--p-card-2);border:1px solid var(--p-line)}
body.portal .cat-link{color:var(--p-ink)}
body.portal .cat-link:hover{background:var(--p-card)}
body.portal .cat-txt b{color:var(--p-ink)}
body.portal .cat-txt small{color:var(--p-sub)}
body.portal .cat-tour,body.portal .dock-link{background:var(--p-ink);color:var(--p-bg)}
body.portal .cat-tour:hover,body.portal .dock-link:hover{background:var(--p-accent);color:#fff;filter:none}
body.portal .sol-strip .portal-chip{background:var(--p-card-2);border-color:var(--p-line);color:var(--p-ink)}
/* 停用 3D 后的紧凑顶部栏 */
body.portal .portal-topbar{background:var(--p-bg)}
/* 页头胶囊（非 3D 背景的普通门户页） */
body.portal .btn-row a,body.portal header.page .pill{background:var(--p-card-2);color:var(--p-ink);border:1px solid var(--p-line)}

/* 主题切换按钮 */
.theme-toggle{cursor:pointer}
.theme-toggle svg{width:17px;height:17px;display:block}
.theme-toggle .t-moon{display:none}
.theme-toggle .t-sun{display:block}
.hero-pill.theme-toggle .theme-label{display:none}
body.portal .theme-toggle{
  background:var(--p-card-2);color:var(--p-ink);border:1px solid var(--p-line);box-shadow:none;
  border-radius:10px;font-weight:600;gap:7px;
}
body.portal .theme-toggle:hover{background:var(--p-card);border-color:var(--p-accent);color:var(--p-accent);filter:none;transform:none}
body.portal .hero-pill.theme-toggle{
  background:rgba(255,255,255,.82);border:1px solid #dfe7fb;color:#2e4070;border-radius:999px;
}
body.portal .hero-pill.theme-toggle:hover{background:#fff;color:#2e4070}
html[data-theme="dark"] body.portal .theme-toggle .t-sun{display:none}
html[data-theme="dark"] body.portal .theme-toggle .t-moon{display:block}

/* 品牌 Logo：3D 园区是明亮底，始终用深色版；深色底场景用白色版 */
.hero-brand .brand-dark{display:none}
.preview-split{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.preview-split>div{display:grid;place-items:center;border-radius:12px;padding:16px;border:1px solid var(--p-line,#e3e3e9)}
.preview-split .on-dark{background:#0c0c10;border-color:#0c0c10}
.preview-split img{display:block;height:34px;width:auto;max-width:100%}
.portal-brand-dark{display:none}
html[data-theme="dark"] .portal-brand-light{display:none}
html[data-theme="dark"] .portal-brand-dark{display:block}

/* ======================================================================
   工作台登录页：居中毛玻璃弹窗（背景柔焦），顶部用门户品牌 Logo
   ====================================================================== */
body.login-entry{
  background:
    radial-gradient(900px 520px at 10% 6%,#dbe6ff 0,transparent 62%),
    radial-gradient(820px 520px at 90% 0,#e8dcff 0,transparent 60%),
    radial-gradient(760px 560px at 50% 112%,#d9f3ee 0,transparent 62%),
    #eef2f8;
  background-repeat:no-repeat;background-attachment:fixed;
}
body.login-entry main{
  max-width:none;margin:0;padding:24px;min-height:100vh;
  display:grid;place-items:center;
}
body.login-entry footer{display:none}
body.login-entry .login-card{
  width:min(520px,100%);
  background:rgba(255,255,255,.72);
  border:1px solid rgba(255,255,255,.78);
  border-radius:24px;
  padding:32px 30px 28px;
  box-shadow:0 34px 90px -36px rgba(12,12,24,.55),0 2px 0 rgba(255,255,255,.6) inset;
  backdrop-filter:blur(22px) saturate(1.25);
  -webkit-backdrop-filter:blur(22px) saturate(1.25);
}
body.login-entry .login-logo{display:block;height:70px;width:auto;max-width:100%;margin:0 auto}
body.login-entry .login-wordmark{
  display:flex;align-items:center;justify-content:center;gap:10px;
  font-size:23px;font-weight:700;letter-spacing:1px;color:#0c0c10;
}
body.login-entry .login-wordmark i{
  display:block;width:7px;height:26px;border-radius:3px;flex:none;
  background:linear-gradient(160deg,#6d5cff,#00b3a4);transform:skewX(-14deg);
}
body.login-entry .login-card h1{font-size:22px;justify-content:center;margin:20px 0 4px;color:#0c0c10}
body.login-entry .login-card .muted{text-align:center;margin:6px 0 16px;color:#6a6a75}
body.login-entry .login-card form{margin:0}
body.login-entry .login-card label{color:#3a3a44}
body.login-entry .login-card input{margin-top:6px}
body.login-entry .login-card form button{width:100%;margin-top:18px;border-radius:12px}
@media(max-width:560px){
  body.login-entry .login-card{padding:26px 20px 22px;border-radius:20px}
  body.login-entry .login-logo{height:56px}
}

/* ======================================================================
   整站统一（工作台 / 后台 / 登录页）：与门户一致的黑白灰 + 品牌色点缀
   ====================================================================== */
body:not(.portal){
  --ui-ink:#0c0c10;--ui-line:#e3e3e9;--ui-card:#ffffff;--ui-sub:#6a6a75;--ui-bg:#f3f3f6;
}
body:not(.login-entry){
  background:
    radial-gradient(900px 480px at 12% -8%,color-mix(in srgb,var(--brand) 14%,transparent) 0,transparent 60%),
    radial-gradient(760px 460px at 96% 4%,#e2f6f2 0,transparent 58%),
    #f3f3f6;
  background-repeat:no-repeat;background-attachment:fixed;color:#0c0c10;
}
body:not(.portal) h1,body:not(.portal) h2,body:not(.portal) h3{color:#0c0c10}
body:not(.portal) a{color:var(--brand)}
body:not(.portal) header.page{padding:14px 2px 12px;border-bottom:1px solid #e3e3e9}
body:not(.portal) header.page h1::before{
  content:"";width:7px;height:24px;border-radius:2px;flex:none;
  background:linear-gradient(160deg,var(--brand),#00b3a4);transform:none;
}
body:not(.portal) section,body:not(.portal) article.card,body:not(.portal) details{
  background:#fff;border:1px solid #e3e3e9;border-radius:16px;backdrop-filter:none;
  box-shadow:0 16px 40px -28px rgba(12,12,24,.4);
}
body:not(.portal) details[open]>summary{border-color:#e3e3e9}
body:not(.portal) label{color:#0c0c10}
body:not(.portal) small,body:not(.portal) .muted{color:#6a6a75}
body:not(.portal) button,body:not(.portal) a.btn{
  background:#0c0c10;border:1px solid #0c0c10;color:#fff;border-radius:10px;box-shadow:none;
}
body:not(.portal) button:hover,body:not(.portal) a.btn:hover{
  background:var(--brand);border-color:var(--brand);filter:none;transform:none;
}
body:not(.portal) button.ghost,body:not(.portal) a.btn.ghost{
  background:transparent;color:#0c0c10;border:1px solid #e3e3e9;
}
body:not(.portal) button.ghost:hover,body:not(.portal) a.btn.ghost:hover{
  border-color:var(--brand);color:var(--brand);background:transparent;
}
body:not(.portal) .pill{background:#f5f5f8;border:1px solid #e3e3e9;color:#0c0c10}
body:not(.portal) a.pill:hover{border-color:var(--brand);background:#fafaff}
body:not(.portal) input,body:not(.portal) select,body:not(.portal) textarea{
  background:#fff;border-color:#e3e3e9;color:#0c0c10;
}
body:not(.portal) input:focus,body:not(.portal) select:focus,body:not(.portal) textarea:focus{
  border-color:var(--brand);box-shadow:0 0 0 3px color-mix(in srgb,var(--brand) 18%,transparent);
}
body:not(.portal) code{background:#f1f1f5;color:#0c0c10}
body:not(.portal) footer{border-color:#e3e3e9;color:#6a6a75}
body:not(.portal) .lang-toggle{border-radius:10px}

/* 设备预览（工作台）：手机（安卓/苹果）× 横竖屏、iPad 横竖屏、桌面窗口 */
.dev-chips{display:flex;gap:8px;margin:0 0 10px;flex-wrap:wrap}
.dev-chips button{
  background:#f5f5f8;border:1px solid #e3e3e9;color:#0c0c10;border-radius:999px;
  padding:7px 16px;min-height:0;margin:0;font-weight:600;
}
.dev-chips button.on{background:#0c0c10;border-color:#0c0c10;color:#fff}
.dev-sub{display:flex;gap:6px;align-items:center;margin:0 0 14px;min-height:34px}
.dev-sub[hidden]{display:none}
.dev-sub .dev-sep{width:1px;height:20px;background:#dcdce4;margin:0 4px}
.dev-icon{
  width:34px;height:34px;min-height:0;padding:0;margin:0;border-radius:10px;
  display:inline-flex;align-items:center;justify-content:center;
  background:#fff;border:1px solid #e3e3e9;color:#3a3a46;cursor:pointer;
}
.dev-icon svg{width:18px;height:18px;display:block}
.dev-icon.on{background:#0c0c10;border-color:#0c0c10;color:#fff}
.dev-icon small{display:none}
.dev-label{font-size:12px;color:#6a6a75;margin:0 2px 0 6px}
.dev-sync{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin:0 0 14px;font-size:13px;color:#4a4a55}
.dev-sync span{display:inline-flex;align-items:center;gap:7px;background:#eef2f7;border-radius:999px;padding:5px 12px;font-weight:600}
.dev-sync span::before{content:'';width:7px;height:7px;border-radius:50%;background:#1f9d63}
.dev-sync.busy span::before{background:#e0a300}
.dev-sync button{background:#fff;border:1px solid #d6d6de;border-radius:10px;color:#0c0c10;padding:6px 12px;min-height:0;margin:0;cursor:pointer}
.dev-sync em{font-style:normal;color:#8a8a95}
.dev-stage{display:flex;justify-content:center;overflow:auto;padding:22px;border-radius:16px;background:#ececf1}
.dev-frame{position:relative;transform-origin:top center}
.dev-frame[data-device="phone"] .dev-screen{padding:9px;border-radius:46px;background:#111114;box-shadow:0 30px 70px -34px rgba(12,12,24,.55)}
.dev-frame[data-device="tablet"] .dev-screen{padding:14px;border-radius:30px;background:#111114;box-shadow:0 30px 70px -34px rgba(12,12,24,.55)}
.dev-frame[data-device="desktop"] .dev-screen{padding:0;border-radius:12px;background:#111114;box-shadow:0 30px 70px -34px rgba(12,12,24,.55);overflow:hidden}
.dev-screen{position:relative;display:block}
.dev-screen iframe{display:block;border:0;background:#fff;width:100%;height:100%}
.dev-frame[data-device="phone"] .dev-screen iframe{border-radius:38px}
.dev-frame[data-device="tablet"] .dev-screen iframe{border-radius:18px}
.dev-frame[data-device="desktop"] .dev-screen iframe{border-radius:0}
/* 屏幕尺寸（逻辑分辨率） */
.dev-frame[data-device="phone"][data-os="ios"][data-orient="portrait"] .dev-screen{width:390px;height:844px}
.dev-frame[data-device="phone"][data-os="ios"][data-orient="landscape"] .dev-screen{width:844px;height:390px}
.dev-frame[data-device="phone"][data-os="android"][data-orient="portrait"] .dev-screen{width:360px;height:800px}
.dev-frame[data-device="phone"][data-os="android"][data-orient="landscape"] .dev-screen{width:800px;height:360px}
.dev-frame[data-device="tablet"][data-orient="portrait"] .dev-screen{width:834px;height:1112px}
.dev-frame[data-device="tablet"][data-orient="landscape"] .dev-screen{width:1112px;height:834px}
.dev-frame[data-device="desktop"][data-orient="landscape"] .dev-screen{width:100%;min-width:1040px;height:720px}
.dev-frame[data-device="desktop"][data-orient="portrait"] .dev-screen{width:900px;height:1180px}
/* 机身细节：灵动岛 / 打孔 / home 条 / 窗口标题栏 */
.dev-notch,.dev-hole,.dev-hbar,.dev-winbar{display:none}
.dev-frame[data-device="phone"][data-os="ios"] .dev-notch{display:block;position:absolute;z-index:2;background:#111114;border-radius:999px}
.dev-frame[data-device="phone"][data-os="ios"][data-orient="portrait"] .dev-notch{left:50%;top:18px;width:118px;height:32px;margin-left:-59px}
.dev-frame[data-device="phone"][data-os="ios"][data-orient="landscape"] .dev-notch{left:18px;top:50%;width:32px;height:118px;margin-top:-59px}
.dev-frame[data-device="phone"][data-os="android"] .dev-hole{display:block;position:absolute;z-index:2;width:11px;height:11px;border-radius:50%;background:#111114}
.dev-frame[data-device="phone"][data-os="android"][data-orient="portrait"] .dev-hole{left:50%;top:16px;margin-left:-5px}
.dev-frame[data-device="phone"][data-os="android"][data-orient="landscape"] .dev-hole{left:16px;top:50%;margin-top:-5px}
.dev-frame[data-device="phone"] .dev-hbar,
.dev-frame[data-device="tablet"] .dev-hbar{display:block;position:absolute;z-index:2;background:rgba(0,0,0,.35);border-radius:999px}
.dev-frame[data-device="phone"][data-orient="portrait"] .dev-hbar{left:50%;bottom:14px;width:130px;height:5px;margin-left:-65px}
.dev-frame[data-device="phone"][data-orient="landscape"] .dev-hbar{left:14px;bottom:auto;top:50%;width:5px;height:130px;margin-top:-65px}
.dev-frame[data-device="tablet"] .dev-hbar{left:50%;bottom:18px;width:170px;height:5px;margin-left:-85px}
.dev-frame[data-device="desktop"] .dev-winbar{
  display:flex;align-items:center;gap:6px;height:30px;padding:0 12px;background:#26262e;color:#d6d6de;font-size:11.5px;
}
.dev-frame[data-device="desktop"] .dev-winbar i{width:10px;height:10px;border-radius:50%;background:#5a5a66;display:block}
.dev-frame[data-device="desktop"] .dev-winbar i:nth-child(1){background:#ff5f57}
.dev-frame[data-device="desktop"] .dev-winbar i:nth-child(2){background:#febc2e}
.dev-frame[data-device="desktop"] .dev-winbar i:nth-child(3){background:#28c840}
.dev-frame[data-device="desktop"] .dev-winbar span{margin-left:8px;opacity:.75}
.dev-note{margin:12px 0 0;font-size:12.5px;color:#6a6a75}
"""


def sheet(theme_color):
    """Full stylesheet with the brand colour injected as --brand."""
    return ":root{--brand:%s}\n" % theme_color + SHEET


# --------------------------------------------------------------------------
# 组件
# --------------------------------------------------------------------------
_BRAND = threading.local()


def set_brand(src="", alt=""):
    """设置**本次请求**页面头部的品牌图。

    平台 / 门户 / 素材市场 / 访客 -> 平台总 Logo；企业会员进入自己的后台 -> 企业自己的 Logo。
    每个请求开始前先清空，避免线程被复用后把上一页的品牌带过来。
    """
    _BRAND.src = src or ""
    _BRAND.alt = alt or ""


def brand_image(href=""):
    src = getattr(_BRAND, "src", "")
    if not src:
        return ""
    img = ('<img class="brand-mark" src="' + escape(src) + '" alt="'
           + escape(getattr(_BRAND, "alt", "") or "") + '">')
    if href:
        return (f'<a class="brand-home" href="{escape(href)}" aria-label="返回首页" '
                f'title="返回首页">{img}</a>')
    return img


def page_header(title, actions="", logo=None, brand_href=""):
    """页面标题栏：左侧品牌图（显式传入优先，否则用本次请求的品牌），右侧操作按钮。

    传 ``brand_href`` 时把品牌图包成首页链接（门户栏目内页用它回到首页）。"""
    mark = brand_image(brand_href) if logo is None else logo
    cls = "page has-logo" if mark else "page"
    return f'<header class="{cls}"><h1>{mark}{escape(title)}</h1>{actions}</header>'



def section(title, content, cls=""):
    head = f"<h2>{escape(title)}</h2>" if title else ""
    return f'<section class="{cls}">{head}{content}</section>'


def details(summary, content):
    return f"<details><summary>{escape(summary)}</summary>{content}</details>"


def grid(items, cols=2, cls=""):
    body = items if isinstance(items, str) else "".join(items)
    return f'<div class="grid cols-{cols} {cls}">{body}</div>'


def card(content, cls=""):
    return f'<article class="card {cls}">{content}</article>'


def form(action, fields, button, cls=""):
    return f'<form method="post" action="/{action}" class="{cls}">{fields}<button>{escape(button)}</button></form>'


def input_box(name, label, kind="text", limit=80, required=True):
    mark = " required" if required else ""
    return (f'<label>{escape(label)}<input{mark} name="{name}" type="{kind}" '
            f'maxlength="{limit}"></label>')


def textarea(name, label, rows=4):
    return f'<label>{escape(label)}<textarea name="{name}" rows="{rows}"></textarea></label>'


def select(name, label, options_html, required=True):
    mark = " required" if required else ""
    return f'<label>{escape(label)}<select name="{name}"{mark}>{options_html}</select></label>'


def options(rows):
    return "".join(f'<option value="{r["id"]}">{escape(r["name"])}</option>' for r in rows)


def checkbox(name, label):
    return f'<label class="check"><input type="checkbox" name="{name}" value="1"> {escape(label)}</label>'


def fieldset(legend, content):
    return f"<fieldset><legend>{escape(legend)}</legend>{content}</fieldset>"


def pill(text):
    return f'<span class="pill">{escape(text)}</span>'


def pills(pairs):
    """概览用的关键指标胶囊：[(标签, 值), ...]"""
    return '<p class="pills">' + "".join(
        f'<span class="pill"><b>{escape(label)}</b> {escape(value)}</span>' for label, value in pairs) + "</p>"


def btn(label, href, ghost=False):
    return f'<a class="btn{" ghost" if ghost else ""}" href="{escape(href)}">{escape(label)}</a>'


def actions(*items):
    body = "".join(item for item in items if item)
    return f'<p class="actions">{body}</p>' if body else ""


def advanced(title, blocks, hint=""):
    """把复杂或低频的功能收进一个抽屉，日常使用不必展开。"""
    body = "".join(blocks)
    note = f'<p class="muted">{escape(hint)}</p>' if hint else ""
    return f'<details class="advanced"><summary>{escape(title)}</summary>{note}{body}</details>'


def hint(text):
    return f'<p class="muted">{escape(text)}</p>'


# --------------------------------------------------------------------------
# 文档
# --------------------------------------------------------------------------
def document(body, *, title="", theme_color="#6d5cff", product_name="企业展厅", footer="",
             scripts=("/app.js", "/lang.js"), body_class="", description="", canonical="", jsonld=(),
             robots="", image="", head_extra="", color_scheme="light", html_lang="zh-CN"):
    """Full HTML document. SEO fields are optional; every page gets Open Graph defaults."""
    title = title or product_name
    meta = [f"<title>{escape(title)}</title>"]
    if robots:
        meta.append(f'<meta name="robots" content="{escape(robots)}">')
    if description:
        meta.append(f'<meta name="description" content="{escape(description)}">')
    if canonical:
        meta.append(f'<link rel="canonical" href="{escape(canonical)}">')
    meta.append(f'<meta property="og:title" content="{escape(title)}">')
    meta.append('<meta property="og:type" content="website">')
    meta.append(f'<meta property="og:site_name" content="{escape(product_name)}">')
    if description:
        meta.append(f'<meta property="og:description" content="{escape(description)}">')
    if canonical:
        meta.append(f'<meta property="og:url" content="{escape(canonical)}">')
    if image:
        meta.append(f'<meta property="og:image" content="{escape(image)}">')
        meta.append('<meta property="og:image:width" content="1200">')
        meta.append('<meta property="og:image:height" content="630">')
    meta.append(f'<meta name="twitter:card" content="{"summary_large_image" if image else "summary"}">')
    meta.append(f'<meta name="twitter:title" content="{escape(title)}">')
    if description:
        meta.append(f'<meta name="twitter:description" content="{escape(description)}">')
    if image:
        meta.append(f'<meta name="twitter:image" content="{escape(image)}">')
    for block in jsonld:
        payload = json.dumps(block, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        meta.append('<script type="application/ld+json">' + payload + "</script>")
    head = (
        '<!doctype html><html lang="' + escape(html_lang) + '">'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="color-scheme" content="' + escape(color_scheme) + '">'
        f'<meta name="theme-color" content="{escape(theme_color)}">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        f'<meta name="apple-mobile-web-app-title" content="{escape(product_name)}">'
        + "".join(meta)
        + head_extra
        + '<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/icon-192.png">'
        '<link rel="stylesheet" href="/app.css">'
    )
    tags = "".join(f'<script src="{escape(src)}" defer></script>' for src in scripts)
    body_tag = f'<body class="{escape(body_class)}">' if body_class else "<body>"
    return f"{head}{body_tag}<main>{body}{footer}</main>{tags}</body></html>"
