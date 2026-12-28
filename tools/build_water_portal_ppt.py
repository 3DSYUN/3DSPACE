"""生成《节水产业门户 · 营销推广方案与宣传片脚本》PPT。

用法：
    python tools/build_water_portal_ppt.py
输出：
    docs/节水产业门户-营销推广与宣传片脚本.pptx
"""
from pathlib import Path

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "docs" / "节水产业门户-营销推广与宣传片脚本.pptx"

FONT = "Microsoft YaHei"
NAVY = "0A1F2F"
DARK2 = "0F2A3C"
INK = "12293A"
GRAY = "5D7182"
SUBTLE = "8CA0AF"
BG = "F5F9FB"
WHITE = "FFFFFF"
LINE = "DDE8EF"
TEAL = "00A5B5"
BLUE = "2B7FB8"
GREEN = "0F8F6F"
INDIGO = "4D7DFF"
PURPLE = "6D5CFF"
GRAYBLUE = "6A6A75"
PALE_TEAL = "E3F5F7"
PALE_BLUE = "E8F1F9"
W = 13.333
H = 7.5


def rgb(h):
    return RGBColor.from_string(h)


def set_run_font(run, size=16, bold=False, color=INK, font=FONT, italic=False):
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.name = font
    run.font.color.rgb = rgb(color)
    rpr = run._r.get_or_add_rPr()
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = rpr.makeelement(qn("a:ea"), {"typeface": font})
        latin = rpr.find(qn("a:latin"))
        if latin is not None:
            latin.addnext(ea)
        else:
            rpr.append(ea)


def bg(slide, color):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = rgb(color)


def add_text(slide, x, y, w, h, paras, size=16, color=INK, bold=False,
             align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, line_spacing=1.15,
             space_after=0, margins=(0, 0, 0, 0)):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left, tf.margin_right, tf.margin_top, tf.margin_bottom = [Inches(m) for m in margins]
    tf.vertical_anchor = anchor
    if isinstance(paras, str):
        paras = [{"text": paras}]
    for i, p in enumerate(paras):
        para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        para.alignment = p.get("align", align)
        para.line_spacing = p.get("line_spacing", line_spacing)
        para.space_after = Pt(p.get("space_after", space_after))
        if "runs" in p:
            for text, opts in p["runs"]:
                r = para.add_run()
                r.text = text
                set_run_font(r, opts.get("size", size), opts.get("bold", bold),
                             opts.get("color", color), opts.get("font", FONT))
        else:
            r = para.add_run()
            r.text = p["text"]
            set_run_font(r, p.get("size", size), p.get("bold", bold),
                         p.get("color", color), p.get("font", FONT))
    return box


def rect(slide, x, y, w, h, fill=WHITE, line=None, radius=0.08,
         shape=MSO_SHAPE.ROUNDED_RECTANGLE, line_width=1.0):
    sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sp.fill.background()
    else:
        sp.fill.solid()
        sp.fill.fore_color.rgb = rgb(fill)
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = rgb(line)
        sp.line.width = Pt(line_width)
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE and radius is not None:
        try:
            sp.adjustments[0] = radius
        except Exception:
            pass
    sp.shadow.inherit = False
    tf = sp.text_frame
    tf.text = ""
    return sp


def circle(slide, x, y, d, fill, line=None, line_width=1.5):
    return rect(slide, x, y, d, d, fill=fill, line=line, shape=MSO_SHAPE.OVAL, line_width=line_width)


def pill(slide, x, y, w, h, text, fill=PALE_TEAL, color=TEAL, size=10.5, bold=True):
    rect(slide, x, y, w, h, fill=fill, radius=0.5)
    add_text(slide, x, y, w, h, [{"text": text, "align": PP_ALIGN.CENTER}],
             size=size, color=color, bold=bold, anchor=MSO_ANCHOR.MIDDLE)


def footer(slide, num, dark=False):
    c = "5A7385" if not dark else "5F7C90"
    add_text(slide, 0.7, 7.1, 6.0, 0.24, "3DSPACE · 节水产业门户营销推广方案",
             size=8.5, color=c)
    add_text(slide, 11.6, 7.1, 1.03, 0.24, f"{num:02d}", size=9, color=c,
             align=PP_ALIGN.RIGHT)


def content_slide(prs, kicker, title, num, title_size=26):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    bg(slide, BG)
    rect(slide, 0.7, 0.48, 0.055, 0.23, fill=TEAL, shape=MSO_SHAPE.RECTANGLE)
    add_text(slide, 0.86, 0.43, 10.5, 0.3, kicker, size=11, color=TEAL, bold=True)
    add_text(slide, 0.7, 0.76, 12.0, 0.62, title, size=title_size, color=INK, bold=True)
    # decorative corner
    circle(slide, 12.25, -0.55, 1.5, "E9F3F6")
    footer(slide, num)
    return slide


def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text


def fit_picture(slide, path, x, y, w, h, border=True):
    if border:
        rect(slide, x, y, w, h, fill=WHITE, line=LINE, radius=0.045, line_width=0.75)
    pad = 0.06
    bx, by, bw, bh = x + pad, y + pad, w - 2 * pad, h - 2 * pad
    iw, ih = Image.open(path).size
    scale = min(bw / iw, bh / ih)
    nw, nh = iw * scale, ih * scale
    left = bx + (bw - nw) / 2
    top = by + (bh - nh) / 2
    slide.shapes.add_picture(str(path), Inches(left), Inches(top), Inches(nw), Inches(nh))


def draw_table(slide, x, y, widths, rows, row_heights, header_h=0.46,
               header_fill=NAVY, header_color=WHITE, body_size=10.5,
               header_size=11, aligns=None, bolds=None, colors=None):
    """rows[0] 为表头。单元格可为 str 或多段（\\n 换行）。"""
    aligns = aligns or [PP_ALIGN.LEFT] * len(widths)
    total_w = sum(widths)
    # header
    cx = x
    for j, w in enumerate(widths):
        rect(slide, cx, y, w, header_h, fill=header_fill, shape=MSO_SHAPE.RECTANGLE)
        add_text(slide, cx + 0.1, y, w - 0.2, header_h, [{"text": rows[0][j], "align": aligns[j]}],
                 size=header_size, color=header_color, bold=True,
                 anchor=MSO_ANCHOR.MIDDLE, margins=(0.04, 0.04, 0, 0))
        cx += w
    cy = y + header_h
    for i, row in enumerate(rows[1:]):
        rh = row_heights[i]
        cx = x
        fill = WHITE if i % 2 == 0 else "EEF5F9"
        for j, w in enumerate(widths):
            rect(slide, cx, cy, w, rh, fill=fill, shape=MSO_SHAPE.RECTANGLE)
            # separator
            rect(slide, cx, cy + rh - 0.012, w, 0.012, fill=LINE, shape=MSO_SHAPE.RECTANGLE)
            txt = row[j]
            col = INK
            if colors and colors.get((i + 1, j)):
                col = colors[(i + 1, j)]
            if colors and colors.get((i, j)) and j == 0:
                col = colors[(i, j)]
            bold = bool(bolds and (j in bolds or (i, j) in bolds))
            if j == 0:
                col = TEAL if j not in (colors or {}) else col
                bold = True
            parts = txt.split("\n") if isinstance(txt, str) else [txt]
            paras = [{"text": p, "size": body_size, "color": col, "bold": bold,
                      "align": aligns[j], "space_after": 3} for p in parts]
            add_text(slide, cx + 0.1, cy + 0.03, w - 0.2, rh - 0.06, paras,
                     anchor=MSO_ANCHOR.MIDDLE, line_spacing=1.12)
            cx += w
        cy += rh


# ----------------------------------------------------------------------
prs = Presentation()
prs.slide_width = Inches(W)
prs.slide_height = Inches(H)

# 01 封面 ---------------------------------------------------------------
s = prs.slides.add_slide(prs.slide_layouts[6])
bg(s, NAVY)
# 装饰：水波 / 展馆意象
circle(s, 9.9, 1.0, 3.6, "0E3144")
circle(s, 10.7, 1.8, 2.0, "124458")
circle(s, 11.7, -0.9, 2.8, "103A4D")
circle(s, 9.6, 4.7, 1.15, "0D3E50")
circle(s, 12.2, 5.1, 0.55, TEAL)
for k in range(5):
    rect(s, 10.05 + k * 0.54, 3.0 + (abs(2 - k) * 0.12), 0.36, 0.9 + (2 - abs(2 - k)) * 0.18,
         fill=["2B7FB8", "0F8F6F", "4D7DFF", "6D5CFF", "00A5B5"][k], radius=0.18)
rect(s, 0.9, 0.75, 2.55, 0.38, fill="113D4E", radius=0.5)
add_text(s, 0.9, 0.75, 2.55, 0.38, "3DSPACE · 行业门户案例", size=10.5, color="7FE0E8",
         bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
add_text(s, 0.9, 1.85, 8.8, 0.9, "节水产业门户", size=56, color=WHITE, bold=True)
add_text(s, 0.92, 2.85, 8.8, 0.55, "一座永不闭馆的节水博览会", size=25, color="7FE0E8", bold=True)
rect(s, 0.95, 3.62, 1.25, 0.045, fill=TEAL, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 0.92, 3.86, 8.6, 0.4, "营销推广方案 · 60 秒宣传片脚本", size=17, color="C9DAE5")
add_text(s, 0.92, 4.42, 8.8, 0.35,
         "1 个门户入口  ·  5 座主题展馆  ·  N 家企业 3D 展厅", size=12.5, color="8FA9BB")
add_text(s, 0.92, 6.55, 8.0, 0.35, "3DSPACE 企业数字展厅平台", size=11.5, color="8FA9BB")
add_text(s, 9.6, 6.55, 2.85, 0.35, "www.3ds.yun", size=12.5, color="7FE0E8", bold=True,
         align=PP_ALIGN.RIGHT)
notes(s, "开场：本方案以「节水产业门户」为案例，先讲清楚门户是什么、解决什么问题，再给出可直接开拍的 60 秒宣传片脚本与 30 秒竖屏版本。")

# 02 目录 ---------------------------------------------------------------
s = content_slide(prs, "CONTENTS", "目录", 2)
items = [
    ("01", "项目定位与机会", "一句话定位、三层价值链"),
    ("02", "解决方案架构", "1 + 5 + N 门户体系"),
    ("03", "核心体验与卖点", "8 项平台能力"),
    ("04", "受众与核心信息", "三类人群、三句主张"),
    ("05", "宣传片总体策略", "60 秒结构时间轴"),
    ("06", "60 秒主片分镜", "10 个镜头 · 画面与旁白"),
    ("07", "30 秒竖屏版", "短视频脚本 + 配音稿"),
    ("08", "制作与落地清单", "录屏素材、规范与节奏"),
]
for i, (no, t, d) in enumerate(items):
    col = i % 2
    row = i // 2
    x = 0.7 + col * 6.15
    y = 1.72 + row * 1.27
    rect(s, x, y, 5.8, 1.02, fill=WHITE, line=LINE, radius=0.1)
    rect(s, x + 0.24, y + 0.2, 0.62, 0.62, fill=PALE_TEAL if col == 0 else PALE_BLUE, radius=0.2)
    add_text(s, x + 0.24, y + 0.2, 0.62, 0.62, no, size=15, color=TEAL if col == 0 else BLUE,
             bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, x + 1.08, y + 0.17, 4.4, 0.4, t, size=16.5, color=INK, bold=True)
    add_text(s, x + 1.08, y + 0.57, 4.4, 0.3, d, size=10.5, color=GRAY)
notes(s, "全片分为两大块：第 1–4 部分讲清案例价值与传播对象，第 5–8 部分给出宣传片策略、分镜脚本、竖屏版与执行清单。")

# 03 定位 ---------------------------------------------------------------
s = content_slide(prs, "01 · 项目定位", "按展馆分区，找技术、找设备、找案例、找企业", 3)
rect(s, 0.7, 1.62, 11.93, 1.42, fill=NAVY, radius=0.1)
add_text(s, 1.05, 1.8, 11.3, 0.55, "「不是企业黄页，而是按节水场景编排的云上博览会。」",
         size=24, color=WHITE, bold=True)
add_text(s, 1.05, 2.45, 11.3, 0.35,
         "单行业模式：界面只保留「展馆」维度，5 个分类即 5 座展馆；后台新增分类自动挂到门户主行业。",
         size=12, color="9DBBCE")
cards = [
    ("门户", "聚合", "聚合企业与方案，匿名可逛可搜；按展馆、地区、场景、方案筛选。", TEAL, PALE_TEAL),
    ("展馆", "编排", "首页 3D 园区：中央大厅 + 5 座主题展馆；效果图一致的总览，拖动即进入漫游。", BLUE, PALE_BLUE),
    ("展厅", "落地", "每家企业自己的 3D 展厅：片头、漫游、数字人导购、独立域名、离线打包。", GREEN, "E5F4EF"),
]
for i, (t, sub, d, c, pale) in enumerate(cards):
    x = 0.7 + i * 4.05
    rect(s, x, 3.3, 3.78, 2.25, fill=WHITE, line=LINE, radius=0.08)
    rect(s, x, 3.3, 0.07, 2.25, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, x + 0.32, 3.5, 3.2, 0.45, [
        {"runs": [(t, {"size": 21, "bold": True, "color": INK}),
                  ("  ·  " + sub, {"size": 12, "bold": True, "color": c})]}
    ])
    add_text(s, x + 0.32, 4.05, 3.2, 1.2, d, size=12, color=GRAY, line_spacing=1.35)
rect(s, 0.7, 5.75, 0.05, 0.95, fill=TEAL, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 0.95, 5.78, 11.6, 0.9, [
    {"runs": [("三层价值链   ", {"size": 12, "bold": True, "color": TEAL}),
              ("门户（找得到） → 展馆（逛得进） → 企业展厅（看得清、留得下）", {"size": 12.5, "bold": True, "color": INK})]},
    {"runs": [("定位关键词   ", {"size": 11.5, "bold": True, "color": TEAL}),
              ("行业入口 · 场景编排 · 3D 体验 · 可自部署 · 可离线交付", {"size": 11.5, "color": GRAY})]},
], line_spacing=1.5)
notes(s, "强调差异化：我们不卖一个黄页目录，而是把产业按「展馆」重新编排成一场云上博览会。门户、展馆、企业展厅构成完整的三层价值链。")

# 04 痛点 ---------------------------------------------------------------
s = content_slide(prs, "01 · 痛点与机会", "行业信息散落，线下展会只有三天", 4)
pains = [
    ("01", "找不着", "技术、设备、案例散落在各处，采购只能靠熟人介绍和搜索引擎碰运气。",
     "门户按 5 座展馆 + 场景 + 解决方案聚合，选择即筛选。"),
    ("02", "只有三天", "展会一结束，展台拆除、宣传册进抽屉，投入巨大却只热闹三天。",
     "企业 3D 展厅 7×24 在线，链接可发客户、上官网、进门户。"),
    ("03", "缺门面", "中小企业做不起 3D 内容，也没有专职讲解员，产品说不清。",
     "浏览器里拖拽编辑一键发布 + 数字人导购带路讲解。"),
    ("04", "没抓手", "园区说不清本地企业分布，也看不到门户流量与转化效果。",
     "申请审核、企业归类、套餐积分、访问统计与 SEO 一套后台。"),
]
for i, (no, t, d, fix) in enumerate(pains):
    col, row = i % 2, i // 2
    x = 0.7 + col * 6.15
    y = 1.68 + row * 2.55
    rect(s, x, y, 5.78, 2.28, fill=WHITE, line=LINE, radius=0.08)
    rect(s, x + 0.3, y + 0.27, 0.52, 0.52, fill="FDECEC", radius=0.2)
    add_text(s, x + 0.3, y + 0.27, 0.52, 0.52, no, size=13, color="D9534F", bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, x + 1.0, y + 0.25, 4.5, 0.45, t, size=19, color=INK, bold=True)
    add_text(s, x + 0.32, y + 0.9, 5.15, 0.62, d, size=11.5, color=GRAY, line_spacing=1.3)
    rect(s, x + 0.32, y + 1.62, 5.14, 0.46, fill=PALE_TEAL, radius=0.28)
    add_text(s, x + 0.48, y + 1.62, 4.85, 0.46, [
        {"runs": [("门户解法  ", {"size": 10.5, "bold": True, "color": TEAL}),
                  (fix, {"size": 10.5, "color": INK})]}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "四个痛点对应四类能力，也是宣传片前 10 秒的素材来源：信息散落、展会时效、企业门面、运营数据。")

# 05 架构 1+5+N ---------------------------------------------------------
s = content_slide(prs, "02 · 解决方案架构", "一套门户体系：1 个入口 + 5 座展馆 + N 家企业展厅", 5, title_size=25)
# 1 入口
rect(s, 0.7, 1.58, 11.93, 0.72, fill=NAVY, radius=0.1)
add_text(s, 0.98, 1.58, 3.9, 0.72, "节水产业门户  ·  首页 3D 园区入口", size=15, color=WHITE,
         bold=True, anchor=MSO_ANCHOR.MIDDLE)
chips = ["中央大厅", "分类展馆", "解决方案", "Logo 墙", "中 / EN"]
cx = 4.9
for c in chips:
    cw = 0.62 + len(c) * 0.11
    rect(s, cx, 1.76, cw, 0.36, fill="163B4E", radius=0.5)
    add_text(s, cx, 1.76, cw, 0.36, c, size=9.5, color="A9DCE4", bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    cx += cw + 0.11
# 5 展馆 + 其他
pavilions = [
    ("工业节水", "industrial", BLUE, "E8F1F9"),
    ("农业节水", "agriculture", GREEN, "E5F4EF"),
    ("生活节水", "domestic", INDIGO, "ECF0FF"),
    ("非常规水利用", "unconventional", PURPLE, "EFEDFF"),
    ("用水计量与监控", "metering", TEAL, "E3F5F7"),
]
for i, (name, slug, c, pale) in enumerate(pavilions):
    x = 0.7 + i * 2.03
    rect(s, x, 2.68, 1.86, 1.55, fill=pale, line=None, radius=0.1)
    rect(s, x, 2.68, 1.86, 0.09, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, x + 0.12, 2.92, 1.62, 0.65, name, size=13.5, color=INK, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, x + 0.12, 3.6, 1.62, 0.32, "/portal/c/" + slug, size=8.5, color=GRAY,
             align=PP_ALIGN.CENTER)
x = 0.7 + 5 * 2.03
rect(s, x, 2.68, 1.66, 1.55, fill="EEF2F5", radius=0.1)
rect(s, x, 2.68, 1.66, 0.09, fill=GRAYBLUE, shape=MSO_SHAPE.RECTANGLE)
add_text(s, x + 0.1, 2.92, 1.46, 0.65, "其他", size=13.5, color=INK, bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
add_text(s, x + 0.1, 3.6, 1.46, 0.32, "站内页 · service", size=8.5, color=GRAY,
         align=PP_ALIGN.CENTER)
add_text(s, 0.7, 4.34, 11.93, 0.3,
         "中央大厅：主会场（展区总览 / 开幕式 / 发布活动），不占分类；分类页支持 3D 展馆漫游（按套餐 tour 开放）。",
         size=10.5, color=GRAY)
# N 企业
rect(s, 0.7, 4.86, 11.93, 1.82, fill=WHITE, line=LINE, radius=0.08)
add_text(s, 0.98, 5.02, 3.0, 0.35, "N 家企业展厅", size=15, color=INK, bold=True)
ent = [
    ("企业独立站", "<企业简称>.根域 或 自有域名（DNS 令牌验证）"),
    ("3D 展厅 + 数字人", "编辑/发布会话、数字人导购、导览路线"),
    ("离线包 + 素材市场", "断网双击运行；模型按授权下载复用"),
]
for i, (t, d) in enumerate(ent):
    x = 0.98 + i * 3.85
    rect(s, x, 5.5, 3.62, 0.95, fill="F2F8FA", radius=0.08)
    add_text(s, x + 0.18, 5.6, 3.3, 0.3, t, size=12, color=TEAL if i == 0 else INK, bold=True)
    add_text(s, x + 0.18, 5.93, 3.3, 0.45, d, size=9.5, color=GRAY)
notes(s, "架构一句话：一个门户首页加五座展馆，承接 N 家企业展厅。企业只需在后台归类到展馆并勾选「发布到门户」，就能进入目录；需要独立品牌的企业还可以获得独立域名。")

# 06 用户路径 -----------------------------------------------------------
s = content_slide(prs, "02 · 体验链路", "从进入门户，到走进企业展厅：6 步转化路径", 6)
steps = [
    ("01", "逛 3D 园区", "首页总览与效果图一致；拖动/缩放后平滑切入可漫游 3D 园区，写实贴图。", TEAL),
    ("02", "选展馆", "工业 / 农业 / 生活 / 非常规水 / 计量监控 5 大分类，点招牌即进。", BLUE),
    ("03", "按需筛选", "地区（宜兴置顶）、场景、解决方案；选择即筛，输入停顿 400ms 自动提交。", GREEN),
    ("04", "企业片头", "节水主色 + 企业 Logo + 口号，进入企业主页与专属 3D 展厅。", INDIGO),
    ("05", "逛 3D 展厅", "漫游展台、旋转展品、电视多频道；数字人导购带路讲解，手机也能逛。", PURPLE),
    ("06", "转化承接", "电话 / 网址、独立域名、离线包；后台归入展馆、发布到门户。", TEAL),
]
for i, (no, t, d, c) in enumerate(steps):
    x = 0.7 + i * 2.0
    rect(s, x, 1.72, 1.86, 3.3, fill=WHITE, line=LINE, radius=0.08)
    rect(s, x + 0.2, 1.92, 0.46, 0.46, fill=c, radius=0.5)
    add_text(s, x + 0.2, 1.92, 0.46, 0.46, no, size=11.5, color=WHITE, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    if i < 5:
        add_text(s, x + 1.86, 2.9, 0.14, 0.3, "›", size=19, color=SUBTLE, bold=True,
                 align=PP_ALIGN.CENTER)
    add_text(s, x + 0.2, 2.55, 1.5, 0.35, t, size=14, color=INK, bold=True)
    add_text(s, x + 0.2, 3.02, 1.52, 1.85, d, size=10, color=GRAY, line_spacing=1.32)
add_text(s, 0.7, 5.3, 11.93, 0.4, "关键转化节点", size=12.5, color=TEAL, bold=True)
flow = ["门户曝光（看板统计）", "分类页 / 3D 漫游", "企业主页", "进入 3D 展厅", "电话 / 网址 / 离线包"]
fx = 0.7
for i, f in enumerate(flow):
    w = 2.35 if i != 4 else 2.45
    rect(s, fx, 5.78, w, 0.62, fill=NAVY if i == 0 else "E8F2F6", radius=0.3)
    add_text(s, fx, 5.78, w, 0.62, f, size=10.5, color=WHITE if i == 0 else INK, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    if i < 4:
        add_text(s, fx + w, 5.92, 0.22, 0.32, "→", size=14, color=TEAL, bold=True,
                 align=PP_ALIGN.CENTER)
    fx += w + 0.22
notes(s, "这条路径既是观众体验路径，也是后台访问统计里的漏斗来源：门户、分类、3D 漫游、解决方案、企业主页、展厅各有浏览数据。")

# 07 核心卖点 8 卡片 -----------------------------------------------------
s = content_slide(prs, "03 · 核心体验与卖点", "八项平台能力，撑起一个可持续运营的产业门户", 7)
feats = [
    ("3D 门户园区", "中央大厅 + 5 座展馆，效果图切入可自由漫游，写实贴图，静态部件合批更流畅。", TEAL),
    ("企业 3D 展厅", "浏览器即开即逛；展台、展品、材质、灯光在编辑器里布置，一键发布与回退。", BLUE),
    ("数字人导购", "写实数字人 25 段真实动作，带路、转身、讲解，支持中文语音与导览路线。", GREEN),
    ("一端控多端演示", "手机/iPad 扫码控制大屏与客户电脑，6 位同步码，客户页只读沉浸。", INDIGO),
    ("离线打包", "展厅打成 ZIP 双击即用；断网、内网、展会现场都能展示。", PURPLE),
    ("多租户 + 独立域名", "企业二级域名自动分配，自有域名 DNS 令牌验证；数据隔离。", TEAL),
    ("全站中英双语", "界面、平台数据、企业内容、3D 面板与讲解全部可切换。", BLUE),
    ("运营后台", "企业申请审核、归类发布、套餐配额、积分钱包、访问统计、SEO 与 sitemap。", GREEN),
]
for i, (t, d, c) in enumerate(feats):
    col, row = i % 4, i // 4
    x = 0.7 + col * 3.03
    y = 1.7 + row * 2.45
    rect(s, x, y, 2.84, 2.2, fill=WHITE, line=LINE, radius=0.08)
    rect(s, x + 0.24, y + 0.24, 0.44, 0.1, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, x + 0.24, y + 0.46, 2.42, 0.38, t, size=14.5, color=INK, bold=True)
    add_text(s, x + 0.24, y + 0.95, 2.4, 1.1, d, size=10.5, color=GRAY, line_spacing=1.35)
notes(s, "八项能力不必在宣传片里逐一念，但它们是分镜和卖点卡片的弹药库。60 秒主片只挑 5 个视觉记忆点：3D 园区、5 座展馆、企业 3D 展厅+数字人、多端演示、离线包。")

# 08 真实页面实景 --------------------------------------------------------
s = content_slide(prs, "03 · 真实页面实景", "真实页面录屏，就是最好的宣传片素材", 8)
add_text(s, 0.7, 1.72, 3.15, 3.6, [
    {"text": "不拍概念片，直接录真实产品", "size": 16, "bold": True, "color": INK, "space_after": 10},
    {"text": "· 3D 展厅桌面端与手机端", "size": 11.5, "color": GRAY, "space_after": 5},
    {"text": "· 门户 3D 园区与漫游小地图", "size": 11.5, "color": GRAY, "space_after": 5},
    {"text": "· 运营后台与离线包", "size": 11.5, "color": GRAY, "space_after": 5},
    {"text": "· 素材市场单件 3D 展示", "size": 11.5, "color": GRAY, "space_after": 12},
    {"text": "截图来自 docs/img/，均为真实页面截取。", "size": 10, "color": SUBTLE},
], line_spacing=1.4)
rect(s, 0.7, 5.55, 3.05, 1.1, fill=NAVY, radius=0.08)
add_text(s, 0.92, 5.68, 2.7, 0.85, [
    {"text": "在线预览 Demo", "size": 10, "color": "8FD6DF", "bold": True, "space_after": 3},
    {"text": "https://www.3ds.yun", "size": 13.5, "color": WHITE, "bold": True},
], line_spacing=1.2)
imgs = [
    ("hall-desktop.jpg", "3D 展厅 · 桌面端"),
    ("backend.jpg", "运营后台 · 平台 / 企业"),
    ("hall-phone.jpg", "3D 展厅 · 手机端"),
    ("offline-package.jpg", "离线包 · 本机运行"),
]
img_x, img_w = 4.05, 4.15
positions = [(0, 0), (1, 0), (0, 1), (1, 1)]
for (idx, (fn, cap)) in enumerate(imgs):
    col, row = positions[idx]
    x = img_x + col * (img_w + 0.25)
    y = 1.68 + row * 2.68
    fit_picture(s, ROOT / "docs" / "img" / fn, x, y, img_w, 2.3)
    add_text(s, x, y + 2.34, img_w, 0.28, cap, size=10.5, color=GRAY, align=PP_ALIGN.CENTER)
notes(s, "这一页是给制作团队的素材地图：现有 docs/img/ 里的真实页面截图可直接做参考分镜，正式成片用网站录屏替代。")

# 09 受众与核心信息 ------------------------------------------------------
s = content_slide(prs, "04 · 受众与核心信息", "对三类人说三句话", 9)
aud = [
    ("政府 / 园区运营方", "主要受众", "一个后台，运营一个产业门户", TEAL, PALE_TEAL, [
        "可自部署、数据自有：Python + 单 SQLite",
        "多租户、独立域名、企业申请与审核",
        "每页独立 SEO / canonical / OG / sitemap",
        "访问统计看板；产业词表一键写入",
    ]),
    ("节水企业", "核心客户", "一个链接，走进你的 3D 展厅", BLUE, PALE_BLUE, [
        "浏览器里编辑展厅，一键发布、历史回退",
        "数字人 24 小时带路讲解，支持中英双语",
        "企业独立站 + 门户展位双重曝光",
        "离线包带去展会与客户现场",
    ]),
    ("行业观众 / 采购", "传播受众", "五座展馆，查一个产业", GREEN, "E5F4EF", [
        "按展馆、地区、场景、解决方案筛选",
        "3D 展位大道横向对比企业",
        "点击展品即可走近查看与听讲解",
        "手机横屏、电脑、电视全端可逛",
    ]),
]
for i, (name, tag, slogan, c, pale, bullets) in enumerate(aud):
    x = 0.7 + i * 4.05
    rect(s, x, 1.62, 3.8, 4.0, fill=WHITE, line=LINE, radius=0.08)
    rect(s, x, 1.62, 3.8, 0.09, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, x + 0.28, 1.86, 2.3, 0.32, name, size=14.5, color=INK, bold=True)
    pill(s, x + 2.62, 1.87, 0.95, 0.3, tag, fill=pale, color=c, size=8.5)
    add_text(s, x + 0.28, 2.35, 3.25, 0.75, f"「{slogan}」", size=14.5, color=c, bold=True,
             line_spacing=1.25)
    add_text(s, x + 0.28, 3.18, 3.25, 2.2,
             [{"text": "· " + b, "size": 10.5, "color": GRAY, "space_after": 6} for b in bullets],
             line_spacing=1.3)
rect(s, 0.7, 5.85, 11.93, 0.82, fill=NAVY, radius=0.1)
add_text(s, 1.0, 5.85, 11.4, 0.82, [
    {"runs": [("主口号  ", {"size": 10.5, "color": "7FE0E8", "bold": True}),
              ("一座永不闭馆的节水博览会", {"size": 17, "color": WHITE, "bold": True}),
              ("      行动号召  ", {"size": 10.5, "color": "7FE0E8", "bold": True}),
              ("访问 www.3ds.yun，即刻入驻", {"size": 13, "color": "C9DAE5", "bold": True})]}],
         anchor=MSO_ANCHOR.MIDDLE)
notes(s, "三类受众对应三种投放素材：面向园区讲「运营与数据」，面向企业讲「获客与门面」，面向观众讲「好找好逛」。主片用一句话统一：一座永不闭馆的节水博览会。")

# 10 宣传片策略 ----------------------------------------------------------
s = content_slide(prs, "05 · 宣传片总体策略", "60 秒主片：真实录屏 + 短句旁白，五段式推进", 10)
info = [
    ("片名", "《一座永不闭馆的节水博览会》"),
    ("版本", "60 秒主片 · 30 秒竖屏 · 3 秒钩子备选"),
    ("调性", "真实、轻快、行业发布会感；录屏为主、空镜为辅"),
    ("受众", "政府/园区运营方（主） · 节水企业（次）"),
]
for i, (k, v) in enumerate(info):
    col, row = i % 2, i // 2
    x = 0.7 + col * 6.15
    y = 1.64 + row * 0.78
    rect(s, x, y, 5.8, 0.64, fill=WHITE, line=LINE, radius=0.1)
    add_text(s, x + 0.22, y, 0.95, 0.64, k, size=11, color=TEAL, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, x + 1.18, y, 4.5, 0.64, v, size=11.5, color=INK, anchor=MSO_ANCHOR.MIDDLE)
add_text(s, 0.7, 3.34, 11.9, 0.32, "结构时间轴（60 秒）", size=12, color=INK, bold=True)
timeline = [
    ("0–9s", "痛点 + 亮相", "展馆闭馆/信息散落 → 点开链接进入 3D 园区", "D9534F", 1.55),
    ("9–29s", "门户体验", "五座展馆高亮 · 宜兴筛选 · 按解决方案浏览", TEAL, 3.9),
    ("29–43s", "企业展厅", "企业片头 → 3D 展厅 → 数字人导购", BLUE, 2.75),
    ("43–55s", "信任与扩展", "3D 展位大道 · 独立域名 · 双语 · 离线包", GREEN, 2.4),
    ("55–60s", "落版 CTA", "后台快切 → Logo + 网址", NAVY, 1.0),
]
total_w = 11.93
tx = 0.7
for t, name, d, c, w in timeline:
    frac = w / 11.6
    bw = total_w * frac
    rect(s, tx, 3.8, bw - 0.06, 0.62, fill=c, radius=0.14)
    add_text(s, tx, 3.8, bw - 0.06, 0.62, t, size=11, color=WHITE, bold=True,
             align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
    add_text(s, tx, 4.55, bw - 0.06, 0.32, name, size=12 if bw > 1.5 else 10.5, color=INK, bold=True,
             align=PP_ALIGN.CENTER)
    add_text(s, tx, 4.9, bw - 0.06, 0.85, d, size=9.5 if bw > 1.5 else 8.5, color=GRAY,
             align=PP_ALIGN.CENTER, line_spacing=1.25)
    tx += bw
rect(s, 0.7, 5.85, 11.93, 0.72, fill=PALE_TEAL, radius=0.1)
add_text(s, 1.0, 5.85, 11.35, 0.72, [
    {"runs": [("创作原则  ", {"size": 11, "color": TEAL, "bold": True}),
              ("每个功能都按「痛点 → 演示 → 一句收益」讲；字幕每屏 ≤ 14 字、动词开头；55 秒收束音乐，最后 5 秒只留品牌与行动指令。",
               {"size": 11, "color": INK})]}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "60 秒主片按时间轴分成五段，每段 8–20 秒，保证信息密度又看得清。制作时优先用真实页面录屏，空镜只做开头 2 秒的情绪铺垫。")

# 11 分镜表（上） --------------------------------------------------------
s = content_slide(prs, "06 · 60 秒主片分镜（1/2）", "镜头 1–5：从行业痛点，到走进门户与展馆", 11)
rows = [
    ["镜号", "时间", "画面（真实页面录屏）", "旁白 / 字幕"],
    ["01", "0–4s", "展馆闭馆灯灭、宣传册散落；搜索框输入“节水设备 哪家好”跳出无关结果",
     "旁白：想找节水技术、节水设备、节水案例，信息散落，怎么找？\n字幕：找技术、找设备、找案例、找企业"],
    ["02", "4–9s", "一个链接被点开，白屏平滑切入 3D 园区全景：中央大厅 + 5 座展馆浮现",
     "旁白：现在，打开一座云上的节水博览会。"],
    ["03", "9–14s", "落版大字「节水产业门户」，副标题「中央大厅 + 5 座展馆」",
     "字幕：节水产业的门户入口\n按展馆分区，一站找全"],
    ["04", "14–22s", "拖动 / 缩放园区，五座展馆招牌依次高亮，悬停提示，点击进入分类页",
     "旁白：工业节水、农业节水、生活节水、非常规水利用、用水计量与监控——五座展馆，查一个产业。"],
    ["05", "22–29s", "分类页：地区下拉选「宜兴」（置顶）；关键词停顿后自动筛选；切「按解决方案浏览」",
     "旁白：按地区、按场景、按解决方案，选一下就筛，不用翻黄页。\n字幕：江苏 · 无锡 · 宜兴 一键直达"],
]
draw_table(s, 0.7, 1.58, [0.72, 0.95, 4.55, 5.71], rows,
           [0.9, 0.78, 0.78, 0.9, 0.92], header_h=0.44, body_size=10, header_size=10.5,
           aligns=[PP_ALIGN.CENTER, PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
notes(s, "前半段的关键是让观众看到「门户」：不是平面列表，而是一个可以走进去的 3D 园区和五座清晰的展馆，以及选择即筛选的流畅交互。")

# 12 分镜表（下） --------------------------------------------------------
s = content_slide(prs, "06 · 60 秒主片分镜（2/2）", "镜头 6–10：从企业展厅，到门户可信与行动", 12)
rows = [
    ["镜号", "时间", "画面（真实页面录屏）", "旁白 / 字幕"],
    ["06", "29–36s", "点击企业卡片 → 企业片头（节水主色 + Logo + 口号）→ 进入 3D 展厅：展台、旋转展品、电视",
     "旁白：点开一家企业，片头过后，直接走进它的 3D 展厅。看产品、看案例、看产线。\n字幕：企业片头 → 3D 展厅"],
    ["07", "36–43s", "数字人导购转身、招手、带路到展品前讲解；切手机端横屏 + 半透明摇杆漫游",
     "旁白：数字人导购全程带路讲解，手机横屏就能逛。\n字幕：数字人导购 · 手机也能逛"],
    ["08", "43–50s", "分类 3D 展馆漫游：企业 3D 展位沿大道一字排开，镜头横移",
     "旁白：同一条展馆大道上，每家企业的 3D 展位都在这里。"],
    ["09", "50–55s", "三宫格快切：① 企业独立域名地址栏 ② 中 / EN 切换全站 ③ 断网双击离线包打开本地展厅",
     "旁白：独立域名、中英双语；没有网络，离线包双击就开，带去展会现场。"],
    ["10", "55–60s", "后台快切：企业申请 → 审核 → 归类 5 馆 → 发布到门户 → 统计看板；落版 Logo + 网址 + 二维码",
     "旁白：申请、审核、归类、看数据，一个后台管好一个产业门户。\n字幕：节水产业门户 · 即刻入驻"],
]
draw_table(s, 0.7, 1.58, [0.72, 0.95, 4.55, 5.71], rows,
           [0.92, 0.9, 0.78, 0.88, 0.95], header_h=0.44, body_size=10, header_size=10.5,
           aligns=[PP_ALIGN.CENTER, PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
notes(s, "后半段把镜头交给企业侧体验与平台可信度：3D 展厅和数字人是记忆点，独立域名/双语/离线包体现交付能力，最后用后台与数据落版收束。")

# 13 旁白文案 ------------------------------------------------------------
s = prs.slides.add_slide(prs.slide_layouts[6])
bg(s, NAVY)
circle(s, 11.6, -0.9, 3.3, "0E3042")
circle(s, -1.1, 5.7, 3.0, "0D2A3B")
rect(s, 0.75, 0.55, 0.055, 0.24, fill=TEAL, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 0.9, 0.5, 8, 0.3, "07 · 配音稿", size=11, color="7FE0E8", bold=True)
add_text(s, 0.72, 0.88, 10, 0.55, "60 秒旁白文案（可直接进提词器）", size=24, color=WHITE, bold=True)
left = [
    "想找节水技术、节水设备、节水案例，信息散落，怎么找？",
    "现在，打开一座云上的节水博览会。",
    "节水产业门户，按展馆分区，一站找全。",
    "工业节水、农业节水、生活节水、非常规水利用、",
    "用水计量与监控——五座展馆，查一个产业。",
    "按地区、按场景、按解决方案，选一下就筛，不用翻黄页。",
]
right = [
    "点开一家企业，片头过后，直接走进它的 3D 展厅。",
    "看产品、看案例、看产线。",
    "数字人导购全程带路讲解，手机横屏就能逛。",
    "同一条展馆大道上，每家企业的 3D 展位都在这里。",
    "独立域名、中英双语；没有网络，离线包双击就开。",
    "申请、审核、归类、看数据，一个后台管好一个产业门户。",
    "节水产业门户，即刻入驻。",
]
add_text(s, 0.78, 1.78, 5.8, 4.5,
         [{"text": t, "size": 14, "color": "E8F3F7", "space_after": 13} for t in left],
         line_spacing=1.45)
add_text(s, 6.78, 1.78, 5.85, 4.5,
         [{"text": t, "size": 14, "color": "E8F3F7", "space_after": 13} for t in right],
         line_spacing=1.45)
rect(s, 0.75, 5.95, 11.85, 0.68, fill="113A4D", radius=0.1)
add_text(s, 1.0, 5.95, 11.4, 0.68, [
    {"runs": [("配音建议  ", {"size": 10.5, "color": "7FE0E8", "bold": True}),
              ("稳重、偏行业发布会感；重读「五座展馆」「3D 展厅」「离线包」；约 60 秒语速，句间留 0.3 秒呼吸。",
               {"size": 11, "color": "C9DAE5"})]}], anchor=MSO_ANCHOR.MIDDLE)
footer(s, 13, dark=True)
notes(s, "配音稿约 280 字，按正常口播语速 4.5–5 字/秒，正好 60 秒左右。需要英文版时按同结构翻译，英文旁白配双语字幕。")

# 14 30 秒竖屏版 ---------------------------------------------------------
s = content_slide(prs, "07 · 短视频版本", "30 秒竖屏版：3 秒钩子，每 6 秒一个记忆点", 14)
rows = [
    ["时间", "画面", "字幕 / 旁白"],
    ["0–3s", "搜索框输入“节水设备哪家好”跳出杂乱结果，镜头猛拉 → 切 3D 园区全景",
     "找节水企业，还在一家一家搜？"],
    ["3–9s", "五座展馆依次高亮：工业 / 农业 / 生活 / 非常规水 / 计量监控",
     "五座展馆，装下一个节水产业。"],
    ["9–15s", "地区选「宜兴」一键命中；点企业卡片进片头 → 3D 展厅，展品旋转",
     "按地区筛，点进去就是企业 3D 展厅。"],
    ["15–21s", "数字人转身招手、带路讲解；切手机横屏漫游 + 摇杆",
     "还有数字人导购，24 小时带路讲解。"],
    ["21–26s", "三连快切：独立域名地址栏 → 中 / EN 切换 → 断网双击离线包",
     "独立域名、中英双语、离线也能看。"],
    ["26–30s", "落版：Logo + www.3ds.yun + 入驻二维码",
     "节水产业门户，访问 www.3ds.yun。"],
]
draw_table(s, 0.7, 1.58, [0.95, 6.1, 4.88], rows,
           [0.68, 0.68, 0.68, 0.68, 0.68, 0.68], header_h=0.44, body_size=10.5,
           header_size=10.5, aligns=[PP_ALIGN.CENTER, PP_ALIGN.LEFT, PP_ALIGN.LEFT])
rect(s, 0.7, 5.85, 11.93, 0.72, fill=PALE_BLUE, radius=0.1)
add_text(s, 1.0, 5.85, 11.35, 0.72, [
    {"runs": [("竖屏开头 3 秒钩子备选  ", {"size": 10.5, "color": BLUE, "bold": True}),
              ("① 找节水技术，别再翻黄页了。   ② 一座永不闭馆的节水博览会，今天开门。   ③ 五座展馆，把节水产业搬进浏览器。",
               {"size": 11, "color": INK})]}], anchor=MSO_ANCHOR.MIDDLE)
notes(s, "30 秒竖屏版用于视频号、抖音和门户首页轮播，节奏更快，每个镜头只保留一个信息点；前 3 秒钩子可在三个备选中做 A/B 测试。")

# 15 制作与落地 ----------------------------------------------------------
s = content_slide(prs, "08 · 制作与落地", "录屏清单、制作规范与发布节奏", 15)
rect(s, 0.7, 1.6, 6.15, 4.25, fill=WHITE, line=LINE, radius=0.08)
add_text(s, 0.98, 1.78, 5.6, 0.35, "录屏 / 拍摄清单（1080p · 60fps · 纯净模式）", size=14, color=INK, bold=True)
shots = [
    "门户首页 3D 园区：静止效果图 → 拖动/缩放平滑切入可漫游 3D 园区",
    "五座展馆招牌悬停高亮 + 点击进分类页",
    "分类页筛选：地区选「宜兴」置顶、关键词自动提交、按解决方案浏览",
    "企业卡片 → 片头 → 3D 展厅漫游（展品、玻璃展柜、电视）",
    "数字人导购行走、转身、讲解、招手 + 手机横屏摇杆漫游",
    "独立域名 / 中英切换 / 离线包解压双击（可断网演示）",
    "后台：企业申请 → 审核 → 归类到 5 馆并发布 → 访问统计看板",
]
add_text(s, 0.98, 2.25, 5.65, 3.45,
         [{"runs": [(f"{i+1:02d}  ", {"size": 10.5, "bold": True, "color": TEAL}),
                    (t, {"size": 10.5, "color": INK})], "space_after": 9} for i, t in enumerate(shots)],
         line_spacing=1.25)
rect(s, 7.0, 1.6, 5.63, 4.25, fill=WHITE, line=LINE, radius=0.08)
add_text(s, 7.28, 1.78, 5.1, 0.35, "制作规范", size=14, color=INK, bold=True)
rules = [
    ("字幕", "每屏 ≤ 14 字，动词开头；关键数字上字幕"),
    ("色彩", "展馆主题色统一：工业 #2b7fb8 · 农业 #0f8f6f · 生活 #4d7dff · 非常规 #6d5cff · 计量 #00a5b5"),
    ("旁白", "稳重发布会感；重读「五座展馆」「3D 展厅」「离线包」"),
    ("音乐", "科技电子轻节奏，55 秒收束；转场用「叮 / 咔嗒」"),
    ("片尾", "必须出现：平台名 + www.3ds.yun + 企业入驻二维码"),
    ("合规", "不写“最全 / 第一 / 零成本”；案例企业画面需授权"),
]
add_text(s, 7.28, 2.25, 5.1, 3.45,
         [{"runs": [(k + "  ", {"size": 10, "bold": True, "color": BLUE}),
                    (v, {"size": 10, "color": INK})], "space_after": 6} for k, v in rules],
         line_spacing=1.22)
add_text(s, 0.7, 6.05, 3.0, 0.3, "发布节奏", size=12, color=TEAL, bold=True)
rhythm = [
    ("预热海报", "发布前 3 天 · 悬念式钩子"),
    ("主片发布", "D-Day · 门户 + 公众号 + 视频号"),
    ("竖屏切片", "D+1 ~ D+7 · 抖音 / 视频号分发"),
    ("入驻专题", "持续 · 企业申请表与案例合集"),
]
for i, (t, d) in enumerate(rhythm):
    x = 0.7 + i * 3.03
    rect(s, x, 6.4, 2.84, 0.52, fill=NAVY if i == 1 else "E8F2F6", radius=0.28)
    add_text(s, x + 0.12, 6.4, 2.6, 0.52, [
        {"runs": [(t + "  ", {"size": 10.5, "bold": True, "color": WHITE if i == 1 else INK}),
                  (d, {"size": 8.5, "color": "A9DCE4" if i == 1 else GRAY})]}],
        anchor=MSO_ANCHOR.MIDDLE)
notes(s, "执行清单分成三块：录屏清单保证素材齐套，制作规范保证品牌一致，发布节奏把一支主片拆成可持续分发的短视频切片。")

# 16 结尾 ---------------------------------------------------------------
s = prs.slides.add_slide(prs.slide_layouts[6])
bg(s, NAVY)
circle(s, 10.2, 0.6, 3.6, "0E3144")
circle(s, 11.7, 4.6, 2.2, "103A4D")
circle(s, -0.8, 5.2, 2.8, "0D2A3B")
rect(s, 0.9, 0.78, 2.2, 0.38, fill="113D4E", radius=0.5)
add_text(s, 0.9, 0.78, 2.2, 0.38, "3DSPACE · 节水产业门户", size=10, color="7FE0E8", bold=True,
         align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE)
add_text(s, 0.9, 2.15, 11.2, 1.45, "让每个节水企业，\n都有一座随时开放的 3D 展厅", size=38, color=WHITE, bold=True,
         line_spacing=1.25)
rect(s, 0.95, 4.15, 1.1, 0.045, fill=TEAL, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 0.92, 4.42, 10.5, 0.4, "节水产业门户 · 即刻入驻    访问 www.3ds.yun", size=16, color="7FE0E8", bold=True)
add_text(s, 0.92, 5.05, 10.5, 0.35, "1 个门户入口  ·  5 座主题展馆  ·  N 家企业 3D 展厅", size=12, color="8FA9BB")
add_text(s, 0.92, 6.7, 11.0, 0.3, "本方案基于项目真实页面与功能整理 · 截图来自 docs/img/ · 示例入口 www.3ds.yun",
         size=9, color="5F7C90")
notes(s, "收尾再次重复核心记忆点：五座展馆 + 企业 3D 展厅 + 一站式运营；引导观众访问 www.3ds.yun 并提交企业入驻申请。")

OUT.parent.mkdir(parents=True, exist_ok=True)
prs.save(OUT)
print("saved:", OUT, "slides:", len(prs.slides))
