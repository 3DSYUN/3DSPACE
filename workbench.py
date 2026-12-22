"""Local pilot of the enterprise showroom workbench. Python 3.10+, no packages."""
import contextlib
import getpass
import hashlib
import hmac
import html
import io
import http.cookies
import json
import os
from pathlib import Path
import re
import secrets
import signal
import sqlite3
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs
from urllib.request import urlopen
import bases
import scene
import library
import license
import domains
import hosts
import metrics
import i18n
import package
import points
import present
import tts
import market
import plans
import portal
import releases
import settings
import templates as studio
import ui
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ORIGIN_PATTERN = re.compile(r"(https?)://(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9.-]+)(?::([1-9]\d{0,4}))?", re.I)
MAX_DRAIN = 64 * 1024 * 1024  # matches the largest upload the workbench accepts

def config():
    """Resolve deployment settings each call: config file, then SHOWROOM_* overrides."""
    return settings.load()

def data_dir_default():
    """SHOWROOM_DATA_DIR (or the config file) wins; otherwise %LOCALAPPDATA%\\ShowroomV2."""
    return settings.data_dir(config()["server"]["data_dir"])

def port_default():
    return settings.port(config()["server"]["port"])

def check_origin(value, https_only=False):
    """Accept only scheme://host[:port] without path, query or credentials.

    Scheme and host are case-insensitive, and browsers send them lowercased, so the
    stored origin is normalised: https://WWW.3DS.YUN becomes https://www.3ds.yun.
    """
    m = ORIGIN_PATTERN.fullmatch((value or "").strip())
    if not m or (https_only and m[1].lower() != "https") or (m[3] and int(m[3]) > 65535):
        return None
    return m[0].lower()

_SETTINGS = config()
BRAND = settings.brand(_SETTINGS)
LICENSE_PUBLIC_KEY = _SETTINGS["license"]["public_key"]
LICENSE_FILE = _SETTINGS["license"]["file"]
# 企业二级域名的根域；空字符串 = 关闭多域名（只有 origin 可用）。
BASE_DOMAIN = hosts.base_domain(_SETTINGS["server"]["base_domain"])
DATA_DIR = data_dir_default()
DB = DATA_DIR / "workbench.sqlite3"
TTS_CACHE = DATA_DIR / "tts-cache"
HOST = _SETTINGS["server"]["host"] or "127.0.0.1"
PORT = port_default()
BUILD_ID = "showroom-v4.5.0-20261222"
URL = f"http://127.0.0.1:{PORT}"

def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)

def tts_options():
    """[tts] 是否启用 + 音频缓存上限（字节）。缺失或填错时按默认值处理。"""
    cfg = _SETTINGS.get("tts", settings.DEFAULTS["tts"])
    on = settings.as_bool(cfg.get("enabled", "0"), False)
    try:
        mib = max(0, int(cfg.get("cache_mib", "200")))
    except (TypeError, ValueError):
        mib = 200
    return on, mib << 20

SCHEMA = """
create table if not exists companies(id integer primary key,name text unique not null,
  name_en text not null default '');
create table if not exists users(id integer primary key,login text unique collate nocase not null,
 password text not null, role text not null, company integer references companies,
 phone text not null default '',
 check((role='platform' and company is null) or (role in ('admin','member') and company is not null)));
create table if not exists sessions(token text primary key,user integer references users,expires integer not null);
create table if not exists templates(id integer primary key,name text unique not null,description text not null,config text not null,
 premium integer not null default 0,points integer not null default 0);
create table if not exists grants(company integer references companies,template integer references templates,primary key(company,template));
create table if not exists halls(id integer primary key,company integer references companies not null,
 template integer references templates not null,name text not null,draft text not null,unique(company,name));
create table if not exists applications(
 id integer primary key autoincrement,
 name text not null,
 contact text not null default '',
 phone text not null default '',
 email text not null default '',
 region integer,
 summary text not null default '',
 categories text not null default '',
 scenarios text not null default '',
 solutions text not null default '',
 status text not null default 'pending',
 note text not null default '',
 company integer,
 actor text not null default '',
 created text not null default current_timestamp,
 decided text);
create index if not exists applications_status on applications(status, id);
"""

@contextlib.contextmanager
def database():
    with contextlib.closing(sqlite3.connect(DB, timeout=5)) as db:
        db.row_factory = sqlite3.Row
        db.execute("pragma foreign_keys=on")
        with db:
            yield db

def initialize():
    DB.parent.mkdir(parents=True, exist_ok=True)
    with database() as db:
        db.execute("pragma journal_mode=wal")
        db.executescript(SCHEMA)
        # 增量迁移（老库补列）：手机号 / 高级模板标记与积分价
        for table, column, spec in (("users", "phone", "text not null default ''"),
                                    ("templates", "premium", "integer not null default 0"),
                                    ("templates", "points", "integer not null default 0")):
            if column not in {r[1] for r in db.execute(f"pragma table_info({table})")}:
                db.execute(f"alter table {table} add column {column} {spec}")
        # 待审核的公司名唯一：防并发重复提交（历史数据已有重复时忽略，不影响启动）
        try:
            db.execute("create unique index if not exists applications_pending_name "
                       "on applications(name) where status='pending'")
        except (sqlite3.IntegrityError, sqlite3.OperationalError):
            pass
        db.executescript(scene.STATE)
        library.migrate(db)
        releases.migrate(db)
        studio.migrate(db)
        plans.migrate(db)
        bases.migrate(db)
        bases.seed(db, (ROOT / "standard.json").read_text("utf-8"))
        license.migrate(db)
        package.migrate(db)
        points.migrate(db)
        present.migrate(db)
        portal.migrate(db)
        domains.migrate(db)
        domains.invalidate()
        metrics.migrate(db)
        market.migrate(db)

class Notice(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)

def field(data, key, limit=80):
    v = data.get(key, "").strip()
    if not 1 <= len(v) <= limit:
        raise Notice(400, f"请填写有效内容（1–{limit} 字）。")
    return v

def number(data, key):
    v = data.get(key, "")
    if not re.fullmatch(r"[1-9][0-9]{0,15}", v):
        raise Notice(400, "请选择有效的项目。")
    return int(v)

def digest(password, salt):
    return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()

def password_hash(password):
    if not 6 <= len(password) <= 12:
        raise Notice(400, "密码长度须为 6–12 个字符。")
    salt = secrets.token_hex(16)
    return salt + ":" + digest(password, salt)

def add_user(db, login, password, role, company=None, phone=""):
    if company == studio.COMPANY:
        raise Notice(400,"平台设计室不能创建企业账号。")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,48}", login):
        raise Notice(400, "账号需为 3–48 位英文字母、数字、点、横线或下划线。")
    db.execute("insert into users(login,password,role,company,phone) values(?,?,?,?,?)",
               (login, password_hash(password), role, company, (phone or "").strip()[:40]))

def escape(x):
    return html.escape(str(x), quote=True)

def input_box(name, label, kind="text", limit=80):
    return ui.input_box(name, label, kind, limit)

def form(action, fields, button):
    return ui.form(action, fields, button)

def options(name, label, rows):
    return ui.select(name, label, ui.options(rows))

def section(title, content):
    return ui.section(title, content)

def account_fields():
    return (input_box("login", "登录账号", limit=48)
            + input_box("password", "密码（6–12 位）", "password", 12)
            + input_box("phone", "手机号（可选，也可用手机号登录）", limit=40))

def operations_panel(db,user):
    platform=user["role"]=="platform"
    targets=db.execute("""select u.id,c.name || ' / ' || u.login || ' · ' ||
        case when u.role='admin' then '管理员' else '会员' end ||
        ' · ' || coalesce(nullif(u.phone,''),'未设手机号') ||
        case when u.enabled=0 then '（停用）' else '' end as name
        from users u join companies c on u.company=c.id
        where c.id>0 and (? or (u.company=? and (u.role='member' or u.id=?))) order by c.name,u.login""",
        (platform,user["company"],user["id"])).fetchall()
    body=""
    if targets:
        select=options("id","账号",targets)
        body+=form("account",select+'<select name="action"><option value="disable">停用并退出登录</option><option value="enable">重新启用</option></select>',"确认账号状态")
        body+=form("account",select+'<input type="hidden" name="action" value="reset">'+input_box("password","新密码（6–12 位）","password",12),"重置密码并退出原会话")
        body+=form("account",select+'<input type="hidden" name="action" value="phone">'
                   +input_box("phone","手机号（可作登录名；留空清除）",limit=40),"保存手机号")
    if platform:
        companies=db.execute("""select id,name || case when enabled=0 then '（停用）' else '' end as name from companies where id>0 order by name""").fetchall()
        if companies:
            select=options("id","企业",companies)
            body+=form("company-state",select+'<select name="action"><option value="disable">停用企业</option><option value="enable">重新启用企业</option></select>',"确认企业状态")
            body+=form("new-admin",select+account_fields(),"添加企业管理员")
    log=db.execute("""select at,actor,action,target from operations where ? or company=? order by id desc limit 30""",
                   (platform,user["company"]))
    logs="".join(f'<p>{escape(r["at"])} UTC · {escape(r["actor"])} · {escape(r["action"])} · {escape(r["target"])}</p>' for r in log)
    return ("<details><summary>账号运维</summary>"+body+"</details>" if body else "")+"<details><summary>近期操作记录</summary>"+(logs or "暂无记录")+"</details>"

def operate(db,user,path,data):
    if not user or user["role"] not in ("admin","platform"):
        raise Notice(403,"无运维权限。")
    db.execute("begin immediate")
    target=number(data,"id")
    action=data.get("action")
    if path=="/release":
        if user["role"]!="admin":
            raise Notice(403,"仅企业管理员可管理展厅版本。")
        if not plans.allows(db, user["company"], "history"):
            raise Notice(403,"当前套餐不含发布历史与回退。")
        r=db.execute("""select r.* from releases r join halls h on h.id=r.hall where r.id=? and h.company=?""",(target,user["company"])).fetchone()
        if not r:
            raise Notice(404,"版本不存在。")
        hall=r["hall"]
        current=db.execute("select id from releases where hall=? and active=1",(hall,)).fetchone()
        if not current or current[0]!=number(data,"current") or r["active"]:
            raise Notice(409,"当前线上版本已变更，或所选版本已在线上。请刷新。")
        if action=="restore":
            db.execute("update releases set active=0 where hall=? and active=1",(hall,))
            db.execute("update releases set active=1 where id=?",(target,))
            db.execute("""update hall_state set live_config=?,live_revision=?,revision=revision+1 where hall=?""",(r["config"],r["revision"],hall))
            db.execute("delete from placements where hall=? and version='live'",(hall,))
            db.execute("insert into placements select hall,'live',slot,asset from placements where hall=? and version=?",(hall,f"v{target}"))
            label="回退上线"
        elif action=="delete":
            db.execute("delete from placements where hall=? and version=?",(hall,f"v{target}"))
            db.execute("delete from releases where id=?",(target,))
            label="删除历史版本"
        else:
            raise Notice(400,"无效的版本操作。")
        releases.audit(db,user["company"],user["login"],label,f"展厅 {hall} / V{target}")
        return
    if path=="/account":
        r=db.execute("select * from users where id=? and role!='platform' and company>0",(target,)).fetchone()
        if not r or (user["role"]!="platform" and
                     (r["company"]!=user["company"] or (r["role"]!="member" and r["id"]!=user["id"]))):
            raise Notice(403,"此账号不在管理范围内。")
        label={"reset":"重置密码","disable":"停用账号","enable":"启用账号"}.get(action)
        if action=="reset":
            db.execute("update users set password=? where id=?",(password_hash(data.get("password","")),target))
        elif action in ("enable","disable"):
            db.execute("update users set enabled=? where id=?",(action=="enable",target))
        elif action=="phone":
            phone=(data.get("phone") or "").strip()
            if phone and not re.fullmatch(r"[0-9+\-\s]{6,20}", phone):
                raise Notice(400,"手机号需为 6–20 位数字，可含 +、- 或空格。")
            db.execute("update users set phone=? where id=?",(phone[:40],target))
            label="修改手机号"
        else:
            raise Notice(400,"无效的账号操作。")
        if action!="phone":
            db.execute("delete from sessions where user=?",(target,))
        releases.audit(db,r["company"],user["login"],label,r["login"])
        return
    if user["role"]!="platform":
        raise Notice(403,"仅平台管理员可管理企业。")
    company=db.execute("select name from companies where id=?",(target,)).fetchone()
    if not company:
        raise Notice(404,"企业不存在。")
    if path=="/new-admin":
        login=field(data,"login",48)
        add_user(db,login,data.get("password",""),"admin",target,phone=data.get("phone",""))
        releases.audit(db,target,user["login"],"添加企业管理员",login)
    elif action in ("enable","disable"):
        db.execute("update companies set enabled=? where id=?",(action=="enable",target))
        db.execute("delete from sessions where user in (select id from users where company=?)",(target,))
        releases.audit(db,target,user["login"],"启用企业" if action=="enable" else "停用企业",company[0])
    else:
        raise Notice(400,"无效的企业操作。")

def licence(db):
    """Deployment licence state, read fresh each time (it can be installed at runtime)."""
    return license.status(db, LICENSE_PUBLIC_KEY, LICENSE_FILE)


def integer(data, key, low, high, label):
    raw = (data.get(key) or "").strip()
    if not re.fullmatch(r"\d{1,9}", raw) or not low <= int(raw) <= high:
        raise Notice(400, f"{label}需为 {low}–{high} 的整数。")
    return int(raw)


def feature_boxes():
    return ui.fieldset("包含功能",
                       "".join(ui.checkbox(key, label) for key, label in plans.FEATURES.items()))


def plans_panel(db):
    """Platform-only licence + plan panels, returned as collapsible blocks for the 「更多」 drawer."""
    state = licence(db)
    info = [f'<p>{escape(state["message"])}</p>']
    if state["state"] in ("valid", "expired"):
        info.append(f'<p>客户：{escape(state["customer"] or "-")} · 版本：{escape(state["plan"] or "-")} · '
                    f'到期：{escape(state["expires"] or "长期")}'
                    + (f'（剩余 {state["days"]} 天）' if state["days"] is not None else "") + "</p>")
        if state["max_companies"] is not None:
            info.append(f'<p>企业上限：{state["max_companies"]} 家</p>')
    licence_block = ui.details(
        "许可证：安装与状态",
        "".join(info)
        + form("license", ui.textarea("token", "许可证令牌", rows=4), "保存许可证")
        + form("license", '<input type="hidden" name="token" value="">', "移除许可证（回到不限制）"))
    companies = db.execute("select id,name from companies where id>0 order by name").fetchall()
    assigned = "".join(f'<p>{escape(r["name"])} · {escape(plans.limits(db, r["id"])["name"])}</p>'
                       for r in companies)
    pick = "".join(f'<option value="{p["code"]}">{escape(p["name"])}（{p["quota_mib"]} MiB）</option>'
                   for p in plans.catalog(db, "tenant"))
    assign_block = ui.details(
        "套餐：给企业分配",
        (assigned or "暂无企业")
        + (form("assign-plan", options("company", "企业", companies)
                + '<label>套餐<select name="code"><option value="">不限制（取消套餐）</option>'
                + pick + "</select></label>", "分配套餐") if companies else ""))
    catalogue = "".join(
        f'<p>{escape(p["name"])}（{p["code"]}）· 空间 {p["quota_mib"]} MiB · 展厅 {p["max_halls"]} · '
        f'会员 {p["max_members"]} · 功能：'
        + escape("、".join(plans.FEATURES.get(f, f) for f in json.loads(p["features"])) or "仅图片") + "</p>"
        for p in plans.catalog(db))
    catalogue_block = ui.details("套餐：档位目录", catalogue)
    editor_block = ui.details("套餐：新增 / 修改档位", form(
        "plan", input_box("code", "档位代码（小写字母/数字）", limit=24)
        + input_box("name", "档位名称")
        + input_box("quota_mib", "空间（MiB）", "number")
        + input_box("max_halls", "展厅上限", "number")
        + input_box("max_members", "会员上限", "number")
        + feature_boxes(), "保存档位"))
    return [licence_block, assign_block, catalogue_block, editor_block]


def administrate(db, user, path, data):
    """Platform-only: deployment licence and tenant plans."""
    if not user or user["role"] != "platform":
        raise Notice(403, "仅平台管理员可管理授权与套餐。")
    if path == "/license":
        token = (data.get("token") or "").strip()
        if len(token) > 8192:
            raise Notice(400, "许可证内容过长。")
        if token:
            if not LICENSE_PUBLIC_KEY:
                raise Notice(400, "尚未配置许可证公钥：请在 config 的 [license] public_key 填写发证方公钥。")
            try:
                license.verify(token, LICENSE_PUBLIC_KEY)
            except license.LicenseError as exc:
                raise Notice(400, str(exc))
        license.store_token(db, token)
        releases.audit(db, None, user["login"], "安装许可证" if token else "移除许可证", "-")
        return
    if path == "/assign-plan":
        company = number(data, "company")
        code = (data.get("code") or "").strip()
        if not db.execute("select 1 from companies where id=? and id>0", (company,)).fetchone():
            raise Notice(404, "企业不存在。")
        try:
            plans.assign(db, company, code)
        except ValueError as exc:
            raise Notice(400, str(exc))
        releases.audit(db, company, user["login"], "分配套餐", code or "不限制")
        return
    code = (data.get("code") or "").strip()
    if not re.fullmatch(r"[a-z0-9_-]{2,24}", code):
        raise Notice(400, "档位代码需为 2–24 位小写字母、数字、横线或下划线。")
    name = field(data, "name", 40)
    plans.save(db, code, name,
               integer(data, "quota_mib", 0, 1024 * 1024, "空间"),
               integer(data, "max_halls", 0, 100000, "展厅上限"),
               integer(data, "max_members", 0, 1000000, "会员上限"),
               [key for key in plans.FEATURES if data.get(key)])
    releases.audit(db, None, user["login"], "保存套餐", f"{code} / {name}")


def portal_manage(db, user, path, data):
    """Platform-only: 行业门户配置（行业 / 分类 / 场景 / 地区 / 企业归类 / 展厅公开）。"""
    if not user or user["role"] != "platform":
        raise Notice(403, "仅平台管理员可配置行业门户。")
    raw = (data.get("id") or "").strip()
    ident = int(raw) if re.fullmatch(r"[1-9]\d{0,14}", raw) else None

    def chosen(key):
        value = (data.get(key) or "").strip()
        return int(value) if re.fullmatch(r"[1-9]\d{0,14}", value) else 0

    if path == "/portal-industry":
        portal.save_industry(db, field(data, "name", 40), integer(data, "sort", 0, 9999, "排序"),
                             bool(data.get("enabled")), ident)
    elif path == "/portal-category":
        slug = (data.get("slug") or "").strip().lower()
        theme = (data.get("theme") or "").strip()
        if not portal.SLUG.fullmatch(slug):
            raise Notice(400, "地址标识需为 1–48 位小写字母、数字或横线。")
        if not portal.THEME.fullmatch(theme):
            raise Notice(400, "主题色需形如 #155679。")
        link = (data.get("link") or "").strip()
        if link and not re.fullmatch(r"(?:https?://[^\s\"'<>]+|/[^\s\"'<>]*)", link):
            raise Notice(400, "外部链接需为 http(s):// 或 / 开头的地址。")
        # 单行业门户：表单不再选行业，未指定时由 portal.save_category 落到门户主行业。
        portal.save_category(db, chosen("industry"), field(data, "name", 60), slug, theme.lower(),
                             integer(data, "sort", 0, 9999, "排序"), bool(data.get("enabled")), ident, link,
                             name_en=(data.get("name_en") or "").strip())
    elif path == "/portal-scenario":
        portal.save_scenario(db, field(data, "name", 40), integer(data, "sort", 0, 9999, "排序"),
                             bool(data.get("enabled")), ident,
                             name_en=(data.get("name_en") or "").strip())
    elif path == "/portal-solution":
        portal.save_solution(db, field(data, "name", 40), integer(data, "sort", 0, 9999, "排序"),
                             bool(data.get("enabled")), ident,
                             name_en=(data.get("name_en") or "").strip())
    elif path == "/portal-region":
        raw_sort = (data.get("sort") or "").strip()
        sort = int(raw_sort) if re.fullmatch(r"-?\d{1,4}", raw_sort) else 0
        portal.add_region(db, field(data, "name", 40), chosen("parent") or None, sort,
                          name_en=(data.get("name_en") or "").strip())
    elif path == "/portal-logo-remove":
        portal.clear_portal_logo(db, "logo")
    elif path == "/portal-logo-remove-dark":
        portal.clear_portal_logo(db, "logo-dark")
    elif path in ("/portal-slug", "/portal-slug-check", "/portal-domain",
                  "/portal-domain-verify", "/portal-domain-remove"):
        company = number(data, "company")
        if not db.execute("select 1 from companies where id=? and id>0", (company,)).fetchone():
            raise Notice(404, "企业不存在。")
        if path.startswith("/portal-slug"):
            if not BASE_DOMAIN:
                raise Notice(400, "平台未开启企业二级域名（config [server] base_domain）。")
            if path == "/portal-slug":
                try:
                    slug = domains.set_slug(db, company, data.get("slug", ""), BASE_DOMAIN)
                except domains.DomainError as exc:
                    raise Notice(exc.status, str(exc))
                releases.audit(db, company, user["login"], "设置二级域名", slug or "（清除）")
                return
            ok, host, detail = domains.check_slug(db, company, BASE_DOMAIN)
            releases.audit(db, company, user["login"], "检测二级域名", f"{host or '（未设置）'}：{detail}")
            if not ok:
                raise Notice(400, detail)
            return
        name = hosts.hostname(data.get("domain", ""))
        if path == "/portal-domain":
            try:
                domains.add_domain(db, company, name, BASE_DOMAIN)
            except domains.DomainError as exc:
                raise Notice(exc.status, str(exc))
            releases.audit(db, company, user["login"], "添加独立域名", name)
            return
        if path == "/portal-domain-verify":
            ok, host, detail = domains.check_domain(db, company, name)
            releases.audit(db, company, user["login"], "检测独立域名", f"{host}：{detail}")
            if not ok:
                raise Notice(400, detail)
            return
        domains.remove_domain(db, company, name)
        releases.audit(db, company, user["login"], "移除独立域名", name)
        return
    elif path == "/portal-section":
        key = (data.get("key") or data.get("id") or data.get("section") or "").strip()
        if key not in portal.SECTION_KEYS:
            raise Notice(400, "栏目不存在。")
        enabled = (data.get("enabled") or "").strip().lower() in ("1", "true", "on", "yes")
        title = (data.get("title") or data.get("name") or "").strip()
        if not 1 <= len(title) <= 200:
            raise Notice(400, "请填写有效内容（1–200 字）。")
        portal.save_section(db, key, title, integer(data, "sort", 0, 9999, "排序"), enabled,
                            title_en=(data.get("title_en") or "").strip())
    elif path == "/portal-profile":
        company = number(data, "company")
        portal.save_profile(db, company, chosen("industry"), chosen("category"), chosen("region"),
                            (data.get("summary") or "").strip(), (data.get("site") or "").strip(),
                            (data.get("phone") or "").strip(), bool(data.get("portal")),
                            # 表单里没带联系人字段（老表单）时不覆盖原有联系人
                            contact=((data.get("contact") or "").strip() if "contact" in data else None))
        # 英文资料：空着保持原值（平台批量表单不清掉企业自己填过的英文）
        portal.save_bilingual(db, company, data.get("name_en", ""), data.get("summary_en", ""),
                              data.get("motto_en", ""), only_if_given=True)
        portal.set_scenarios(db, company,
                             [int(k[2:]) for k in data if k.startswith("sc") and k[2:].isdigit() and data[k]])
        portal.set_solutions(db, company,
                             [int(k[2:]) for k in data if k.startswith("so") and k[2:].isdigit() and data[k]])
        motto = (data.get("intro_motto") or "").strip()
        if len(motto) > 60:
            raise Notice(400, "片头口号请控制在 60 字以内。")
        color = (data.get("intro_color") or "").strip()
        if color and not portal.THEME.fullmatch(color):
            raise Notice(400, "片头主色需形如 #155679。")
        raw = (data.get("intro_seconds") or "5").strip()
        seconds = int(raw) if re.fullmatch(r"\d{1,2}", raw) and 1 <= int(raw) <= 60 else 5
        portal.save_intro(db, company, motto, color.lower(), seconds, bool(data.get("intro")))
    elif path == "/portal-hall":
        hall = number(data, "hall")
        if not db.execute("select 1 from halls where id=? and company>0", (hall,)).fetchone():
            raise Notice(404, "展厅不存在。")
        portal.set_hall_portal(db, hall, data.get("published") == "1")
    elif path == "/portal-demo":
        portal.load_demo(db)
    else:
        raise Notice(404, "页面不存在。")
    releases.audit(db, None, user["login"], "门户配置", path)


def manage_domains(db, user, path, data):
    """企业管理员：二级域名（本平台根域下）与独立域名（付费客户绑定）。"""
    if not user or user["role"] != "admin":
        raise Notice(403, "仅企业管理员可管理门户域名。")
    company = user["company"]
    if path == "/company-slug":
        if not BASE_DOMAIN:
            raise Notice(400, "平台未开启企业二级域名（config [server] base_domain）。")
        try:
            slug = domains.set_slug(db, company, data.get("slug", ""), BASE_DOMAIN)
        except domains.DomainError as exc:
            raise Notice(exc.status, str(exc))
        releases.audit(db, company, user["login"], "设置二级域名", slug or "（清除）")
        return
    if path == "/company-domain":
        try:
            domains.add_domain(db, company, data.get("domain", ""), BASE_DOMAIN)
        except domains.DomainError as exc:
            raise Notice(exc.status, str(exc))
        releases.audit(db, company, user["login"], "添加独立域名", hosts.hostname(data.get("domain", "")))
        return
    name = hosts.hostname(data.get("domain", ""))
    if path == "/company-domain-verify":
        try:
            domains.verify(db, company, name)
        except domains.DomainError as exc:
            raise Notice(exc.status, str(exc))
        releases.audit(db, company, user["login"], "验证独立域名", name)
        return
    if path == "/company-domain-remove":
        domains.remove_domain(db, company, name)
        releases.audit(db, company, user["login"], "移除独立域名", name)
        return
    raise Notice(404, "页面不存在。")


def package_manage(db, user, path, data):
    """增值服务：企业申请离线打包；平台管理员审批（审批只留痕，下载仍看套餐）。"""
    if path == "/package-apply":
        if not user or user["role"] != "admin" or not user["company"]:
            raise Notice(403, "仅企业管理员可申请展厅离线打包。")
        note = (data.get("note") or "").strip()
        if len(note) > 500:
            raise Notice(400, "需求说明请控制在 500 字以内。")
        package.apply(db, user["company"], user["login"], note)
        releases.audit(db, user["company"], user["login"], "申请离线打包", note[:80] or "-")
        return
    if not user or user["role"] != "platform":
        raise Notice(403, "仅平台管理员可审批离线打包申请。")
    rid = number(data, "id")
    status = (data.get("status") or "").strip()
    decision = (data.get("decision") or "").strip()
    if status not in ("approved", "rejected"):
        raise Notice(400, "请选择通过或驳回。")
    if len(decision) > 300:
        raise Notice(400, "审批备注请控制在 300 字以内。")
    if not db.execute("select 1 from package_requests where id=?", (rid,)).fetchone():
        raise Notice(404, "申请不存在。")
    package.decide(db, rid, status, user["login"], decision)
    releases.audit(db, None, user["login"], "审批离线打包", f"#{rid} {status}")


def domains_page(db, user):
    """企业管理员看到的「门户域名」页：二级域名 + 独立域名与验证指引。"""
    company = user["company"]
    slug = domains.slug_of(db, company)
    rows = domains.domains_of(db, company)
    verified = sum(1 for r in rows if r["verified"])
    body = ui.section("概览", ui.pills([
        ("二级域名", slug or "未设置"),
        ("独立域名", f"{verified} 已验证 / {len(rows)} 个"),
    ]), cls="lead")
    if BASE_DOMAIN:
        address = f"https://{slug}.{BASE_DOMAIN}/" if slug else "（未设置）"
        body += ui.details("企业二级域名", ui.hint(f"当前访问地址：{address}；形如 <简称>.{BASE_DOMAIN}")
                           + form("company-slug",
                                  ui.input_box("slug", "英文简称（2–32 位小写字母、数字或横线）", limit=32),
                                  "保存简称")
                           + ui.hint("留空保存即清除。保留名与已被占用的简称不能用。"))
    else:
        body += ui.section("企业二级域名",
                           ui.hint("平台没有开启二级域名：需在 config 的 [server] base_domain 配置根域。"))
    cards = []
    for row in rows:
        if row["verified"]:
            cards.append(ui.card(f'<b>{escape(row["domain"])}</b> · 已验证'
                                 + ui.actions(ui.btn("打开", f'https://{row["domain"]}/', ghost=True))
                                 + form("company-domain-remove",
                                        f'<input type="hidden" name="domain" value="{escape(row["domain"])}">',
                                        "移除")))
        else:
            cards.append(ui.card(
                f'<b>{escape(row["domain"])}</b> · 待验证'
                + ui.hint(f'把下面这行令牌放到 https://{row["domain"]}{domains.VERIFY_PATH}'
                          f'（域名要先解析到本服务器）')
                + f'<p><code>{escape(row["token"])}</code></p>'
                + form("company-domain-verify",
                       f'<input type="hidden" name="domain" value="{escape(row["domain"])}">', "立即验证")
                + form("company-domain-remove",
                       f'<input type="hidden" name="domain" value="{escape(row["domain"])}">', "移除")))
    body += ui.section("独立域名（付费客户专用）",
                       ui.grid(cards, 2) if cards else ui.hint("还没有绑定独立域名。"))
    body += ui.details("绑定一个新的独立域名",
                       form("company-domain",
                            ui.input_box("domain", "域名，例如 showroom.yourcompany.com", limit=253),
                            "添加并取得验证令牌")
                       + ui.hint("添加后需要在域名根放一个验证文件；验证通过之前不会生效。"))
    body += ui.actions(ui.btn("返回工作台", "/workbench", ghost=True))
    return body


def profile_en_page(db, user):
    """企业管理员：填写英文资料（英文模式下展示；留空回退中文）。"""
    row = portal.bilingual_of(db, user["company"])
    if not row:
        raise Notice(404, "企业不存在。")

    def area(name, label, value, limit):
        return (f'<label>{escape(label)}<textarea name="{name}" rows="4" maxlength="{limit}">'
                f'{escape(value)}</textarea></label>')

    return (ui.section("英文资料（英文模式下显示）",
                       ui.hint("中文名、中文简介与中文口号由平台维护；这里只填英文。"
                               "英文模式下优先显示英文，留空自动回退中文。")
                       + ui.form("profile-en",
                                 f'<label>英文名称（≤120 字）<input name="name_en" maxlength="120" '
                                 f'value="{escape(row["name_en"])}"></label>'
                                 + area("summary_en", "英文简介（≤600 字）", row["summary_en"], 600)
                                 + f'<label>片头英文口号（≤60 字）<input name="motto_en" maxlength="60" '
                                   f'value="{escape(row["motto_en"])}"></label>',
                                 "保存英文资料"))
            + ui.section("当前中文（对照）",
                         f'<p class="muted">中文名：{escape(row["name"])}</p>'
                         f'<p class="muted">中文简介：{escape(row["summary"]) or "（暂无）"}</p>'
                         f'<p class="muted">中文口号：{escape(row["motto"]) or "（暂无，片头会用简介首行）"}</p>'
                         + ui.actions(ui.btn("返回工作台", "/workbench", ghost=True))))


def stats_page(db, user):
    """企业管理员：自己企业在门户上的流量。"""
    company = user["company"]
    data = metrics.for_company(db, company, 30)
    week = metrics.for_company(db, company, 7)
    names = {r["id"]: r["name"] for r in db.execute("select id,name from halls where company=?", (company,))}
    body = ui.section("概览", ui.pills([
        ("30 天总浏览", str(data["total"])),
        ("企业主页", f'{data["company"]}（7 天 {week["company"]}）'),
        ("展厅合计", f'{sum(data["halls"].values())}（7 天 {sum(week["halls"].values())}）'),
    ]), cls="lead")
    if data["hall_ids"]:
        body += ui.section("各展厅浏览", "".join(
            f'<p>{escape(names.get(hid, str(hid)))} · {data["halls"].get(hid, 0)} 次</p>'
            for hid in data["hall_ids"]))
    else:
        body += ui.section("各展厅浏览", ui.hint("还没有展厅。"))
    days, counts = metrics.for_company_series(db, company, 14)
    detail = "".join(f'<p>{day} · {count} 次</p>' for day, count in zip(days, counts) if count)
    body += ui.details("最近 14 天明细", detail or ui.hint("最近 14 天没有访问。"))
    body += ui.hint("只统计门户页面的公开访问（爬虫已过滤），不含登录后的工作台操作，也不记录 IP 与浏览器信息。")
    body += ui.actions(ui.btn("返回工作台", "/workbench", ghost=True))
    return body


def stats_section(db):
    """平台：门户整体流量看板（放在行业门户配置页里）。"""
    totals = metrics.totals(db, 30)
    week = metrics.totals(db, 7)
    pills = ui.pills([(metrics.LABELS[kind], f'{week[kind]} / {totals[kind]}（7 天 / 30 天）')
                      for kind in metrics.KINDS])

    def label(kind, target):
        if kind in ("category", "tour"):
            row = db.execute("select name from categories where slug=?", (target,)).fetchone()
            return row[0] if row else target
        table = {"company": "companies", "solution": "solutions"}.get(kind, "halls")
        row = db.execute(f"select name from {table} where id=?", (target,)).fetchone()
        return row[0] if row else target

    blocks = []
    for kind in ("category", "tour", "solution", "company", "hall"):
        rows = metrics.top(db, kind, 30, 10)
        if rows:
            blocks.append(ui.details(f'{metrics.LABELS[kind]} · 前 10', "".join(
                f'<p>{escape(label(kind, r["target"]))} · {r["hits"]} 次</p>' for r in rows)))
    return ui.section("访问统计（门户）",
                      pills + ("".join(blocks) or ui.hint("最近 30 天还没有门户访问。"))
                      + ui.hint("只统计公开门户页面，爬虫已过滤；数据保留 400 天，不记录 IP 与浏览器信息。"))


def login_page(db):
    """登录页：居中毛玻璃弹窗，顶部用门户品牌 Logo（未上传则用文字品牌）。"""
    logo_url = portal.brand_url(db, "logo") or portal.brand_url(db, "logo-dark")
    if logo_url:
        brand = (f'<img class="login-logo" src="{escape(logo_url)}" '
                 f'alt="{escape(BRAND["product_name"])}">')
    else:
        brand = (f'<div class="login-wordmark"><i></i>'
                 f'<span>{escape(BRAND["product_name"])}</span></div>')
    return ('<div class="login-card">' + brand
            + '<h1>登录展厅</h1>'
            + ui.hint(f'{BRAND["workbench_name"]}：请使用企业账号登录。')
            + form("login", input_box("login", "账号 / 手机号", limit=48)
                   + input_box("password", "密码", "password", 128), "登录")
            + '<p class="muted" style="margin-top:14px">还没有账号？'
              '<a href="/join">企业申请加入</a> · 平台审核通过后即可登录</p>'
            + '</div>')


def preview_page(db, user, hid):
    """手机 / iPad / 桌面三档设备预览：用 iframe 实时加载该展厅（服务端版，无需单文件包）。"""
    row = db.execute("""select h.id,h.name,h.company,coalesce(s.revision,0) as revision,
                               coalesce(s.live_revision,-1) as live_revision
                        from halls h left join hall_state s on s.hall=h.id where h.id=?""", (hid,)).fetchone()
    if not row:
        raise Notice(404, "展厅不存在。")
    if not user or user["role"] not in ("platform", "admin", "member"):
        raise Notice(403, "请先登录后再预览展厅。")
    if user["role"] != "platform" and row["company"] != user["company"]:
        raise Notice(403, "只能预览本企业的展厅。")
    # 企业管理员看**当前草稿**（发布后客户看到的就是它）；平台可看自己模板设计厅的草稿；
    # 会员与企业展厅（平台）一律看线上已发布版本。
    own_draft = user["role"] == "admin" and row["company"] == user["company"]
    template_design = user["role"] == "platform" and row["company"] == studio.COMPANY
    if own_draft or template_design:
        mode = "preview"
    else:
        mode = "live" if row["live_revision"] is not None else "preview"
    rev = int(row["revision"])
    body = ui.page_header("手机 / iPad 预览 · " + row["name"],
                          form("logout", "", "退出") + i18n.button())
    ICON_ANDROID = ('<svg viewBox="0 0 24 24" fill="currentColor"><path d="M6 10.2h12V16a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2z"/>'
                    '<path d="M8.3 6.3 6.9 4.9l.8-.8 1.6 1.6a6.2 6.2 0 0 1 5.4 0l1.6-1.6.8.8-1.4 1.4A4.7 4.7 0 0 1 17.2 9H6.8a4.7 4.7 0 0 1 1.5-2.7Z"/>'
                    '<circle cx="9.6" cy="7.7" r=".75" fill="#fff"/><circle cx="14.4" cy="7.7" r=".75" fill="#fff"/></svg>')
    ICON_APPLE = ('<svg viewBox="0 0 24 24" fill="currentColor"><path d="M16.4 12.7c0-2.2 1.8-3.3 1.9-3.4-1-1.5-2.6-1.7-3.2-1.7-1.4-.1-2.6.8-3.3.8'
                  '-.7 0-1.7-.8-2.8-.8-1.4 0-2.8.8-3.5 2.1-1.5 2.6-.4 6.5 1.1 8.6.7 1 1.6 2.2 2.7 2.1 1.1 0 1.5-.7 2.8-.7 1.3 0 1.6.7 2.7.7'
                  '1.2 0 1.9-1 2.6-2.1.8-1.2 1.2-2.4 1.2-2.4-.1 0-2.2-.9-2.2-3.2Zm-2.2-6.1c.6-.7 1-1.7.9-2.7-.9 0-1.9.6-2.5 1.3-.6.6-1 1.6-.9 2.6 1 .1 1.9-.5 2.5-1.2Z"/></svg>')
    ICON_PORTRAIT = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
                     '<rect x="7" y="3" width="10" height="18" rx="2.6"/><path d="M10.6 18.2h2.8"/></svg>')
    ICON_LANDSCAPE = ('<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round">'
                      '<rect x="3" y="7" width="18" height="10" rx="2.6"/><path d="M18.2 10.6v2.8"/></svg>')

    def icon(attr, value, svg, label, title):
        return (f'<button type="button" class="dev-icon" data-{attr}="{value}" title="{escape(title)}" '
                f'aria-label="{escape(title)}">{svg}<small>{escape(label)}</small></button>')

    subs = (
        '<div class="dev-sub" data-for="phone">'
        + icon("os", "android", ICON_ANDROID, "安卓", "安卓手机")
        + icon("os", "ios", ICON_APPLE, "苹果", "苹果手机")
        + '<span class="dev-sep"></span>'
        + icon("orient", "portrait", ICON_PORTRAIT, "竖屏", "竖屏")
        + icon("orient", "landscape", ICON_LANDSCAPE, "横屏", "横屏")
        + '</div>'
        '<div class="dev-sub" data-for="tablet" hidden>'
        + icon("orient", "portrait", ICON_PORTRAIT, "竖屏", "竖屏")
        + icon("orient", "landscape", ICON_LANDSCAPE, "横屏", "横屏")
        + '</div>'
        '<div class="dev-sub" data-for="desktop" hidden>'
        + icon("orient", "landscape", ICON_LANDSCAPE, "横屏", "横屏窗口")
        + icon("orient", "portrait", ICON_PORTRAIT, "竖屏", "竖向窗口")
        + '</div>')
    body += ('<section><div class="dev-chips">'
             '<button type="button" data-device="phone" class="on">手机</button>'
             '<button type="button" data-device="tablet">iPad</button>'
             '<button type="button" data-device="desktop">桌面</button>'
             '</div>' + subs
             + (f'<p class="dev-sync" id="devSyncRow"><span id="devSync">已同步 · V{rev}'
                f'（{"草稿" if mode == "preview" else "线上已发布"}）</span>'
                '<button type="button" id="devReload">立即刷新预览</button>'
                '<em>在设计室保存的修改会自动同步到这里</em></p>')
             + f'<div class="dev-stage" id="devStage" data-hall="{hid}" data-rev="{rev}">'
               '<div class="dev-frame" id="devFrame" '
               'data-device="phone" data-os="ios" data-orient="portrait">'
               '<div class="dev-winbar"><i></i><i></i><i></i><span>展厅预览</span></div>'
               '<div class="dev-screen">'
               f'<iframe id="devIframe" src="/scene/{hid}-{mode}?device=phone&pr=2&guest=1&r={rev}" '
               'title="展厅预览" loading="lazy" allow="fullscreen; xr-spatial-tracking"></iframe>'
               '<span class="dev-notch"></span><span class="dev-hole"></span><span class="dev-hbar"></span>'
               '</div></div></div>'
             + '<p class="dev-note" id="devNote"></p>'
             + ui.hint("按设备逻辑分辨率与像素密度渲染：手机 / iPad 用 2× 渲染，桌面 1×；帧率与真机可能有差异。"
                       "预览的是当前草稿（含未发布的修改），发布后客户看到的就是它。")
             + '</section>')
    return body


def registration_section(db, company):
    """企业登录后展示申请加入时填写并经平台审核确认的基础信息。"""
    co = db.execute("select name from companies where id=?", (company,)).fetchone()
    prof = dict(portal.profile(db, company) or {})
    app_row = db.execute("""select * from applications where company=?
                            order by case when status='approved' then 0 else 1 end, id desc limit 1""",
                         (company,)).fetchone()
    app = dict(app_row) if app_row else {}
    def names(table, ids):
        ids = [int(i) for i in ids]
        if not ids:
            return []
        marks = ",".join("?" * len(ids))
        return [r[0] for r in db.execute(
            f"select name from {table} where id in ({marks}) order by sort,name", ids)]
    category = ""
    if prof.get("category"):
        row = db.execute("select name from categories where id=?", (prof["category"],)).fetchone()
        category = row[0] if row else ""
    if not category and app.get("categories"):
        category = "、".join(id_names(db, "categories", app["categories"]))
    scens = names("scenarios", portal.company_scenarios(db, company))
    if not scens and app.get("scenarios"):
        scens = id_names(db, "scenarios", app["scenarios"])
    sols = names("solutions", portal.company_solutions(db, company))
    if not sols and app.get("solutions"):
        sols = id_names(db, "solutions", app["solutions"])
    region_id = prof.get("region") or app.get("region")
    region = portal.region_label(db, region_id) if region_id else ""
    fields = [
        ("公司名称", co[0] if co else (app.get("name") or "")),
        ("联系人", prof.get("contact") or app.get("contact") or ""),
        ("手机号", prof.get("phone") or app.get("phone") or ""),
        ("邮箱", app.get("email") or ""),
        ("所在地区", region),
        ("展馆分类", category),
        ("应用场景", "、".join(scens)),
        ("解决方案", "、".join(sols)),
        ("企业简介", prof.get("summary") or app.get("summary") or ""),
    ]
    detail = "".join(f'<p><b>{escape(label)}</b>：{escape(value or "（未填）")}</p>'
                     for label, value in fields)
    meta = []
    if app:
        meta.append(f'申请提交 {escape(app.get("created") or "")} UTC')
        if app.get("decided"):
            meta.append(f'审核 {escape(app.get("decided"))} UTC · {escape(app.get("actor") or "")}')
        meta.append(APPLY_NAMES.get(app.get("status"), app.get("status") or ""))
    body = (ui.hint("以下为申请注册并经平台审核确认的企业基础信息。"
                    "如需修改分类、简介等资料，请联系平台管理员。")
            + ui.card(detail + (f'<p class="muted">{" · ".join(meta)}</p>' if meta else "")))
    return ui.section("企业基础信息", body)


def home(db, user):
    if not user:
        return section("登录展厅", form("login", input_box("login", "账号 / 手机号", limit=48)
                                       + input_box("password", "密码", "password", 128), "登录"))
    if user["role"] == "member":
        rows = db.execute("""select h.id,h.name from halls h join hall_state s on s.hall=h.id
                            where company=? and live_revision is not null order by h.id desc""",(user["company"],)).fetchall()
        cards = [ui.card(f'<b>{escape(r["name"])}</b>'
                         + ui.actions(ui.btn("进入展厅", f'/scene/{r["id"]}-live'),
                                      ui.btn("手机 / iPad 预览", f'/preview/{r["id"]}', ghost=True)))
                 for r in rows]
        return (registration_section(db, user["company"])
                + ui.section("我的展厅", ui.grid(cards, 2) if cards
                             else ui.hint("暂无已发布展厅。企业发布后，将在这里展示。")))
    if user["role"] == "platform":
        companies = db.execute("select id,name from companies where id>0 order by name").fetchall()
        templates = db.execute("""select t.id,t.name,t.description,t.premium,t.points,d.hall,s.live_revision,s.revision from templates t
            join template_designs d on d.template=t.id join hall_state s on s.hall=d.hall order by t.name""").fetchall()
        published = [r for r in templates if r["live_revision"] is not None]
        state = licence(db)
        used_total = sum(library.usage(db, co["id"])[0] for co in companies)
        # 第一屏只放一眼要看懂的状态，其余按重要度往下排
        body = ui.section("概览", ui.pills([
            ("企业", f"{len(companies)} 家"),
            ("模板", f"{len(templates)} 个 · 已发布 {len(published)}"),
            ("素材占用", f"{used_total/library.MIB:.2f} MiB"),
            ("授权", {"valid": "有效", "expired": "已过期", "invalid": "无效", "none": "未安装"}[state["state"]]),
        ]) + ui.actions(ui.btn("基础库（数字人装配）", "/base"),
                        ui.btn("平台模板素材库", "/library", ghost=True),
                        ui.btn("行业门户配置", "/portal-admin", ghost=True),
                        ui.btn("预览门户", "/portal", ghost=True)), cls="lead")

        # 主要工作对象：平台模板
        if templates:
            cards = [ui.card(f'<b>{escape(r["name"])}</b> · '
                             + ('未发布' if r["live_revision"] is None else
                                '已发布' if r["live_revision"] == r["revision"] else '有未发布修改')
                             + (f' · <span class="pill">高级 · {int(r["points"])} 积分</span>' if int(r["premium"]) else '')
                             + f'<p>{escape(r["description"])}</p>'
                             + ui.actions(ui.btn("设计模板", f'/scene/{r["hall"]}-edit'),
                                          ui.btn("预览与发布", f'/scene/{r["hall"]}-preview', ghost=True))
                             + form("template",
                                    f'<input type="hidden" name="tid" value="{int(r["id"])}">'
                                    '<label class="check"><input type="checkbox" name="premium" value="1"'
                                    + (" checked" if int(r["premium"]) else "")
                                    + '> 高级模板（用此模板新建展厅扣积分）</label>'
                                    + f'<label>积分价<input name="points" type="number" min="0" max="100000" step="1" value="{int(r["points"])}"></label>',
                                    "保存高级设置"))
                     for r in templates]
            body += ui.section("平台模板", ui.grid(cards, 2))
        else:
            body += ui.section("平台模板", ui.hint("还没有模板。用下面的「制作模板」创建一个，再设计并发布给企业。"))

        # 常用动作只留最简单的表单；带参数的复杂选项在「更多」里
        body += ui.details("制作模板", ui.hint("默认使用 RC5 标准配置；创建后在 3D 场景里设计空间与布展。"
                           "勾选「高级模板」并填积分价后，企业用该模板新建展厅会扣对应积分（余额不足则拒绝）；"
                           "不勾选则对企业免费。")
                           + form("template", input_box("name", "模板名称")
                                  + input_box("description", "模板简介", limit=240)
                                  + '<label class="check"><input type="checkbox" name="premium" value="1"> 高级模板（用此模板新建展厅扣积分）</label>'
                                  + '<label>积分价<input name="points" type="number" min="0" max="100000" step="1" value="20"></label>'
                                  + '<input type="hidden" name="source" value="standard">', "创建模板草稿"))

        body += applications_section(db, user)

        # 企业与授权：企业、模板授权、套餐、空间用量合并成一行一家
        granted = db.execute("""select c.id,c.name,group_concat(t.name,'、') as names from companies c
            left join grants g on g.company=c.id left join templates t on t.id=g.template
            where c.id>0 group by c.id order by c.name""").fetchall()
        lines = []
        for co in granted:
            used, limit = library.usage(db, co["id"])
            lines.append(f'<p><b>{escape(co["name"])}</b> · {escape(co["names"] or "暂无模板")}'
                         f' · {escape(plans.limits(db, co["id"])["name"])}'
                         f' · {used/library.MIB:.2f} / {limit/library.MIB:g} MiB</p>')
        body += ui.section("企业与授权", "".join(lines) or ui.hint("先开通一家企业，再为它分配模板。"))
        body += ui.details("开通企业", ui.hint("创建企业时会同时生成该企业的管理员账号。")
                           + form("company", input_box("name", "企业名称") + account_fields(), "创建企业和管理员"))
        if companies and published:
            body += ui.section("分配模板", form("grant", options("company", "企业", companies)
                + options("template", "模板", published)
                + '<label>操作<select name="mode"><option value="allow">授权使用</option><option value="deny">撤销授权</option></select></label>', "确认"))

        # 增值服务申请：平台集中审批
        body += package.admin_panel(db)

        # 复杂与低频功能：全部收进一个「更多」抽屉
        more = [ui.details("制作模板（自定义配置 JSON）", form("template", input_box("name", "模板名称")
                    + input_box("description", "模板简介", limit=240)
                    + '<label>配置来源<select name="source"><option value="standard">RC5 标准配置</option>'
                      '<option value="custom">粘贴 RC5 配置 JSON</option></select></label>'
                    + '<label>自定义配置（选标准时无需填写）<textarea name="config"></textarea></label>',
                    "创建模板草稿"))]
        if companies:
            stats = []
            for co in companies:
                used, limit = library.usage(db, co["id"])
                stats.append(f'<p>{escape(co["name"])}：{used/library.MIB:.2f} / {limit/library.MIB:g} MiB</p>')
            more.append(ui.details("企业空间配额（手动覆盖套餐）", "".join(stats)
                                   + form("quota", options("company", "企业", companies)
                                          + input_box("mib", "配额（MiB；0 表示停止新增）", "number"), "保存配额")))
        more.append(points.admin_section(db, user))
        more.append(present.admin_section(db, user))
        more += plans_panel(db)
        more.append(operations_panel(db, user))
        body += ui.advanced("更多（高级设置与运维）", more,
                            hint="需要填参数或很少用到的功能都在这里，日常使用不必展开。")
        return body

    # 企业工作台
    c = user["company"]
    halls = db.execute("""select h.id,h.name,t.name as source,s.live_revision from halls h join templates t on t.id=h.template
                         left join hall_state s on s.hall=h.id where h.company=? order by h.id desc""", (c,)).fetchall()
    limits = plans.limits(db, c)
    counts = plans.used(db, c)
    used, limit = library.usage(db, c)

    def cap(value):
        return "不限" if value is None else str(value)

    body = ui.section("概览", ui.pills([
        ("展厅", f'{counts["halls"]}/{cap(limits["max_halls"])}'),
        ("套餐", limits["name"]),
        ("素材", f"{used/library.MIB:.2f} / {limit/library.MIB:g} MiB"),
        ("积分", str(points.balance(db, c))),
        ("会员", f'{counts["members"]}/{cap(limits["max_members"])}'),
    ]) + ui.actions(ui.btn("打开企业素材库", "/library"),
                    ui.btn("积分与明细", "/points", ghost=True),
                    ui.btn("一端控多端演示", "/present", ghost=True)), cls="lead")
    body += registration_section(db, c)

    # 主要工作对象：本企业的展厅
    cards = []
    offline_allowed = plans.allows(db, c, package.FEATURE)
    for h in halls:
        buttons = ui.btn("编辑草稿", f'/scene/{h["id"]}-edit')
        buttons += ui.btn("手机 / iPad 预览", f'/preview/{h["id"]}', ghost=True)
        if h["live_revision"] is not None:
            buttons += ui.btn("查看已发布版", f'/scene/{h["id"]}-live', ghost=True)
            if offline_allowed:
                buttons += ui.btn("下载离线包", f'/export/hall/{h["id"]}', ghost=True)
        mark = "" if h["live_revision"] is not None else ' <span class="pill">未发布</span>'
        cards.append(ui.card(f'<b>{escape(h["name"])}</b> <small>来自 {escape(h["source"])}</small>{mark}'
                             + ui.actions(buttons) + releases.controls(db, h["id"])))
    body += ui.section("我的展厅", ui.grid(cards, 2) if cards
                       else ui.hint("还没有展厅，从下方「可用模板」创建第一个。"))
    if not offline_allowed and any(h["live_revision"] is not None for h in halls):
        body += ui.hint("增值服务：专业版及以上套餐可把已发布展厅打包成离线本机展示包（不需要平台与网络）。")
    body += package.panel(db, c, offline_allowed)

    templates = db.execute("""select t.* from templates t join grants g on g.template=t.id
        join template_designs d on d.template=t.id join hall_state s on s.hall=d.hall
        where company=? and s.live_revision is not null order by t.name""", (c,)).fetchall()
    cards = [ui.card(f'<b>{escape(t["name"])}</b>'
                     + (f' <span class="pill">高级 · {int(t["points"])} 积分</span>' if int(t["premium"]) else '')
                     + f'<p>{escape(t["description"])}</p>'
                     + form("hall", f'<input type="hidden" name="template" value="{t["id"]}">'
                            + input_box("name", "新展厅名称"),
                            ("创建草稿（扣 %d 积分）" % int(t["points"]))
                            if (int(t["premium"]) and int(t["points"]) > 0) else "创建草稿"))
                 for t in templates]
    body += ui.section("可用模板", ui.grid(cards, 2) if cards else ui.hint("暂无可用模板，请联系平台管理员。"))

    # 辅助信息与运维：折叠起来
    members = db.execute("select login from users where company=? and role='member' order by login", (c,)).fetchall()
    body += ui.advanced("更多（会员与账号运维）", [
        ui.details("企业会员", "<p>" + ("、".join(escape(r["login"]) for r in members) or "暂无普通会员") + "</p>"
                   + form("member", account_fields(), "添加普通会员")),
        ui.details("企业资料（中英文）",
                   ui.hint("英文模式下显示企业的英文名、英文简介与片头英文口号；留空自动用中文。")
                   + ui.actions(ui.btn("填写英文资料", "/profile-en"))),
        ui.details("门户域名与流量", ui.hint("设置企业二级域名、绑定自己的独立域名，并查看门户访问量。")
                   + ui.actions(ui.btn("管理门户域名", "/domain"), ui.btn("查看门户流量", "/stats", ghost=True))),
        ui.details("数字人导购（胸牌）", ui.hint("给每个展厅配置导购姓名、性别、胸牌职位、底色、大小与胸牌图片；挂带颜色跟随展厅主点缀色。")
                   + ui.actions(ui.btn("配置数字人导购", "/guide"))),
        operations_panel(db, user),
    ], hint="日常布展不需要用到这些。")
    return body

GUIDE_TEXT = re.compile(r"[<>&\"'`\\]")


def guide_clean(value, limit):
    """Plain text only: the hall draft validator rejects markup and quotes."""
    return GUIDE_TEXT.sub("", (value or "").strip())[:limit]


def guide_defaults(cfg):
    g = cfg.get("guide") if isinstance(cfg.get("guide"), dict) else {}

    def num(key, default, lo, hi):
        try:
            value = int(g.get(key, default))
        except (TypeError, ValueError):
            return default
        return max(lo, min(hi, value))

    return {
        "name": guide_clean(g.get("name"), 24),
        "gender": "male" if g.get("gender") == "male" else "female",
        "badgeTitle": guide_clean(g.get("badgeTitle"), 16) or "产品顾问",
        "badgeFinish": "silver" if g.get("badgeFinish") == "silver" else "white",
        "badgeWidth": num("badgeWidth", 85, 40, 140),
        "badgeHeight": num("badgeHeight", 37, 20, 80),
        "badgeX": num("badgeX", 0, -50, 50),
        "badgeY": num("badgeY", 0, -50, 50),
        "badgeZ": num("badgeZ", 0, -20, 50),
        "followLogo": g.get("followLogo") is not False,
        "strap": bool(g.get("strap")),
    }


ATTACH_LABELS = (("bip01spine2", "胸部"), ("bip01spine1", "胸口下方"), ("bip01spine", "腹部"),
                 ("bip01neck1", "颈部（上）"), ("bip01neck", "颈部"), ("bip01lclavicle", "左肩"),
                 ("bip01rclavicle", "右肩"), ("bip01pelvis", "腰部"))


def attach_label(key):
    for k, name in ATTACH_LABELS:
        if k == key:
            return name
    return "胸部"


FLOOR_LABELS = (("keep", "保留现场地面"), ("terrazzo", "水磨石"),
                ("marble_white", "白色大理石"), ("marble_dark", "深色大理石"),
                ("granite_dark", "深色花岗岩"), ("microcement", "微水泥 · 暖白"),
                ("screed", "水泥自流平"), ("epoxy_gray", "环氧地坪 · 浅灰"),
                ("epoxy_blue", "环氧地坪 · 深蓝"), ("epoxy_green", "环氧地坪 · 草绿"),
                ("oak", "浅橡木地板"), ("walnut", "胡桃木地板"),
                ("carpet_gray", "展厅地毯 · 深灰"), ("carpet_blue", "展厅地毯 · 蓝灰"),
                ("polish_tile", "镜面抛光砖"))


WALL_LABELS = (("theme", "跟随主题（默认）"), ("paint_white", "乳胶漆 · 珍珠白"),
               ("paint_warm", "乳胶漆 · 暖白"), ("paint_gray", "乳胶漆 · 浅灰"),
               ("paint_deep", "乳胶漆 · 深灰"), ("paint_black", "乳胶漆 · 石墨黑"),
               ("art_clay", "艺术涂料 · 陶土"), ("art_green", "艺术涂料 · 雾霾绿"),
               ("art_blue", "艺术涂料 · 灰蓝"), ("microcement", "微水泥 · 暖白"),
               ("wood_oak", "木饰面 · 浅橡木"), ("wood_walnut", "木饰面 · 胡桃木"),
               ("wood_gray", "木饰面 · 灰橡"), ("stone_white", "岩板 · 雪白"),
               ("stone_gray", "岩板 · 灰"), ("terrazzo_wall", "水磨石墙板"),
               ("metal_brush", "拉丝不锈钢"), ("metal_black", "烤漆黑（亮）"),
               ("fabric_gray", "布艺软包 · 深灰"), ("fabric_blue", "布艺软包 · 蓝灰"),
               ("brick_white", "文化砖 · 白"), ("gloss_panel", "亮面饰面板"))

GLASS_LABELS = (("default", "原样（不做处理）"), ("clear", "透明玻璃"), ("ultra", "超白玻璃"),
                ("frosted", "磨砂玻璃"), ("gray", "灰玻"), ("bronze", "茶玻"), ("blue", "蓝玻"),
                ("reeded", "长虹玻璃"), ("mirror", "镜面玻璃"))


def base_glass_name(db):
    key = bases.glass(db)
    for k, name in GLASS_LABELS:
        if k == key:
            return name
    return GLASS_LABELS[0][1]


def base_floor_name(db):
    key = bases.floor(db)
    for k, name in FLOOR_LABELS:
        if k == key:
            return name
    return FLOOR_LABELS[0][1]


def base_manage(db, user, data):
    """平台：设置基础库的地板材质（模板/展厅只继承，全平台统一）。"""
    if not user or user["role"] != "platform":
        raise Notice(403, "仅平台管理员可修改基础库。")
    floors, walls = dict(FLOOR_LABELS), dict(WALL_LABELS)
    glasses = dict(GLASS_LABELS)
    # 允许只提交其中一个（旧页面/局部表单），缺的保持原值
    key = data.get("floor") or bases.floor(db)
    wall = data.get("wall") or bases.wall(db)
    glass = data.get("glass") or bases.glass(db)
    if key not in floors:
        raise Notice(400, "请选择有效的地面材质。")
    if wall not in walls:
        raise Notice(400, "请选择有效的墙面材质。")
    if glass not in glasses:
        raise Notice(400, "请选择有效的玻璃预设。")
    cfg = bases.config(db) or {}
    v3 = cfg.get("v3")
    if not isinstance(v3, dict):
        v3 = {}
    v3["floor"] = key
    v3["wall"] = wall
    v3["glass"] = glass
    cfg["v3"] = v3
    # 入口门头（A4）公司名称立体字：平台统一设定，新建模板/展厅继承
    if data.get("entrance_form") == "1":
        ent = cfg.get("entrance") if isinstance(cfg.get("entrance"), dict) else {}
        size_raw = (data.get("entrance_size") or "").strip()
        depth_raw = (data.get("entrance_depth") or "").strip()
        ent["use"] = data.get("entrance_use") == "1"
        ent["size"] = (max(60, min(600, int(size_raw))) / 1000) if re.fullmatch(r"\d{1,3}", size_raw) else ent.get("size", 0.3)
        ent["depth"] = (max(0, min(300, int(depth_raw))) / 1000) if re.fullmatch(r"\d{1,3}", depth_raw) else ent.get("depth", 0.06)
        cfg["entrance"] = ent
    bases.save(db, json.dumps(cfg, ensure_ascii=False))
    releases.audit(db, None, user["login"], "基础库默认材质",
                   f'{floors[key]} / {walls[wall]} / {glasses[glass]}')
    db.commit()


def base_page(db):
    """平台：基础库（新建模板/展厅从这里继承，含数字人胸牌装配）。"""
    base = bases.row(db)
    cfg = bases.config(db) or {}
    guide = cfg.get("guide") or {}
    rig = guide.get("rig") or {}

    def spec(gender, title):
        r = rig.get(gender) or {}
        sz = r.get("size") if isinstance(r.get("size"), list) and len(r.get("size")) == 2 else \
            [guide.get("badgeWidth", 85), guide.get("badgeHeight", 37)]
        pos = r.get("pos") if isinstance(r.get("pos"), list) else [0, 0, 0]
        rot = r.get("rot") if isinstance(r.get("rot"), list) else [0, 0, 0]
        state = "已设置（模板继承这一套）" if r.get("set") else "未单独设置：车间默认为「贴合身体」的自动位置"
        return (f'<p><b>{title}</b> · {state}<br>'
                f'挂接位置 {escape(attach_label(r.get("attach")))}'
                f' · 尺寸 {sz[0]}×{sz[1]} mm'
                f' · 位移 {pos[0]}, {pos[1]}, {pos[2]} mm'
                f' · 旋转 {rot[0]}, {rot[1]}, {rot[2]}°</p>')

    body = ui.section("数字人 · 胸牌装配",
                      ui.hint("这是平台级装配规格：新建模板与新展厅直接继承；模板与企业都不能改这里。"
                              "在 3D 里可以点选胸牌，直接拖动、Shift 拖动旋转、滚轮缩放。")
                      + spec("female", "女士 · 小艾") + spec("male", "男士 · 小安")
                      + ui.actions(ui.btn("进入 3D 调整（基础库）", "/scene/base-edit"),
                                   ui.btn("工作台", "/workbench", ghost=True)))
    body += ui.section("基础库内容",
                       ui.pills([
                           ("地板材质", base_floor_name(db)),
                           ("布局部件", f"{len(cfg.get('layout') or [])} 件"),
                           ("三维展品", f"{len(cfg.get('exhibits') or [])} 件"),
                           ("素材引用", f"{len(cfg.get('resources') or {})} 个"),
                           ("展台玻璃", base_glass_name(db)),
                           ("材质覆盖", f"{len(cfg.get('materialOverrides') or [])} 处"),
                           ("修订", f"V{base['revision'] if base else 0}"),
                       ])
                       + ui.hint("基础库里的一切都会被子模板/子展厅继承："
                                 "空间与造型墙、展具与展台、材质与贴图、灯光氛围，以及数字人胸牌装配。"
                                 "要新增基础物件，直接在这里「进入 3D 调整」里布置即可（后续会再拆出更细的「基础物件库」）。"))
    body += ui.section("地面 / 墙面 / 玻璃材质（平台默认）",
                       ui.form("base", ui.select("floor", "地面材质", "".join(
                           f'<option value="{k}"{" selected" if k == bases.floor(db) else ""}>{name}</option>'
                           for k, name in FLOOR_LABELS))
                           + ui.select("wall", "墙面材质", "".join(
                               f'<option value="{k}"{" selected" if k == bases.wall(db) else ""}>{name}</option>'
                               for k, name in WALL_LABELS))
                           + ui.select("glass", "展台玻璃", "".join(
                               f'<option value="{k}"{" selected" if k == bases.glass(db) else ""}>{name}</option>'
                               for k, name in GLASS_LABELS)), "保存默认材质")
                       + ui.hint("这是**新建模板/展厅的默认地面、墙面与展台玻璃**；建好之后，每个模板/展厅都能在 3D 里"
                                 "点「部件库 → A1 地板 / A2 墙面模块 / 玻璃展台」，换材质、微调颜色与花纹大小。"))
    ent = cfg.get("entrance") if isinstance(cfg.get("entrance"), dict) else {}
    ent_size = int(round(float(ent.get("size") if ent.get("size") is not None else 0.3) * 1000))
    ent_depth = int(round(float(ent.get("depth") if ent.get("depth") is not None else 0.06) * 1000))
    ent_checked = " checked" if ent.get("use", True) else ""
    body += ui.section("入口门头 · 公司名称立体字",
                       ui.hint("入口门头（A4）不再放 Logo，改为显示<b>公司名称的立体字</b>。这里设定大小与立体度，"
                               "新建模板 / 展厅继承，企业只继承不能改；实际展厅会显示该企业自己的公司名。")
                       + ui.form("base",
                                 '<input type="hidden" name="entrance_form" value="1">'
                                 '<label class="check"><input type="checkbox" name="entrance_use" value="1"'
                                 + ent_checked + '> 显示公司名称</label>'
                                 + f'<label>文字大小（mm）<input name="entrance_size" type="number" min="60" max="600" step="10" value="{ent_size}"></label>'
                                 + f'<label>立体度（mm）<input name="entrance_depth" type="number" min="0" max="300" step="5" value="{ent_depth}"></label>',
                                 "保存入口门头文字"))
    body += ui.section("继承与权限",
                       "<p>模板 / 展厅：<b>只继承、不能覆盖</b>（要改就改这里，全平台一致）。</p>"
                       "<p>企业管理员：只能更换胸牌图片、职位文字、姓名与「是否跟随展厅 Logo」。</p>")
    return body


def guide_manage(db, user, path, data):
    """企业管理员：数字人导购（姓名 / 性别 / 胸牌 / 胸牌图片）。挂带颜色跟随展厅主点缀色。"""
    if not user or user["role"] not in ("admin", "platform"):
        raise Notice(403, "仅企业管理员或平台管理员可配置数字人导购。")
    hid = number(data, "hall")
    company = user["company"] if user["company"] else studio.COMPANY
    row = db.execute("select id,name,draft from halls where id=? and company=?",
                     (hid, company)).fetchone()
    if not row:
        raise Notice(404, "展厅不存在。")
    try:
        cfg = json.loads(row["draft"])
    except (TypeError, ValueError):
        raise Notice(400, "展厅草稿无法读取，请先在 3D 场景里保存一次。")
    if not isinstance(cfg, dict):
        raise Notice(400, "展厅草稿无法读取。")
    base = guide_defaults(cfg)
    platform = user["role"] == "platform"          # 平台超管才能调大小与位置

    def sized(key, low, high, label):
        if not platform:
            return base[key]                        # 企业管理员：保持平台设定的尺寸/位置
        raw = (data.get(key) or "").strip()
        if not re.fullmatch(r"-?\d{1,4}", raw) or not low <= int(raw) <= high:
            raise Notice(400, f"{label}需为 {low}–{high} 的整数（毫米）。")
        return int(raw)

    cfg["guide"] = {
        "name": guide_clean(data.get("name"), 24),
        "gender": "male" if data.get("gender") == "male" else "female",
        "badgeTitle": guide_clean(data.get("badgeTitle"), 16) or base["badgeTitle"],
        "badgeFinish": "silver" if data.get("badgeFinish") == "silver" else "white",
        "badgeWidth": sized("badgeWidth", 40, 140, "胸牌宽度"),
        "badgeHeight": sized("badgeHeight", 20, 80, "胸牌高度"),
        "badgeX": sized("badgeX", -50, 50, "胸牌左右"),
        "badgeY": sized("badgeY", -50, 50, "胸牌上下"),
        "badgeZ": sized("badgeZ", -20, 50, "胸牌前后"),
        "followLogo": bool(data.get("followLogo")),
        "strap": (bool(data.get("strap")) if platform else base["strap"]),
        "show": True,
        "logo": None,
    }
    resources = cfg.get("resources") if isinstance(cfg.get("resources"), dict) else {}
    badge = (data.get("badge") or "").strip()
    if badge == "0":
        resources.pop("badge", None)
    elif re.fullmatch(r"[1-9]\d{0,14}", badge):
        media = db.execute("select id,kind from media where id=? and company=?",
                           (int(badge), company)).fetchone()
        if not media or media["kind"] != "image":
            raise Notice(400, "胸牌图片需为本企业素材库里的图片。")
        resources["badge"] = int(badge)
        cfg["guide"]["followLogo"] = False
    cfg["resources"] = resources
    db.execute("insert into hall_state(hall) values(?) on conflict do nothing", (hid,))
    db.execute("update halls set draft=? where id=?", (json.dumps(cfg, ensure_ascii=False), hid))
    db.execute("update hall_state set revision=revision+1 where hall=?", (hid,))
    if resources.get("badge"):
        library.place(db, hid, "draft", "badge", resources["badge"])
    else:
        db.execute("delete from placements where hall=? and version='draft' and slot='badge'", (hid,))
    releases.audit(db, user["company"], user["login"], "保存数字人导购", row["name"])


def guide_page(db, user):
    """企业管理员：数字人导购设置（每个展厅一张卡）。"""
    company = user["company"] if user["company"] else studio.COMPANY
    halls = db.execute("""select h.id,h.name,h.draft,s.live_revision from halls h
        left join hall_state s on s.hall=h.id where h.company=? order by h.id desc""",
        (company,)).fetchall()
    if not halls:
        return ui.section("数字人导购", ui.hint("还没有展厅：先在「可用模板」里创建草稿，再回来配置导购。"))
    platform = user["role"] == "platform"
    cards = []
    for h in halls:
        try:
            cfg = json.loads(h["draft"])
        except (TypeError, ValueError):
            cfg = {}
        if not isinstance(cfg, dict):
            cfg = {}
        g = guide_defaults(cfg)
        refs = cfg.get("resources") if isinstance(cfg.get("resources"), dict) else {}
        badge_id = refs.get("badge")
        badge_name = None
        if badge_id:
            found = db.execute("select name from media where id=?", (badge_id,)).fetchone()
            badge_name = found[0] if found else None
        gender_options = "".join(f'<option value="{v}"{" selected" if g["gender"] == v else ""}>{t}</option>'
                                 for v, t in (("female", "女 · 小艾"), ("male", "男 · 小安")))
        gender = f'<label>性别<select name="gender" required>{gender_options}</select></label>'
        finish_options = "".join(f'<option value="{v}"{" selected" if g["badgeFinish"] == v else ""}>{t}</option>'
                                 for v, t in (("white", "白色"), ("silver", "银灰")))
        finish = f'<label>胸牌底色<select name="badgeFinish" required>{finish_options}</select></label>'
        if platform:
            rows = "".join(
                f'<label>{label}<input name="{key}" type="number" min="{lo}" max="{hi}" value="{g[key]}" required></label>'
                for key, label, lo, hi in (
                    ("badgeWidth", "胸牌宽度 mm", 40, 140), ("badgeHeight", "胸牌高度 mm", 20, 80),
                    ("badgeX", "胸牌左右 mm", -50, 50), ("badgeY", "胸牌上下 mm", -50, 50),
                    ("badgeZ", "胸牌前后 mm", -20, 50)))
            rows += (f'<label class="ck"><input type="checkbox" name="strap" value="1"'
                     f'{" checked" if g["strap"] else ""}> 胸牌挂带（实验）</label>')
        else:
            rows = ('<p class="muted">胸牌的大小与位置由平台统一设置；企业管理员只能更换胸牌图片与文字。</p>')
        checked = ' checked' if g["followLogo"] else ''
        fields = (
            f'<input type="hidden" name="hall" value="{h["id"]}">'
            f'<input type="hidden" name="badge" value="">'
            f'<label>导购姓名（留空用默认「小艾 / 小安」）<input name="name" maxlength="24" value="{escape(g["name"])}"></label>'
            f'{gender}'
            f'<label>胸牌职位<input name="badgeTitle" maxlength="16" value="{escape(g["badgeTitle"])}"></label>'
            f'{finish}'
            f'{rows}'
            f'<label class="ck"><input type="checkbox" name="followLogo" value="1"{checked}> 胸牌 Logo 跟随展厅 Logo</label>'
            f'<label>胸牌图片（可选，上传后覆盖 Logo）<input type="file" accept="image/*" data-badge-upload></label>'
            f'<p><small>当前：{escape(badge_name or "跟随展厅 Logo")}</small> '
            f'<button type="button" data-guide-clear>清除胸牌图片</button></p>'
            f'<output data-guide-status aria-live="polite"></output>')
        mark = "已发布" if h["live_revision"] is not None else "未发布"
        cards.append(ui.card(f'<b>{escape(h["name"])}</b> <small>{mark} · 挂带颜色自动跟随该展厅主点缀色</small>'
                             + form("guide", fields, "保存数字人导购设置")))
    tip = ("胸牌画面默认用企业 Logo，也可以给这个展厅单独上传一张图片。"
           + ("大小与位置也由你设置。" if platform else "大小与位置由平台统一设置，企业只能改图片与文字。"))
    return ui.section("数字人导购（胸牌）",
                      ui.hint(tip + "保存后进入展厅刷新即可看到；发布后访客看到的也是这套设置。")
                      + ui.grid(cards, 1)
                      + '<script src="/guide.js" defer></script>')


# ------------------------------------------------------------ 企业申请加入 -
APPLY_PENDING, APPLY_APPROVED, APPLY_REJECTED = "pending", "approved", "rejected"
APPLY_NAMES = {APPLY_PENDING: "待审核", APPLY_APPROVED: "已开通", APPLY_REJECTED: "已驳回"}


def optional_id(data, key):
    """可选的下拉/隐藏字段：空值或非法值都当 0（不限/未填）。"""
    raw = (data.get(key) or "").strip()
    return int(raw) if re.fullmatch(r"[1-9][0-9]{0,15}", raw) else 0


def picked_ids(db, data, prefix, table):
    """表单多选（pc12 / ps3 / po5 …）：只收真实存在的 id。"""
    ids = set()
    for key in list(data):
        if not key.startswith(prefix):
            continue
        tail = key[len(prefix):]
        if tail.isdigit() and data.get(key) and \
                db.execute("select 1 from %s where id=?" % table, (int(tail),)).fetchone():
            ids.add(int(tail))
    return sorted(ids)


def id_names(db, table, raw):
    """把申请表里存的 id 列表还原成名字（按排序）。"""
    try:
        ids = [int(i) for i in json.loads(raw or "[]")]
    except (TypeError, ValueError):
        return []
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    return [r[0] for r in db.execute("select name from %s where id in (%s) order by sort,name"
                                     % (table, marks), ids)]


def apply_submit(db, data):
    """访客提交「企业申请加入」：公司名称 + 联系人 + 手机号必填，地区与详细资料可选。"""
    name = field(data, "name", 60)
    contact = field(data, "contact", 40)
    phone = (data.get("phone") or "").strip()[:40]
    if not re.fullmatch(r"[0-9+\-\s]{6,20}", phone):
        raise Notice(400, "请填写有效的手机号（手机号必填）。")
    email = (data.get("email") or "").strip()[:80]
    if email and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise Notice(400, "邮箱格式不正确（可留空）。")
    summary = (data.get("summary") or "").strip()[:600]
    region = optional_id(data, "region")
    if region and not db.execute("select 1 from regions where id=?", (region,)).fetchone():
        raise Notice(400, "请选择有效地区。")
    cats = picked_ids(db, data, "pc", "categories")
    scens = picked_ids(db, data, "ps", "scenarios")
    sols = picked_ids(db, data, "po", "solutions")
    if db.execute("select 1 from applications where status=? and name=?",
                  (APPLY_PENDING, name)).fetchone():
        raise Notice(409, "这家公司已提交过申请，请等待平台审核。")
    aid = db.execute("""insert into applications(name,contact,phone,email,region,summary,
                        categories,scenarios,solutions) values(?,?,?,?,?,?,?,?,?)""",
                     (name, contact, phone, email, region or None, summary,
                      json.dumps(cats), json.dumps(scens), json.dumps(sols))).lastrowid
    releases.audit(db, None, "(申请)", "企业申请加入", name)
    return aid


def applications(db, status=None, limit=200):
    sql = "select * from applications"
    args = []
    if status:
        sql += " where status=?"
        args.append(status)
    sql += " order by id desc limit ?"
    args.append(max(1, min(int(limit), 500)))
    return db.execute(sql, args).fetchall()


def decide_application(db, user, aid, action, data):
    """平台：通过申请（开通企业 + 写入企业资料 + 建管理员账号）或驳回。"""
    if not user or user["role"] != "platform":
        raise Notice(403, "仅平台管理员可审核企业申请。")
    row = db.execute("select * from applications where id=?", (aid,)).fetchone()
    if not row or row["status"] != APPLY_PENDING:
        raise Notice(404, "申请不存在或已处理。")
    if action == "reject":
        db.execute("update applications set status=?,note=?,actor=?,decided=current_timestamp where id=?",
                   (APPLY_REJECTED, (data.get("note") or "").strip()[:200], user["login"], aid))
        releases.audit(db, None, user["login"], "驳回企业申请", row["name"])
        return f'已驳回：{row["name"]}（申请人可联系平台补充资料后重新提交）。'
    if action != "approve":
        raise Notice(400, "未知操作。")
    state = licence(db)
    if state["state"] == "expired":
        raise Notice(403, "许可证已过期，暂不能新增企业；请联系发证方续期。")
    if state["state"] == "valid" and state["max_companies"] is not None:
        count = db.execute("select count(*) from companies where id>0").fetchone()[0]
        if count >= state["max_companies"]:
            raise Notice(409, f'已达许可证的企业上限（{state["max_companies"]} 家）。')
    name = (data.get("name") or row["name"]).strip()[:60]
    if not name:
        raise Notice(400, "请填写公司名称。")
    if db.execute("select 1 from companies where name=?", (name,)).fetchone():
        raise Notice(409, "已有同名企业，请改名后重试。")
    phone = (row["phone"] or "").strip()
    login = (data.get("login") or "").strip()[:48]
    if not login:                                   # 留空时用手机号当登录名
        login = re.sub(r"[^0-9A-Za-z_.-]", "", phone) or phone
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,48}", login):
        raise Notice(400, "请填写有效的企业管理员登录名（留空时将用申请里的手机号）。")
    password = (data.get("password") or "").strip() or "123456"   # 初始密码
    cid = db.execute("insert into companies(name,enabled) values(?,1)", (name,)).lastrowid
    add_user(db, login, password, "admin", cid, phone=phone)
    slug = (data.get("slug") or "").strip()
    if slug:
        if not BASE_DOMAIN:
            raise Notice(400, "平台未开启企业二级域名（config [server] base_domain）。")
        try:
            domains.set_slug(db, cid, slug, BASE_DOMAIN)
        except domains.DomainError as exc:
            raise Notice(exc.status, str(exc))
    summary = (data.get("summary") or row["summary"] or "").strip()[:600]
    category = optional_id(data, "category")
    if not category:                      # 审核时没选主分类 → 用申请里多选的第一个
        try:
            first = json.loads(row["categories"] or "[]")
        except (TypeError, ValueError):
            first = []
        category = int(first[0]) if first else 0
    region = optional_id(data, "region") or (row["region"] or 0)
    portal.save_profile(db, cid, portal.default_industry(db) or 0, category or 0, region or None,
                        summary, "", row["phone"] or "", False, contact=row["contact"])
    portal.set_scenarios(db, cid, json.loads(row["scenarios"] or "[]"))
    portal.set_solutions(db, cid, json.loads(row["solutions"] or "[]"))
    db.execute("update applications set status=?,company=?,actor=?,decided=current_timestamp where id=?",
               (APPLY_APPROVED, cid, user["login"], aid))
    points.start(db, cid, user["login"])
    releases.audit(db, cid, user["login"], "审核开通企业", name)
    return (f'已开通：{name}（企业 #{cid}）\n'
            f'管理员登录名：{login}\n初始密码：{password}\n'
            "请把登录名（或手机号）与初始密码转给企业管理员；登录后请尽快在「账号」里修改密码（6–12 位）。"
            "企业登录后可在「门户域名」设置二级域名，在「企业资料」补英文。")


def join_form(db):
    """申请表单：必填（公司名称 / 联系人）+ 可选（联系方式 / 地区 / 简介 / 分类 / 场景 / 方案）。"""
    region_opts = "".join(f'<option value="{int(r["id"])}">{escape(r["label"])}</option>'
                          for r in portal.region_tree(db))
    regions = ui.select("region", "所在地区",
                        '<option value="" selected>（可不填）</option>' + region_opts, required=False)
    cats = portal.categories(db, only_enabled=True)
    scens = portal.scenarios(db, True)
    sols = portal.solutions(db, True)
    return form("join",
                ui.input_box("name", "公司名称", limit=60)
                + ui.input_box("contact", "联系人", limit=40)
                + ui.input_box("phone", "手机号（必填）", limit=40)
                + ui.input_box("email", "邮箱（可不填）", limit=80, required=False)
                + regions
                + ui.textarea("summary", "企业简介（可不填，≤600 字）")
                + ui.fieldset("展馆分类（可多选；审核通过时以「主分类」为准）",
                              "".join(ui.checkbox("pc%d" % c["id"], c["name"]) for c in cats)
                              or ui.hint("还没有分类。"))
                + ui.fieldset("应用场景（可多选）",
                              "".join(ui.checkbox("ps%d" % s["id"], s["name"]) for s in scens)
                              or ui.hint("还没有场景。"))
                + ui.fieldset("解决方案（可多选）",
                              "".join(ui.checkbox("po%d" % s["id"], s["name"]) for s in sols)
                              or ui.hint("还没有解决方案。")),
                "提交申请")


def join_page(db):
    return (ui.page_header("企业申请加入", ui.btn("返回登录", "/workbench", ghost=True))
            + ui.section("申请加入",
                         ui.hint("填好后由平台审核；通过后平台会开通企业账号并通知你。"
                                 "手机号必填，可直接用作登录名；初始密码 123456，登录后可自行修改（6–12 位）。"
                                 "带 * 的为必填，其他资料可选（填了会一起写入企业资料）。")
                         + join_form(db), cls="lead"))


JOIN_JS = ('document.addEventListener("DOMContentLoaded",function(){'
           'var o=document.createElement("div");o.className="joinModal";'
           'o.innerHTML=\'<div class="joinModalCard"><b>申请已提交</b>'
           '<p>平台收到你的申请后会尽快审核；通过后会开通企业账号并通知你。</p>'
           '<button type="button">知道了</button></div>\';'
           'document.body.appendChild(o);'
           'o.querySelector("button").onclick=function(){o.remove()};});')
JOIN_CSS = ('<style>.joinModal{position:fixed;inset:0;z-index:4000;background:rgba(12,20,38,.45);'
            'display:flex;align-items:center;justify-content:center;padding:18px}'
            '.joinModalCard{background:#fff;color:#152f43;border-radius:14px;padding:18px 20px;'
            'max-width:360px;width:100%;box-shadow:0 18px 50px rgba(0,0,0,.3);text-align:left}'
            '.joinModalCard b{display:block;font-size:17px;margin-bottom:8px}'
            '.joinModalCard p{margin:0 0 14px;color:#4a5a70}'
            '.joinModalCard button{min-height:40px;padding:0 18px;border:0;border-radius:10px;'
            'background:#145581;color:#fff;font:inherit;cursor:pointer}</style>')


def join_done_page(db):
    return (ui.section("申请已提交",
                       ui.hint("平台收到你的申请后会尽快审核；通过后会开通企业账号并通知你。"
                               "若资料不全，平台可能联系你补充。"
                               "审核通过后，登录名可用你留的登录名，或直接用手机号，初始密码 123456。")
                       + ui.actions(ui.btn("返回登录", "/workbench")))
            + JOIN_CSS + '<script src="/join.js" defer></script>')


def application_card(db, row, user):
    """一张申请表：资料 + （待审核时）通过/驳回操作。"""
    cats = id_names(db, "categories", row["categories"])
    scens = id_names(db, "scenarios", row["scenarios"])
    sols = id_names(db, "solutions", row["solutions"])
    region = portal.region_label(db, row["region"]) if row["region"] else "（未填）"
    bits = [f'{APPLY_NAMES.get(row["status"], row["status"])}', f'提交 {row["created"]} UTC']
    if row["company"]:
        bits.append(f'企业 #{int(row["company"])}')
    if row["decided"]:
        bits.append(f'审核 {row["decided"]} UTC · {row["actor"]}')
    detail = (f'<p><b>{escape(row["name"])}</b></p>'
              f'<p class="muted">{escape(" · ".join(bits))}</p>'
              f'<p>联系人：{escape(row["contact"])}'
              + (f' · {escape(row["phone"])}' if row["phone"] else "")
              + (f' · {escape(row["email"])}' if row["email"] else "") + '</p>'
              f'<p>地区：{escape(region)}</p>'
              f'<p>分类：{escape("、".join(cats)) or "（未填）"}</p>'
              f'<p>场景：{escape("、".join(scens)) or "（未填）"}</p>'
              f'<p>方案：{escape("、".join(sols)) or "（未填）"}</p>'
              f'<p>简介：{escape(row["summary"]) or "（未填）"}</p>')
    if row["status"] != APPLY_PENDING:
        note = f'<p class="muted">备注：{escape(row["note"])}</p>' if row["note"] else ""
        return ui.card(detail + note, cls="mkCard")
    default_cat = 0
    try:
        first = json.loads(row["categories"] or "[]")
        default_cat = int(first[0]) if first else 0
    except (TypeError, ValueError):
        pass
    cat_opts = "".join(f'<option value="{int(c["id"])}"'
                       f'{" selected" if c["id"] == default_cat else ""}>{escape(c["name"])}</option>'
                       for c in portal.categories(db, only_enabled=True))
    hidden = f'<input type="hidden" name="id" value="{int(row["id"])}">'
    approve = form("company-apply",
                   hidden + '<input type="hidden" name="action" value="approve">'
                   + f'<label>公司名称<input name="name" maxlength="60" required value="{escape(row["name"])}"></label>'
                   + ui.input_box("login", "企业管理员登录名（留空用手机号）", limit=48, required=False)
                   + ui.input_box("password", "密码（留空=初始 123456）", "password", 12, required=False)
                   + ui.input_box("slug", "企业简称（可选，二级域名）", limit=32, required=False)
                   + ui.select("category", "主分类", cat_opts, required=False)
                   + f'<label>企业简介<textarea name="summary" rows="3" maxlength="600">'
                     f'{escape(row["summary"])}</textarea></label>',
                   "通过并开通")
    reject = form("company-apply",
                  hidden + '<input type="hidden" name="action" value="reject">'
                  + ui.input_box("note", "驳回原因（可选）", limit=200, required=False),
                  "驳回")
    return ui.card(detail + '<div class="mkForms">' + approve + reject + '</div>', cls="mkCard")


def applications_section(db, user):
    pending = applications(db, APPLY_PENDING)
    cards = "".join(application_card(db, r, user) for r in pending)
    done = applications(db, None, 50)
    history = "".join(
        f'<p>{escape(r["name"])} · {APPLY_NAMES.get(r["status"], r["status"])}'
        + (f' · 企业 #{int(r["company"])}' if r["company"] else "")
        + f' · {escape(r["actor"]) or "访客"} · {escape(r["created"])} UTC</p>' for r in done)
    return (ui.section("企业申请（待审核）",
                       (ui.grid(cards, 2) if cards else ui.hint("暂无待审核的企业申请。"))
                       + ui.hint("通过后会立即开通企业（把申请里的分类/地区/简介/场景/方案一并写入）"
                                 "并创建管理员账号，密码只在这一次显示。"))
            + ui.details("申请记录（最近 50 条）", history or ui.hint("还没有申请记录。")))


def create_record(db, user, action, data):
    required = {"company": "platform", "template": "platform", "grant": "platform", "member": "admin", "hall": "admin"}
    if action not in required:
        raise Notice(404, "页面不存在。")
    if not user or user["role"] != required[action]:
        raise Notice(403, "当前账号没有此权限。")
    if action == "company":
        state = licence(db)
        if state["state"] == "expired":
            raise Notice(403, "许可证已过期，暂不能新增企业；请联系发证方续期。")
        if state["state"] == "valid" and state["max_companies"] is not None:
            count = db.execute("select count(*) from companies where id>0").fetchone()[0]
            if count >= state["max_companies"]:
                raise Notice(409, f'已达许可证的企业上限（{state["max_companies"]} 家）。')
        cid = db.execute("insert into companies(name) values(?)", (field(data, "name"),)).lastrowid
        add_user(db, field(data, "login", 48), data.get("password", "") or "123456", "admin", cid,
                 phone=data.get("phone", ""))
        slug = (data.get("slug") or "").strip()
        if slug:
            if not BASE_DOMAIN:
                raise Notice(400, "平台未开启企业二级域名（config [server] base_domain）。")
            try:
                domains.set_slug(db, cid, slug, BASE_DOMAIN)
            except domains.DomainError as exc:
                raise Notice(exc.status, str(exc))
        points.start(db, cid, user["login"])
        releases.audit(db,cid,user["login"],"开通企业",data["name"])
    elif action == "member":
        limits = plans.limits(db, user["company"])
        if limits["max_members"] is not None:
            used_members = plans.used(db, user["company"])["members"]
            if used_members >= limits["max_members"]:
                raise Notice(409, f'当前套餐“{limits["name"]}”最多 {limits["max_members"]} 个会员账号，请升级套餐。')
        add_user(db, field(data, "login", 48), data.get("password", "") or "123456", "member", user["company"],
                 phone=data.get("phone", ""))
        releases.audit(db,user["company"],user["login"],"添加会员",data["login"])
    elif action == "template":
        premium = 1 if data.get("premium") == "1" else 0
        praw = (data.get("points") or "0").strip()
        pprice = int(praw) if re.fullmatch(r"\d{1,5}", praw) else 0
        if data.get("tid"):                        # 更新已有模板的高级设置
            tid = number(data, "tid")
            db.execute("update templates set premium=?, points=? where id=?", (premium, pprice, tid))
            releases.audit(db, None, user["login"], "模板高级设置",
                           f'#{tid} {"高级 " + str(pprice) + " 积分" if premium else "普通（免费）"}')
            return
        if data.get("source") == "standard":
            cfg = bases.text(db) or (ROOT / "standard.json").read_text("utf-8")
        elif data.get("source") == "custom":
            cfg = data.get("config", "")
        else:
            raise Notice(400, "请选择配置来源。")
        obj,refs = scene.checked_config(cfg)
        if refs:
            raise Notice(400, "请先移除导入配置中的素材编号，再在设计室选择平台素材。")
        name = field(data, "name")
        cfg = json.dumps(obj,ensure_ascii=False)
        tid = db.execute("insert into templates(name,description,config,premium,points) values(?,?,?,?,?)",
                         (name, field(data, "description", 240), cfg, premium, pprice)).lastrowid
        studio.register(db,tid,name,cfg)
    elif action == "grant":
        pair = number(data, "company"), number(data, "template")
        if data.get("mode") == "allow":
            db.execute("begin immediate")
            if not db.execute("""select 1 from template_designs d join hall_state s on d.hall=s.hall
                                 where d.template=? and s.live_revision is not null""",(pair[1],)).fetchone():
                raise Notice(409, "模板须先在设计室预览并发布，才能授权。")
            db.execute("insert into grants values(?,?) on conflict do nothing", pair)
        elif data.get("mode") == "deny":
            db.execute("delete from grants where company=? and template=?", pair)
        else:
            raise Notice(400, "无效的授权操作。")
        releases.audit(db,pair[0],user["login"],"分配模板" if data["mode"]=="allow" else "撤销模板",pair[1])
    elif action == "hall":
        limits = plans.limits(db, user["company"])
        if limits["max_halls"] is not None:
            used_halls = plans.used(db, user["company"])["halls"]
            if used_halls >= limits["max_halls"]:
                raise Notice(409, f'当前套餐“{limits["name"]}”最多 {limits["max_halls"]} 个展厅，请升级套餐。')
        tid = number(data, "template")
        trow = db.execute("select name,premium,points from templates where id=?", (tid,)).fetchone()
        price = int(trow["points"]) if (trow and int(trow["premium"])) else 0
        if price > 0 and points.balance(db, user["company"]) < price:
            have = points.balance(db, user["company"])
            raise Notice(403, f'积分不足：高级模板「{trow["name"]}」需要 {price} 积分，'
                              f'当前只有 {have}；请联系平台管理员充值。')
        studio.clone(db,user["company"],tid,field(data,"name"))
        if price > 0:                                   # 使用高级模板：扣对应积分（留流水）
            points.add(db, user["company"], -price, "template", user["login"], trow["name"])
    else:
        raise Notice(404, "页面不存在。")

# ---- 白标外壳：样式表、图标与 PWA 资源 -------------------------------------
APP_JS = ('if("serviceWorker" in navigator){addEventListener("load",()=>'
          'navigator.serviceWorker.register("/sw.js").catch(()=>{}))}'
          "document.addEventListener('click',function(e){"
          "var b=e.target.closest&&e.target.closest('[data-device]');if(!b)return;"
          "document.querySelectorAll('[data-device]').forEach(function(x){x.classList.toggle('on',x===b)});"
          "var pv=window.__devPreview;if(pv)pv.device(b.getAttribute('data-device'));});"
          # 设备预览：手机（安卓/苹果）× 横竖屏、iPad 横竖屏、桌面窗口，各自带小图标切换。
          "(function(){var f=document.getElementById('devFrame'),fr=document.getElementById('devIframe'),"
          "st=document.getElementById('devStage'),note=document.getElementById('devNote');"
          "if(!f||!fr)return;var S={device:'phone',os:'ios',orient:'portrait',"
          "orientOf:{phone:'portrait',tablet:'portrait',desktop:'landscape'}},base=fr.getAttribute('src').split('?')[0];"
          "var NAME={phone:'手机',tablet:'iPad',desktop:'桌面'},OS={ios:'苹果',android:'安卓'};"
          "function paint(){f.setAttribute('data-device',S.device);f.setAttribute('data-os',S.os);"
          "f.setAttribute('data-orient',S.orient);"
          "document.querySelectorAll('[data-device]').forEach(function(b){b.classList.toggle('on',b.getAttribute('data-device')===S.device)});"
          "document.querySelectorAll('.dev-sub').forEach(function(d){d.hidden=d.getAttribute('data-for')!==S.device});"
          "document.querySelectorAll('[data-os]').forEach(function(b){b.classList.toggle('on',b.getAttribute('data-os')===S.os)});"
          "document.querySelectorAll('.dev-sub [data-orient]').forEach(function(b){b.classList.toggle('on',b.getAttribute('data-orient')===S.orient)});"
          "var sc=document.querySelector('.dev-screen'),w=sc?sc.offsetWidth:0,h=sc?sc.offsetHeight:0,av=st?st.clientHeight-44:0;"
          "var k=av>0&&h>av?Math.max(.35,av/h):1;f.style.transform='scale('+k+')';"
          "if(note)note.textContent='当前：'+NAME[S.device]+(S.device==='phone'?' · '+OS[S.os]:'')+' · '+(S.orient==='landscape'?'横屏':'竖屏')+' '+w+'×'+h+'（'+(S.device==='desktop'?'1×':'2×')+' 渲染）';}"
          "function src(){var pr=S.device==='desktop'?1:2,dev=S.device==='tablet'?'tablet':(S.device==='phone'?'phone':'desktop');"
          "return base+'?device='+dev+'&pr='+pr+'&guest=1&r='+rev;}"
          # 草稿一改就自动同步：轮询修订号，变了就重载 iframe（防抖 1.2s）。
          "var st2=document.getElementById('devStage'),hid=st2?st2.getAttribute('data-hall'):'',"
          "rev=Number(st2&&st2.getAttribute('data-rev')||0),sy=document.getElementById('devSync'),"
          "row2=document.getElementById('devSyncRow'),tick2=0;"
          "function poll(){if(!hid||document.hidden)return;fetch('/preview/'+hid+'-rev',{cache:'no-store'})"
          ".then(function(r){return r.json()}).then(function(d){"
          "if(!d||typeof d.rev!=='number'||d.rev===rev)return;rev=d.rev;"
          "if(sy)sy.textContent='检测到新修改，正在同步…';if(row2)row2.classList.add('busy');"
          "clearTimeout(tick2);tick2=setTimeout(function(){fr.setAttribute('src',src());"
          "setTimeout(function(){if(sy)sy.textContent='已同步 · V'+rev;if(row2)row2.classList.remove('busy')},900)},1200)"
          "}).catch(function(){})}"
          "var rb=document.getElementById('devReload');if(rb)rb.onclick=function(){fr.setAttribute('src',src())};"
          "if(hid)setInterval(poll,3000);"
          "window.__devPreview={device:function(v){if(!NAME[v]||v===S.device)return;S.orientOf[S.device]=S.orient;S.device=v;"
          "S.orient=S.orientOf[v]||'portrait';fr.setAttribute('src',src());paint();},"
          "os:function(v){if(S.os===v)return;S.os=v;paint();},"
          "orient:function(v){if(S.orient===v)return;S.orient=v;S.orientOf[S.device]=v;paint();}};"
          "document.addEventListener('click',function(e){var b=e.target.closest&&e.target.closest('[data-os],[data-orient]');if(!b)return;"
          "if(b.hasAttribute('data-os'))window.__devPreview.os(b.getAttribute('data-os'));"
          "else window.__devPreview.orient(b.getAttribute('data-orient'));});"
          "window.addEventListener('resize',paint);paint();})();"
          # 筛选器自动提交：下拉一改就筛选，关键词输入停顿 400ms 后也自动筛选。
          "document.querySelectorAll('form[data-autofilter]').forEach(function(f){"
          "var t=null;function fire(){if(t){clearTimeout(t);t=null;}f.submit();}"
          "f.addEventListener('change',function(e){"
          "if(e.target&&e.target.tagName==='SELECT')fire();});"
          "f.addEventListener('input',function(e){"
          "if(!e.target||e.target.tagName!=='INPUT')return;"
          "if(t)clearTimeout(t);t=setTimeout(fire,400);});"
          "f.addEventListener('keydown',function(e){if(e.key==='Enter')fire();});});")
# 极简 Service Worker：只为“添加到主屏幕”，不缓存任何内容，避免影响 3D 展厅与视频拖动。
SW_JS = ("self.addEventListener('install',()=>self.skipWaiting());\n"
         "self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));\n"
         "self.addEventListener('fetch',()=>{});\n")
# 语言切换：写入 lang Cookie 后整页刷新（页面文案由服务端按语言渲染）。
LANG_JS = ("document.addEventListener('click',function(e){"
           "var b=e.target.closest&&e.target.closest('[data-lang-toggle]');if(!b)return;"
           "e.preventDefault();var n=b.getAttribute('data-lang-next')||'en';"
           "document.cookie='lang='+n+';path=/;max-age=31536000;SameSite=Lax';"
           "location.reload();});")

_ICONS = {}


def stylesheet():
    """Brand-injected stylesheet served at /app.css and cached by ETag."""
    return ui.sheet(BRAND["theme_color"]).encode()


def brand_logo(height=28):
    if not BRAND["logo_url"]:
        return ""
    return (f'<img src="{escape(BRAND["logo_url"])}" alt="" height="{height}" '
            f'style="height:{height}px;width:auto">')


def brand_icon(size):
    """Branded PNG icon rendered with Pillow and cached; works without any font installed."""
    key = (size, BRAND["theme_color"], BRAND["product_name"])
    cached = _ICONS.get(key)
    if cached is not None:
        return cached
    from PIL import Image, ImageDraw, ImageFont
    raw = BRAND["theme_color"].lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    rgb = tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    canvas = Image.new("RGBA", (size, size), rgb + (255,))
    draw = ImageDraw.Draw(canvas)
    initial = next((ch for ch in BRAND["product_name"] if ch.isascii() and ch.isalnum()), "")
    font = None
    if initial:
        try:
            font = ImageFont.load_default(size=int(size * 0.52))
        except Exception:
            font = None
    if font is not None:
        box = draw.textbbox((0, 0), initial, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
                  initial, font=font, fill=(255, 255, 255, 255))
    else:
        pad = size // 4
        draw.rounded_rectangle([pad, pad, size - pad, size - pad], radius=size // 12,
                               outline=(255, 255, 255, 255), width=max(2, size // 28))
    buffer = io.BytesIO()
    canvas.save(buffer, "PNG")
    data = _ICONS[key] = buffer.getvalue()
    return data


def brand_asset(h, path):
    """Public brand-derived assets: PWA manifest, icons and the tiny app/service scripts."""
    if path == "/app.js":
        return scene.send(h, APP_JS.encode(), "text/javascript", cache="no-store")
    if path == "/lang.js":
        return scene.send(h, LANG_JS.encode(), "text/javascript", cache="no-store")
    if path == "/sw.js":
        return scene.send(h, SW_JS.encode(), "text/javascript", cache="no-store")
    if path == "/manifest.webmanifest":
        manifest = {"name": BRAND["product_name"], "short_name": BRAND["product_name"][:12],
                    "start_url": "/", "scope": "/", "display": "standalone",
                    "background_color": "#f4f7f9", "theme_color": BRAND["theme_color"],
                    "icons": [{"src": "/icon-192.png", "sizes": "192x192", "type": "image/png"},
                              {"src": "/icon-512.png", "sizes": "512x512", "type": "image/png",
                               "purpose": "any maskable"}]}
        return scene.send(h, json.dumps(manifest, ensure_ascii=False).encode(),
                          "application/manifest+json", cache="no-store")
    match = re.fullmatch(r"/icon-(192|512)\.png", path)
    if match:
        return scene.send(h, brand_icon(int(match[1])), "image/png", cache="no-store")
    raise Notice(404, "页面不存在。")


class Handler(BaseHTTPRequestHandler):
    def read_body(self, size):
        """Read request bytes and remember how many were taken.

        The count lets us drain whatever is left when a request is refused.
        """
        data = self.rfile.read(size)
        self._body_read += len(data)
        return data

    def drain_body(self):
        """Swallow a request body nobody wants to read.

        Answering while the client is still uploading makes the peer reset the
        connection, so the browser shows a network error instead of our page.
        """
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        left = min(length, MAX_DRAIN) - getattr(self, "_body_read", 0)
        if left <= 0:
            return
        keep = self.connection.gettimeout()
        try:
            self.connection.settimeout(30)
            while left > 0:
                chunk = self.rfile.read(min(65536, left))
                if not chunk:
                    break
                left -= len(chunk)
        except OSError:
            pass
        finally:
            try:
                self.connection.settimeout(keep)
            except OSError:
                pass

    def reply(self, status, body, cookie=None, body_class="", seo=None, location=None):
        seo = seo or {}
        footer = ""
        if BRAND["footer"] or BRAND["powered_by"]:
            footer = ("<footer><span>" + escape(BRAND["footer"]) + "</span><span>"
                      + escape(BRAND["powered_by"]) + "</span></footer>")
        portal_page = "portal" in body_class.split()
        head_extra = ('<script src="/portal/theme.js"></script>'
                      '<meta name="color-scheme" content="light dark">') if portal_page else ""
        page = ui.document(body, title=seo.get("title") or BRAND["product_name"],
                           theme_color=BRAND["theme_color"], product_name=BRAND["product_name"],
                           footer=footer, body_class=body_class,
                           description=seo.get("description", ""),
                           canonical=seo.get("canonical", ""),
                           jsonld=seo.get("jsonld", ()),
                           robots=seo.get("robots", ""),
                           image=seo.get("image", ""),
                           head_extra=head_extra,
                           color_scheme="light dark" if portal_page else "light",
                           html_lang=i18n.html_lang())
        page = i18n.render(page).encode()
        self.send_response(status)
        external = (getattr(self.server, "external_origin", None) or "").lower()
        if cookie:
            secure = "; Secure" if external.startswith("https://") else ""
            # 多域名：会话 Cookie 覆盖根域，企业/提供者在 market 子域登录后到工作台仍然有效。
            shared = ("; Domain=." + BASE_DOMAIN) if BASE_DOMAIN else ""
            self.send_header("Set-Cookie", cookie + "; HttpOnly; SameSite=Strict; Path=/" + shared + secure)
        if status == 303:
            self.send_header("Location", location or
                             ("/library" if self.path.startswith("/library/") else "/workbench"))
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if external.startswith("https://"):
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob: data:; "
                         "manifest-src 'self'; worker-src 'self'; frame-src 'self'; form-action 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def redirect(self, location, status=302):
        """A bare redirect with no body; used by the default homepage -> /portal."""
        self.send_response(status)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def handle_request(self, post):
        i18n.set_lang(i18n.pick(self))
        ui.set_brand("")      # 先清空：线程会被复用，别把上一个请求的品牌带过来
        external = getattr(self.server, "external_origin", None)
        port = self.server.server_port
        host = self.headers.get("Host", "")
        sent = self.headers.get("Origin", "")
        # Browsers serialise an opaque origin as the word "null": they do that
        # when they upgrade a request to https themselves, and in-app browsers
        # (WeChat, QQ, some compatibility modes) send it for ordinary posts.
        # The request is still aimed at our own address, and the session cookie
        # is SameSite=Strict, so it cannot act for a visitor of another site;
        # a request that declares itself cross-site is refused all the same.
        opaque = sent.lower() == "null" and self.headers.get("Sec-Fetch-Site", "").lower() != "cross-site"
        # Which of our names is this request aimed at? A published server answers to its
        # canonical address, the bare/www base domain, tenant subdomains and verified
        # custom domains; a local run answers to both loopback spellings, port included.
        kind, value = (hosts.shape(host, external, BASE_DOMAIN) if external
                       else hosts.shape_local(host, port))
        tenant = None
        if kind == "domain":
            # 不是规范地址、也不在根域下：只有当它是某个已通过验证的独立域名时才放行。
            with database() as lookup:
                tenant = domains.company_by_domain(lookup, value)
            kind = "tenant" if tenant else "reject"
        # A form post must come from the very host it is aimed at (compared as sent, port included).
        same_origin = hosts.same_origin(sent, host, external or "")
        if kind == "reject" or (post and not opaque and not same_origin):
            # The operator needs to see what actually arrived; the visitor only gets a hint.
            self.log_error("Rejected request: Host=%s Origin=%s FetchSite=%s", host or "(none)",
                           sent or "(none)", self.headers.get("Sec-Fetch-Site", "") or "(none)")
            if external:
                raise Notice(403, "请求来源不正确，请从配置的工作台地址打开。")
            if post and not sent:
                raise Notice(403, f"浏览器没有发送来源信息（Origin），通常是用 IE 内核或兼容模式浏览器打开造成的。"
                                  f"请改用 Chrome 或 Edge 打开 http://127.0.0.1:{port} 。")
            raise Notice(403, f"请求来源不正确，请从 http://127.0.0.1:{port} 或 http://localhost:{port} 打开。")
        if kind == "unknown":
            raise Notice(404, "这个地址还没有对应的企业：请检查二级域名拼写，或回到行业门户浏览。")
        self.host_kind, self.host_value = kind, value
        self.tenant = tenant
        if not post and self.path == "/health":
            return self.reply(200, BUILD_ID)
        if not post and self.path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "max-age=604800")
            self.end_headers()
            return
        if self.path.split("?", 1)[0] in ("/tts", "/tts/voices"):
            enabled, cache_bytes = tts_options()
            return tts.handle(self, post, TTS_CACHE, cache_bytes, enabled)
        asset_path = self.path.split("?", 1)[0]
        if not post and asset_path.startswith("/assets/") and (asset_path in scene.ASSETS or asset_path == scene.KTX2_THREE):
            # 程序自带的运行时资源（three.js / KTX2 / HDRI / 数字人模型）：匿名可读，
            # 门户访客本来就能在 /portal/assets/ 下取到同一批文件。
            return scene.serve_asset(self, asset_path)
        if not post and (self.path in ("/app.js", "/lang.js", "/sw.js", "/manifest.webmanifest")
                         or re.fullmatch(r"/icon-(192|512)\.png", self.path)):
            return brand_asset(self, self.path)
        if not post and (self.path in ("/portal.js", "/portal/tour.js", "/portal/theme.js")
                         or self.path.startswith(("/portal/assets/", "/portal/asset/"))):
            return portal.static(self, self.path)
        if not post and self.path == "/i18n.js":
            # 浏览器端的同一套词典：给 3D 运行时（面板/弹窗是运行时拼的）用
            return scene.send(self, i18n.client_script().encode(), "text/javascript",
                              cache="private, no-cache")
        if not post and self.path == "/join.js":
            # 企业申请提交后的弹窗提醒（同源脚本，配合页面 CSP 的 script-src 'self'）
            return scene.send(self, JOIN_JS.encode(), "text/javascript", cache="no-store")
        if not post and self.path == "/app.css":
            css = stylesheet()
            return scene.send(self, css, "text/css; charset=utf-8", cache="private, no-cache",
                              etag='"' + hashlib.sha256(css).hexdigest()[:32] + '"')
        jar = http.cookies.SimpleCookie()
        jar.load(self.headers.get("Cookie", ""))
        token = hashlib.sha256((jar["sid"].value if "sid" in jar else "").encode()).hexdigest()
        cookie = None
        with database() as db:
            user = db.execute("""select u.*, c.kind as company_kind from sessions s join users u on u.id=s.user
                                 left join companies c on c.id=u.company where s.token=? and s.expires>?
                                 and u.enabled=1 and (u.company is null or c.enabled=1)""", (token, time.time())).fetchone()
            if self.host_kind == "slug":
                tenant = domains.company_by_slug(db, self.host_value)
                if not tenant:
                    raise Notice(404, "这个地址还没有对应的企业：请检查二级域名拼写，或回到行业门户浏览。")
                self.tenant = tenant
            # 页面头部品牌：企业自己的站（二级域名 / 已验证独立域名）与企业会员自己的后台
            # 都用「企业自己的 Logo」；门户 / 素材市场 / 访客 / 平台用「平台总 Logo」。
            tenant_id = 0
            if user and user["company"] is not None:
                try:
                    tenant_id = int(user["company"])
                except (TypeError, ValueError):
                    tenant_id = 0
            host_tenant = 0
            if self.tenant:
                try:
                    host_tenant = int(self.tenant)
                except (TypeError, ValueError):
                    host_tenant = 0
            in_portal = self.path == "/portal" or self.path.startswith("/portal/")
            brand_company = host_tenant if host_tenant > 0 else (tenant_id if not in_portal else 0)
            if brand_company > 0:
                row = db.execute("select name from companies where id=?", (brand_company,)).fetchone()
                ui.set_brand("/company-logo.png", row["name"] if row else "")
            else:
                ui.set_brand(portal.brand_url(db, "logo") or portal.brand_url(db, "logo-dark"),
                             BRAND["product_name"])
            if not post and self.path == "/company-logo.png":
                # 企业自己的 Logo：企业会员只能取本企业的；访客在企业自己的域名/子域名上也能取
                # （那是该企业的公开站点）。其它情况一律不暴露，避免枚举私有企业。
                cid = tenant_id or host_tenant
                if cid <= 0:
                    raise Notice(404, "没有企业 Logo。")
                data, mime = portal.brand_logo(db, cid)
                return scene.send(self, data, mime, None, cache="private, max-age=600")
            if not post and self.path.startswith("/portal/scene/"):
                # 一端控多端演示的只读场景：放在 /portal/ 下（与 /portal/hall/<id> 同深度），
                # 引擎的相对资源 ../assets/… 才会落到 /portal/assets/…（数字人模型 / HDRI / KTX2）。
                code = self.path[len("/portal/scene/"):].split("?", 1)[0].strip("/")
                return present.serve_scene(self, db, code)
            if self.host_kind == "market" and (self.path == "/portal" or self.path.startswith("/portal/")):
                return self.redirect("/")           # 市场站点不晒行业门户（门户资源在前面已处理）
            if self.path == "/portal" or self.path.startswith("/portal/"):
                return portal.handle(self, db, user, post, BASE_DOMAIN)
            if not post and self.path == "/portal-admin":
                if not user or user["role"] != "platform":
                    raise Notice(403, "仅平台管理员可配置行业门户。")
                return self.reply(200, ui.page_header("行业门户配置", form("logout", "", "退出")
                                  + i18n.button())
                                  + portal.admin_page(db, BASE_DOMAIN) + stats_section(db),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/robots.txt":
                return scene.send(self, portal.robots_text(
                    db, self.host_kind, getattr(self.server, "external_origin", None) or "", BASE_DOMAIN
                ).encode(), "text/plain; charset=utf-8", cache="public, max-age=3600")
            if not post and self.path == "/sitemap.xml":
                return scene.send(self, portal.sitemap(
                    db, getattr(self.server, "external_origin", None) or "", BASE_DOMAIN
                ), "application/xml; charset=utf-8", cache="public, max-age=3600")
            if not post and self.path == "/stats":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可查看门户流量。")
                return self.reply(200, ui.page_header("门户流量", form("logout", "", "退出"))
                                  + stats_page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/base":
                if not user or user["role"] != "platform":
                    raise Notice(403, "仅平台管理员可打开基础库。")
                return self.reply(200, ui.page_header("基础库", form("logout", "", "退出"))
                                  + base_page(db),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/guide.js":
                return scene.send(self, (ROOT / "guide.js").read_bytes(), "text/javascript")
            if not post and self.path == "/guide":
                if not user or user["role"] not in ("admin", "platform"):
                    raise Notice(403, "仅企业管理员或平台管理员可配置数字人导购。")
                return self.reply(200, ui.page_header("数字人导购", form("logout", "", "退出"))
                                  + guide_page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/points":
                if not user:
                    raise Notice(403, "请先登录后再查看积分。")
                return self.reply(200, ui.page_header("积分与明细",
                                                     form("logout", "", "退出") + i18n.button())
                                  + points.page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/present/client.js":
                return scene.send(self, present.client_js(), "text/javascript", cache="no-store")
            if not post and self.path.startswith("/present/view/"):
                code = self.path[len("/present/view/"):].split("?", 1)[0].strip("/")
                return present.view_page(self, db, code)
            if not post and self.path.startswith("/present/state/"):
                code = self.path[len("/present/state/"):].split("?", 1)[0].strip("/")
                query = parse_qs(urlsplit(self.path).query)
                try:
                    since = int((query.get("since") or ["-1"])[0])
                except ValueError:
                    since = -1
                body = json.dumps(present.state(db, code, since), ensure_ascii=False)
                return scene.send(self, body.encode(), "application/json", cache="no-store")
            if not post and self.path == "/present":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可以使用一端控多端演示。")
                return self.reply(200, ui.page_header("一端控多端演示",
                                                      form("logout", "", "退出") + i18n.button())
                                  + present.page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path.startswith("/present/control/"):
                code = self.path[len("/present/control/"):].split("?", 1)[0].strip("/")
                return present.control_page(self, db, user, code)
            if not post and self.path == "/profile-en":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可填写英文资料。")
                return self.reply(200, ui.page_header("英文资料", form("logout", "", "退出"))
                                  + profile_en_page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            if not post and self.path == "/domain":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可管理门户域名。")
                return self.reply(200, ui.page_header("门户域名", form("logout", "", "退出"))
                                  + domains_page(db, user),
                                  seo={"robots": "noindex,nofollow"})
            revmatch = re.fullmatch(r"/preview/([1-9]\d{0,14})-rev", self.path)
            if not post and revmatch:
                hid = int(revmatch.group(1))
                row = db.execute("""select h.company,coalesce(s.revision,0) as revision,
                                           coalesce(s.live_revision,-1) as live_revision
                                    from halls h left join hall_state s on s.hall=h.id where h.id=?""", (hid,)).fetchone()
                if not row or not user or user["role"] not in ("platform","admin","member"):
                    raise Notice(404, "展厅不存在。")
                if user["role"] != "platform" and row["company"] != user["company"]:
                    raise Notice(404, "展厅不存在。")
                return scene.send(self, json.dumps({"rev": int(row["revision"]),
                                                    "live": int(row["live_revision"])}).encode(),
                                  "application/json", cache="no-store")
            match = re.fullmatch(r"/preview/([1-9]\d{0,14})", self.path)
            if not post and match:
                return self.reply(200, preview_page(db, user, int(match.group(1))),
                                  seo={"title": f'展厅预览 · {BRAND["product_name"]}',
                                       "robots": "noindex,nofollow"})
            if self.path.startswith(("/scene/","/assets/")):
                return scene.handle(self,db,studio.scene_actor(db,user,self.path),post)
            if not post and self.path.startswith("/media/"):
                aid=number({"id":self.path[7:]},"id")
                if user:
                    return library.deliver(self,db,studio.media_actor(user),aid)
                if self.tenant:
                    # 企业独立站：匿名可看本企业线上展厅引用到的素材（不要求发布到门户）。
                    return library.deliver_tenant(self,db,self.tenant,aid)
                # 行业门户：匿名访客只能看被「发布到门户」的展厅当前版本引用到的素材。
                return library.deliver_public(self,db,aid)
            if not post and self.path.startswith("/export/hall/"):
                return package.download(self, db, user, self.path)
            if not post and self.path.startswith("/library"):
                actor=studio.media_actor(user)
                if not actor or actor["role"]!="admin":
                    raise Notice(403,"仅管理员可进入素材库。")
                if self.path=="/library":
                    return self.reply(200,library.library_page(db,actor["company"],user["role"]=="platform"))
                if self.path=="/library/ui.js":
                    return scene.send(self,(ROOT/"library.js").read_bytes(),"text/javascript")
                raise Notice(404,"页面不存在。")
            if post and self.path=="/library/upload":
                aid=library.upload(self,db,studio.media_actor(user))
                db.commit()          # 先落库再回复：紧接着的请求才读得到
                return scene.send(self,json.dumps({"id":aid}).encode(),"application/json")
            if post and self.path=="/portal-logo":
                portal.upload_brand(self,db,user,"logo")
                db.commit()
                return self.reply(303,"",location="/portal-admin")
            if post and self.path=="/portal-logo-dark":
                portal.upload_brand(self,db,user,"logo-dark")
                db.commit()
                return self.reply(303,"",location="/portal-admin")
            if not post and market.is_market_request(self.host_kind, self.path):
                return market.get(self, db, user, local=(self.host_kind != "market"))
            if not post:
                route = self.path.split("?", 1)[0]
                if route == "/join":
                    return self.reply(200, join_page(db),
                                      seo={"title": f'企业申请加入 · {BRAND["product_name"]}'})
                if route not in ("/", "/workbench"):
                    raise Notice(404, "页面不存在。")
                if route == "/workbench":
                    if user and user["company_kind"] == "provider":
                        return self.redirect("/market/me")
                    if not user:
                        return self.reply(200, login_page(db), body_class="login-entry",
                                          seo={"title": f'登录 · {BRAND["product_name"]}',
                                               "robots": "noindex,nofollow"})
                    titles = {"platform": BRAND["platform_name"], "admin": BRAND["workbench_name"],
                              "member": BRAND["hall_name"]}
                    title = titles[user["role"]]
                    return self.reply(200, ui.page_header(title, form("logout", "", "退出") + i18n.button())
                                      + home(db, user),
                                      seo={"title": f"{title} · {BRAND['product_name']}",
                                           "robots": "noindex,nofollow"})
                if self.tenant:
                    # 企业自己的域名/子域名：打开的是它的专属门户。
                    body, page_seo = portal.tenant_page_for(self, db, self.tenant, user)
                    return self.reply(200, body, body_class="portal", seo=page_seo)
                # 首页默认进入行业门户；登录后门户会自动展开右侧「展区总览」。
                return self.redirect("/portal")
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise Notice(415, "表单格式不正确。")
            size = self.headers.get("Content-Length", "")
            if not size.isdecimal() or len(size)>7 or int(size)>1_000_000:
                raise Notice(413, "表单过大。")
            try:
                data = dict((k,v[0]) for k,v in parse_qs(self.read_body(int(size)).decode(), max_num_fields=64).items())
            except ValueError:
                raise Notice(400, "表单格式不正确。") from None
            if user and user["company_kind"] == "provider" and not (
                    self.path in ("/login", "/logout") or self.path.startswith("/library/")
                    or market.is_market_request(self.host_kind, self.path)):
                raise Notice(403, "素材提供者账号只能使用「素材市场」。")
            if self.path == "/login":
                login = field(data, "login", 48)
                row = db.execute("""select u.* from users u left join companies c on c.id=u.company
                                    where (u.login=? or u.phone=?) and u.enabled=1 and (u.company is null or c.enabled=1)""", (login, login)).fetchone()
                salt, expected = (row["password"] if row else "00"*16 + ":" + "00"*64).split(":")
                pwd = data.get("password", "")
                if len(pwd)>128 or not hmac.compare_digest(digest(pwd,salt),expected) or not row:
                    raise Notice(401, "账号或密码不正确。")
                sid = secrets.token_urlsafe(32)
                db.execute("delete from sessions where expires<=? or token=?", (time.time(), token))
                inserted=db.execute("""insert into sessions select ?,u.id,? from users u left join companies c on c.id=u.company
                                 where u.id=? and u.password=? and u.enabled=1 and (u.company is null or c.enabled=1)""",
                                 (hashlib.sha256(sid.encode()).hexdigest(),int(time.time())+28800,row["id"],row["password"]))
                if inserted.rowcount!=1:
                    raise Notice(401,"账号状态已变更，请重新登录。")
                cookie = "sid="+sid
            elif self.path == "/logout":
                db.execute("delete from sessions where token=?", (token,))
                cookie = "sid=; Max-Age=0"
            elif self.path.startswith("/library/") or self.path=="/quota":
                library.manage(db,user if self.path=="/quota" else studio.media_actor(user),
                               "quota" if self.path=="/quota" else self.path,data)
                if self.path=="/quota":
                    releases.audit(db,number(data,"company"),user["login"],"调整配额",f'{library.number(data,"mib")} MiB')
            elif self.path == "/base":
                base_manage(db,user,data)
            elif self.path == "/guide":
                guide_manage(db,user,self.path,data)
            elif self.path in ("/release","/account","/company-state","/new-admin"):
                operate(db,user,self.path,data)
            elif self.path in ("/license","/plan","/assign-plan"):
                administrate(db,user,self.path,data)
            elif self.path == "/join":
                apply_submit(db, data)
                db.commit()          # 先落库再回复（否则紧接着的重复提交可能读不到）
                return self.reply(200, join_done_page(db),
                                  seo={"title": "已提交申请 · 企业申请加入", "robots": "noindex,nofollow"})
            elif self.path == "/company-apply":
                notice = decide_application(db, user, optional_id(data, "id"),
                                            data.get("action") or "", data)
                db.commit()
                return self.reply(200, ui.page_header("企业申请",
                                                     form("logout", "", "退出") + i18n.button())
                                  + ui.section("审核结果", notice.replace("\n", "<br>"))
                                  + applications_section(db, user),
                                  seo={"robots": "noindex,nofollow"})
            elif self.path == "/points-admin":
                if not user or user["role"] != "platform":
                    raise Notice(403, "仅平台管理员可管理积分。")
                action = (data.get("action") or "").strip()
                raw_count = (data.get("cost") or "0").strip()
                raw_delta = (data.get("delta") or "0").strip()
                try:
                    if action == "service":
                        price = int(raw_count) if re.fullmatch(r"\d{1,6}", raw_count) else 0
                        points.save_service(db, (data.get("code") or "").strip(),
                                            data.get("name", ""), price, bool(data.get("enabled")),
                                            user["login"])
                    elif action == "adjust":
                        delta = int(raw_delta) if re.fullmatch(r"-?\d{1,7}", raw_delta) else 0
                        points.adjust(db, user, optional_id(data, "company"), delta,
                                      data.get("note", ""))
                    else:
                        raise Notice(400, "未知操作。")
                except points.PointError as exc:
                    raise Notice(exc.status, str(exc)) from None
                db.commit()
                return self.redirect("/workbench", 303)
            elif self.path == "/present-start":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可以开始一端控多端演示。")
                raw_hall = (data.get("hall") or "").strip()
                if not re.fullmatch(r"[1-9]\d{0,14}", raw_hall):
                    raise Notice(400, "请先选择要演示的展厅。")
                row = present.start(db, user, int(raw_hall), user["login"])
                db.commit()              # 先落库（含扣分）再跳转
                return self.redirect(f'/present/control/{row["code"]}', 303)
            elif self.path == "/present-stop":
                present.stop(db, user, data.get("code") or "", user["login"] if user else "")
                db.commit()
                return self.redirect("/present", 303)
            elif self.path == "/present/state":
                present.publish(db, user, data.get("code") or "", data)
                db.commit()
                return scene.send(self, b'{"ok":true}', "application/json", cache="no-store")
            elif self.path == "/profile-en":
                if not user or user["role"] != "admin":
                    raise Notice(403, "仅企业管理员可填写英文资料。")
                portal.save_bilingual(db, user["company"], data.get("name_en", ""),
                                      data.get("summary_en", ""), data.get("motto_en", ""))
                releases.audit(db, user["company"], user["login"], "更新英文资料", "")
            elif self.path.startswith("/portal-"):
                portal_manage(db,user,self.path,data)
            elif self.path.startswith("/company-"):
                manage_domains(db,user,self.path,data)
            elif self.path in ("/package-apply","/package-decide"):
                package_manage(db,user,self.path,data)
            elif market.is_market_request(self.host_kind, self.path):
                return market.post(self,db,user,data,local=(self.host_kind!="market"))
            else:
                create_record(db,user,self.path[1:],data)
        login_home = "/" if self.tenant else "/portal"
        self.reply(303, "", cookie, location=(login_home if self.path == "/login" else None))

    def dispatch(self, post):
        self._body_read = 0
        try:
            self.handle_request(post)
        except (Notice,scene.SceneError,library.LibraryError,portal.PortalError,market.MarketError) as e:
            self.fail(post, e.status, section("操作未完成", escape(e) + ' <a href="/workbench">返回工作台</a>'))
        except sqlite3.IntegrityError:
            self.fail(post, 409, section("无法保存", '名称或账号重复，或所选项目已不存在。<a href="/workbench">返回</a>'))
        except sqlite3.OperationalError as e:
            self.log_error("Database error: %s", e)
            self.fail(post, 503, section("暂时无法访问数据库", "请稍后重试，或联系管理员查看服务窗口。"))
        except (BrokenPipeError, ConnectionResetError):
            # Visitors close video ranges and stale pages mid-response; that is not an error.
            pass

    def fail(self, post, status, body):
        """Send an error page, but only once the request body is out of the way."""
        if post:
            self.drain_body()
        try:
            self.reply(status, body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.dispatch(False)

    def do_POST(self):
        self.dispatch(True)

def open_browser(url):
    """Servers have no desktop; never block or fail on a missing browser."""
    if settings.as_bool(config()["server"]["no_browser"]):
        return
    if sys.platform != "win32" and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return
    try:
        webbrowser.open(url)
    except Exception:
        pass

def ensure_platform_admin(db, interactive):
    """First run only. Servers without a terminal get a command instead of a hanging prompt."""
    if db.execute("select 1 from users where role='platform'").fetchone():
        return
    login = os.environ.get("SHOWROOM_ADMIN_LOGIN", "").strip()
    password = os.environ.get("SHOWROOM_ADMIN_PASSWORD", "")
    if login and password:
        add_user(db, login, password, "platform")
        log(f"已按环境变量创建平台管理员 {login}；请立即从环境文件中删除密码。")
        return
    if not interactive:
        log("尚未创建平台管理员：请执行 python maintenance.py create-platform-admin <登录名> 后再登录。")
        return
    print("首次启动：创建本机平台管理员。")
    try:
        login = input("管理员账号（3–48 位英文、数字等）：").strip()
        pwd = getpass.getpass("密码（6–12 位，输入时不显示）：")
        if pwd != getpass.getpass("再次输入密码："):
            raise Notice(400, "两次密码不同。")
    except EOFError:
        raise Notice(400, "无法读取输入，请改用 python maintenance.py create-platform-admin <登录名>。") from None
    add_user(db, login, pwd, "platform")

class Server(ThreadingHTTPServer):
    # A public visitor loads dozens of scene assets at once; the default backlog of 5 drops connections.
    request_queue_size = 128

def launch(external_origin=None, custom_data=False, host=None, port=None):
    host = host or HOST
    port = port or PORT
    url = f"http://127.0.0.1:{port}"
    try:
        srv = Server((host, port), Handler)
    except OSError as exc:
        if external_origin or custom_data or host not in ("127.0.0.1", "localhost"):
            raise Notice(409, f"无法启动后端：{host}:{port} 已被占用或不可用（{exc.strerror or exc}）。") from None
        try:
            with urlopen(url + "/health", timeout=2) as response:
                running = BUILD_ID.encode() in response.read(8192)
        except Exception:
            running = False
        if not running:
            raise Notice(409, f"端口 {port} 已被其他程序占用，请先关闭它。") from None
        open_browser(url)
        return
    srv.external_origin = external_origin
    with srv:
        initialize()
        with database() as db:
            # A configured public origin means "server": never block an unattended start on a prompt.
            ensure_platform_admin(db, sys.stdin.isatty() and not external_origin)
        if external_origin and external_origin.lower().startswith("http://"):
            log("警告：当前以明文 HTTP 对外提供服务，登录密码和会话可能被网络中间人截获。"
                "请在 Nginx 中限制访问来源 IP，并尽快启用 HTTPS（见《部署到云服务器.md》）。")
        log("展厅：" + (external_origin or url) + "；Ctrl+C 停止。")

        def stop(signum, frame):
            threading.Thread(target=srv.shutdown, daemon=True).start()

        try:
            signal.signal(signal.SIGTERM, stop)
        except ValueError:
            pass
        if not external_origin:
            open_browser(url)
        srv.serve_forever()

if __name__ == "__main__":
    try:
        import argparse
        parser=argparse.ArgumentParser(description="企业展厅工作台服务")
        parser.add_argument("--data-dir",type=Path,help="数据目录；默认取 SHOWROOM_DATA_DIR，否则为 %%LOCALAPPDATA%%\\ShowroomV2")
        parser.add_argument("--https-origin",help="可信 HTTPS 反向代理的唯一外部地址，后端仍只监听本机")
        parser.add_argument("--origin",help="对外访问地址，如 https://showroom.example.com 或 http://203.0.113.10（无域名时用）")
        parser.add_argument("--host",help="监听地址，默认 127.0.0.1；由 Nginx 反向代理时不要改")
        parser.add_argument("--port",type=int,help="监听端口，默认 8092")
        parser.add_argument("--no-browser",action="store_true",help="启动时不打开浏览器（服务器上会自动跳过）")
        args=parser.parse_args()
        if args.data_dir:
            DB=args.data_dir.resolve()/"workbench.sqlite3"
        if args.origin and args.https_origin:
            parser.error("--origin 与 --https-origin 只能用一个")
        raw=(args.origin or args.https_origin or config()["server"]["origin"]).strip()
        origin=check_origin(raw,https_only=bool(args.https_origin)) if raw else None
        if raw and not origin:
            parser.error("外部地址格式应为 https://域名 或 http://IP[:端口]，不含路径")
        if args.port is not None and not 1<=args.port<=65535:
            parser.error("--port 必须是 1–65535")
        if args.no_browser:
            os.environ["SHOWROOM_NO_BROWSER"]="1"
        launch(origin,bool(args.data_dir),args.host or HOST,args.port or PORT)
    except Notice as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        pass
