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


def escape(value):
    return html.escape(str(value), quote=True)


# --------------------------------------------------------------------------
# 样式表（移动优先；断点 560 / 700 / 820 / 1000）
# --brand 由 sheet() 注入，其余为固定设计令牌。
# --------------------------------------------------------------------------
SHEET = """
:root{
  --brand-ink:#fff;--bg:#f4f7f9;--ink:#162c3c;--line:#dfe6eb;--muted:#526570;
  --radius:12px;--shadow:0 1px 2px #10203012;
}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{
  margin:0;background:var(--bg);color:var(--ink);
  font:16px/1.6 system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,"Noto Sans SC",sans-serif;
}
main{
  max-width:1100px;margin:0 auto;padding:20px max(16px,env(safe-area-inset-right)) 48px max(16px,env(safe-area-inset-left));
}
a{color:var(--brand)}
h1,h2,h3{line-height:1.25}
h1{font-size:clamp(20px,4vw,26px);margin:0;display:flex;align-items:center;gap:10px}
h2{font-size:clamp(17px,3vw,20px);margin:0 0 6px}
h1 img{border-radius:8px}

/* 顶部栏 */
header.page{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:6px 0}
header.page form{margin:0}
header.page button{margin-top:0}

/* 区块与折叠面板 */
section,article.card,details{background:#fff;border:1px solid var(--line);border-radius:var(--radius)}
section{padding:16px;margin:14px 0;box-shadow:var(--shadow)}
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

/* 表单：控件高度不小于 44px，便于触控 */
label{display:block;margin:10px 0;font-weight:600}
label.check{display:flex;align-items:center;gap:8px;font-weight:600}
label.check input{width:auto;min-height:0;margin:0}
input,select,textarea,button{font:inherit;color:inherit}
input,select,textarea{
  display:block;width:100%;padding:11px;background:#fff;
  border:1px solid #aebcc6;border-radius:8px;min-height:44px;
}
textarea{min-height:88px}
fieldset{border:1px solid var(--line);border-radius:8px;margin:10px 0;padding:10px 12px}
legend{font-weight:700;padding:0 6px}
button{
  display:inline-flex;align-items:center;justify-content:center;
  min-height:44px;padding:11px 18px;margin-top:8px;cursor:pointer;font-weight:600;
  border:1px solid var(--brand);border-radius:8px;background:var(--brand);color:var(--brand-ink);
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
.pill{display:inline-block;padding:2px 10px;border-radius:999px;background:#eaf1f6;color:var(--brand);font-size:13px;font-weight:600}
.pill b{font-weight:700}
a.pill{text-decoration:none;border:1px solid #cfe0ec}
a.pill:hover{border-color:var(--brand)}

/* 概览：优先展示重要信息与主要动作 */
section.lead{border-color:#c9dbe8;box-shadow:0 2px 10px #1020301a}
.pills{display:flex;flex-wrap:wrap;gap:8px;margin:8px 0 0}
.actions{display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin:12px 0 0}
a.btn{
  display:inline-flex;align-items:center;justify-content:center;min-height:44px;padding:11px 18px;
  border-radius:8px;background:var(--brand);color:var(--brand-ink);text-decoration:none;font-weight:600;
}
a.btn.ghost{background:#fff;color:var(--brand);border:1px solid var(--brand)}

/* 「更多」抽屉：区分于普通折叠面板 */
details.advanced{margin:22px 0 0;border-style:dashed}
details.advanced>summary{color:var(--muted)}

/* 页脚 */
footer{
  margin:26px 0 0;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);
  font-size:14px;display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between;
}
small,.muted{color:var(--muted)}
code{font:13px/1.4 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:#eef3f7;
  padding:2px 6px;border-radius:6px;word-break:break-all}

@media(max-width:560px){
  main{padding-top:14px;padding-bottom:40px}
  section{padding:14px}
  h1{gap:8px}
}
@media print{footer{display:none}details{break-inside:avoid}}

/* Logo 墙：一屏看完一批企业 */
.wall{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(150px,1fr))}
.wall-item{display:flex;flex-direction:column;align-items:center;gap:8px;padding:14px;
  background:#fff;border:1px solid var(--line);border-radius:var(--radius);
  text-decoration:none;color:inherit;text-align:center;transition:transform .12s ease}
.wall-item:hover{border-color:var(--brand);box-shadow:0 2px 12px #1020301f;transform:translateY(-2px)}
.wall-item img{width:100%;height:auto;aspect-ratio:1/1;object-fit:contain;border-radius:10px;
  background:#f7fafc;border:1px solid var(--line)}
.wall-item b{font-size:15px;line-height:1.3}
.wall-item small{color:var(--muted);font-size:12px;line-height:1.35}
@media(max-width:560px){
  .wall{grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:10px}
  .wall-item{padding:10px;gap:6px}
  .wall-item b{font-size:14px}
  .wall-item small{font-size:11px}
}

/* 行业门户：3D 门厅、企业卡片与只读展厅 */
.hero{position:relative;height:min(62vh,560px);min-height:320px;overflow:hidden;
  border-radius:var(--radius);border:1px solid #d5e2ec;margin:14px 0;
  background:linear-gradient(#eef4f9,#d9e6f1)}
.hero canvas{display:block;width:100%;height:100%}
#portal3d{position:absolute;inset:0}
.hero-hint{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);margin:0;
  padding:6px 12px;border-radius:999px;background:#ffffffd9;color:#1d3b57;font-size:13px;
  border:1px solid #cfe0ec;max-width:92%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.hero-note{position:absolute;left:0;right:0;top:50%;transform:translateY(-50%);margin:0;
  padding:0 20px;text-align:center;color:#1d3b57}
body.portal main{max-width:1180px}

/* 分类 3D 展馆漫游：等距门厅同款的浅色白天博览会方向 */
.tour-stage{position:relative;height:min(72vh,640px);min-height:380px;overflow:hidden;
  border-radius:var(--radius);border:1px solid #d5e2ec;margin:14px 0;
  background:linear-gradient(#eef4f9,#d9e6f1);touch-action:none;user-select:none;-webkit-user-select:none}
.tour-canvas{position:absolute;inset:0}
.tour-canvas canvas{display:block;width:100%;height:100%}
.tour-badge{position:absolute;left:12px;top:12px;margin:0;padding:6px 12px;border-radius:999px;
  background:#ffffffd9;color:#1d3b57;font-size:13px;font-weight:600;border:1px solid #cfe0ec;
  pointer-events:none;z-index:2}
.tour-menu{position:absolute;right:12px;top:12px;display:flex;gap:8px;flex-wrap:wrap;
  justify-content:flex-end;z-index:2}
.tour-controls{position:absolute;left:12px;right:12px;bottom:52px;display:flex;gap:10px;
  flex-wrap:wrap;justify-content:space-between;pointer-events:none;z-index:2}
.tour-pad{display:flex;gap:8px;flex-wrap:wrap;pointer-events:auto}
.tour-btn{display:inline-flex;align-items:center;justify-content:center;min-height:44px;margin:0;
  padding:0 14px;border-radius:12px;border:1px solid #cfe0ec;background:#ffffffe6;color:#1d3b57;
  font:inherit;font-size:14px;font-weight:600;cursor:pointer;touch-action:none;user-select:none;
  -webkit-user-select:none;box-shadow:0 1px 4px #10203014}
.tour-btn:hover{filter:none;border-color:var(--brand)}
.tour-btn:active,.tour-btn.on{background:var(--brand);border-color:var(--brand);color:var(--brand-ink)}
.tour-hint{position:absolute;left:50%;bottom:12px;transform:translateX(-50%);margin:0;padding:5px 12px;
  border-radius:999px;background:#ffffffd9;color:#1d3b57;font-size:13px;border:1px solid #cfe0ec;
  max-width:92%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;pointer-events:none}
@media(max-width:640px){
  .tour-stage{height:68vh;min-height:360px}
  .tour-hint{display:none}
  .tour-controls{bottom:10px;gap:6px}
  .tour-pad{gap:6px}
  .tour-btn{padding:0 11px;font-size:13px}
  .tour-badge{font-size:12px;max-width:calc(100% - 196px);white-space:nowrap;overflow:hidden;
    text-overflow:ellipsis}
  .tour-menu{gap:6px}
}
body.portal header.page a{min-height:44px;display:inline-flex;align-items:center}
"""


def sheet(theme_color):
    """Full stylesheet with the brand colour injected as --brand."""
    return ":root{--brand:%s}\n" % theme_color + SHEET


# --------------------------------------------------------------------------
# 组件
# --------------------------------------------------------------------------
def page_header(title, actions="", logo=""):
    return f'<header class="page"><h1>{logo}{escape(title)}</h1>{actions}</header>'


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


def input_box(name, label, kind="text", limit=80):
    return f'<label>{escape(label)}<input required name="{name}" type="{kind}" maxlength="{limit}"></label>'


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
def document(body, *, title="", theme_color="#155679", product_name="企业展厅", footer="",
             scripts=("/app.js",), body_class="", description="", canonical="", jsonld=(),
             robots="", image=""):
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
        '<!doctype html><html lang="zh-CN">'
        '<meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
        '<meta name="color-scheme" content="light">'
        f'<meta name="theme-color" content="{escape(theme_color)}">'
        '<meta name="apple-mobile-web-app-capable" content="yes">'
        f'<meta name="apple-mobile-web-app-title" content="{escape(product_name)}">'
        + "".join(meta)
        + '<link rel="manifest" href="/manifest.webmanifest">'
        '<link rel="apple-touch-icon" href="/icon-192.png">'
        '<link rel="stylesheet" href="/app.css">'
    )
    tags = "".join(f'<script src="{escape(src)}" defer></script>' for src in scripts)
    body_tag = f'<body class="{escape(body_class)}">' if body_class else "<body>"
    return f"{head}{body_tag}<main>{body}{footer}</main>{tags}</body></html>"
