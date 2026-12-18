"""界面多语言（中文 / English）。

策略：页面仍按中文生成，英文时在输出前用词典整页替换（见 ``render``）。
这样无需改动几百处调用点，新增语言/词条只要往 ``EN`` / ``RULES`` 里加。

- 语言来自 Cookie ``lang``；没有时按浏览器 ``Accept-Language``（以 en 开头→英文）。
- 默认中文：未命中的字符串保持原样，因此既有测试与中文体验不受影响。
- 切换按钮由 ``/lang.js`` 处理：写入 Cookie 后整页刷新。
"""
import re
import threading

LANGS = ("zh", "en")
NAMES = {"zh": "中文", "en": "English"}
COOKIE = "lang"

_local = threading.local()


def set_lang(value):
    _local.lang = value if value in LANGS else "zh"


def lang():
    return getattr(_local, "lang", "zh")


def html_lang():
    return "en" if lang() == "en" else "zh-CN"


def other(value=None):
    return "en" if (value or lang()) == "zh" else "zh"


def pick(handler):
    """请求语言：Cookie 优先，其次 Accept-Language。"""
    cookie = handler.headers.get("Cookie", "") if hasattr(handler, "headers") else ""
    match = re.search(r"(?:^|;\s*)lang=(zh|en)", cookie)
    if match:
        return match.group(1)
    accept = (handler.headers.get("Accept-Language", "") if hasattr(handler, "headers") else "").lower()
    for part in accept.split(","):
        tag = part.split(";")[0].strip()
        if tag.startswith("zh"):
            return "zh"
        if tag.startswith("en"):
            return "en"
    return "zh"


def button(cls="btn ghost"):
    """语言切换按钮：显示“另一种语言”的名字（中文界面显示 English）。"""
    nxt = other()
    label = NAMES[nxt]
    klass = (cls + " lang-toggle").strip() if cls is not None else "lang-toggle"
    return (f'<button type="button" class="{klass}" data-lang-toggle '
            f'data-lang-next="{nxt}" aria-label="Language / 语言">{label}</button>')


# ---------------------------------------------------------------- 词典 ----
# 键是页面里的中文原文；渲染时按长度从长到短替换，避免短词先吃掉长句。
EN = {
    # 导航 / 通用
    "进入工作台": "Workbench",
    "企业登录": "Sign in",
    "返回门户": "Back to portal",
    "返回企业主页": "Company home",
    "浏览行业门户": "Browse the portal",
    "返回工作台": "Back to workbench",
    "查看企业": "View company",
    "进入 3D 展厅": "Enter 3D showroom",
    "登录展厅": "Sign in",
    "退出": "Sign out",
    "账号": "Account",
    "密码": "Password",
    "登录": "Sign in",
    "关闭": "Close",
    "筛选": "Filter",
    "查询": "Search",
    "移除": "Remove",
    "保存": "Save",
    "确认": "Confirm",
    "已发布": "Published",
    "未发布": "Unpublished",
    "已验证": "Verified",
    "待验证": "Pending verification",
    "未检测": "Not checked",
    # 门户入口
    "展区总览": "Overview",
    "分类导航": "Categories",
    "按解决方案浏览": "Solutions",
    "企业 Logo 墙": "Logo wall",
    "进入 Logo 墙 →": "Open logo wall →",
    "每一家企业，都值得被看见": "Every company deserves to be seen",
    "拖动旋转 · 滚轮缩放 · 右键/Shift 拖动平移 · 点击建筑查看展区":
        "Drag to rotate · Scroll to zoom · Right/Shift-drag to pan · Click a hall for details",
    "3D 展馆园区": "3D pavilion park",
    "园区控制按钮": "Park controls",
    "中央标语": "Tagline",
    "操作提示": "Hint",
    "回到总览": "Overview",
    "自动漫游": "Auto tour",
    "放大": "Zoom in",
    "缩小": "Zoom out",
    "展览馆": "Pavilion",
    "3D 漫游": "3D tour",
    "进入 3D 展馆漫游": "Enter 3D tour",
    "还没有分类": "No categories yet",
    "请平台管理员在后台配置行业与分类。": "Ask the platform admin to configure industries and categories.",
    "园区正在建设中：请平台管理员在后台配置行业与分类。":
        "The park is under construction: the platform admin needs to configure industries and categories.",
    "无法启用 3D 园区（浏览器未开放 WebGL），请使用下方栏目进入。":
        "3D park unavailable (WebGL is disabled). Use the sections below.",
    # 筛选与列表
    "企业 Logo 墙 · 行业门户": "Company logo wall · Portal",
    "企业主页 · 行业门户": "Company · Portal",
    "一屏看完企业 · 六维筛选": "Every company at a glance · six-way filters",
    "筛选企业": "Filter companies",
    "名称或关键词": "Name or keyword",
    "行业": "Industry",
    "分类": "Category",
    "场景": "Scenario",
    "解决方案": "Solution",
    "地区": "Region",
    "全部行业": "All industries",
    "全部场景": "All scenarios",
    "全部解决方案": "All solutions",
    "全部地区": "All regions",
    "没有匹配的企业。试试放宽筛选条件。": "No companies match. Try widening the filters.",
    "共": "Total",
    "家企业": "companies",
    "关于我们": "About",
    "展厅": "Showrooms",
    "这家企业暂未公开展厅。": "This company has no public showroom yet.",
    "应用场景": "Scenarios",
    "所在分类：": "Category: ",
    "漫游展位企业": "Booths on the tour",
    "点击展位直达企业主页。": "Click a booth to open the company page.",
    "回到入口": "Back to entrance",
    "前进": "Forward",
    "后退": "Backward",
    "左转": "Turn left",
    "右转": "Turn right",
    "前进 (W / ↑)": "Forward (W / ↑)",
    "后退 (S / ↓)": "Backward (S / ↓)",
    "左转 (A / ←)": "Turn left (A / ←)",
    "右转 (D / →)": "Turn right (D / →)",
    # 展厅（3D）HUD
    "导览": "Guide",
    "灯光 / 格栅": "Lighting / grille",
    "导购": "Assistant",
    "进入漫游": "Start tour",
    "画质：清爽": "Quality: Clean",
    "工作台": "Workbench",
    "返回编辑": "Back to editor",
    "预览草稿": "Preview draft",
    "发布模板": "Publish template",
    "发布给会员": "Publish to member",
    "更换 Logo": "Change logo",
    "场景编辑": "Edit scene",
    "布置素材": "Place assets",
    "使用所选素材": "Use selected asset",
    "移除此处素材": "Remove asset",
    "位置": "Slot",
    "企业素材": "Company asset",
    "正在载入展厅…": "Loading showroom…",
    # 工作台常用
    "平台管理": "Platform admin",
    "企业工作台": "Workbench",
    "我的展厅": "My showrooms",
    "概览": "Overview",
    "素材": "Assets",
    "会员": "Members",
    "套餐": "Plan",
    "行业门户配置": "Portal settings",
    "预览门户": "Preview portal",
    "返回工作台": "Back to workbench",
    "打开企业素材库": "Open asset library",
    "编辑草稿": "Edit draft",
    "查看已发布版": "View published",
    "下载离线包": "Download offline pack",
    "来自": "From",
    "手机 / iPad 预览": "Mobile / iPad preview",
    "手机": "Phone",
    "桌面": "Desktop",
    "这是本机按设备逻辑分辨率渲染的预览；帧率与真机可能有差异。":
        "Preview rendered at each device's logical resolution on this machine; frame rate may differ from the real device.",
    "跳过片头": "Skip intro",
    "进入展厅": "Enter showroom",
    "进入片头口号（≤60 字，留空用简介首行）": "Intro motto (≤60 chars; blank = first line of summary)",
    "片头主色 #RRGGBB（留空=分类主题色）": "Intro primary colour #RRGGBB (blank = category theme)",
    "片头秒数（1–60，默认 3）": "Intro seconds (1–60, default 3)",
    "启用进入片头": "Enable cinematic intro",
}

# 带数字的句式：先用词典之外的正则处理。
RULES = (
    (re.compile(r"(\d+) 家公开企业"), r"\1 public companies"),
    (re.compile(r"(\d+) 家企业开通 3D 展位"), r"\1 companies with 3D booths"),
    (re.compile(r"另有 (\d+) 家公开企业未开通 3D 展位"), r"\1 more public companies without a 3D booth"),
    (re.compile(r"共 (\d+) 家企业"), r"\1 companies"),
    (re.compile(r"漫游展位企业（(\d+) 家）"), r"Booths on the tour (\1)"),
    (re.compile(r"(\d+) 个分类展馆 · 点击进入"), r"\1 pavilions · click to enter"),
    (re.compile(r"(\d+) 家"), r"\1 companies"),
)

_SORTED = sorted(EN.items(), key=lambda kv: -len(kv[0]))


def render(html):
    """英文时按词典整页替换；中文直接返回原串。"""
    if lang() != "en" or not html:
        return html
    for zh, en in _SORTED:
        if zh in html:
            html = html.replace(zh, en)
    for pattern, repl in RULES:
        html = pattern.sub(repl, html)
    return html
