"""针对性行业门户：行业 -> 分类（3D 展览馆）-> 企业 -> 展厅。

公开部分是**只读**的：门户页、分类页、企业主页与白名单运行时资源对匿名访客开放；
企业上传的素材（/media/<id>）与编辑器（/scene/*）始终受会话保护。

默认什么都不公开：企业要在后台归类并勾选「发布到门户」，展厅要单独勾选「发布到门户」。
"""
import hashlib
import io
import json
import re
import base64
import secrets
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import hosts
import i18n
import terms
import metrics
import plans
import scene
import seo
import settings
import share
import ui
import domains

ROOT = Path(__file__).resolve().parent
escape = ui.escape
FONT_PATH = ROOT / "runtime" / "fonts" / "wqy-microhei.ttc"
BRAND = settings.brand(settings.load())
# 工作台在规范地址上；二级域名打开时「进入工作台」要跳回那里，不能让用户原地打转。
# 首页（/）默认进入行业门户 /portal，工作台固定走 /workbench。
WORKBENCH = ((settings.load()["server"]["origin"] or "").rstrip("/") + "/workbench") or "/workbench"


def context(origin="", root=""):
    """本次请求的门户上下文 -> (基地址, 根域)。

    两者都由调用方从**正在运行的服务**传入（规范地址 + `BASE_DOMAIN`），
    而不是重新读一遍配置——这样 sitemap 与 canonical 用的就是这台机器实际对外服务的地址。
    """
    values = settings.load()
    root = hosts.base_domain(root or values["server"]["base_domain"])
    origin = (origin or values["server"]["origin"] or "").rstrip("/")
    if not origin:
        return "", root
    return (f"{urlsplit(origin).scheme}://{root}" if root else origin), root


def public_base(origin="", root=""):
    return context(origin, root)[0]


def absolute(path, base=""):
    base = base or context()[0]
    return base + path if base else path


def company_canonical(db, company, base="", root=""):
    """企业页面的规范地址：有自己的域名就用它（自定义域名优先，其次二级域名），否则用门户里的企业页。

    同一家企业可能同时能从门户地址和自有域名访问，canonical 必须唯一，否则搜索引擎会判重复内容。
    """
    root = hosts.base_domain(root or settings.load()["server"]["base_domain"])
    row = db.execute("""select domain from company_domains where company=? and verified=1
                        order by domain limit 1""", (company,)).fetchone()
    if row:
        return f"https://{row['domain']}/"
    slug = db.execute("select slug from companies where id=?", (company,)).fetchone()
    if root and slug and slug[0]:
        return f"https://{slug[0]}.{root}/"
    return absolute(f"/portal/company/{company}", base)

SCHEMA = """
create table if not exists industries(
 id integer primary key autoincrement, name text unique not null,
 name_en text not null default '',
 sort integer not null default 0, enabled integer not null default 1);
create table if not exists categories(
 id integer primary key autoincrement, industry integer not null references industries on delete cascade,
 name text not null, name_en text not null default '', slug text unique not null,
 theme text not null default '#155679',
 sort integer not null default 0, enabled integer not null default 1, unique(industry,name));
create table if not exists scenarios(
 id integer primary key autoincrement, name text unique not null, name_en text not null default '',
 sort integer not null default 0, enabled integer not null default 1);
create table if not exists solutions(
 id integer primary key autoincrement, name text unique not null, name_en text not null default '',
 sort integer not null default 0, enabled integer not null default 1);
create table if not exists company_solutions(
 company integer not null references companies on delete cascade,
 solution integer not null references solutions on delete cascade, primary key(company,solution));
create table if not exists regions(
 id integer primary key autoincrement, parent integer references regions on delete cascade,
 name text not null, name_en text not null default '',
 level integer not null check(level between 1 and 3),
 sort integer not null default 0, unique(parent,name));
create table if not exists company_profiles(
 company integer primary key references companies on delete cascade,
 industry integer references industries, category integer references categories,
 region integer references regions, summary text not null default '',
 summary_en text not null default '', site text not null default '',
 phone text not null default '', contact text not null default '',
 portal integer not null default 0);
create table if not exists company_scenarios(
 company integer not null references companies on delete cascade,
 scenario integer not null references scenarios on delete cascade, primary key(company,scenario));
create table if not exists hall_portal(
 hall integer primary key references halls on delete cascade,
 published integer not null default 0, sort integer not null default 0);
create table if not exists portal_sections(
 key text primary key, title text not null, title_en text not null default '',
 sort integer not null default 0, enabled integer not null default 1);
create table if not exists portal_brand(
 slot text primary key, mime text not null, data blob not null,
 updated text not null default current_timestamp);
create table if not exists company_intro(
 company integer primary key references companies on delete cascade,
 motto text not null default '', motto_en text not null default '', color text not null default '',
 seconds integer not null default 5, enabled integer not null default 1,
 updated text not null default current_timestamp);
"""

# 一级行政区（省 / 自治区 / 直辖市 / 特别行政区）。市、区由后台按需补充。
PROVINCES = ("北京市", "天津市", "河北省", "山西省", "内蒙古自治区", "辽宁省", "吉林省", "黑龙江省",
             "上海市", "江苏省", "浙江省", "安徽省", "福建省", "江西省", "山东省", "河南省",
             "湖北省", "湖南省", "广东省", "广西壮族自治区", "海南省", "重庆市", "四川省",
             "贵州省", "云南省", "西藏自治区", "陕西省", "甘肃省", "青海省", "宁夏回族自治区",
             "新疆维吾尔自治区", "台湾省", "香港特别行政区", "澳门特别行政区")

# 门户首页（/portal）可配置的栏目：超级管理员可在 /portal-admin 改标题/文案、排序、停用。
# key 固定，title 对栏目而言是「标题」或「文案」；默认值保持原有首页文案与 DOM 钩子不变。
SECTION_DEFAULTS = (
    ("hero", "3D 展馆园区", 10, 1),
    ("overview", "展区总览", 20, 1),
    ("categories", "分类导航", 30, 1),
    ("solutions", "按解决方案浏览", 40, 1),
    ("wall", "企业 Logo 墙", 50, 1),
    ("slogan", "每一家企业，都值得被看见", 60, 1),
    ("hint", "拖动旋转 · 滚轮缩放 · 右键/Shift 拖动平移 · 点击建筑查看展区", 70, 1),
    ("controls", "园区控制按钮", 80, 1),
)
SECTION_KEYS = tuple(row[0] for row in SECTION_DEFAULTS)
# 后台字段说明：(名称, 用途提示)
SECTION_LABELS = {
    "hero": ("3D 展馆园区", "标题用作 3D 园区的无障碍说明；停用后首页只保留顶部品牌栏与下方栏目。"),
    "overview": ("展区总览", "右侧展区总览面板与「展区总览」按钮的标题；需同时启用 3D 展馆园区。"),
    "categories": ("分类导航", "分类胶囊行的标题与显示开关。"),
    "solutions": ("按解决方案浏览", "解决方案胶囊行的标题与显示开关。"),
    "wall": ("企业 Logo 墙", "Logo 墙入口行的标题与显示开关。"),
    "slogan": ("中央标语", "水滴广场旁的标语胶囊文案。"),
    "hint": ("操作提示", "3D 园区左下角的操作提示文案。"),
    "controls": ("园区控制按钮", "3D 园区右下角的回到总览 / 自动漫游 / 放大 / 缩小按钮组。"),
}

# 门户可以匿名加载的运行时资源。路径与引擎的相对引用对齐：3D 页面放在 /portal/hall/<id>，
# 引擎里的 new URL('../assets/…', document.baseURI) 会正好解析到 /portal/assets/…。
# runtime/ 下全是随程序发布的引擎与演示资源，不含任何企业数据。
PUBLIC_PREFIXES = ("/portal/assets/", "/portal/asset/")
KTX2_BRIDGE = "ktx2/build/three-bridge.js"

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,47}")
THEME = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
# 3D 展馆漫游一次最多排多少家展位；更多的企业仍列在页面下方的展位列表里。
TOUR_LIMIT = 60


class PortalError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


# ---------------------------------------------------------------- 迁移 -

L10N_COLUMNS = (
    ("companies", "name_en", "text not null default ''"),
    ("industries", "name_en", "text not null default ''"),
    ("categories", "name_en", "text not null default ''"),
    ("scenarios", "name_en", "text not null default ''"),
    ("solutions", "name_en", "text not null default ''"),
    ("regions", "name_en", "text not null default ''"),
    ("company_profiles", "summary_en", "text not null default ''"),
    ("company_intro", "motto_en", "text not null default ''"),
    ("portal_sections", "title_en", "text not null default ''"),
    ("company_profiles", "contact", "text not null default ''"),
)


def migrate(db):
    db.executescript(SCHEMA)
    # 多语言：老库补英文列（DDL 放在显式事务之前）
    for table, column, spec in L10N_COLUMNS:
        if column not in {r[1] for r in db.execute("pragma table_info(%s)" % table)}:
            db.execute("alter table %s add column %s %s" % (table, column, spec))
    db.execute("begin immediate")
    # 再用内置词表把已有中文数据补上英文（只填空，不覆盖后台改过的；必须在事务内写）
    terms.seed(db)
    if "link" not in {r[1] for r in db.execute("pragma table_info(categories)")}:
        db.execute("alter table categories add column link text not null default ''")
    if "sort" not in {r[1] for r in db.execute("pragma table_info(regions)")}:
        db.execute("alter table regions add column sort integer not null default 0")
    # 首页栏目的默认值只补缺不覆盖：后台改过的标题 / 排序 / 开关在迁移后保留。
    for key, title, sort, enabled in SECTION_DEFAULTS:
        db.execute("insert or ignore into portal_sections(key,title,sort,enabled) values(?,?,?,?)",
                   (key, title, sort, enabled))
    # parent 为 NULL 时 UNIQUE 不生效，所以一级地区要显式判重，避免重复迁移时插两遍。
    for name in PROVINCES:
        if not db.execute("select 1 from regions where parent is null and name=?", (name,)).fetchone():
            db.execute("insert into regions(parent,name,level) values(null,?,1)", (name,))


# ---------------------------------------------------------------- 查询 -

def industries(db, only_enabled=False):
    sql = "select * from industries" + (" where enabled=1" if only_enabled else "") + " order by sort, name"
    return db.execute(sql).fetchall()


def default_industry(db):
    """单行业门户：没有显式行业时，一律落到唯一 / 第一个启用的行业。

    行业表仍然保留（白标可做多行业），但门户界面不再暴露「行业」这一维，
    分类、企业归类都默认挂在节水产业这样的门户主行业上。
    """
    row = db.execute("select id from industries where enabled=1 order by sort, id limit 1").fetchone()
    if not row:
        row = db.execute("select id from industries order by sort, id limit 1").fetchone()
    return row[0] if row else None


def localized(row, *fields):
    """英文模式下把有值的 *_en 字段换成英文；中文模式原样返回（sqlite3.Row / dict 都能用）。"""
    if row is None or i18n.lang() != "en":
        return row
    data = dict(row)
    for field in fields:
        en = (data.get(field + "_en") or "").strip()
        if en:
            data[field] = en
    return data


def en_col(table, column):
    """英文模式下取 *_en（为空回退中文）；SQL 里用，例如拼接标签。"""
    if i18n.lang() == "en":
        return "coalesce(nullif(%s.%s_en,''), %s.%s)" % (table, column, table, column)
    return "%s.%s" % (table, column)


def localized_rows(rows, *fields):
    return [localized(row, *fields) for row in rows]


def categories(db, industry=None, only_enabled=False):
    where, params = [], []
    if industry:
        where.append("c.industry=?")
        params.append(industry)
    if only_enabled:
        where.append("c.enabled=1")
        where.append("i.enabled=1")
    sql = ("select c.*,i.name as industry_name from categories c join industries i on i.id=c.industry"
           + (" where " + " and ".join(where) if where else "")
           + " order by i.sort, i.name, c.sort, c.name")
    return localized_rows(db.execute(sql, params).fetchall(), "name", "industry_name")


def category_by_slug(db, slug):
    return localized(db.execute("""select c.*,i.name as industry_name from categories c
                         join industries i on i.id=c.industry where c.slug=?""", (slug,)).fetchone(),
                     "name", "industry_name")


def scenarios(db, only_enabled=False):
    sql = "select * from scenarios" + (" where enabled=1" if only_enabled else "") + " order by sort, name"
    return localized_rows(db.execute(sql).fetchall(), "name")


def solutions(db, only_enabled=False):
    sql = "select * from solutions" + (" where enabled=1" if only_enabled else "") + " order by sort, name"
    return localized_rows(db.execute(sql).fetchall(), "name")


def save_solution(db, name, sort=0, enabled=True, ident=None, name_en=None):
    if name_en is None:
        name_en = terms.lookup(name)   # 未填英文时按内置词表自动补（词表没有就不动）
    if ident:
        if name_en is None:
            db.execute("update solutions set name=?,sort=?,enabled=? where id=?",
                       (name, sort, int(enabled), ident))
        else:
            db.execute("update solutions set name=?,name_en=?,sort=?,enabled=? where id=?",
                       (name, name_en, sort, int(enabled), ident))
        return ident
    return db.execute("insert into solutions(name,name_en,sort,enabled) values(?,?,?,?)",
                      (name, (name_en or ""), sort, int(enabled))).lastrowid


def section_map(db):
    """首页栏目配置：数据库值优先，缺失的键回落到默认值（按 sort, key 排序）。"""
    out = {}
    for row in localized_rows(db.execute("select key,title,title_en,sort,enabled from portal_sections "
                                         "order by sort,key").fetchall(), "title"):
        out[row["key"]] = {"key": row["key"], "title": row["title"],
                           "title_en": row["title_en"] or "",
                           "sort": int(row["sort"]), "enabled": bool(row["enabled"])}
    for key, title, sort, enabled in SECTION_DEFAULTS:
        out.setdefault(key, {"key": key, "title": title, "title_en": "",
                             "sort": sort, "enabled": bool(enabled)})
    return out


def sections(db):
    """首页栏目标题：英文模式取 title_en（为空回退中文）。"""
    return sorted(section_map(db).values(), key=lambda s: (s["sort"], s["key"]))


def save_section(db, key, title, sort, enabled, title_en=None):
    if title_en is None:
        title_en = terms.lookup(title)
    if key not in SECTION_KEYS:
        raise PortalError(400, "栏目不存在。")
    cur = db.execute("update portal_sections set title=?,sort=?,enabled=? where key=?",
                     (title, int(sort), int(bool(enabled)), key))
    if cur.rowcount == 0:
        db.execute("insert into portal_sections(key,title,sort,enabled) values(?,?,?,?)",
                   (key, title, int(sort), int(bool(enabled))))


BRAND_SLOTS = ("logo", "logo-dark")


def portal_logo(db, slot="logo"):
    """门户上传的品牌图 -> (mime, bytes)，没有则 None。slot: logo（深色底）/ logo-dark（白色底）。"""
    row = db.execute("select mime,data from portal_brand where slot=?", (slot,)).fetchone()
    return (row["mime"], row["data"]) if row and row["data"] else None


def save_portal_logo(db, data, mime="image/png", slot="logo"):
    db.execute("""insert into portal_brand(slot,mime,data,updated) values(?,?,?,current_timestamp)
                  on conflict(slot) do update set mime=excluded.mime, data=excluded.data,
                  updated=current_timestamp""", (slot, mime, data))


def clear_portal_logo(db, slot="logo"):
    db.execute("delete from portal_brand where slot=?", (slot,))


def _svg_ok(text):
    """只接受不含脚本/外链的 SVG：品牌图会公开提供，必须挡掉 XSS 与外链追踪。"""
    low = text.lower()
    bad = ("<script", "<foreignobject", "<iframe", "<embed", "<object", "javascript:",
           "<!entity", "onload=", "onerror=", "onclick=", "xlink:href", "href=\"http", "href='http")
    return not any(token in low for token in bad) and "<svg" in low


def _brand_ext(mime):
    return "svg" if mime == "image/svg+xml" else "png"


def brand_url(db, slot="logo"):
    row = portal_logo(db, slot)
    return f"/portal/brand/{slot}.{_brand_ext(row[0])}" if row else ""


def _brand_html(db):
    """门户首页左上角：上传了 Logo 就用图片（这里是明亮 3D 背景，只用深色版），否则文字。"""
    light = brand_url(db, "logo") or brand_url(db, "logo-dark")
    if not light:
        return f'<div class="hero-brand"><i></i><span>{escape(BRAND["product_name"])}</span></div>'
    return (f'<div class="hero-brand logo"><img src="{escape(light)}" '
            f'alt="{escape(BRAND["product_name"])}"></div>')


def _multipart_file(body, boundary):
    """从 multipart 表单里取第一个 file part（Logo 上传只需一个文件）。"""
    delim = b"--" + boundary
    for part in body.split(delim):
        if not part or part in (b"--", b"--\r\n"):
            continue
        head, sep, content = part.partition(b"\r\n\r\n")
        if not sep:
            continue
        if b'name="logo"' not in head.lower():
            continue
        if content.endswith(b"\r\n"):
            content = content[:-2]
        return content
    return None


def upload_brand(h, db, user, slot="logo"):
    """平台管理员上传门户品牌图：PNG/JPEG/WebP/SVG，≤ 2 MiB。slot: logo / logo-dark。"""
    if not user or user["role"] != "platform":
        raise PortalError(403, "仅平台管理员可配置门户品牌。")
    if slot not in BRAND_SLOTS:
        raise PortalError(404, "页面不存在。")
    ctype = h.headers.get("Content-Type", "")
    size = h.headers.get("Content-Length", "")
    if "multipart/form-data" not in ctype.lower():
        raise PortalError(400, "请通过门户品牌表单上传 Logo。")
    if not re.fullmatch(r"\d{1,9}", size) or not 1 <= int(size) <= 2 * 1024 * 1024:
        raise PortalError(413, "Logo 文件需在 2 MiB 以内。")
    body = h.read_body(int(size))
    if len(body) != int(size):
        raise PortalError(400, "上传未完成。")
    match = re.search(r'boundary="?([0-9A-Za-z\'()+_,\-./:=? ]+)"?', ctype)
    if not match:
        raise PortalError(400, "上传格式不正确。")
    data = _multipart_file(body, match.group(1).encode())
    if not data:
        raise PortalError(400, "请选择要上传的 Logo 图片。")
    head = data[:1024].lstrip()
    if head[:4] == b"<svg" or head[:5] == b"<?xml":
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise PortalError(400, "SVG 需为 UTF-8 编码。") from None
        if not _svg_ok(text):
            raise PortalError(400, "SVG 含不允许的脚本或外部引用，请改用无脚本的纯矢量/位图。")
        save_portal_logo(db, data, "image/svg+xml", slot)
    else:
        save_portal_logo(db, scene.png_logo(data), "image/png", slot)


def bilingual_of(db, company):
    """企业当前的（中/英）资料，用于表单预填。"""
    return db.execute("""select c.name as name, coalesce(c.name_en,'') as name_en,
                                coalesce(p.summary,'') as summary, coalesce(p.summary_en,'') as summary_en,
                                coalesce(i.motto,'') as motto, coalesce(i.motto_en,'') as motto_en
                         from companies c
                         left join company_profiles p on p.company=c.id
                         left join company_intro i on i.company=c.id
                         where c.id=? and c.id>0""", (company,)).fetchone()


def save_bilingual(db, company, name_en="", summary_en="", motto_en="", *, only_if_given=False):
    """保存企业英文资料（英文名 / 英文简介 / 片头英文口号）。留空则英文模式回退中文。

    `only_if_given=True`：平台后台的批量表单用——只写提交了的，空着保持原值。
    """
    if not db.execute("select 1 from companies where id=? and id>0", (company,)).fetchone():
        raise PortalError(404, "企业不存在。")
    name_en, summary_en, motto_en = name_en.strip(), summary_en.strip(), motto_en.strip()
    if len(name_en) > 120:
        raise PortalError(400, "英文名称请控制在 120 字以内。")
    if len(summary_en) > 600:
        raise PortalError(400, "英文简介请控制在 600 字以内。")
    if len(motto_en) > 60:
        raise PortalError(400, "英文口号请控制在 60 字以内。")
    if name_en or not only_if_given:
        db.execute("update companies set name_en=? where id=?", (name_en, company))
    if summary_en or not only_if_given:
        db.execute("""insert into company_profiles(company,summary_en) values(?,?)
                      on conflict(company) do update set summary_en=excluded.summary_en""",
                   (company, summary_en))
    if motto_en or not only_if_given:
        db.execute("""insert into company_intro(company,motto_en,updated) values(?,?,current_timestamp)
                      on conflict(company) do update set motto_en=excluded.motto_en,
                      updated=current_timestamp""", (company, motto_en))


def set_solutions(db, company, ids):
    db.execute("delete from company_solutions where company=?", (company,))
    for sid in sorted({int(i) for i in ids}):
        if db.execute("select 1 from solutions where id=?", (sid,)).fetchone():
            db.execute("insert into company_solutions(company,solution) values(?,?)", (company, sid))


def company_solutions(db, company):
    return [r[0] for r in db.execute("select solution from company_solutions where company=?", (company,))]


# ------------------------------------------------- 企业 Logo（Logo 墙用）-

_MONOGRAM = {}
# 没有上传 Logo 时的首字底色（都够深，白字清晰）
MONOGRAM_COLORS = ("#155679", "#0f6e5c", "#8a5a12", "#7a2f4f", "#2f5aa8",
                   "#4b6b2f", "#6b4b8a", "#1f6b8a", "#8a3b2f", "#3f5b8a")


def logo_bytes(db, company):
    """企业形象墙的 Logo：优先线上版，其次草稿；都没有则 None。"""
    for version in ("live", None):
        sql = """select m.data from placements p join media m on m.id=p.asset
                 where p.slot='logo' and p.hall in (select id from halls where company=?)"""
        params = [company]
        if version:
            sql += " and p.version=?"
            params.append(version)
        else:
            sql += " and p.version<>'live'"
        sql += " limit 1"
        row = db.execute(sql, params).fetchone()
        if row and row[0]:
            return row[0]
    return None


def monogram_bytes(name, color, size=256):
    """没 Logo 时的首字方块：中性浅底 + 深色字，只留一圈企业主题色做点缀。"""
    key = ((name or "?")[:1], color, size)
    if key in _MONOGRAM:
        return _MONOGRAM[key]
    from PIL import Image, ImageDraw, ImageFont
    raw = color.lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    accent = tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    image = Image.new("RGB", (size, size), (241, 244, 249))
    draw = ImageDraw.Draw(image)
    char = (name or "?").strip()[:1] or "?"
    font = None
    if FONT_PATH.is_file():
        try:
            font = ImageFont.truetype(str(FONT_PATH), int(size * 0.4))
        except OSError:
            font = None
    if font is not None:
        box = draw.textbbox((0, 0), char, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
                  char, font=font, fill=(44, 61, 104))
    pad = max(1, size // 22)
    draw.rounded_rectangle([pad, pad, size - pad, size - pad],
                           radius=max(2, size // 9), outline=accent, width=max(1, size // 48))
    data = io.BytesIO()
    image.save(data, "PNG")
    _MONOGRAM[key] = payload = data.getvalue()
    return payload


def brand_logo(db, company):
    """Logo 墙用的方形图：企业上传的 Logo，或按名字生成的首字方块。

    只缓存生成出来的首字方块（按「首字 + 颜色」做内容寻址），上传的 Logo 每次现查，
    这样企业换了 Logo 立刻生效。
    """
    row = db.execute("select name,name_en from companies where id=?", (company,)).fetchone()
    # localized 在英文模式下返回 dict，中文模式返回 sqlite3.Row：两种都按字段名取值。
    name = localized(row, "name")["name"] if row else ""
    data = logo_bytes(db, company)
    if data:
        return data, "image/png"
    theme = None
    prof = profile(db, company)
    if prof and prof["category"]:
        cat = db.execute("select theme from categories where id=?", (prof["category"],)).fetchone()
        theme = cat[0] if cat else None
    color = theme if theme and THEME.fullmatch(theme) else \
        MONOGRAM_COLORS[sum(name.encode("utf-8")) % len(MONOGRAM_COLORS)]
    return monogram_bytes(name, color), "image/png"


def regions(db, level=None, parent=None):
    where, params = [], []
    if level:
        where.append("level=?")
        params.append(level)
    if parent is not None:
        where.append("parent=?")
        params.append(parent)
    sql = ("select * from regions"
           + (" where " + " and ".join(where) if where else "")
           + " order by sort, name")
    return localized_rows(db.execute(sql, params).fetchall(), "name")


def region_tree(db):
    """Flat list with a depth prefix, ready for one <select>.

    `sort < 0` 的地区是「置顶项」：排在最前，并用完整路径显示（如 江苏省 / 无锡市 / 宜兴市），
    方便行业客户快速选中自家所在地；其余地区仍按 sort、名称走三级缩进树。
    """
    out = []
    pinned = [r["id"] for r in db.execute("select id from regions where sort<0 order by sort, name")]
    for rid in pinned:
        out.append({"id": rid, "label": region_label(db, rid), "level": 3})

    def walk(parent, depth):
        for row in db.execute("select * from regions where parent is ? order by sort, name",
                              (parent,)):
            if row["id"] not in pinned:
                out.append({"id": row["id"],
                            "label": ("　" * depth) + localized(row, "name")["name"],
                            "level": row["level"]})
            walk(row["id"], depth + 1)

    walk(None, 0)
    return out


def region_label(db, rid):
    names = []
    while rid:
        row = db.execute("select parent,name,name_en from regions where id=?", (rid,)).fetchone()
        if not row:
            break
        names.append(localized(row, "name")["name"])
        rid = row["parent"]
    return " / ".join(reversed(names))


def descendant_ids(db, rid):
    """The region itself plus every descendant (三级树，最多三层)."""
    ids, frontier = [int(rid)], [int(rid)]
    while frontier:
        marks = ",".join("?" * len(frontier))
        rows = db.execute(f"select id from regions where parent in ({marks})", frontier).fetchall()
        frontier = [r[0] for r in rows]
        ids += frontier
    return ids


def profile(db, company):
    return localized(db.execute("select * from company_profiles where company=?", (company,)).fetchone(),
                     "summary")


def company_scenarios(db, company):
    return [r[0] for r in db.execute("select scenario from company_scenarios where company=?", (company,))]


def hall_published(db, hall):
    row = db.execute("select published from hall_portal where hall=?", (hall,)).fetchone()
    return bool(row and row[0])


def published_halls(db, company):
    return db.execute("""select h.id,h.name from halls h join hall_portal hp on hp.hall=h.id
                         join hall_state s on s.hall=h.id
                         where h.company=? and hp.published=1 and s.live_revision is not null
                         order by hp.sort, h.name""", (company,)).fetchall()


def live_halls(db, company):
    """A tenant's own live halls, regardless of the portal publishing switch."""
    return db.execute("""select h.id,h.name from halls h join hall_state s on s.hall=h.id
                         where h.company=? and s.live_revision is not null order by h.id""",
                      (company,)).fetchall()


def search(db, q="", industry="", category="", scenario="", solution="", region="", limit=80):
    """Only companies with an enabled profile that is published to the portal."""
    clauses = ["c.enabled=1", "p.portal=1"]
    params = [int(scenario) if scenario else -1]
    if q:
        clauses.append("(c.name like ? or p.summary like ?)")
        params += [f"%{q}%", f"%{q}%"]
    if industry:
        clauses.append("p.industry=?")
        params.append(int(industry))
    if category:
        clauses.append("p.category=?")
        params.append(int(category))
    if scenario:
        clauses.append("exists(select 1 from company_scenarios cs where cs.company=c.id and cs.scenario=?)")
        params.append(int(scenario))
    if solution:
        clauses.append("exists(select 1 from company_solutions cs where cs.company=c.id and cs.solution=?)")
        params.append(int(solution))
    if region:
        ids = descendant_ids(db, region) or [-1]
        clauses.append("p.region in (" + ",".join("?" * len(ids)) + ")")
        params += ids
    sql = ("select c.id,c.name,c.name_en,p.summary,p.summary_en,p.site,p.phone,p.industry,p.category,p.region,"
           "(select theme from categories where id=p.category) as theme,"
           "(select group_concat(" + en_col("s", "name") + ",'、') from company_scenarios cs "
           "join scenarios s on s.id=cs.scenario where cs.company=c.id) as scenario_names,"
           "(select group_concat(" + en_col("s", "name") + ",'、') from company_solutions cs "
           "join solutions s on s.id=cs.solution"
           " where cs.company=c.id) as solution_names,"
           "(select count(*) from company_scenarios cs where cs.company=c.id and cs.scenario=?) as hits,"
           "(select count(*) from halls h join hall_portal hp on hp.hall=h.id join hall_state st on st.hall=h.id"
           " where h.company=c.id and hp.published=1 and st.live_revision is not null) as halls "
           "from companies c join company_profiles p on p.company=c.id where "
           + " and ".join(clauses) + " order by hits desc, c.name limit ?")
    params.append(max(1, min(int(limit), 200)))
    return localized_rows(db.execute(sql, params).fetchall(), "name", "summary")


def tour_booths(db, category):
    """可以进分类 3D 展馆漫游的企业：公开到门户，且当前套餐含 `tour` 功能。

    未分配套餐的企业按既有规则不受限，因此默认部署与演示里所有公开企业都有展位；
    只有明确分配了不含 `tour` 的套餐（试用 / 基础）才会被拦在 3D 场景之外。
    """
    rows = search(db, category=category, limit=200)
    return [r for r in rows if plans.allows(db, r["id"], "tour")]


def tour_slugs(db):
    """至少有 1 家企业开通 3D 展位的已启用分类 slug（入口页给直进按钮）。"""
    cats = {r["id"]: r["slug"] for r in db.execute(
        """select c.id,c.slug from categories c join industries i on i.id=c.industry
           where c.enabled=1 and i.enabled=1""")}
    rows = db.execute("""select c.id,p.category from companies c
                         join company_profiles p on p.company=c.id
                         where c.enabled=1 and p.portal=1 and p.category is not null""").fetchall()
    return {cats[r["category"]] for r in rows
            if r["category"] in cats and plans.allows(db, r["id"], "tour")}


# ---------------------------------------------------------------- 写入 -

def save_industry(db, name, sort=0, enabled=True, ident=None, name_en=None):
    if name_en is None:
        name_en = terms.lookup(name)   # 未填英文时按内置词表自动补（词表没有就不动）
    if ident:
        if name_en is None:
            db.execute("update industries set name=?,sort=?,enabled=? where id=?",
                       (name, sort, int(enabled), ident))
        else:
            db.execute("update industries set name=?,name_en=?,sort=?,enabled=? where id=?",
                       (name, name_en, sort, int(enabled), ident))
        return ident
    return db.execute("insert into industries(name,name_en,sort,enabled) values(?,?,?,?)",
                      (name, (name_en or ""), sort, int(enabled))).lastrowid


def save_category(db, industry, name, slug, theme, sort=0, enabled=True, ident=None, link="",
                  name_en=None):
    if name_en is None:
        name_en = terms.lookup(name)   # 未填英文时按内置词表自动补（词表没有就不动）
    if not industry:
        # 单行业门户：界面不再选行业，分类默认挂在门户主行业上。
        industry = default_industry(db)
        if not industry:
            raise PortalError(400, "请先在后台配置门户行业。")
    if ident:
        db.execute("""update categories set industry=?,name=?,slug=?,theme=?,sort=?,enabled=?,link=?
                      where id=?""",
                   (industry, name, slug, theme, sort, int(enabled), link, ident))
        if name_en is not None:
            db.execute("update categories set name_en=? where id=?", (name_en, ident))
        return ident
    ident = db.execute("""insert into categories(industry,name,slug,theme,sort,enabled,link)
                          values(?,?,?,?,?,?,?)""",
                       (industry, name, slug, theme, sort, int(enabled), link)).lastrowid
    if name_en is not None:
        db.execute("update categories set name_en=? where id=?", (name_en, ident))
    return ident


def save_scenario(db, name, sort=0, enabled=True, ident=None, name_en=None):
    if name_en is None:
        name_en = terms.lookup(name)   # 未填英文时按内置词表自动补（词表没有就不动）
    if ident:
        if name_en is None:
            db.execute("update scenarios set name=?,sort=?,enabled=? where id=?",
                       (name, sort, int(enabled), ident))
        else:
            db.execute("update scenarios set name=?,name_en=?,sort=?,enabled=? where id=?",
                       (name, name_en, sort, int(enabled), ident))
        return ident
    return db.execute("insert into scenarios(name,name_en,sort,enabled) values(?,?,?,?)",
                      (name, (name_en or ""), sort, int(enabled))).lastrowid


def add_region(db, name, parent=None, sort=0, name_en=None):
    if name_en is None:
        name_en = terms.lookup(name)
    if parent:
        row = db.execute("select level from regions where id=?", (parent,)).fetchone()
        if not row:
            raise PortalError(400, "上级地区不存在。")
        level = row[0] + 1
        if level > 3:
            raise PortalError(400, "地区最多三级。")
    else:
        level = 1
    return db.execute("insert into regions(parent,name,name_en,level,sort) values(?,?,?,?,?)",
                      (parent, name, (name_en or ""), level, int(sort))).lastrowid


def save_profile(db, company, industry, category, region, summary, site, phone, portal,
                 contact=None):
    """Never let a company point at another company's category/industry."""
    if not db.execute("select 1 from companies where id=? and id>0", (company,)).fetchone():
        raise PortalError(404, "企业不存在。")
    if category:
        row = db.execute("select industry from categories where id=?", (category,)).fetchone()
        if not row:
            raise PortalError(400, "分类不存在。")
        if industry and row[0] != industry:
            raise PortalError(400, "分类与所选行业不一致。")
        industry = row[0]
    for label, value in (("站点", site), ("电话", phone)):
        if len(value) > 120:
            raise PortalError(400, f"{label}过长。")
    if contact is not None and len((contact or "").strip()) > 40:
        raise PortalError(400, "联系人请控制在 40 字以内。")
    if len(summary) > 600:
        raise PortalError(400, "企业简介请控制在 600 字以内。")
    db.execute("""insert into company_profiles(company,industry,category,region,summary,site,phone,portal)
                  values(?,?,?,?,?,?,?,?) on conflict(company) do update set industry=excluded.industry,
                  category=excluded.category,region=excluded.region,summary=excluded.summary,
                  site=excluded.site,phone=excluded.phone,portal=excluded.portal""",
               (company, industry or None, category or None, region or None, summary, site, phone, int(portal)))
    if contact is not None:
        # 联系人：企业自产内容（不参与翻译），平台可在「企业资料」里补全
        db.execute("update company_profiles set contact=? where company=?",
                   ((contact or "").strip(), company))


def set_scenarios(db, company, ids):
    db.execute("delete from company_scenarios where company=?", (company,))
    for sid in sorted({int(i) for i in ids}):
        if db.execute("select 1 from scenarios where id=?", (sid,)).fetchone():
            db.execute("insert into company_scenarios(company,scenario) values(?,?)", (company, sid))


def set_hall_portal(db, hall, published):
    db.execute("""insert into hall_portal(hall,published) values(?,?)
                  on conflict(hall) do update set published=excluded.published""",
               (hall, int(published)))


DEMO_INDUSTRIES = (("智能装备", (("数控机床", "cnc"), ("工业机器人", "robot"), ("视觉检测", "vision"))),
                   ("绿色建材", (("装配式构件", "prefab"), ("节能门窗", "window"))))
DEMO_SCENARIOS = ("汽车产线", "3C 电子", "仓储物流", "新能源", "公共建筑")
DEMO_SOLUTIONS = ("整线交付", "备件服务", "改造升级", "视觉方案", "工程交付")


def load_demo(db):
    """示例数据：只为试用 3D 效果，可在后台逐个删除。"""
    for sort, (name, cats) in enumerate(DEMO_INDUSTRIES):
        row = db.execute("select id from industries where name=?", (name,)).fetchone()
        iid = row[0] if row else save_industry(db, name, sort)
        for index, (cname, slug) in enumerate(cats):
            if not db.execute("select 1 from categories where slug=?", (slug,)).fetchone():
                save_category(db, iid, cname, slug, "#155679", index)
    for sort, name in enumerate(DEMO_SCENARIOS):
        if not db.execute("select 1 from scenarios where name=?", (name,)).fetchone():
            save_scenario(db, name, sort)
    for sort, name in enumerate(DEMO_SOLUTIONS):
        if not db.execute("select 1 from solutions where name=?", (name,)).fetchone():
            save_solution(db, name, sort)
    return True


# -------------------------------------------------------- 白名单资源 -

def public_rel(path):
    """The runtime-relative path behind /portal/assets/<rel>, or None."""
    for prefix in PUBLIC_PREFIXES:
        if path.startswith(prefix):
            rel = path[len(prefix):]
            break
    else:
        return None
    if not rel or rel.startswith("/") or "\\" in rel or ".." in rel.split("/"):
        return None
    return rel


def public_asset_path(path):
    """Map a portal asset URL to a served runtime file, or None when not whitelisted.

    Whitelisting is by existence inside runtime/: the engine, HDRI samples, KTX2 decoders
    and the bundled demo props. Tenant uploads live in media blobs and are never here.
    """
    rel = public_rel(path)
    if rel is None or rel == KTX2_BRIDGE:
        return None
    return scene.ASSETS.get("/assets/" + rel)


def static(h, path):
    """Anonymous: the portal's own modules and the runtime files the scene needs."""
    if path in ("/portal.js", "/portal/tour.js", "/portal/theme.js"):
        name = {"/portal.js": "portal.mjs", "/portal/tour.js": "tour.mjs",
                "/portal/theme.js": "theme.mjs"}[path]
        return scene.send(h, (ROOT / name).read_bytes(), "text/javascript", cache="no-store")
    rel = public_rel(path)
    if rel is None:
        raise PortalError(404, "资源不存在。")
    if rel == KTX2_BRIDGE:
        # Not a file on disk: the bridge is generated so KTX2Loader reuses the renderer's classes.
        raw = scene.ktx2_three_bridge()
        return scene.send(h, raw, "text/javascript", cache="public, max-age=604800")
    if scene.ASSETS.get("/assets/" + rel) is None:
        raise PortalError(404, "资源不存在。")
    raw, etag, packed, suffix = scene.static_asset("/assets/" + rel)
    mime = {".js": "text/javascript", ".json": "application/json",
            ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
            ".webp": "image/webp"}.get(suffix, "application/octet-stream")
    # Emscripten needs dynamic bindings inside the fixed Basis decoder worker.
    policy = "default-src 'none'; script-src 'self' 'unsafe-eval'" if rel.endswith("/scene-worker.js") else None
    return scene.send(h, raw, mime, policy, cache="public, max-age=604800", etag=etag, packed=packed or False)


# ------------------------------------------------------------ 页面 -

def _query(path):
    raw = path.split("?", 1)[1] if "?" in path else ""
    try:
        return {k: v[0] for k, v in parse_qs(raw, max_num_fields=24).items()}
    except ValueError:
        return {}


def _search_form(db, action, state, lock_solution=None):
    def pick(name, label, options, current):
        body = "".join(f'<option value="{value}"{" selected" if str(value) == str(current) else ""}>'
                       f'{escape(label)}</option>' for value, label in options)
        return f'<label>{escape(label)}<select name="{name}">{body}</select></label>'

    scenarios_options = [("", "全部场景")] + [(r["id"], r["name"]) for r in scenarios(db, True)]
    solutions_options = [("", "全部解决方案")] + [(r["id"], r["name"]) for r in solutions(db, True)]
    regions_options = [("", "全部地区")] + [(r["id"], r["label"]) for r in region_tree(db)]
    if lock_solution is not None:
        # 专题页固定在这个解决方案下：不再提供切换下拉，避免同页出现相互矛盾的结果。
        solution_field = f'<input type="hidden" name="solution" value="{int(lock_solution)}">'
    else:
        solution_field = pick("solution", "解决方案", solutions_options, state.get("solution", ""))
    # data-autofilter：任一条件下拉一旦改变就立刻筛选（关键词输入也会自动提交），
    # 不用再点「筛选」按钮；按钮保留给键盘用户与不支持 JS 的环境。
    return ('<form method="get" action="' + escape(action) + '" class="toolbar" data-autofilter>'
            '<label>名称或关键词<input name="q" value="' + escape(state.get("q", "")) + '"></label>'
            + pick("scenario", "场景", scenarios_options, state.get("scenario", ""))
            + solution_field
            + pick("region", "地区", regions_options, state.get("region", ""))
            + ui.select("category", "分类",
                        "".join(f'<option value="{r["id"]}"'
                                f'{" selected" if str(r["id"]) == str(state.get("category", "")) else ""}>'
                                f'{escape(r["name"])}</option>'
                                for r in categories(db, only_enabled=True)),
                        required=False)
            + "<button>筛选</button></form>")


def _monogram(name, theme=""):
    """企业卡片上的主题色首字徽章；没有合法主题色时用品牌色。"""
    ch = next((c for c in str(name or "").strip() if not c.isspace()), "?")
    color = theme if theme and THEME.fullmatch(theme) else BRAND["theme_color"]
    return f'<span class="mono" style="--mono:{escape(color)}" aria-hidden="true">{escape(ch.upper())}</span>'


def _company_cards(db, rows):
    cards = []
    for row in rows:
        bits = []
        if row["region"]:
            bits.append(escape(region_label(db, row["region"])))
        if row["scenario_names"]:
            bits.append(escape(row["scenario_names"]))
        level = ui.pill("已发布展厅") if row["halls"] else ""
        cards.append(ui.card(
            f'<div class="card-head">{_monogram(row["name"], row["theme"] if "theme" in row.keys() else "")}'
            f'<div><b>{ui.user_text(row["name"])}</b> {level}</div></div>'
            + (f'<p>{ui.user_text(row["summary"])}</p>' if row["summary"] else "")
            + (f'<p class="muted">{" · ".join(bits)}</p>' if bits else "")
            + ui.actions(ui.btn("查看企业", f'/portal/company/{row["id"]}', ghost=True))))
    return cards


_THEME_SVG = {
    "sun": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
           'stroke-linecap="round"><circle cx="12" cy="12" r="4.2"/>'
           '<path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6'
           'M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6"/></svg>',
    "moon": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round" stroke-linejoin="round">'
            '<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4a8.5 8.5 0 1 0 10.5 10.5z"/></svg>',
}


def theme_button(cls="btn ghost"):
    """浅色 / 深色 / 跟随系统 切换按钮（由 /portal/theme.js 接管）。"""
    return ('<button type="button" class="' + escape(cls) + ' theme-toggle" data-theme-toggle '
            'aria-label="切换主题" title="切换主题">'
            '<span class="t-sun">' + _THEME_SVG["sun"] + '</span>'
            '<span class="t-moon">' + _THEME_SVG["moon"] + '</span>'
            '<span class="theme-label">跟随系统</span></button>')


def _nav(user):
    """A signed-in visitor always gets a way back to the workbench (canonical host)."""
    items = [ui.btn("进入工作台", WORKBENCH, ghost=True)] if user else []
    items.append(theme_button())
    items.append(i18n.button())
    return ui.actions(*items)


def _company_view(db, row, prof, user=None, back="/portal", base="", root="", standalone=False):
    """Shared body for an enterprise page: the directory version and its own subdomain both use it.

    `standalone=True` is the enterprise's own domain: no industry-portal links and
    its live halls are listed even when they are not published to the portal.
    """
    bits = []
    if prof and prof["region"]:
        bits.append("地区：" + region_label(db, prof["region"]))
    if prof and prof["site"]:
        bits.append("网址：" + prof["site"])
    if prof and prof["phone"]:
        bits.append("电话：" + prof["phone"])
    names = [r[0] for r in db.execute("""select s.name from company_scenarios cs join scenarios s on s.id=cs.scenario
                                         where cs.company=? order by s.sort,s.name""", (row["id"],))]
    sols = db.execute("""select s.id,s.name from company_solutions cs join solutions s on s.id=cs.solution
                         where cs.company=? order by s.sort,s.name""", (row["id"],)).fetchall()
    cat = None
    if prof and prof["category"]:
        cat = localized(db.execute("select name,name_en,slug from categories where id=?",
                                   (prof["category"],)).fetchone(), "name")
    halls = live_halls(db, row["id"]) if standalone else published_halls(db, row["id"])
    summary = (f'<p>{ui.user_text(prof["summary"])}</p>' if prof and prof["summary"]
               else ui.hint("这家企业还没有填写简介。"))
    tags = ""
    if names:
        tags += ('<p class="pills"><span class="muted">应用场景：</span>'
                 + "".join(ui.pill(n) for n in names) + "</p>")
    if sols:
        if standalone:
            tags += ('<p class="pills"><span class="muted">解决方案：</span>'
                     + "".join(ui.pill(s["name"]) for s in sols) + "</p>")
        else:
            tags += ('<p class="pills"><span class="muted">解决方案：</span>'
                     + "".join(f'<a class="pill" href="/portal/solution/{s["id"]}">{escape(s["name"])}</a>'
                               for s in sols) + "</p>")
    cat_action = "" if standalone or not cat else ui.actions(
        ui.btn(f'所在分类：{cat["name"]}', f'/portal/c/{cat["slug"]}', ghost=True))
    body = (ui.page_header(row["name"], _nav(user), brand_href="/portal")
            + ui.section("关于我们", summary
                         + (f'<p class="muted">{" · ".join(escape(b) for b in bits)}</p>' if bits else "")
                         + tags + cat_action,
                         cls="lead")
            + ui.section("展厅",
                         ui.grid([ui.card(f'<b>{ui.user_text(h["name"])}</b>'
                                          + ui.actions(ui.btn("进入 3D 展厅", f'/portal/intro/{h["id"]}'),
                                                       ui.btn("跳过片头", f'/portal/hall/{h["id"]}', ghost=True)))
                                  for h in halls], 3) if halls
                         else ui.hint("这家企业暂未公开展厅。")))
    if back != "/portal":
        body += ui.actions(ui.btn("浏览行业门户", "/portal", ghost=True))
    # 结构化数据：企业本体 + 展厅清单，让搜索引擎把企业当实体收录
    region_names = region_label(db, prof["region"]).split(" / ") if prof and prof["region"] else []
    url = company_canonical(db, row["id"], base, root)
    description = (prof["summary"] if prof and prof["summary"]
                   else f'{row["name"]} 的线上展厅与企业介绍。')
    blocks = [seo.organization(row["name"], url, description=description,
                              phone=(prof["phone"] if prof else ""),
                              site=(prof["site"] if prof else ""),
                              region=region_names)]
    if halls:
        blocks.append(seo.item_list([(h["name"], absolute(f'/portal/hall/{h["id"]}', base))
                                     for h in halls]))
    # 只有已发布到门户的企业才出企业专属分享图（接口同样只放行公开企业，避免泄露私有信息）
    image = absolute(f'/portal/share/company/{row["id"]}.png', base) if prof and prof["portal"] \
        else absolute("/portal/share/portal.png", base)
    page_seo = {"title": f"{row['name']} · 企业展厅",
                "description": description[:160], "canonical": url, "jsonld": blocks,
                "image": image}
    return body, page_seo


def company_page(db, company, user=None, base="", root=""):
    row = localized(db.execute("select id,name,name_en,enabled from companies where id=?", (company,)).fetchone(),
                    "name")
    prof = profile(db, company)
    if not row or not prof or not prof["portal"] or not row["enabled"]:
        raise PortalError(404, "企业未公开或不存在。")
    return _company_view(db, row, prof, user,
                         back=f'/portal/c/{prof["category"] or ""}', base=base, root=root)


def tenant_page(db, company, user=None, base="", root=""):
    """企业专属门户：二级域名（acme.abc.com）或已验证的独立域名打开时看到的就是这一页。

    这是企业的**独立站**：不出现行业门户入口与目录链接；客户用自己的域名访问，
    不要求先「发布到门户」。企业自己的已发布展厅也直接列出，门户发布开关只决定
    它是否出现在行业门户里。
    """
    row = localized(db.execute("select id,name,name_en,enabled from companies where id=?", (company,)).fetchone(),
                    "name")
    if not row or not row["enabled"]:
        raise PortalError(404, "企业不存在或已停用。")
    return _company_view(db, row, profile(db, company), user, base=base, root=root, standalone=True)


def _wall_items(db, rows):
    """Logo 墙的每一格：整格可点，方形 Logo + 企业名 + 分类/地区 + 标签。"""
    items = []
    for row in rows:
        cat = localized(db.execute("select name,name_en from categories where id=?",
                                   (row["category"],)).fetchone(), "name") \
            if row["category"] else None
        bits = [b for b in ((cat["name"] if cat else ""),
                            region_label(db, row["region"]) if row["region"] else "") if b]
        tags = "、".join(t for t in (row["scenario_names"], row["solution_names"]) if t)
        items.append(
            f'<a class="wall-item" href="/portal/company/{row["id"]}">'
            f'<img src="/portal/logo/{row["id"]}.png" alt="{escape(row["name"])}" loading="lazy"'
            f' width="256" height="256">'
            f'<b>{ui.user_text(row["name"])}</b>'
            + (f'<small>{escape(" · ".join(bits))}</small>' if bits else "")
            + (f'<small>{escape(tags)}</small>' if tags else "")
            + "</a>")
    return "".join(items)


def wall_page(db, query, user=None, base="", root=""):
    """Logo 墙：一屏看完一批企业，可按 分类/场景/解决方案/地区/关键词 过滤。"""
    state = {"q": query.get("q", ""),
             "category": query.get("category", ""), "scenario": query.get("scenario", ""),
             "solution": query.get("solution", ""), "region": query.get("region", "")}
    rows = search(db, q=state["q"], category=state["category"],
                  scenario=state["scenario"], solution=state["solution"], region=state["region"],
                  limit=200)
    filtered = any(state.values())
    sols = solutions(db, True)
    quick = ('<p class="pills"><span class="muted">解决方案专题：</span>'
             + "".join(f'<a class="pill" href="/portal/solution/{s["id"]}">{escape(s["name"])}</a>'
                       for s in sols) + "</p>") if sols else ""
    body = (ui.page_header("企业 Logo 墙", _nav(user), brand_href="/portal")
            + quick
            + ui.section("筛选", _search_form(db, "/portal/wall", state), cls="lead")
            + ui.section(f"共 {len(rows)} 家企业",
                         ('<div class="wall">' + _wall_items(db, rows) + "</div>") if rows
                         else ui.hint("没有匹配的企业。试试放宽筛选条件。"))
            + ui.actions(ui.btn("返回门户", "/portal", ghost=True)))
    url = absolute("/portal/wall", base)
    page_seo = {"title": "企业 Logo 墙 · 行业门户",
                "description": "按分类、场景、解决方案与地区筛选企业，一屏看完。",
                "canonical": url,
                "image": absolute("/portal/share/wall.png", base),
                "robots": "noindex,follow" if filtered else "",
                "jsonld": seo.collection(
                    "企业 Logo 墙", url,
                    [(r["name"], company_canonical(db, r["id"], base, root)) for r in rows][:60])}
    return body, page_seo


def wall_logo(db, company):
    """Logo 墙用的图：只放行已发布到门户的企业，避免被拿来枚举私有企业。"""
    row = db.execute("""select 1 from companies c join company_profiles p on p.company=c.id
                        where c.id=? and c.enabled=1 and p.portal=1""", (company,)).fetchone()
    if not row:
        raise PortalError(404, "企业未公开。")
    return brand_logo(db, company)


# ---------------------------------------------------- 分享图（og:image）-

_SHARE_CACHE = {}
_SHARE_LIMIT = 48


def _digest(value):
    return hashlib.sha1(value if isinstance(value, bytes) else repr(value).encode("utf-8")).digest()


def _company_theme(db, company, default):
    row = db.execute("""select cat.theme from company_profiles p join categories cat on cat.id=p.category
                        where p.company=?""", (company,)).fetchone()
    theme = row[0] if row and row[0] and THEME.fullmatch(row[0]) else None
    return theme or default


def _share_items(db, rows, default_theme):
    items = []
    for row in rows[:4]:
        data, _ = brand_logo(db, row["id"])
        items.append({"name": row["name"], "logo": data,
                      "theme": _company_theme(db, row["id"], default_theme)})
    return items


def _share_cached(key, fingerprint, build):
    """按页面缓存分享图字节；数据/Logo/主题色变了指纹就变，立刻重画。"""
    hit = _SHARE_CACHE.get(key)
    if hit and hit[0] == fingerprint:
        return hit[1]
    data = build()
    if len(_SHARE_CACHE) >= _SHARE_LIMIT:
        _SHARE_CACHE.clear()
    _SHARE_CACHE[key] = (fingerprint, data)
    return data


def share_image(db, kind, ident=""):
    """生成公开页面的 1200x630 等距分享图（JPEG 字节）；私有/不存在一律 404。"""
    accent = BRAND["theme_color"]
    if kind == "portal":
        cats = categories(db, only_enabled=True)
        items = [{"name": c["name"], "theme": c["theme"]} for c in cats[:6]]
        fp = _digest((BRAND["product_name"], items, len(cats)))

        def build():
            lines = ([f"{len(cats)} 座展馆 · 线上博览会"] if cats
                     else ["平台正在配置展馆与分类"])
            lines.append("按分类、场景、解决方案与地区发现企业展厅")
            return share.cover_portal(BRAND["product_name"], "行业门户 · 展馆街区", lines, items, accent=accent)
        return _share_cached(("portal",), fp, build)
    if kind == "wall":
        rows = search(db, limit=4)
        items = _share_items(db, rows, accent) if rows else [
            {"name": c["name"], "theme": c["theme"]} for c in categories(db, only_enabled=True)[:4]]
        fp = _digest(([(it["name"], it["theme"],
                        _digest(it["logo"]) if it.get("logo") else b"") for it in items]))

        def build():
            return share.cover_collection("企业 Logo 墙", "行业门户 · Logo 墙",
                                          ["一屏看完企业 · 多维筛选",
                                           "分类 / 场景 / 解决方案 / 地区 / 关键词"],
                                          items, accent=accent)
        return _share_cached(("wall",), fp, build)
    if kind == "category":
        row = category_by_slug(db, str(ident))
        if not row or not row["enabled"]:
            raise PortalError(404, "分类不存在。")
        rows = search(db, category=row["id"], limit=200)
        items = _share_items(db, rows[:4], row["theme"])
        fp = _digest((row["id"], row["name"], row["theme"], len(rows),
                      [(it["name"], _digest(it["logo"])) for it in items]))

        def build():
            return share.cover_collection(
                row["name"], "行业门户 · 分类展馆",
                [f"{len(rows)} 家企业的线上展厅", "点进企业主页与 3D 展厅"], items, accent=row["theme"])
        return _share_cached(("category", row["id"]), fp, build)
    if kind == "solution":
        row = db.execute("select id,name,enabled from solutions where id=?", (int(ident),)).fetchone()
        if not row or not row["enabled"]:
            raise PortalError(404, "解决方案不存在。")
        rows = search(db, solution=row["id"], limit=200)
        items = _share_items(db, rows[:4], accent)
        fp = _digest((row["id"], row["name"], len(rows),
                      [(it["name"], _digest(it["logo"])) for it in items]))

        def build():
            return share.cover_collection(
                f'解决方案：{row["name"]}', "行业门户 · 解决方案专题",
                [f"{len(rows)} 家企业的线上展厅", "按场景与地区筛选"], items, accent=accent)
        return _share_cached(("solution", row["id"]), fp, build)
    if kind == "company":
        row = db.execute("select id,name,enabled from companies where id=?", (int(ident),)).fetchone()
        prof = profile(db, int(ident))
        if not row or not row["enabled"] or not prof or not prof["portal"]:
            raise PortalError(404, "企业未公开或不存在。")
        style = _company_theme(db, row["id"], accent)
        cat = db.execute("select name from categories where id=?", (prof["category"],)).fetchone() \
            if prof["category"] else None
        lines = []
        if cat:
            lines.append(cat[0])
        if prof["region"]:
            lines.append(region_label(db, prof["region"]))
        halls = published_halls(db, row["id"])
        lines.append(f"{len(halls)} 个展厅 · 行业门户" if halls else "企业主页 · 行业门户")
        logo, _ = brand_logo(db, row["id"])
        fp = _digest((row["id"], row["name"], lines, style, _digest(logo)))

        def build():
            return share.cover_company(row["name"], "行业门户 · 企业展厅", lines, logo, accent=style)
        return _share_cached(("company", row["id"]), fp, build)
    raise PortalError(404, "分享图不存在。")


_HERO_ICON = {
    "overview": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
                'stroke-linecap="round" stroke-linejoin="round"><rect x="3.5" y="3.5" width="7" height="7" '
                'rx="2"/><rect x="13.5" y="3.5" width="7" height="7" rx="2"/><rect x="3.5" y="13.5" '
                'width="7" height="7" rx="2"/><rect x="13.5" y="13.5" width="7" height="7" rx="2"/></svg>',
    "home": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M4 11.5 12 5l8 6.5V19a1 1 0 0 1-1 '
            '1h-4v-5H9v5H5a1 1 0 0 1-1-1z"/></svg>',
    "roam": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M12 3v18M3 12h18M12 3l-3 3M12 '
            '3l3 3M12 21l-3-3M12 21l3-3M3 12l3-3M3 12l3 3M21 12l-3-3M21 12l-3 3"/></svg>',
    "in": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
          'stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
    "out": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" '
           'stroke-linecap="round"><path d="M5 12h14"/></svg>',
    "cube": '<svg class="cube" viewBox="0 0 34 34" fill="none" stroke="#fff" stroke-width="1.8" '
            'stroke-linejoin="round"><path d="M17 4 29 10.5v13L17 30 5 23.5v-13z"/>'
            '<path d="M5 10.5 17 17l12-6.5M17 17v13"/></svg>',
    "arrow": '<svg class="arr" viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="2.2" '
             'stroke-linecap="round" stroke-linejoin="round"><path d="m9 5 7 7-7 7"/></svg>',
    # 分类 3D 展馆漫游的图标：与入口共用同一套描边圆角风格
    "play": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
            'stroke-linejoin="round"><path d="M8.5 5.8v12.4L19 12z"/></svg>',
    "up": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
          'stroke-linecap="round" stroke-linejoin="round"><path d="M12 19V5M6 11l6-6 6 6"/></svg>',
    "down": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
            'stroke-linecap="round" stroke-linejoin="round"><path d="M12 5v14M6 13l6 6 6-6"/></svg>',
    "turnLeft": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
                'stroke-linecap="round" stroke-linejoin="round"><path d="M3 12a9 9 0 1 0 9-9 '
                '9.75 9.75 0 0 0-6.74 2.74L3 8"/><path d="M3 3v5h5"/></svg>',
    "turnRight": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" '
                 'stroke-linecap="round" stroke-linejoin="round"><path d="M21 12a9 9 0 1 1-9-9 '
                 '9.75 9.75 0 0 1 6.74 2.74L21 8"/><path d="M21 3v5h-5"/></svg>',
}


def intro_of(db, company):
    return localized(db.execute("select * from company_intro where company=?", (company,)).fetchone(), "motto")


def save_intro(db, company, motto, color, seconds, enabled):
    db.execute("""insert into company_intro(company,motto,color,seconds,enabled,updated)
                  values(?,?,?,?,?,current_timestamp)
                  on conflict(company) do update set motto=excluded.motto, color=excluded.color,
                  seconds=excluded.seconds, enabled=excluded.enabled, updated=current_timestamp""",
               (company, motto, color, seconds, int(bool(enabled))))


def intro_color(db, company):
    """片头主色：企业设置 > 所属分类主题色（3D 场景主色）> 品牌色。"""
    row = intro_of(db, company)
    if row and THEME.fullmatch(row["color"] or ""):
        return row["color"]
    prof = profile(db, company)
    if prof and prof["category"]:
        cat = db.execute("select theme from categories where id=?", (prof["category"],)).fetchone()
        if cat and THEME.fullmatch(cat["theme"] or ""):
            return cat["theme"]
    return BRAND["theme_color"]


def cinematic_html(db, company, hall, base=""):
    """企业片头页：logo + 口号 + 主色，约 N 秒后自动进入 3D 展厅。"""
    template = (ROOT / "runtime" / "cinematic.html").read_text("utf-8")
    name = db.execute("select name,name_en from companies where id=?", (company,)).fetchone()
    name = localized(name, "name")["name"] if name else BRAND["product_name"]
    prof = profile(db, company)
    row = intro_of(db, company)
    motto = ((row["motto"] if row else "") or "").strip()
    if not motto and prof and prof["summary"]:
        motto = prof["summary"].strip().splitlines()[0]
    en = i18n.lang() == "en"
    motto = (motto or ("A showroom that never closes, for your company" if en
                       else "为您的企业，造一座永不落幕的展厅"))[:60]
    seconds = int(row["seconds"]) if row and 1 <= int(row["seconds"]) <= 60 else 5
    raw_logo = logo_bytes(db, company)
    if raw_logo:
        logo_uri = "data:image/png;base64," + base64.b64encode(raw_logo).decode()
        name_text = ""
    else:
        logo_uri, name_text = "", name
    nonce = secrets.token_urlsafe(18)
    site = {"title": f'{name} · {"Showroom" if en else "企业展厅"}', "logoOnDark": logo_uri, "logoOnLight": logo_uri,
            "logoAlt": name, "motto": motto, "brand": intro_color(db, company),
            "theme": "dark", "cta": {"text": "Enter showroom" if en else "进入展厅", "href": f"/portal/hall/{hall}"},
            "controls": False}
    html = (template
            .replace("__SITE_JSON__", json.dumps(site, ensure_ascii=False).replace("<", "\\u003c"))
            .replace("__NONCE__", nonce)
            .replace("__TITLE__", escape(site["title"]))
            .replace("__DESC__", escape(motto))
            .replace("__NAME__", escape(name))
            .replace("__NAME_JSON__", json.dumps(name, ensure_ascii=False).replace("<", "\\u003c"))
            .replace("__HREF_JSON__", json.dumps(f"/portal/hall/{hall}"))
            .replace("__AUTO_MS__", str(seconds * 1000)))
    csp = (f"default-src 'none'; script-src 'nonce-{nonce}'; style-src 'unsafe-inline'; "
           "img-src 'self' data:; connect-src 'self'; frame-src 'self'; base-uri 'none'; "
           "frame-ancestors 'none'")
    return html.encode(), csp


def entrance_page(db, user=None, base=""):
    """3D 展馆园区入口：等距感的白天博览会园区（每个分类一座玻璃展馆）+ 分类导航。

    园区最多展示前 5 个分类（空间布局按「中央主题广场 + 环绕展馆」排布），
    其余分类仍在下方「分类导航」卡片里；没有 WebGL 时整块区域降级为分类卡片。
    首页栏目由 portal_sections 配置（超级管理员在 /portal-admin 编辑）。
    """
    rows = categories(db, only_enabled=True)
    tours = tour_slugs(db)
    counts = {r["category"]: r["n"] for r in db.execute(
        "select p.category as category, count(*) as n from company_profiles p "
        "join companies c on c.id=p.company where c.enabled=1 and p.portal=1 "
        "and p.category is not null group by p.category")}
    cats_data = []
    for row in rows:
        top = search(db, category=row["id"], limit=3)
        allowed = row["slug"] in tours
        cats_data.append({
            "name": row["name"], "slug": row["slug"],
            "theme": row["theme"] if THEME.fullmatch(row["theme"] or "") else BRAND["theme_color"],
            "count": counts.get(row["id"], 0), "tour": allowed,
            "url": (row["link"] or f'/portal/c/{row["slug"]}'),
            "external": bool(row["link"]),
            "tour_url": f'/portal/tour/{row["slug"]}' if allowed else "",
            "companies": [{"name": c["name"], "url": f'/portal/company/{c["id"]}'} for c in top],
        })
    sec = section_map(db)
    hero_on = sec["hero"]["enabled"]
    overview_on = hero_on and sec["overview"]["enabled"]
    signed = bool(user)
    data = {
        "brand": BRAND["product_name"], "categories": cats_data,
        "signedIn": signed,
        "overview": ({"enabled": True, "title": sec["overview"]["title"], "open": signed}
                     if overview_on else {"enabled": False}),
        "slogan": ({"enabled": True, "text": sec["slogan"]["title"]}
                   if hero_on and sec["slogan"]["enabled"] else {"enabled": False}),
    }
    if i18n.lang() == "en":
        # 3D 园区里由 portal.mjs 拼出来的文案（画布标签、信息面板）随语言走
        data["text"] = {
            "overviewDefault": "Overview",
            "sloganDefault": "Every company deserves to be seen",
            "close": "Close",
            "viewAria": "View the {cat} pavilion",
            "count": "{n} public companies",
            "countPavilions": "{n} pavilions · click to enter",
            "pavilion": "Pavilion",
            "tour": "3D tour",
            "tourLong": "3D pavilion tour",
            "enterCard": "Enter the {cat} pavilion",
            "zone": "Zone {i} / {n}",
            "desc": "{cat} pavilion, home to {n} publicly listed companies.",
            "descTour": " A 3D pavilion tour is available — walk into the booths in first person.",
            "descNoTour": " Open the pavilion to filter companies and jump to their 3D showrooms.",
            "empty": "No public companies yet — open the pavilion for details.",
            "go": "Enter the {cat} pavilion →",
        }
    if rows:
        note = "无法启用 3D 园区（浏览器未开放 WebGL），请使用下方栏目进入。"
    else:
        note = "园区正在建设中：请平台管理员在后台配置展馆与分类。"
    pills = (f'<a class="hero-pill" href="{escape(WORKBENCH)}">'
             + ("进入工作台" if user else "企业登录") + "</a>")
    if overview_on:
        pills += ('<button type="button" class="hero-pill" id="heroOverview">'
                  + _HERO_ICON["overview"]
                  + f'<span>{escape(sec["overview"]["title"])}</span></button>')
    pills += theme_button("hero-pill")
    pills += i18n.button("hero-pill")
    brand = _brand_html(db)
    overview_html = ""
    if overview_on:
        # 服务端直接渲染总览面板：登录时默认展开，匿名时 hidden；portal.mjs 只做开关与联动。
        palette = ("#4d7dff", "#7b67ff", "#4d9bff", "#8a6bff", "#5a8bff")
        ov_rows = []
        for idx, cat in enumerate(cats_data):
            links = f'<a href="{escape(cat["url"])}">展览馆</a>'
            if cat["tour_url"]:
                links += f'<a href="{escape(cat["tour_url"])}">3D 漫游</a>'
            ov_rows.append(
                f'<div class="hero-ov-row"><i style="background:{palette[idx % len(palette)]}"></i>'
                f'<div><b>{escape(cat["name"])}</b>'
                f'<small>{cat["count"]} 家公开企业</small></div>'
                f'<span class="hero-ov-links">{links}</span></div>')
        overview_html = (
            f'<div class="hero-overview" id="heroOverviewPanel"{" hidden" if not signed else ""}>'
            f'<div class="hero-ov-head"><b>{escape(sec["overview"]["title"])}</b>'
            '<button type="button" class="hero-x" id="heroOverviewClose" aria-label="关闭">✕</button></div>'
            f'<p class="hero-ov-sub">共 {len(cats_data)} 个分类展馆 · 点击进入</p>'
            f'<div class="hero-ov-list">{"".join(ov_rows)}</div></div>')
    if hero_on:
        hint = (f'<p class="hero-hint" id="heroHint">{escape(sec["hint"]["title"])}</p>'
                if sec["hint"]["enabled"] else "")
        if sec["controls"]["enabled"]:
            ctrls = ('<div class="hero-ctrls" id="heroCtrls" aria-label="'
                     + escape(sec["controls"]["title"]) + '">'
                     '<button type="button" class="hero-cbtn" id="heroHome" title="回到总览" aria-label="回到总览">'
                     + _HERO_ICON["home"] + '</button>'
                     '<button type="button" class="hero-cbtn" id="heroRoam" title="自动漫游" aria-label="自动漫游">'
                     + _HERO_ICON["roam"] + '</button>'
                     '<button type="button" class="hero-cbtn" id="heroIn" title="放大" aria-label="放大">'
                     + _HERO_ICON["in"] + '</button>'
                     '<button type="button" class="hero-cbtn" id="heroOut" title="缩小" aria-label="缩小">'
                     + _HERO_ICON["out"] + '</button>'
                     '</div>')
        else:
            ctrls = ""
        sig = ' data-signed-in="1"' if signed else ""
        hero = (
            f'<div class="hero" id="hero"{sig}>'
            f'<div id="portal3d" role="img" aria-label="{escape(sec["hero"]["title"])}：'
            '拖动旋转、滚轮缩放，点击建筑查看分类"></div>'
            f'<div class="hero-top">{brand}<div class="hero-pills">{pills}</div></div>'
            '<div class="hero-labels" id="heroLabels"></div>'
            '<button type="button" class="hero-card off" id="heroCard">'
            + _HERO_ICON["cube"]
            + '<span class="hero-card-txt"><b id="heroCardTitle"></b><small id="heroCardSub"></small></span>'
            + _HERO_ICON["arrow"] + '</button>'
            '<aside class="hero-info" id="heroInfo" aria-live="polite">'
            '<button type="button" class="hero-x" id="heroInfoClose" aria-label="关闭">✕</button>'
            '<div class="hero-eyebrow" id="heroInfoEye"></div>'
            '<h2 id="heroInfoName"></h2><p id="heroInfoDesc"></p>'
            '<div class="hero-items" id="heroInfoList"></div>'
            '<div class="hero-go-wrap" id="heroInfoGo"></div></aside>'
            + overview_html
            + f'<p class="hero-note" id="heroNote" hidden>{escape(note)}</p>'
            + hint + ctrls + '</div>')
    else:
        hero = f'<header class="portal-topbar">{brand}<div class="hero-pills">{pills}</div></header>'
    sols = solutions(db, True)
    if rows:
        nav_items = []
        for row in rows:
            count = counts.get(row["id"], 0)
            dot = row["theme"] if THEME.fullmatch(row["theme"] or "") else BRAND["theme_color"]
            tour_link = (f'<a class="cat-tour" href="/portal/tour/{escape(row["slug"])}" '
                         f'title="进入 {escape(row["name"])} 3D 展馆漫游">3D 漫游</a>'
                         if row["slug"] in tours else "")
            nav_items.append(
                f'<div class="cat-item" style="--dot:{escape(dot)}">'
                f'<a class="cat-link" href="{escape(row["link"] or "/portal/c/" + row["slug"])}">'
                f'<i class="cat-dot"></i><span class="cat-txt"><b>{escape(row["name"])}</b>'
                f'<small>{count} 家</small></span></a>'
                + tour_link + '</div>')
        sol_chips = "".join(
            f'<a class="portal-chip" href="/portal/solution/{s["id"]}">'
            f'{escape(s["name"])}<span>→</span></a>' for s in sols)
        dock_rows = []
        dock_order = sorted((sec[k] for k in ("categories", "solutions", "wall") if sec[k]["enabled"]),
                            key=lambda s: (s["sort"], s["key"]))
        for item in dock_order:
            key = item["key"]
            if key == "categories":
                dock_rows.append(
                    f'<div class="dock-row" data-section="categories">'
                    f'<span class="dock-label">{escape(item["title"])}</span>'
                    f'<div class="cat-strip">{"".join(nav_items)}</div></div>')
            elif key == "solutions" and sols:
                dock_rows.append(
                    f'<div class="dock-row" data-section="solutions">'
                    f'<span class="dock-label">{escape(item["title"])}</span>'
                    f'<div class="sol-strip">{sol_chips}</div></div>')
            elif key == "wall":
                dock_rows.append(
                    f'<div class="dock-row" data-section="wall">'
                    f'<span class="dock-label">{escape(item["title"])}</span>'
                    '<div class="dock-wall"><a class="dock-link" href="/portal/wall">进入 Logo 墙 →</a></div></div>')
        body = hero + ('<div class="portal-dock">' + "".join(dock_rows) + '</div>' if dock_rows else "")
    else:
        body = hero + ui.section("还没有分类", ui.hint("请平台管理员在后台配置展馆与分类。"))
    body += '<script type="application/json" id="portalData">' + \
            json.dumps(data, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
    body += '<script type="module" src="/portal.js"></script>'
    url = absolute("/portal", base)
    blocks = [seo.website(BRAND["product_name"], url, "按展馆与分类浏览企业展厅与 3D 展览馆。")]
    if rows:
        blocks.append(seo.item_list([(r["name"], absolute(f'/portal/c/{r["slug"]}', base)) for r in rows]))
    if sols and sec["solutions"]["enabled"]:
        blocks.append(seo.item_list([(s["name"], absolute(f'/portal/solution/{s["id"]}', base))
                                     for s in sols]))
    page_seo = {"title": f'{BRAND["product_name"]} · 行业门户',
                "description": "按展馆与分类浏览企业展厅：3D 展览馆入口、企业主页与线上展厅。",
                "canonical": url, "jsonld": blocks,
                "image": absolute("/portal/share/portal.png", base)}
    return body, page_seo


def category_page(db, slug, query, user=None, base="", root=""):
    row = category_by_slug(db, slug)
    if not row or not row["enabled"]:
        raise PortalError(404, "分类不存在。")
    state = {"q": query.get("q", ""),
             "scenario": query.get("scenario", ""), "solution": query.get("solution", ""),
             "region": query.get("region", ""), "category": query.get("category", "") or row["id"]}
    rows = search(db, q=state["q"], category=state["category"],
                  scenario=state["scenario"], solution=state["solution"], region=state["region"])
    shown = bool(state["q"] or state["scenario"] or state["solution"]
                 or state["region"])
    title = row["name"]
    tours = tour_booths(db, row["id"])
    if tours:
        tour_call = ui.section(
            "3D 展馆漫游",
            ui.hint(f"本分类已有 {len(tours)} 家企业开通 3D 展位：进入展馆第一人称漫游，"
                    f"点击展位直达企业主页。")
            + ui.actions(ui.btn("进入 3D 展馆漫游", f"/portal/tour/{slug}")))
    elif search(db, category=row["id"], limit=1):
        # 有公开企业但都没开通 3D 展位：给一个清楚的套餐提示，不显示进不去的按钮。
        tour_call = ui.section(
            "3D 展馆漫游",
            ui.hint("本分类暂时没有企业开通 3D 展位（3D 展馆漫游随专业版及以上套餐开放）。"))
    else:
        tour_call = ""
    body = (ui.page_header(title, _nav(user), brand_href="/portal")
            + tour_call
            + ui.section("筛选企业", _search_form(db, f"/portal/c/{slug}", state), cls="lead")
            + ui.section(f"共 {len(rows)} 家企业",
                         ui.grid(_company_cards(db, rows), 3) if rows
                         else ui.hint("没有匹配的企业。试试放宽筛选条件。"))
            + ui.actions(ui.btn("看本分类的 Logo 墙", f'/portal/wall?category={row["id"]}'),
                         ui.btn("返回门户", "/portal", ghost=True)))
    url = absolute(f"/portal/c/{slug}", base)
    blocks = seo.collection(title, url,
                            [(r["name"], company_canonical(db, r["id"], base, root)) for r in rows],
                            f'{row["name"]} 分类下共 {len(rows)} 家企业。')
    page_seo = {"title": f"{title} · 企业展厅",
                "description": f'{row["name"]} 分类下的企业列表与线上展厅入口。',
                "canonical": url,
                "image": absolute(f"/portal/share/category/{slug}.png", base),
                # 搜索结果页不要被收录成规范内容
                "robots": "noindex,follow" if shown else "",
                "jsonld": blocks}
    return body, page_seo


def solution_page(db, ident, query, user=None, base="", root=""):
    """解决方案专题页：固定在一个解决方案下，可再用分类/场景/地区/关键词收窄。"""
    row = localized(db.execute("select id,name,name_en,sort,enabled from solutions where id=?",
                                (int(ident),)).fetchone(), "name")
    if not row or not row["enabled"]:
        raise PortalError(404, "解决方案不存在。")
    state = {"q": query.get("q", ""),
             "category": query.get("category", ""), "scenario": query.get("scenario", ""),
             "solution": str(row["id"]), "region": query.get("region", "")}
    rows = search(db, q=state["q"], category=state["category"],
                  scenario=state["scenario"], solution=state["solution"], region=state["region"])
    shown = bool(state["q"] or state["category"] or state["scenario"]
                 or state["region"])
    title = f'解决方案：{row["name"]}'
    body = (ui.page_header(title, _nav(user), brand_href="/portal")
            + ui.section("筛选企业", _search_form(db, f'/portal/solution/{row["id"]}', state,
                                                  lock_solution=row["id"]), cls="lead")
            + ui.section(f"共 {len(rows)} 家企业",
                         ui.grid(_company_cards(db, rows), 3) if rows
                         else ui.hint("这个解决方案下暂时没有公开的企业。"))
            + ui.actions(ui.btn("看本解决方案的 Logo 墙", f'/portal/wall?solution={row["id"]}'),
                         ui.btn("返回门户", "/portal", ghost=True)))
    url = absolute(f'/portal/solution/{row["id"]}', base)
    blocks = seo.collection(title, url,
                            [(r["name"], company_canonical(db, r["id"], base, root)) for r in rows],
                            f'{row["name"]} 解决方案下的企业列表与线上展厅入口。')
    page_seo = {"title": f'{row["name"]} · 解决方案 · 企业展厅',
                "description": f'{row["name"]} 解决方案下的企业列表与线上展厅入口。',
                "canonical": url,
                "image": absolute(f"/portal/share/solution/{row['id']}.png", base),
                "robots": "noindex,follow" if shown else "",
                "jsonld": blocks}
    return body, page_seo


def _booth_meta(db, row):
    bits = []
    if row["region"]:
        label = region_label(db, row["region"])
        if label:
            bits.append(label)
    if row["halls"]:
        bits.append(f'{row["halls"]} 个展厅')
    return " · ".join(bits)


def tour_page(db, slug, user=None, base="", root=""):
    """分类的 3D 展馆漫游：第一人称走在展馆大道上，两侧是企业的 3D 展位。

    只放当前套餐含 `tour` 功能且已公开到门户的企业；未公开/未授权企业不会进入
    页面里的 3D 数据，也不能通过这个页面枚举。没有展位时仍给一个说明页（noindex）。
    """
    row = category_by_slug(db, slug)
    industry = db.execute("select enabled from industries where id=?",
                          (row["industry"],)).fetchone() if row else None
    if not row or not row["enabled"] or not industry or not industry["enabled"]:
        raise PortalError(404, "分类不存在。")
    rows = tour_booths(db, row["id"])
    public_total = len(search(db, category=row["id"], limit=200))
    accent = row["theme"] if THEME.fullmatch(row["theme"] or "") else BRAND["theme_color"]
    title = row["name"]
    back = ui.actions(ui.btn(f'返回 {row["name"]} 分类页', f'/portal/c/{slug}'),
                      ui.btn("看本分类的 Logo 墙", f'/portal/wall?category={row["id"]}', ghost=True),
                      ui.btn("返回门户", "/portal", ghost=True))
    if not rows:
        body = (ui.page_header(title, _nav(user), brand_href="/portal")
                + ui.section("3D 展馆漫游",
                             ui.hint("这个分类下暂时没有开通 3D 展位的企业。"
                                     "3D 展馆漫游随专业版及以上套餐开放；可以先逛分类页里的企业列表与线上展厅。"),
                             cls="lead")
                + back)
        page_seo = {"title": f"{title} · 3D 展馆漫游 · 企业展厅",
                    "description": f'{row["name"]} 分类的 3D 展馆漫游。',
                    "canonical": absolute(f"/portal/tour/{slug}", base),
                    "image": absolute(f"/portal/share/category/{slug}.png", base),
                    "robots": "noindex,follow",
                    "jsonld": seo.collection(title, absolute(f"/portal/tour/{slug}", base), [],
                                             f'{row["name"]} 分类的 3D 展馆漫游。')}
        return body, page_seo

    shown = rows[:TOUR_LIMIT]
    payload = {
        "category": {"name": row["name"], "slug": slug, "theme": accent},
        "booths": [{"id": r["id"], "name": r["name"], "url": f'/portal/company/{r["id"]}',
                    "logo": f'/portal/logo/{r["id"]}.png', "meta": _booth_meta(db, r)}
                   for r in shown],
        "total": len(rows),
    }
    if i18n.lang() == "en":
        # 3D 画布上的文字由 JS 绘制，无法靠整页词典替换：把英文文案模板传给它
        payload["text"] = {
            "hint": "Click to enter →",
            "sign": "{category} · 3D pavilion tour",
            "count": "{n} booths · click a booth to open the company page",
            "wall": "{category} · Industry portal",
            "keys": "W A S D / arrow keys · drag to turn · auto tour",
            "auto": "Auto tour",
            "autoPause": "Pause tour",
        }
    hero = ('<div class="tour-stage" id="tourStage">'
            '<div id="tour3d" class="tour-canvas" role="img" '
            'aria-label="3D 展馆漫游：拖动转向，或使用按钮参观企业展位"></div>'
            '<p class="tour-badge">3D 展馆漫游 · 点击展位进入企业</p>'
            '<p class="hero-note" id="tourNote" hidden>无法启用 3D 漫游，请从下方展位企业进入。</p>'
            '<p class="tour-hint" id="tourHint">拖动转向 · W A S D / 方向键移动 · 点击展位进入企业</p>'
            '<div class="tour-menu" id="tourMenu">'
            '<button type="button" class="hero-pill tour-pill" data-tour="auto" id="tourAuto" '
            'aria-label="自动漫游">' + _HERO_ICON["play"]
            + '<span class="tour-btn-label">自动漫游</span></button>'
            '<button type="button" class="hero-pill tour-pill" data-tour="reset" '
            'aria-label="回到入口">' + _HERO_ICON["home"] + '<span>回到入口</span></button>'
            '</div>'
            '<div class="tour-controls" id="tourControls">'
            '<div class="tour-pad">'
            '<button type="button" class="hero-cbtn tour-btn" data-move="back" '
            'title="后退 (S / ↓)" aria-label="后退">' + _HERO_ICON["down"] + '</button>'
            '<button type="button" class="hero-cbtn tour-btn" data-move="forward" '
            'title="前进 (W / ↑)" aria-label="前进">' + _HERO_ICON["up"] + '</button>'
            '</div>'
            '<div class="tour-pad">'
            '<button type="button" class="hero-cbtn tour-btn" data-turn="left" '
            'title="左转 (A / ←)" aria-label="左转">' + _HERO_ICON["turnLeft"] + '</button>'
            '<button type="button" class="hero-cbtn tour-btn" data-turn="right" '
            'title="右转 (D / →)" aria-label="右转">' + _HERO_ICON["turnRight"] + '</button>'
            '</div>'
            '</div>'
            '</div>')
    extra = ""
    if public_total > len(rows):
        extra += ui.hint(f"本分类另有 {public_total - len(rows)} 家公开企业未开通 3D 展位"
                         f"（3D 展位随专业版及以上套餐开放），可在分类页查看全部。")
    if len(rows) > len(shown):
        extra += ui.hint(f"共 {len(rows)} 家企业开通 3D 展位；3D 展馆先排前 {len(shown)} 家，"
                         f"其余在下方列表里。")
    body = ('<div class="tour-head">' + ui.page_header(f'{title} · 3D 展馆漫游', _nav(user), brand_href="/portal") + '</div>'
            + hero
            + '<div class="tour-body">'
            + ui.section(f"漫游展位企业（{len(rows)} 家）",
                         extra + ui.grid(_company_cards(db, rows), 3))
            + back
            + '</div>'
            + '<script type="application/json" id="tourData">'
            + json.dumps(payload, ensure_ascii=False).replace("<", "\\u003c") + "</script>"
            + '<script type="module" src="/portal/tour.js"></script>')
    url = absolute(f"/portal/tour/{slug}", base)
    description = (f'进入 {row["name"]} 分类的 3D 展馆，'
                   f'漫游 {len(rows)} 家企业的线上展位。')
    blocks = seo.collection(f"{title} · 3D 展馆漫游", url,
                            [(r["name"], company_canonical(db, r["id"], base, root)) for r in rows],
                            description)
    page_seo = {"title": f"{title} · 3D 展馆漫游 · 企业展厅",
                "description": description, "canonical": url,
                "image": absolute(f"/portal/share/category/{slug}.png", base),
                "jsonld": blocks}
    return body, page_seo


def _share_response(h, data):
    etag = '"' + hashlib.sha256(data).hexdigest()[:32] + '"'
    return scene.send(h, data, "image/jpeg", cache="public, max-age=3600", etag=etag, packed=False)


def handle(h, db, user, post, root=""):
    if post:
        raise PortalError(404, "页面不存在。")
    base, root = context(getattr(h.server, "external_origin", None) or "", root)
    path = h.path.split("?", 1)[0]
    # 企业独立站（二级域名 / 独立域名）：不展示行业门户，目录页一律回到企业主页。
    tenant = getattr(h, "tenant", None)
    if tenant and (path == "/portal" or path.startswith(
            ("/portal/wall", "/portal/tour/", "/portal/c/", "/portal/solution/", "/portal/company/"))):
        return h.redirect("/")
    match = re.fullmatch(r"/portal/brand/(logo|logo-dark)\.(png|svg)", path)
    if match:
        row = portal_logo(db, match[1])
        if not row:
            raise PortalError(404, "还没有上传门户 Logo。")
        mime, data = row
        policy = "default-src 'none'; style-src 'unsafe-inline'" if mime == "image/svg+xml" else None
        return scene.send(h, data, mime, policy, cache="public, max-age=3600",
                          etag='"' + hashlib.sha256(data).hexdigest()[:32] + '"')
    if path == "/portal":
        body, page_seo = entrance_page(db, user, base)
        metrics.record_view(h, db, "portal")
        return h.reply(200, body, body_class="portal portal-entry", seo=page_seo)
    if path == "/portal/wall":
        body, page_seo = wall_page(db, _query(h.path), user, base, root)
        metrics.record_view(h, db, "wall")
        return h.reply(200, body, body_class="portal", seo=page_seo)
    match = re.fullmatch(r"/portal/tour/([a-z0-9-]{1,48})", path)
    if match:
        body, page_seo = tour_page(db, match[1], user, base, root)
        metrics.record_view(h, db, "tour", match[1])
        return h.reply(200, body, body_class="portal tour-entry", seo=page_seo)
    match = re.fullmatch(r"/portal/share/(portal|wall)\.png", path)
    if match:
        return _share_response(h, share_image(db, match[1]))
    match = re.fullmatch(r"/portal/share/category/([a-z0-9-]{1,48})\.png", path)
    if match:
        return _share_response(h, share_image(db, "category", match[1]))
    match = re.fullmatch(r"/portal/share/(solution|company)/([1-9]\d{0,14})\.png", path)
    if match:
        return _share_response(h, share_image(db, match[1], int(match[2])))
    match = re.fullmatch(r"/portal/logo/([1-9]\d{0,14})\.png", path)
    if match:
        data, mime = wall_logo(db, int(match[1]))
        return scene.send(h, data, mime, None, cache="public, max-age=3600")
    match = re.fullmatch(r"/portal/c/([a-z0-9-]{1,48})", path)
    if match:
        body, page_seo = category_page(db, match[1], _query(h.path), user, base, root)
        metrics.record_view(h, db, "category", match[1])
        return h.reply(200, body, body_class="portal", seo=page_seo)
    match = re.fullmatch(r"/portal/solution/([1-9]\d{0,14})", path)
    if match:
        body, page_seo = solution_page(db, int(match[1]), _query(h.path), user, base, root)
        metrics.record_view(h, db, "solution", match[1])
        return h.reply(200, body, body_class="portal", seo=page_seo)
    match = re.fullmatch(r"/portal/company/([1-9]\d{0,14})", path)
    if match:
        company = int(match[1])
        halls = published_halls(db, company)
        if halls and "full" not in _query(h.path):
            # ????????????? 3D ??????????full=1 ??????
            return h.redirect(f'/portal/intro/{halls[0]["id"]}')
        body, page_seo = company_page(db, company, user, base, root)
        metrics.record_view(h, db, "company", company)
        return h.reply(200, body, body_class="portal", seo=page_seo)
    match = re.fullmatch(r"/portal/intro/([1-9]\d{0,14})", path)
    if match:
        hid = int(match[1])
        if tenant:
            row = db.execute("""select h.id,h.company from halls h join hall_state s on s.hall=h.id
                                where h.id=? and h.company=? and s.live_revision is not null""",
                             (hid, tenant)).fetchone()
        else:
            row = db.execute("""select h.id,h.company from halls h join hall_portal hp on hp.hall=h.id
                                join hall_state s on s.hall=h.id
                                where h.id=? and hp.published=1 and s.live_revision is not null""",
                             (hid,)).fetchone()
        if not row:
            raise PortalError(404, "展厅未公开或不存在。")
        cfg = intro_of(db, row["company"])
        if cfg and not cfg["enabled"]:
            return h.redirect(f"/portal/hall/{hid}")
        metrics.record_view(h, db, "hall", hid)
        body, csp = cinematic_html(db, row["company"], hid, base)
        return scene.send(h, body, "text/html; charset=utf-8", csp)
    match = re.fullmatch(r"/portal/hall/([1-9]\d{0,14})", path)
    if match:
        # 匿名可读：门户入口只放行企业显式「发布到门户」的展厅；
        # 企业自己的域名（tenant）只放行它自己的线上展厅，可不必先发布到门户。
        # 引擎资源由 /portal/assets/ 白名单提供，展厅里的素材由 /media/ 的公开规则提供。
        hid = int(match[1])
        metrics.record_view(h, db, "hall", hid)
        if tenant:
            return scene.public_hall(h, db, hid, company=tenant,
                                     nav='<a href="/">返回企业主页</a>')
        return scene.public_hall(h, db, hid)
    raise PortalError(404, "页面不存在。")


def tenant_page_for(h, db, company, user=None, root=""):
    """企业域名/子域名上的首页：把访问算到这家企业的「企业主页」上。"""
    base, root = context(getattr(h.server, "external_origin", None) or "", root)
    body, page_seo = tenant_page(db, company, user, base, root)
    metrics.record_view(h, db, "company", company)
    return body, page_seo


# ----------------------------------------------------- SEO：robots / sitemap -

def robots_text(db, host_kind, origin="", root=""):
    return seo.robots(host_kind, public_base(origin, root))


def sitemap(db, origin="", root=""):
    """门户里所有可公开收录的地址：首页、分类、3D 展馆漫游、解决方案、企业主页、已公开展厅。"""
    base, root = context(origin, root)
    entries = [(f"{base}/portal", "1.0", "daily")]
    for row in categories(db, only_enabled=True):
        entries.append((f"{base}/portal/c/{row['slug']}", "0.8", "weekly"))
        if tour_booths(db, row["id"]):
            entries.append((f"{base}/portal/tour/{row['slug']}", "0.6", "weekly"))
    for row in db.execute("""select distinct s.id from solutions s
                             join company_solutions cs on cs.solution=s.id
                             join company_profiles p on p.company=cs.company
                             join companies c on c.id=p.company
                             where s.enabled=1 and p.portal=1 and c.enabled=1 order by s.id"""):
        entries.append((f"{base}/portal/solution/{row['id']}", "0.7", "weekly"))
    for row in db.execute("""select c.id from companies c join company_profiles p on p.company=c.id
                             where p.portal=1 and c.enabled=1 order by c.id"""):
        entries.append((company_canonical(db, row["id"], base, root), "0.7", "weekly"))
    for row in db.execute("""select h.id from halls h join hall_portal hp on hp.hall=h.id
                             join hall_state s on s.hall=h.id
                             where hp.published=1 and s.live_revision is not null order by h.id"""):
        entries.append((f"{base}/portal/hall/{row['id']}", "0.6", "weekly"))
    return seo.urlset(entries)


# -------------------------------------------------------- 后台配置页 -

def _options(rows, label_key="name", current=None, blank=""):
    out = f'<option value="">{escape(blank)}</option>' if blank is not None else ""
    for row in rows:
        mark = " selected" if current is not None and str(row["id"]) == str(current) else ""
        out += f'<option value="{row["id"]}"{mark}>{escape(row[label_key])}</option>'
    return out


def _industry_form(row=None):
    return (f'<input type="hidden" name="id" value="{row["id"] if row else ""}">'
            + ui.input_box("name", "行业名称") + ui.input_box("sort", "排序", "number")
            + f'<label class="check"><input type="checkbox" name="enabled" value="1"'
              f'{" checked" if not row or row["enabled"] else ""}> 启用</label>'
            + ui.form("portal-industry", "", "保存行业"))


def _category_form(db, row=None):
    # 单行业门户：不再选行业，分类自动挂在门户主行业上（多行业留作白标能力）。
    return (f'<input type="hidden" name="id" value="{row["id"] if row else ""}">'
            + ui.input_box("name", "分类名称", limit=60)
            + ui.input_box("name_en", "英文名称（留空=中文名）", limit=80, required=False)
            + ui.input_box("slug", "地址标识（小写字母/数字/横线）", limit=48)
            + ui.input_box("theme", "主题色 #RRGGBB", limit=9)
            + ui.input_box("link", "外部展馆链接（留空=站内分类页）", limit=200)
            + ui.input_box("sort", "排序", "number")
            + f'<label class="check"><input type="checkbox" name="enabled" value="1"'
              f'{" checked" if not row or row["enabled"] else ""}> 启用</label>'
            + ui.form("portal-category", "", "保存分类"))


def _scenario_form(row=None):
    return (f'<input type="hidden" name="id" value="{row["id"] if row else ""}">'
            + ui.input_box("name", "场景名称", limit=40)
            + ui.input_box("name_en", "英文名称（留空=中文名）", limit=80, required=False)
            + ui.input_box("sort", "排序", "number")
            + f'<label class="check"><input type="checkbox" name="enabled" value="1"'
              f'{" checked" if not row or row["enabled"] else ""}> 启用</label>'
            + ui.form("portal-scenario", "", "保存场景"))


def _solution_form(row=None):
    return (f'<input type="hidden" name="id" value="{row["id"] if row else ""}">'
            + ui.input_box("name", "解决方案名称", limit=40)
            + ui.input_box("name_en", "英文名称（留空=中文名）", limit=80, required=False)
            + ui.input_box("sort", "排序", "number")
            + f'<label class="check"><input type="checkbox" name="enabled" value="1"'
              f'{" checked" if not row or row["enabled"] else ""}> 启用</label>'
            + ui.form("portal-solution", "", "保存解决方案"))


def _region_form(db):
    return (ui.select("parent", "上级地区（留空 = 新增一级）",
                      _options(region_tree(db), "label", blank="（作为一级地区）"), required=False)
            + ui.input_box("name", "地区名称", limit=40)
            + ui.input_box("name_en", "英文名称（留空=中文名）", limit=80, required=False)
            + ui.input_box("sort", "置顶排序（填负数＝排在地区列表最前，留空＝普通）",
                           "number", limit=9, required=False)
            + ui.form("portal-region", "", "新增地区"))


def _profile_form(db):
    companies = db.execute("select id,name from companies where id>0 order by name").fetchall()
    if not companies:
        return ui.hint("还没有企业。先在首页「开通企业」。")
    scs = scenarios(db, True)
    sols = solutions(db, True)
    sc_boxes = "".join(ui.checkbox(f"sc{s['id']}", s["name"]) for s in scs) or ui.hint("还没有场景标签。")
    so_boxes = "".join(ui.checkbox(f"so{s['id']}", s["name"]) for s in sols) or ui.hint("还没有解决方案。")
    return (ui.select("company", "企业", _options(companies, blank=None))
            + ui.select("category", "主分类",
                        _options([{"id": r["id"], "name": r["name"]} for r in categories(db)],
                                 blank="（不限）"), required=False)
            + ui.select("region", "地区", _options(region_tree(db), "label", blank="（不限）"), required=False)
            + ui.textarea("summary", "企业简介（≤600 字）")
            + ui.input_box("name_en", "英文名称（≤120 字，留空=用中文名）", limit=120, required=False)
            + ui.textarea("summary_en", "英文简介（≤600 字，留空=用中文简介）")
            + ui.input_box("motto_en", "片头英文口号（≤60 字，留空=用中文口号）", limit=60, required=False)
            + ui.input_box("site", "网址", limit=120) + ui.input_box("phone", "电话", limit=120)
            + ui.input_box("contact", "联系人", limit=40, required=False)
            + ui.fieldset("应用场景", sc_boxes)
            + ui.fieldset("解决方案", so_boxes)
            + ui.input_box("intro_motto", "进入片头口号（≤60 字，留空用简介首行）", limit=60)
            + ui.input_box("intro_color", "片头主色 #RRGGBB（留空=分类主题色）", limit=9)
            + ui.input_box("intro_seconds", "片头秒数（1–60，默认 3）", "number")
            + '<label class="check"><input type="checkbox" name="intro" value="1" checked> 启用进入片头</label>'
            + '<label class="check"><input type="checkbox" name="portal" value="1"> 发布到门户（公开可见）</label>'
            + ui.form("portal-profile", "", "保存企业资料"))


def _hall_form(db):
    halls = db.execute("""select h.id,h.name,c.name as company_name,
                          coalesce(hp.published,0) as published
                          from halls h join companies c on c.id=h.company
                          left join hall_portal hp on hp.hall=h.id
                          where h.company>0 order by c.name,h.name""").fetchall()
    if not halls:
        return ui.hint("还没有企业展厅。")
    rows = "".join(f'<p>{escape(r["company_name"])} / <b>{escape(r["name"])}</b> · '
                   f'{"已发布" if r["published"] else "未发布"}</p>'
                   + ui.form("portal-hall", f'<input type="hidden" name="hall" value="{r["id"]}">'
                            + '<select name="published"><option value="1">发布到门户</option>'
                              '<option value="0">取消发布</option></select>', "确认")
                   for r in halls)
    return rows


def _section_form(row):
    key = row["key"]
    label, hint = SECTION_LABELS.get(key, (key, ""))
    checked = " checked" if row["enabled"] else ""
    fields = (f'<input type="hidden" name="key" value="{escape(key)}">'
              + f'<label>{escape(label)} · 标题 / 文案'
                f'<input required name="title" maxlength="200" value="{escape(row["title"])}"></label>'
              + f'<label>英文标题 / 文案（留空=中文）'
                f'<input name="title_en" maxlength="200" value="{escape(row["title_en"])}"></label>'
              + f'<label>排序<input required name="sort" type="number" min="0" max="9999"'
                f' value="{row["sort"]}"></label>'
              + f'<label class="check"><input type="checkbox" name="enabled" value="1"{checked}> 显示</label>')
    return ui.form("portal-section", fields, f"保存{label}") + (ui.hint(hint) if hint else "")


def _domain_admin(db, company, base=""):
    """平台代管：为某企业设置二级域名、绑定/验证独立域名，并显示最近一次检测状态。"""
    cid = company["id"]
    base = hosts.base_domain(base)
    bits = [f'<b>{escape(company["name"])}</b>']
    if not base:
        bits.append(ui.hint("平台未开启企业二级域名（config [server] base_domain）。"))
    else:
        host = domains.slug_host(db, cid, base)
        if host:
            check = domains.check_of(db, cid, host)
            state = (f'{"✅" if check["ok"] else "⚠"} {check["detail"]}（{check["at"]} UTC）'
                     if check else "未检测")
            bits.append(f'<p>二级域名：<a href="http://{escape(host)}/" target="_blank" '
                        f'rel="noopener">{escape(host)}</a> · {escape(state)}</p>')
        else:
            bits.append('<p>二级域名：（未设置）</p>')
        bits.append(ui.form("portal-slug",
                            f'<input type="hidden" name="company" value="{cid}">'
                            + ui.input_box("slug", "英文简称（留空清除）", limit=32), "保存简称")
                    + ui.form("portal-slug-check",
                              f'<input type="hidden" name="company" value="{cid}">', "检测二级域名"))
    rows = domains.domains_of(db, cid)
    if not rows:
        bits.append(ui.hint("还没绑定独立域名。"))
    for row in rows:
        check = domains.check_of(db, cid, row["domain"])
        state = "已验证" if row["verified"] else "待验证"
        detail = f' · {check["detail"]}（{check["at"]} UTC）' if check else ""
        bits.append(f'<p><code>{escape(row["domain"])}</code> · {state}{escape(detail)}</p>')
        if not row["verified"]:
            bits.append(ui.hint(f'验证文件：https://{row["domain"]}{domains.VERIFY_PATH}'
                                f' 内容为 {row["token"]}'))
        bits.append(ui.form("portal-domain-verify",
                            f'<input type="hidden" name="company" value="{cid}">'
                            f'<input type="hidden" name="domain" value="{escape(row["domain"])}">',
                            "验证 / 检测")
                    + ui.form("portal-domain-remove",
                              f'<input type="hidden" name="company" value="{cid}">'
                              f'<input type="hidden" name="domain" value="{escape(row["domain"])}">',
                              "移除"))
    bits.append(ui.form("portal-domain",
                        f'<input type="hidden" name="company" value="{cid}">'
                        + ui.input_box("domain", "独立域名，例如 showroom.acme.com", limit=253),
                        "添加独立域名"))
    return ui.card("".join(bits))


def company_profile_forms(db):
    """逐个企业的资料补全表单：预填现有值，可直接改分类/地区/简介/联系人/英文资料/场景/方案/发布。"""
    companies = db.execute("""select id,name,coalesce(name_en,'') as name_en from companies
                              where id>0 order by name""").fetchall()
    if not companies:
        return ui.hint("还没有企业。可在首页「开通企业」，或等企业申请通过。")
    cat_opts = categories(db, only_enabled=True)
    scs = scenarios(db, True)
    sols = solutions(db, True)

    def inp(name, label, value, limit=120, kind="text"):
        return (f'<label>{escape(label)}<input type="{kind}" name="{name}" maxlength="{limit}" '
                f'value="{escape(value or "")}"></label>')

    cards = []
    for co in companies:
        prof = profile(db, co["id"])
        cur_scens = set(company_scenarios(db, co["id"]))
        cur_sols = set(company_solutions(db, co["id"]))
        intro = intro_of(db, co["id"])
        cat_html = "".join(
            f'<option value="{int(c["id"])}"'
            f'{" selected" if prof and c["id"] == prof["category"] else ""}>{escape(c["name"])}</option>'
            for c in cat_opts)
        region_html = '<option value="">（不限）</option>' + "".join(
            f'<option value="{int(r["id"])}"'
            f'{" selected" if prof and r["id"] == prof["region"] else ""}>{escape(r["label"])}</option>'
            for r in region_tree(db))
        sc_html = "".join(
            f'<label class="check"><input type="checkbox" name="sc{int(x["id"])}" value="1"'
            f'{" checked" if x["id"] in cur_scens else ""}> {escape(x["name"])}</label>' for x in scs)
        so_html = "".join(
            f'<label class="check"><input type="checkbox" name="so{int(x["id"])}" value="1"'
            f'{" checked" if x["id"] in cur_sols else ""}> {escape(x["name"])}</label>' for x in sols)
        fields = (f'<input type="hidden" name="company" value="{int(co["id"])}">'
                  + ui.select("category", "主分类", cat_html, required=False)
                  + ui.select("region", "地区", region_html, required=False)
                  + f'<label>企业简介（≤600 字）<textarea name="summary" rows="2" maxlength="600">'
                    f'{escape(prof["summary"] if prof else "")}</textarea></label>'
                  + inp("contact", "联系人", prof["contact"] if prof else "", 40)
                  + inp("site", "网址", prof["site"] if prof else "", 120)
                  + inp("phone", "电话", prof["phone"] if prof else "", 120)
                  + inp("name_en", "英文名称（留空=中文名）", co["name_en"], 120)
                  + f'<label>英文简介（≤600 字，留空=用中文）<textarea name="summary_en" rows="2" '
                    f'maxlength="600">{escape(prof["summary_en"] if prof else "")}</textarea></label>'
                  + inp("intro_motto", "片头口号（≤60 字）", intro["motto"] if intro else "", 60)
                  + inp("intro_color", "片头主色 #RRGGBB", intro["color"] if intro else "", 9)
                  + inp("intro_seconds", "片头秒数（1–60）", str(intro["seconds"]) if intro else "5", 2,
                        "number")
                  + inp("motto_en", "片头英文口号（留空=用中文）", intro["motto_en"] if intro else "", 60)
                  + (f'<label class="check"><input type="checkbox" name="intro" value="1"'
                     f'{" checked" if intro and intro["enabled"] else ""}> 启用进入片头</label>')
                  + (f'<label class="check"><input type="checkbox" name="portal" value="1"'
                     f'{" checked" if prof and prof["portal"] else ""}> 发布到门户（公开可见）</label>')
                  + ui.fieldset("应用场景（可多选）", sc_html or ui.hint("还没有场景。"))
                  + ui.fieldset("解决方案（可多选）", so_html or ui.hint("还没有解决方案。")))
        cards.append(ui.details(f'{escape(co["name"])}（企业 #{int(co["id"])}）'
                                + ("" if prof and prof["portal"] else " · 未公开"),
                                ui.form("portal-profile", fields, "保存企业资料")))
    return (ui.hint("一个企业一张卡片，值已预填——只改需要补的字段再保存即可。"
                    "「发布到门户」勾上后，该企业才会出现在门户与 Logo 墙。")
            + "".join(cards))


def admin_page(db, base=""):
    """Platform-only 行业门户 configuration."""
    cats = categories(db)
    scs = scenarios(db)
    sols = solutions(db)
    secs = sections(db)
    body = ui.section("概览", ui.pills([("分类", str(len(cats))),
                                        ("场景", str(len(scs))), ("解决方案", str(len(sols))),
                                        ("首页栏目", f'{sum(1 for r in secs if r["enabled"])}/{len(secs)} 显示'),
                                        ("一级地区", str(len(regions(db, level=1))))])
                      + ui.actions(ui.btn("预览门户", "/portal"),
                                   ui.btn("预览 Logo 墙", "/portal/wall"),
                                   ui.btn("返回工作台", "/workbench", ghost=True)),
                      cls="lead")
    body += ui.section("首页栏目",
                       "".join(f'<p><b>{escape(SECTION_LABELS.get(r["key"], (r["key"], ""))[0])}</b> · '
                               f'{escape(r["title"])} · 排序 {r["sort"]}'
                               f'{" · 已停用" if not r["enabled"] else ""}</p>' for r in secs)
                       + ui.hint("首页 /portal 的每个栏目都可改标题/文案、排序或停用；"
                                 "分类导航、按解决方案浏览、企业 Logo 墙按排序值从小到大显示。"))
    body += ui.details("编辑首页栏目", ui.grid([_section_form(r) for r in secs], 2))
    light_url = brand_url(db, "logo")
    dark_url = brand_url(db, "logo-dark")
    if light_url or dark_url:
        light_img = (f'<img class="portal-brand-preview portal-brand-light" src="{escape(light_url)}" '
                     f'alt="{escape(BRAND["product_name"])}">') if light_url else ui.hint("（未上传深色版）")
        dark_img = (f'<img class="portal-brand-preview portal-brand-dark" src="{escape(dark_url)}" '
                    f'alt="{escape(BRAND["product_name"])}">') if dark_url else ui.hint("（未上传白色版）")
        preview = (f'<div class="preview-split"><div>{light_img}</div>'
                   f'<div class="on-dark">{dark_img}</div></div>')
    else:
        preview = ui.hint("当前没有上传 Logo：门户首页左上角显示品牌名称文字。")
    forms = ('<form method="post" action="/portal-logo" enctype="multipart/form-data">'
             '<label>深色版 Logo（浅色底使用，推荐 SVG；PNG / JPEG / WebP 也可，≤ 2 MiB）'
             '<input type="file" name="logo" accept="image/png,image/jpeg,image/webp,image/svg+xml" required>'
             '</label><button>上传深色版</button></form>'
             '<form method="post" action="/portal-logo-dark" enctype="multipart/form-data">'
             '<label>白色版 Logo（深色底使用，推荐 SVG，≤ 2 MiB）'
             '<input type="file" name="logo" accept="image/png,image/jpeg,image/webp,image/svg+xml" required>'
             '</label><button>上传白色版</button></form>')
    removes = ""
    if light_url:
        removes += ui.form("portal-logo-remove", "", "清除深色版")
    if dark_url:
        removes += ui.form("portal-logo-remove-dark", "", "清除白色版")
    body += ui.section(
        "门户品牌",
        preview + forms + removes
        + ui.hint("门户首页左上角是明亮的 3D 背景，使用深色版 Logo；深色底页面使用白色版。"
                  "未上传时显示品牌名称文字。SVG 会做脚本与外链检查。"))
    companies = db.execute("select id,name from companies where id>0 order by name").fetchall()
    body += ui.details("门户域名（平台代管）",
                       ui.hint("在这里直接为企业设置二级域名、绑定 / 验证独立域名，不需要企业登录。"
                               "「检测」会做 DNS 解析与实际访问探测；独立域名的「验证 / 检测」会读取域名的验证文件。")
                       + (ui.grid([_domain_admin(db, c, base) for c in companies], 2) if companies
                          else ui.hint("还没有企业。")))
    body += ui.hint("门户按「行业门户」单行业运行：分类就是一座座展馆，不需要再配置行业。")
    body += ui.section("分类（每个分类 = 一座 3D 展览馆）",
                       "".join(f'<p><b>{escape(r["name"])}</b> · '
                               f'<code>{escape(r["slug"])}</code> · {escape(r["theme"])}'
                               f'{" · 已停用" if not r["enabled"] else ""}</p>' for r in cats)
                       or ui.hint("还没有分类。"))
    body += ui.details("新增 / 修改分类", _category_form(db))
    body += ui.section("应用场景", "".join(f'<p>{escape(r["name"])}'
                                           f'{" · 已停用" if not r["enabled"] else ""}</p>' for r in scs)
                       or ui.hint("还没有场景标签。"))
    body += ui.details("新增 / 修改场景", _scenario_form())
    body += ui.section("解决方案", "".join(f'<p>{escape(r["name"])}'
                                           f'{" · 已停用" if not r["enabled"] else ""}</p>' for r in sols)
                       or ui.hint("还没有解决方案。"))
    body += ui.details("新增 / 修改解决方案", _solution_form())
    body += ui.details("地区（三级）", _region_form(db))
    body += ui.advanced("更多（企业归类、展厅公开、示例数据）", [
        ui.details("企业归类与公开（新增用）", _profile_form(db)),
        ui.details("企业资料（逐个补全）", company_profile_forms(db)),
        ui.details("展厅发布到门户", _hall_form(db)),
        ui.details("载入示例行业与分类", ui.hint("仅用于试用 3D 效果；可逐个删除。")
                   + ui.form("portal-demo", "", "载入示例数据")),
    ], hint="配置一次就够，日常不需要展开。")
    return body
