"""界面多语言（中文 / English）。

策略：页面仍按中文生成，英文时在输出前用词典整页替换（见 ``render``）。
这样无需改动几百处调用点，新增语言/词条只要往 ``EN`` / ``RULES`` 里加。

- 语言来自 Cookie ``lang``；没有时按浏览器 ``Accept-Language``（以 en 开头→英文）。
- 默认中文：未命中的字符串保持原样，因此既有测试与中文体验不受影响。
- 切换按钮由 ``/lang.js`` 处理：写入 Cookie 后整页刷新。
"""
import json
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


CLIENT_JS = r'''
(function () {
  var D = window.__I18N || { en: false, dict: {}, rules: [] };
  if (!D.en) { window.t = function (s) { return s; }; window.i18nScan = function () {}; return; }
  var keys = Object.keys(D.dict).sort(function (a, b) { return b.length - a.length; });
  var CJK = /[\u4e00-\u9fff]/;
  function t(s) {
    if (!s || !CJK.test(s)) return s;
    var i;
    for (i = 0; i < D.rules.length; i++) {
      try { s = s.replace(new RegExp(D.rules[i][0], "g"), D.rules[i][1]); } catch (e) {}
    }
    for (i = 0; i < keys.length; i++) {
      if (s.indexOf(keys[i]) >= 0) s = s.split(keys[i]).join(D.dict[keys[i]]);
    }
    return s;
  }
  window.t = t;
  var ATTRS = ["title", "aria-label", "placeholder"];
  var SKIP = { SCRIPT: 1, STYLE: 1, TEXTAREA: 1, INPUT: 1 };
  function scan(root) {
    if (!root || !root.ownerDocument) return;
    var w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null), n;
    while ((n = w.nextNode())) {
      var p = n.parentNode;
      if (!p || SKIP[p.nodeName] || (p.closest && p.closest("[data-i18n-skip]"))) continue;
      var v = n.nodeValue, nv = t(v);
      if (nv !== v) n.nodeValue = nv;
    }
    var els = root.querySelectorAll ? root.querySelectorAll("*") : [];
    for (var i = 0; i < els.length; i++) {
      var e = els[i];
      if (SKIP[e.nodeName] || (e.closest && e.closest("[data-i18n-skip]"))) continue;
      for (var k = 0; k < ATTRS.length; k++) {
        var a = e.getAttribute(ATTRS[k]);
        if (a) { var na = t(a); if (na !== a) e.setAttribute(ATTRS[k], na); }
      }
    }
  }
  window.i18nScan = scan;
  var run = function () { try { scan(document.body); } catch (e) {} };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", run);
  else run();
  setInterval(run, 1200);
})();
'''


def client_script():
    """给浏览器用的同一套词典（/i18n.js）。

    3D 运行时的界面与弹窗有一部分是**运行时拼出来的**（部件名、导购面板、问候语），
    整页替换够不到；浏览器端用同一份词典做轻量扫描即可（纯英文文本直接跳过，开销很小）。
    """
    payload = {"en": lang() == "en",
               "dict": (EN if lang() == "en" else {}),
               # Python 的替换引用是 \1，JS 的 String.replace 用 $1：这里转一下
               "rules": [[p.pattern, re.sub(r"\\\d", lambda m: "$" + m.group(0)[1:], r)]
                         for p, r in RULES]}
    return ("window.__I18N=" + json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c")
            + ";" + CLIENT_JS)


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
    "请平台管理员在后台配置展馆与分类。": "Ask the platform admin to configure pavilions and categories.",
    "园区正在建设中：请平台管理员在后台配置展馆与分类。":
        "The park is under construction: the platform admin needs to configure pavilions and categories.",
    "无法启用 3D 园区（浏览器未开放 WebGL），请使用下方栏目进入。":
        "3D park unavailable (WebGL is disabled). Use the sections below.",
    # 筛选与列表
    "企业 Logo 墙 · 行业门户": "Company logo wall · Portal",
    "企业主页 · 行业门户": "Company · Portal",
    "一屏看完企业 · 多维筛选": "Every company at a glance · multi-way filters",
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
    "家企业": "companies",
    "关于我们": "About",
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
    "直接上传": "Upload directly",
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
    "3D 展馆漫游": "3D pavilion tour",
    "展馆漫游": "pavilion tour",
    "跟随系统": "Follow system",
    "看本分类的 Logo 墙": "Logo wall of this category",
    "看本解决方案的 Logo 墙": "Logo wall of this solution",
    "解决方案专题": "Solution topic",
    "其他": "Other",
    "身份": "Role",
    "访客": "Visitor",
    "请使用企业账号登录。": "Please sign in with a company account.",
    "无法启用 3D 漫游，请从下方展位企业进入。":
        "3D tour unavailable — use the booths below to enter a company.",
    "拖动转向 · W A S D / 方向键移动 · 点击展位进入企业":
        "Drag to turn · W A S D / arrow keys to move · click a booth to enter",
    "点击展位进入企业": "click a booth to enter a company",
    # ---- 3D 运行时：面板 / 工具栏 / 提示（scene.html 内联 JS 的字面量同样会被替换）----
    "3D 展厅": "3D showroom",
    "正在构建展厅…": "Building the showroom…",
    "一键全厅主题": "Whole-hall theme",
    "主点缀色（企业主色）": "Primary accent (brand colour)",
    "自定义主点缀色": "Custom primary accent",
    "自定义辅助色": "Custom secondary accent",
    "点缀色应用范围": "Where the accent applies",
    "灯带发光": "Light strips",
    "边框描线": "Panel outlines",
    "格栅背光": "Grille backlight",
    "天花光环": "Ceiling halo",
    "辅助色 · 格栅背光": "Secondary · grille backlight",
    "辅助色跟随主色": "Secondary follows primary",
    "灯光氛围": "Lighting mood",
    "发光强度": "Glow intensity",
    "光晕强度": "Bloom strength",
    "光晕范围": "Bloom radius",
    "灯带宽度": "Light-strip width",
    "描线粗细": "Outline width",
    "描线亮度": "Outline brightness",
    "射灯亮度": "Spot brightness",
    "日光强度": "Sun intensity",
    "线条强化": "Edge strength",
    "结构线条强化": "Structural edge strength",
    "恢复基础版": "Restore base version",
    "导出配置": "Export config",
    "导入配置": "Import config",
    "配置文件": "config file",
    "渲染出图": "Render",
    "固定机位（点击切换）": "Saved cameras (click to switch)",
    "保存当前视角为机位": "Save the current view as a camera",
    "焦距 / 视野": "Focal length / FOV",
    "渲染当前画面": "Render current view",
    "批量渲染全部机位": "Render all cameras",
    "导出位置": "Export folder",
    "选择文件夹…": "Choose folder…",
    "渲染图、平面图、GLB、配置文件都保存到这里":
        "Renders, floor plans, GLB and config files are saved here",
    "出图时自动开启高清阴影，并隐藏挂点框":
        "High-quality shadows are enabled and anchor boxes hidden while rendering",
    "展厅平面图": "Floor plan",
    "单位 mm": "Units mm",
    "网格 1 000 mm · 蓝色虚线": "Grid 1 000 mm · blue dashed",
    "设备挂点 · 绿色虚线": "Device anchors · green dashed",
    "拖动物体或标签移动 · 靠墙物体自动贴墙、可换墙 · 其他物体靠近墙面自动贴边 · R 旋转 15° · Shift+R 旋转 90° · 按住 Alt 取消吸附":
        "Drag objects or tags to move · wall items snap to walls and can swap them · "
        "others snap to the wall edge · R rotates 15° · Shift+R rotates 90° · hold Alt to disable snapping",
    "按住 Alt 取消吸附": "Hold Alt to disable snapping",
    "撤销 (Ctrl": "Undo (Ctrl",
    "浏览界面": "View mode",
    "编辑器": "editor",
    "编辑模式": "edit mode",
    "实时预览 · 点击进入": "Live preview · click to enter",
    "发布与扫码": "Publish & QR code",
    "设备预览（电脑端）": "Device preview (desktop)",
    "点击部件快速进入 · 双击环绕查看": "Click a part to jump in · double-click to orbit",
    "绿植冠幅": "Plant canopy",
    "当前视角为机位": "Current view as a camera",
    "渲染预览": "Render preview",
    "切换到 3D 透视": "Switch to 3D perspective",
    "分辨率": "Resolution",
    "视野": "Field of view",
    "比例": "Aspect ratio",
    "浏览": "View",
    "编辑": "Edit",
    "自定义": "Custom",
    "射灯": "Spots",
    "挂点": "Anchors",
    "环绕": "Orbit",
    "平面图": "Floor plan",
    # ---- 数字人导购弹窗 ----
    "数字人导购": "Digital guide",
    "数字导购 · 在线": "Digital guide · online",
    "导购设置（编辑模式可见）": "Guide settings (visible in edit mode)",
    "基础库 · 胸牌装配（男女各一套，新建模板自动继承）":
        "Base library · badge rig (one per gender; new templates inherit it)",
    "在展厅中显示数字人": "Show the digital guide in the showroom",
    "胸牌还没准备好": "The badge is not ready yet",
    "点我咨询": "Ask me",
    "讲解标题": "Caption title",
    "语音：开": "Voice: on",
    "语音：关": "Voice: off",
    "结束 3D 调整": "Finish 3D editing",
    "3D 调整胸牌": "Adjust the badge in 3D",
    "男士": "Male",
    "女士": "Female",
    "左右": "Left / right",
    "上下": "Up / down",
    "前后": "Front / back",
    "上仰": "Pitch up",
    "侧倾": "Roll",
    "待机": "Idle",
    "招手": "Wave",
    "点头": "Nod",
    "讲解": "Present",
    "步态预演": "Gait preview",
    "转身预演": "Turn preview",
    "职位": "Job title",
    "在线音色（服务器 edge-tts）": "Online voices (server edge-tts)",
    "真实动作片段": "Real animation clips",
    "展品": "Exhibit",
    "无可检查站点": "No checkpoint available",
    "请先填写讲解": "Add a caption first",
    "这是我们的联系方式": "Here is our contact",
    "已复制联系方式": "Contact copied",
    "复制失败，请手动选择文字": "Copy failed — select the text manually",
    "浏览器不支持复制": "This browser does not support clipboard access",
    "已按当前姿态记录": "Saved at the current pose",
    "已重新贴合身体": "Re-fitted to the body",
    "已切换到系统语音": "Switched to the system voice",
    "这是在线音色的试听": "This is a preview of the online voice",
    "您好，欢迎来到我们的数字展厅！我是您的导购{name}。我可以带您参观，也可以为您介绍展品。":
        "Hello and welcome to our digital showroom! I am your guide, {name}. "
        "I can walk you through, or introduce the exhibits.",
    # ---- 导览条（数字人带逛）----
    "第一人称漫游（快捷键 G）": "First-person roam (shortcut G)",
    "直达模式：直接到下一站": "Direct mode: jump to the next stop",
    "行走模式：导购带你一步步走过去": "Walk mode: the guide walks you there step by step",
    "暂停 / 继续讲解": "Pause / resume the presentation",
    "前往下一站": "Go to the next stop",
    "更多视角": "More viewpoints",
    "继续": "Resume",
    "暂停": "Pause",
    "请先加载并显示写实导购": "Load and show the realistic guide first",
    "接待台附近没有可通行位置": "No walkable spot near the reception desk",
    "没有可参观展品": "No exhibits to tour",
    "导览结束，可自由参观": "Tour finished — feel free to explore",
    "现在来到": "Now arriving at",
    "已暂停，点击继续": "Paused — click to resume",
    "漫游": "Roam",
    "直达": "Direct",
    "行走": "Walk",
    "白天": "Day",
    "展陈": "Exhibition",
    "夜间": "Night",
    "输出": "Output",
    "输出路径": "Output path",
    "透视": "Perspective",
    "人视": "Eye level",
    "俯视": "Top view",
    "正视": "Front view",
    "侧视": "Side view",
    "部件库": "Parts library",
    "部件位": "Slot",
    "重置布局": "Reset layout",
    "恢复默认": "Restore defaults",
    "3D 小窗": "Mini 3D view",
    "风格": "Style",
    "高清": "High quality",
    "轻量": "Lightweight",
    "导出平面图": "Export floor plan",
    "导出平面图 PNG": "Export floor plan PNG",
    # ---- 漫游（第一人称）界面与提示 ----
    "漫游操作说明": "Roam controls",
    "漫游操作": "Roam controls",
    "漫游模式": "Roam mode",
    "退出漫游": "Exit roam",
    "退出漫游，": "exit roam, ",
    "随时进入漫游": "enter roam anytime",
    "摇杆移动 · 滑动看四周": "Joystick to move · drag to look around",
    "WASD 移动 · 拖动看四周": "WASD to move · drag to look around",
    "拖动方向反转（像玩游戏那样看）": "Invert drag direction (look around like in a game)",
    "走路时轻微晃动": "Subtle head bob while walking",
    "碰撞（关闭后可穿过物体）": "Collision (turn off to pass through objects)",
    "左下": "Bottom left",
    "摇杆": "joystick",
    "移动，推到底加速": "to move; push to the edge to sprint",
    "单指在屏幕上": "Swipe with one finger on the screen",
    "滑动": "to look around",
    "双指": "Two fingers",
    "捏合": "pinch",
    "调整视野": "to adjust the field of view",
    "轻点地面": "Tap the floor",
    "走过去；": "to walk there; ",
    "轻点展品": "tap an exhibit",
    "走到它面前": "to walk up to it",
    "轻点导购": "Tap the guide",
    "和数字人对话": "to talk to the digital guide",
    "点右上": "Tap the top-right",
    "放大，再点任意位置瞬移": "to zoom in, then tap anywhere to teleport",
    "体感": "Motion",
    "转动设备看四周（需 https 网址）": "turn your device to look around (needs an https URL)",
    "或方向键移动，": "or arrow keys to move, ",
    " 加速": " to sprint",
    " 转身": " to turn",
    "按住鼠标左键": "Hold the left mouse button",
    "拖动": "drag",
    "看四周，滚轮前进 / 后退": "to look around; the wheel moves forward / backward",
    "单击地面": "Click the floor",
    "单击展品": "click an exhibit",
    "单击导购": "click the guide",
    " 对话": " to talk",
    "放大平面图，点击任意位置瞬移": "Zoom the floor plan — tap anywhere to teleport",
    "锁定鼠标（第一人称），": "lock the mouse (first-person), ",
    "知道了": "Got it",
    # ---- 积分 ----
    "积分": "Points",
    "积分与明细": "Points and history",
    "我的积分": "My points",
    "余额": "Balance",
    "服务价目": "Service prices",
    "最近流水": "Recent history",
    "积分管理": "Points admin",
    "手动发放 / 扣除": "Grant / deduct",
    "数量（正数发放 / 负数扣除）": "Amount (positive = grant, negative = deduct)",
    "备注（可选）": "Note (optional)",
    "确认调整": "Confirm",
    "账户一览": "Accounts",
    "全站流水（最近 80 条）": "All history (latest 80)",
    "平台调整": "Platform adjustment",
    "免费": "Free",
    "还没有积分记录。": "No points history yet.",
    "还没有积分账户。": "No points accounts yet.",
    "平台还没有配置积分服务。": "The platform has not configured any point services yet.",
    "积分不足请联系平台管理员充值。": "Ask the platform admin to top up when the balance runs low.",
    "离线打包下载": "Offline package download",
    "首次下载市场素材": "First download of a marketplace item",
    "提供者收益（每件被首次下载）": "Provider reward (per first download)",
    "一端控多端演示（超出免费次数）": "One-screen-drives-many (after the free trials)",
    "积分 / 次": "points / use",
    # ---- 一端控多端演示 ----
    "一端控多端演示": "One screen drives many",
    "开始一场演示": "Start a demo",
    "免费体验剩余": "Free trials left",
    "超出后单价": "Price after the free trials",
    "积分余额": "Points balance",
    "选择展厅": "Choose a showroom",
    "客户链接打开即看，无需安装任何软件": "Customers just open a link - no software to install",
    "开始演示": "Start demo",
    "我的演示": "My demos",
    "还没有演示记录，选一个展厅开始吧。": "No demos yet - pick a showroom to begin.",
    "还没有已发布的线上展厅：请先在「展厅管理」里发布一个，再回来做演示。":
        "No published showroom yet: publish one under Showrooms first, then come back.",
    "继续控制": "Resume control",
    "客户链接": "Customer link",
    "结束演示": "End demo",
    "进行中": "Live",
    "已结束": "Finished",
    "已过期": "Expired",
    "免费体验": "Free trial",
    "客户": "Customers",
    "同步码": "Sync code",
    "正在与演示同步…": "Syncing with the demo...",
    "连接演示中，请稍候…": "Connecting to the demo, please wait...",
    "演示已结束": "Demo finished",
    "演示已结束，可以关闭这个页面了。": "The demo has finished; you can close this page.",
    "这一场演示已经结束了，可以关闭这个页面。": "This demo has ended; you can close this page.",
    "复制客户链接": "Copy customer link",
    "已复制": "Copied",
    "预览客户画面": "Preview the customer view",
    "返回列表": "Back to the list",
    "全屏": "Fullscreen",
    "自由控制": "Free control",
    "用手机或 iPad 讲解，客户的电视 / 电脑 / 手机打开链接就能同步看到画面；客户不用装任何软件，也不能自己操作。每次演示默认有效期 2 小时。":
        "Talk from a phone or iPad; customers see the same view on their TV, computer or phone "
        "just by opening a link. They install nothing and cannot take over. Each demo lasts 2 hours.",
    "平台管理员没有企业展厅，无法开始一端控多端演示。":
        "A platform admin has no showroom, so a demo cannot be started here.",
    "还没有企业用过一端控多端演示。": "No company has used the one-screen-drives-many demo yet.",
    "实时演示的同步码、收费与客户进入次数。":
        "Sync codes, charges and how often customers joined each live demo.",
    "展厅不存在，或还没有发布（演示只能用已发布的线上展厅）。":
        "The showroom is missing or not published (a demo needs a published live showroom).",
    "演示不存在。": "That demo does not exist.",
    "演示已结束。": "The demo has finished.",
    "演示已结束，请回「一端控多端」重新开始。":
        "The demo has finished; start a new one from One screen drives many.",
    "仅企业管理员可以开始一端控多端演示。": "Only a company admin can start this demo.",
    "仅企业管理员可以结束演示。": "Only a company admin can end the demo.",
    "仅企业管理员可以控制演示。": "Only a company admin can control the demo.",
    "仅企业管理员可以使用一端控多端演示。": "Only a company admin can use the one-screen-drives-many demo.",
    "只有演示的控制端可以上传画面。": "Only the demo controller can publish the view.",
    "机位数据不合法。": "Invalid camera data.",
    "机位数据过大。": "Camera data too large.",
    "同步码生成失败，请稍后再试。": "Could not create a sync code, please retry.",
    "请先选择要演示的展厅。": "Choose a showroom to present first.",

    "还没有账号？": "No account yet? ",
    "平台审核通过后即可登录": "sign in once the platform approves",


    # ---- 企业申请加入 / 平台审核 ----
    "企业申请加入": "Apply to join",
    "返回登录": "Back to sign in",
    "申请加入": "Apply to join",
    "公司名称": "Company name",
    "联系人": "Contact person",
    "手机 / 电话（可不填）": "Phone (optional)",
    "邮箱（可不填）": "Email (optional)",
    "所在地区（可不填）": "Region (optional)",
    "企业简介（可不填，≤600 字）": "Company summary (optional, ≤600 chars)",
    "展馆分类（可多选；审核通过时以「主分类」为准）":
        "Pavilions (multi-select; the primary one is used on approval)",
    "应用场景（可多选）": "Scenarios (multi-select)",
    "解决方案（可多选）": "Solutions (multi-select)",
    "提交申请": "Submit application",
    "待审核": "Pending review",
    "已开通": "Activated",
    "已驳回": "Rejected",
    "通过并开通": "Approve & activate",
    "驳回": "Reject",
    "驳回原因（可选）": "Reason (optional)",
    "企业管理员登录名": "Company admin login",
    "密码（留空自动生成并显示）": "Password (blank = generate & show)",
    "企业简称（可选，二级域名）": "Tenant slug (optional, subdomain)",
    "主分类": "Primary pavilion",
    "企业申请": "Company applications",
    "企业申请（待审核）": "Company applications (pending)",
    "申请记录（最近 50 条）": "Application history (last 50)",
    "审核结果": "Review result",
    "审核完成": "Review done",
    "还没有申请记录。": "No applications yet.",
    "暂无待审核的企业申请。": "No pending applications.",
    "申请已提交": "Application submitted",
    "（未填）": "(blank)",
    # ---- 导购面板 / 讲解 / 设置（运行时拼，靠浏览器端词典）----
    "带我参观": "Take me around",
    "展品介绍": "Exhibits",
    "联系我们": "Contact us",
    "返回": "Back",
    "按顺序参观": "Tour in order",
    "想了解哪一件？点一下我就带您过去。": "Which one would you like? Tap it and I'll take you there.",
    "语音引擎": "Voice engine",
    "本地（内置）": "Local (built-in)",
    "语音音色（男 / 女 · 多音色）": "Voice (male / female · multiple)",
    "系统语音（本机已安装，只影响这台设备）": "System voice (installed on this device only)",
    "语速": "Rate",
    "音调": "Pitch",
    "试听语音": "Preview voice",
    "重新检测语音": "Re-detect voices",
    "动作来源（真实 mocap 片段 / 程序化）": "Motion source (real mocap clips / procedural)",
    "程序化": "Procedural",
    "称呼（留空则用默认：小艾 / 小安）": "Name (blank = default: Xiaoai / Xiaoan)",
    "欢迎语（{name} 会替换成称呼）": "Welcome message ({name} is replaced by the name)",
    "联系方式": "Contact",
    "胸牌 Logo 跟随展厅 Logo": "Badge logo follows the showroom logo",
    "上传胸牌 Logo": "Upload badge logo",
    "平移": "Move",
    "尺寸 mm（宽 / 高）": "Size mm (width / height)",
    "位置 mm（左右 / 上下 / 前后）": "Position mm (left-right / up-down / front-back)",
    "旋转 °（上仰 / 左右 / 侧倾，绕胸牌中心）": "Rotation ° (pitch / yaw / roll, around the badge centre)",
    "正在调：": "Editing: ",
    "这一套（换性别后各调一套）": "this set (one per gender)",
    "主视图：拖动胸牌 = 平移 ｜ Shift + 拖动 = 旋转 ｜ 滚轮 = 缩放":
        "Main view: drag the badge = move | Shift+drag = rotate | wheel = scale",
    "胸牌挂带（实验）": "Badge lanyard (experimental)",
    "点「3D 调整胸牌」后可在场景里直接拖动 / 旋转 / 缩放":
        "Click “Adjust the badge in 3D” to drag / rotate / scale it in the scene",
    "不可达": "unreachable",
    "好的，这是": "Alright, this is ",
    "您好，我是": "Hello, I am ",
    "很高兴为您介绍这件展品。": ", and I am glad to present this exhibit.",
    "您好！我是": "Hello! I am ",
    "，欢迎光临。点我可以带您参观～": ", welcome. Tap me and I'll show you around.",
    "欢迎光临": "welcome",
    # ---- 编辑器状态提示（scene.js / guide.js / library.js）----
    "正在上传…": "Uploading…",
    "正在保存草稿…": "Saving the draft…",
    "已自动保存": "Autosaved",
    "尚未发布": "not published yet",
    "未保存：": "Not saved: ",
    "已上传：": "Uploaded: ",
    "上传失败：": "Upload failed: ",
    "未上传：": "Not uploaded: ",
    "保存后改用展厅 Logo": "Save to switch to the showroom logo",
    "模型没有可显示的网格": "The model has no visible mesh",
    "素材与位置不匹配：": "The asset does not match the slot: ",
    "无法播放该视频，请使用 H.264 MP4 或 WebM": "Cannot play this video — please use H.264 MP4 or WebM",
    "视频播放失败：": "Video playback failed: ",
    "浏览器无法预览此文件，请检查文件或编码。":
        "This browser cannot preview the file — check the file or its encoding.",
    "锁定鼠标": "Lock mouse",
    "地图": "Map",
    "设置": "Settings",
    " 或 ": " or ",
    "走近": "Approach",
    "查看": "View",
    "；": "; ",
    "恢复本次初始设置": "Restore initial settings",
    # ---- 部件库：分组与部件名 ----
    "建筑壳体": "Building shell",
    "前台与形象墙": "Reception & brand wall",
    "展示位": "Display spots",
    "展示台": "Display platforms",
    "海报与屏幕": "Posters & screens",
    "绿植": "Plants",
    "家具与导视": "Furniture & signage",
    "地板": "Floor",
    "地板材质": "Floor material",
    "墙面模块": "Wall module",
    "天花灯具": "Ceiling lights",
    "入口门头": "Entrance portal",
    "入口门头 · 公司名称立体字": "Entrance portal · 3D company name",
    "文字大小": "Text size",
    "立体度": "Depth",
    "显示公司名称": "Show company name",
    "保存入口门头文字": "Save entrance text",
    "弧形接待前台": "Curved reception desk",
    "Logo 形象墙": "Logo brand wall",
    "格栅造型墙": "Grille feature wall",
    "弧形造型墙": "Curved feature wall",
    "圆形展台": "Round platform",
    "方形展台": "Square platform",
    "玻璃展柜": "Glass showcase",
    "旋转展台": "Rotating platform",
    "落地海报架": "Floor poster stand",
    "挂墙海报框": "Wall poster frame",
    "立式灯箱": "Standing lightbox",
    "大屏电视": "Large screen",
    "大盆栽": "Large planter",
    "桌面绿植": "Desk plant",
    "绿植墙": "Plant wall",
    "休闲沙发": "Lounge sofa",
    "圆茶几": "Round coffee table",
    "吧台椅": "Bar stool",
    "导视立牌": "Signage stand",
    "会议桌": "Conference table",
    "沙盘": "Sand table",
    "沙盘内容": "Sand table content",
    "默认规划": "Default plan",
    "工业城市": "Industrial city",
    "生态绿地": "Green park",
    "仅台面": "Tabletop only",
    "自定义模型": "Custom model",
    "显示图层": "Visible layers",
    "已隐藏图层": "Hidden layers",
    "全部显示": "All shown",
    "道路": "Roads",
    "绿地": "Greenery",
    "建筑": "Buildings",
    "河道": "River",
    "地标": "Landmark",
    "点击图层可隐藏 / 显示该类台面内容（适用于预设场景）": "Click a layer to hide / show that kind of tabletop content (for preset scenes).",
    "上传 GLB 模型": "Upload GLB model",
    "更换 GLB 模型": "Replace GLB model",
    "移除模型": "Remove model",
    "面 · 自动适配台面": "tris · auto-fitted to tabletop",
    "GLB 2.0 单文件（≤ 64 MiB），上传后自动适配到台面并切换为「自定义模型」场景。": "Single-file GLB 2.0 (≤ 64 MiB); it is fitted to the tabletop automatically and switches to the Custom model scene.",
    "动态效果": "Motion effects",
    "自动旋转": "Auto spin",
    "关节动作": "Joint motion",
    "风车转动": "Turbine spin",
    "光带流动": "Light flow",
    "已识别": "Detected",
    "个风车，叶片绕轴自动旋转。": " wind turbines; the blades spin automatically.",
    "模型里没有识别到风车（需要三片细长叶片绕同一中心均布）。": "No wind turbine found in the model (needs three slender blades evenly spaced around one hub).",
    "上传模型后，台面灯带与模型里的发光材质会自动流动。": "Once a model is uploaded, the table light strips and the model's glowing materials flow automatically.",
    "面数较多，手机可能卡顿": "many triangles; phones may stutter",
    "正在加载沙盘模型…": "Loading the sand table model…",
    "模型加载失败：": "Model failed to load: ",
    "自定义模型已放到沙盘台面": "Custom model placed on the sand table",
    "请选择 .glb 模型文件": "Please choose a .glb model file",
    "模型文件不能超过 64 MiB": "The model file must be 64 MiB or smaller",
    "正在上传模型…": "Uploading the model…",
    "模型上传失败：": "Model upload failed: ",
    "3.6×1.3 m，8 人位": "3.6×1.3 m, 8 seats",
    "2.4×1.6 m，含玻璃围边": "2.4×1.6 m, with glass rim",
    "点击展位进入企业主页": "click a booth to open the company page",
    "：": ": ",
    "行业门户": "Industry portal",
    "行业门户配置": "Portal settings",
    "进入展馆第一人称漫游，": "walk the pavilion in first person; ",
    "点击展位直达企业主页。": "click a booth to open the company page.",
    "已发布展厅": "Showroom published",
    "本分类已有": "This category has",
    "登录名（3–48 位英文/数字）": "Login (3–48 letters/digits)",
    "3–48 位英文/数字": "3–48 letters/digits",
    "位英文/数字": "letters/digits",
    "挂接位置": "Attachment bone",
    "位移": "Offset",
    "旋转": "Rotation",
    "尺寸": "Size",
    "文件": "File",
    "只读": "Read-only",
    "草稿": "Draft",
    "已上架": "Published",
    "待审核": "Pending review",
    "已驳回": "Rejected",
    "上架": "Publish",
    "官方发布": "Official release",
    "全部条目": "All items",
    "素材提供者": "Asset provider",
    "提供者": "Provider",
    "企业账号": "Company account",
    "平台管理员": "Platform admin",
    "企业管理员": "Company admin",
    "当前套餐": "Your plan",
    "版本号": "Version",
    "封面": "Cover",
    "标签": "Tags",
    "简介": "Summary",
    "署名": "Credit",
    "作者署名": "Author credit",
    "源文件": "Source file",
    "或直接上传源文件": "Or upload the source file directly",
    "或直接上传封面": "Or upload the cover directly",
    "空间配额": "Storage quota",
    "已用空间": "Used storage",
    "账号状态": "Account status",
    "账号状态": "Account status",
    "占用": "Used",
    # ---- 复合词：先于其组成词被替换，避免「公共建筑节水」被「共」串掉这类问题 ----
    "企业展厅": "Showroom",
    "3D 数字展厅": "3D digital showroom",
    "数字展厅": "digital showroom",
    "素材市场": "Asset marketplace",
    "市场首页": "Marketplace home",
    "市场后台": "Marketplace admin",
    "成为素材提供者": "Become an asset provider",
    "成为提供者": "Become a provider",
    "我的背包": "My pack",
    "我的作品": "My works",
    "下载到我的背包": "Download to my pack",
    "查看 / 下载": "View / Download",
    "更新到最新版": "Update to latest",
    "授权白名单": "Whitelist",
    "尚未授权任何企业": "No company authorised yet",
    "尚无评分": "No ratings yet",
    "免费下载": "Free download",
    "需授权（白名单）": "Authorised (whitelist)",
    "仅自己可见": "Private",
    "次下载": "downloads",
    "已下载": "Downloaded",
    "平台官方": "Official",
    "提交审核": "Submit for review",
    "通过并上架": "Approve & publish",
    "加入白名单": "Add to whitelist",
    "移除授权": "Remove authorisation",
    "包含文件": "Files included",
    "挑选素材": "Browse assets",
    "评分最高": "Top rated",
    "热门（下载最多）": "Popular (most downloads)",
    "最新上架": "Newest",
    "3D 预览": "3D preview",
    "返回市场": "Back to marketplace",
    # ---- 市场分类 ----
    "基础造型": "Base forms",
    "墙壁与空间": "Walls & space",
    "人物与数字人": "Characters & avatars",
    "材质与贴图": "Materials & textures",
    "展具与陈列": "Fixtures & displays",
    # ---- 市场字段/按钮 ----
    "条目": "Items",
    "全部": "All",
    "搜索": "Search",
    "排序": "Sort",
    "标题": "Title",
    "示例": "Sample",
    "类型": "Type",
    "大小为": "Size",
    "大小": "Size",
    "作者": "Author",
    "评分": "Rating",
    "版本": "Version",
    "空间": "Storage",
    "下载": "Download",
    "授权": "Licence",
    "驳回": "Reject",
    "下架": "Unpublish",
    "发新版": "Release new version",
    "提交": "Submit",
    "角色": "Role",
    "登录名": "Login",
    "工作室 / 店铺名称": "Studio / shop name",
    "密码（6–12 位）": "Password (6–12 chars)",
    "账号 / 手机号": "Account / phone",
    "手机号（必填）": "Phone (required)",
    "企业管理员登录名（留空用手机号）": "Admin login (blank = use the phone)",
    "密码（留空=初始 123456）": "Password (blank = initial 123456)",
    "高级模板": "Premium template",
    "高级模板（用此模板新建展厅扣积分）": "Premium template (creating a showroom with it charges points)",
    "积分价": "Point price",
    "保存高级设置": "Save premium settings",
    # ---- 常见提示句 ----
    "请用企业账号登录后再下载。": "Sign in with a company account to download.",
    "该条目需要作者授权，请联系平台管理员。":
        "This item needs the author's authorisation — please ask the platform admin.",
    "当前套餐不含「市场下载」，请联系平台管理员升级。":
        "Your plan does not include marketplace downloads — ask the platform admin to upgrade.",
    "下载使用之后才可以评分。": "Download and use the item before rating it.",
    "登录并下载后即可评分。": "Sign in and download to rate this item.",
    "感谢评分！": "Thanks for rating!",
    "复制": "Copy",
    "全选": "Select all",
}

# 带数字的句式：先用词典之外的正则处理。
RULES = (
    (re.compile(r"(\d+) 家公开企业"), r"\1 public companies"),
    (re.compile(r"(\d+) 家企业开通 3D 展位"), r"\1 companies with 3D booths"),
    (re.compile(r"另有 (\d+) 家公开企业未开通 3D 展位"), r"\1 more public companies without a 3D booth"),
    (re.compile(r"共 (\d+) 家企业"), r"Total \1 companies"),
    (re.compile(r"漫游展位企业（(\d+) 家）"), r"Booths on the tour (\1)"),
    (re.compile(r"共 (\d+) 个分类展馆"), r"\1 pavilions"),
    (re.compile(r"(\d+) 个分类展馆 · 点击进入"), r"\1 pavilions · click to enter"),
    (re.compile(r"(\d+) 家"), r"\1 companies"),
    (re.compile(r"(\d+) 次下载"), r"\1 downloads"),
    (re.compile(r"扣 (\d+) 积分"), r"Costs \1 points"),
    (re.compile(r"(\d+) 人评分"), r"\1 ratings"),
    (re.compile(r"导出全部 GLB（(\d+) 个）"), r"Export all GLB (\1)"),
    # 欢迎语：名字在运行时被替换过，用正则兜住
    (re.compile(r"您好，欢迎来到我们的数字展厅！我是您的导购(.+?)。我可以带您参观，也可以为您介绍展品。"),
     r"Hello and welcome to our digital showroom! I am your guide, \1. "
     r"I can walk you through, or introduce the exhibits."),
    (re.compile(r"您好！我是(.+?)，欢迎光临。点我可以带您参观～"),
     r"Hello! I am \1, welcome. Tap me and I'll show you around."),
)

_SORTED = sorted(EN.items(), key=lambda kv: -len(kv[0]))


LOCKED = re.compile("\x01.*?\x02", re.S)


def _translate(html):
    for pattern, repl in RULES:
        html = pattern.sub(repl, html)
    for zh, en in _SORTED:
        if zh in html:
            html = html.replace(zh, en)
    return html


def render(html):
    """英文时按词典整页替换；企业自产的被锁内容一律原样保留（中文直接返回原串）。"""
    if not html:
        return html
    if "\x01" in html:
        parts, marks = LOCKED.split(html), LOCKED.findall(html)
        out = []
        for i, part in enumerate(parts):
            out.append(_translate(part) if lang() == "en" else part)
            if i < len(marks):
                out.append(marks[i])
        return "".join(out).replace("\x01", "").replace("\x02", "")
    return _translate(html) if lang() == "en" else html
