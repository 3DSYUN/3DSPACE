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
import scene
import library
import releases
import settings
import templates as studio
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
    stored origin is normalised: https://3D.SAVEWATER.NET.CN becomes https://3d.savewater.net.cn.
    """
    m = ORIGIN_PATTERN.fullmatch((value or "").strip())
    if not m or (https_only and m[1].lower() != "https") or (m[3] and int(m[3]) > 65535):
        return None
    return m[0].lower()

_SETTINGS = config()
BRAND = settings.brand(_SETTINGS)
DATA_DIR = data_dir_default()
DB = DATA_DIR / "workbench.sqlite3"
HOST = _SETTINGS["server"]["host"] or "127.0.0.1"
PORT = port_default()
BUILD_ID = "showroom-v3.2-20261216"
URL = f"http://127.0.0.1:{PORT}"

def log(message):
    print(time.strftime("%Y-%m-%d %H:%M:%S"), message, flush=True)
SCHEMA = """
create table if not exists companies(id integer primary key,name text unique not null);
create table if not exists users(id integer primary key,login text unique collate nocase not null,
 password text not null, role text not null, company integer references companies,
 check((role='platform' and company is null) or (role in ('admin','member') and company is not null)));
create table if not exists sessions(token text primary key,user integer references users,expires integer not null);
create table if not exists templates(id integer primary key,name text unique not null,description text not null,config text not null);
create table if not exists grants(company integer references companies,template integer references templates,primary key(company,template));
create table if not exists halls(id integer primary key,company integer references companies not null,
 template integer references templates not null,name text not null,draft text not null,unique(company,name));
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
        db.executescript(scene.STATE)
        library.migrate(db)
        releases.migrate(db)
        studio.migrate(db)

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
    if not 12 <= len(password) <= 128:
        raise Notice(400, "密码长度须为 12–128 个字符。")
    salt = secrets.token_hex(16)
    return salt + ":" + digest(password, salt)

def add_user(db, login, password, role, company=None):
    if company == studio.COMPANY:
        raise Notice(400,"平台设计室不能创建企业账号。")
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,48}", login):
        raise Notice(400, "账号需为 3–48 位英文字母、数字、点、横线或下划线。")
    db.execute("insert into users(login,password,role,company) values(?,?,?,?)",
               (login, password_hash(password), role, company))

def escape(x):
    return html.escape(str(x), quote=True)

def input_box(name, label, kind="text", limit=80):
    return f'<label>{label}<input required name="{name}" type="{kind}" maxlength="{limit}"></label>'

def form(action, fields, button):
    return f'<form method="post" action="/{action}">{fields}<button>{button}</button></form>'

def options(name, label, rows):
    opts = "".join(f'<option value="{r["id"]}">{escape(r["name"])}</option>' for r in rows)
    return f'<label>{label}<select name="{name}" required>{opts}</select></label>'

def section(title, content):
    return f"<section><h2>{title}</h2>{content}</section>"

def account_fields():
    return input_box("login", "登录账号", limit=48) + input_box("password", "密码（至少 12 位）", "password", 128)

def operations_panel(db,user):
    platform=user["role"]=="platform"
    targets=db.execute("""select u.id,c.name || ' / ' || u.login || ' · ' ||
        case when u.role='admin' then '管理员' else '会员' end ||
        case when u.enabled=0 then '（停用）' else '' end as name
        from users u join companies c on u.company=c.id
        where c.id>0 and (? or (u.company=? and u.role='member')) order by c.name,u.login""",(platform,user["company"])).fetchall()
    body=""
    if targets:
        select=options("id","账号",targets)
        body+=form("account",select+'<select name="action"><option value="disable">停用并退出登录</option><option value="enable">重新启用</option></select>',"确认账号状态")
        body+=form("account",select+'<input type="hidden" name="action" value="reset">'+input_box("password","新密码（至少 12 位）","password",128),"重置密码并退出原会话")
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
        if not r or (user["role"]!="platform" and (r["company"]!=user["company"] or r["role"]!="member")):
            raise Notice(403,"此账号不在管理范围内。")
        if action=="reset":
            db.execute("update users set password=? where id=?",(password_hash(data.get("password","")),target))
        elif action in ("enable","disable"):
            db.execute("update users set enabled=? where id=?",(action=="enable",target))
        else:
            raise Notice(400,"无效的账号操作。")
        db.execute("delete from sessions where user=?",(target,))
        releases.audit(db,r["company"],user["login"],{"reset":"重置密码","disable":"停用账号","enable":"启用账号"}[action],r["login"])
        return
    if user["role"]!="platform":
        raise Notice(403,"仅平台管理员可管理企业。")
    company=db.execute("select name from companies where id=?",(target,)).fetchone()
    if not company:
        raise Notice(404,"企业不存在。")
    if path=="/new-admin":
        login=field(data,"login",48)
        add_user(db,login,data.get("password",""),"admin",target)
        releases.audit(db,target,user["login"],"添加企业管理员",login)
    elif action in ("enable","disable"):
        db.execute("update companies set enabled=? where id=?",(action=="enable",target))
        db.execute("delete from sessions where user in (select id from users where company=?)",(target,))
        releases.audit(db,target,user["login"],"启用企业" if action=="enable" else "停用企业",company[0])
    else:
        raise Notice(400,"无效的企业操作。")

def home(db, user):
    if not user:
        return section("登录展厅", form("login", input_box("login", "账号", limit=48)
                                       + input_box("password", "密码", "password", 128), "登录"))
    if user["role"] == "member":
        rows = db.execute("""select h.id,h.name from halls h join hall_state s on s.hall=h.id
                            where company=? and live_revision is not null order by h.id desc""",(user["company"],))
        return section("我的展厅", "".join(f'<p><a href="/scene/{r["id"]}-live">{escape(r["name"])} · 进入展厅</a></p>' for r in rows)
                       or "<p>暂无已发布展厅。企业发布后，将在这里展示。</p>")
    if user["role"] == "platform":
        companies = db.execute("select id,name from companies where id>0 order by name").fetchall()
        templates = db.execute("""select t.id,t.name,t.description,d.hall,s.live_revision,s.revision from templates t
            join template_designs d on d.template=t.id join hall_state s on s.hall=d.hall order by t.name""").fetchall()
        published = [r for r in templates if r["live_revision"] is not None]
        rows = db.execute("""select c.name,group_concat(t.name,'、') as names from companies c
            left join grants g on g.company=c.id left join templates t on t.id=g.template where c.id>0 group by c.id order by c.name""")
        body = section("企业与授权", "".join(f'<p><b>{escape(r["name"])}</b> · {escape(r["names"] or "暂无模板")}</p>'
                                            for r in rows) or "<p>先开通一家企业，再为它分配模板。</p>")
        body += "<details><summary>开通企业</summary>" + form("company", input_box("name", "企业名称") + account_fields(), "创建企业和管理员") + "</details>"
        body += "<details><summary>制作模板</summary>" + form("template", input_box("name", "模板名称")
            + input_box("description", "模板简介", limit=240)
            + '<label>配置来源<select name="source"><option value="standard">RC5 标准配置</option><option value="custom">粘贴 RC5 配置 JSON</option></select></label>'
            + '<label>自定义配置（选标准时无需填写）<textarea name="config"></textarea></label>', "创建模板草稿") + "</details>"
        body += section("模板设计室", '<p><a href="/library">打开平台模板素材库</a></p><p>先编辑模板，在预览中发布后，再授权给企业。已创建的企业副本不随模板变更。</p>')
        if templates:
            body += section("平台模板", "".join(
                f'<article><b>{escape(r["name"])}</b> · '+
                ('未发布' if r["live_revision"] is None else '已发布' if r["live_revision"]==r["revision"] else '有未发布修改')+
                f'<p>{escape(r["description"])}</p><a href="/scene/{r["hall"]}-edit">设计模板</a> · '
                f'<a href="/scene/{r["hall"]}-preview">预览与发布</a></article>' for r in templates))
        if companies and published:
            body += section("分配模板", form("grant", options("company", "企业", companies)
                + options("template", "模板", published)
                + '<label>操作<select name="mode"><option value="allow">授权使用</option><option value="deny">撤销授权</option></select></label>', "确认"))
        if companies:
            stats = []
            for co in companies:
                used,limit = library.usage(db,co["id"])
                stats.append(f'<p>{escape(co["name"])}：{used/library.MIB:.2f} / {limit/library.MIB:g} MiB</p>')
            body += '<details><summary>企业空间配额</summary>' + "".join(stats) + form("quota",options("company","企业",companies)
                    +input_box("mib","配额（MiB；0 表示停止新增）","number"),"保存配额")+"</details>"
        return body+operations_panel(db,user)
    c = user["company"]
    halls = db.execute("""select h.id,h.name,t.name as source,s.live_revision from halls h join templates t on t.id=h.template
                         left join hall_state s on s.hall=h.id where h.company=? order by h.id desc""", (c,))
    body = section("我的展厅", "".join(f'<p><b>{escape(h["name"])}</b> · <a href="/scene/{h["id"]}-edit">编辑草稿</a> · '
                           + (f'<a href="/scene/{h["id"]}-live">查看已发布版</a>' if h["live_revision"] is not None else '未发布')
                           + f' <small>来自 {escape(h["source"])}</small></p>'+releases.controls(db,h["id"]) for h in halls)
                   or "<p>还没有展厅，从下方选择模板开始。</p>")
    templates = db.execute("""select t.* from templates t join grants g on g.template=t.id
        join template_designs d on d.template=t.id join hall_state s on s.hall=d.hall
        where company=? and s.live_revision is not null order by t.name""", (c,))
    cards = "".join(f'<article><b>{escape(t["name"])}</b><p>{escape(t["description"])}</p>' +
                    form("hall", f'<input type="hidden" name="template" value="{t["id"]}">' + input_box("name", "新展厅名称"), "创建草稿") + "</article>" for t in templates)
    used,limit=library.usage(db,c)
    body += section("素材", f'<a href="/library">打开企业素材库</a> · {used/library.MIB:.2f} / {limit/library.MIB:g} MiB')
    body += section("可用模板", cards or "<p>暂无可用模板，请联系平台管理员。</p>")
    members = db.execute("select login from users where company=? and role='member' order by login", (c,))
    return body + "<details><summary>企业会员</summary><p>" + ("、".join(escape(r["login"]) for r in members) or "暂无普通会员") + "</p>" + form("member", account_fields(), "添加普通会员") + "</details>"+operations_panel(db,user)

def create_record(db, user, action, data):
    required = {"company": "platform", "template": "platform", "grant": "platform", "member": "admin", "hall": "admin"}
    if action not in required:
        raise Notice(404, "页面不存在。")
    if not user or user["role"] != required[action]:
        raise Notice(403, "当前账号没有此权限。")
    if action == "company":
        cid = db.execute("insert into companies(name) values(?)", (field(data, "name"),)).lastrowid
        add_user(db, field(data, "login", 48), data.get("password", ""), "admin", cid)
        releases.audit(db,cid,user["login"],"开通企业",data["name"])
    elif action == "member":
        add_user(db, field(data, "login", 48), data.get("password", ""), "member", user["company"])
        releases.audit(db,user["company"],user["login"],"添加会员",data["login"])
    elif action == "template":
        if data.get("source") == "standard":
            cfg = (ROOT / "standard.json").read_text("utf-8")
        elif data.get("source") == "custom":
            cfg = data.get("config", "")
        else:
            raise Notice(400, "请选择配置来源。")
        obj,refs = scene.checked_config(cfg)
        if refs:
            raise Notice(400, "请先移除导入配置中的素材编号，再在设计室选择平台素材。")
        name = field(data, "name")
        cfg = json.dumps(obj,ensure_ascii=False)
        tid = db.execute("insert into templates(name,description,config) values(?,?,?)",
                         (name, field(data, "description", 240), cfg)).lastrowid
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
    else:
        studio.clone(db,user["company"],number(data,"template"),field(data,"name"))

# ---- 白标外壳：品牌、响应式样式与 PWA 资源 ---------------------------------
SHELL_CSS = (
    "*{box-sizing:border-box}"
    "html{-webkit-text-size-adjust:100%}"
    "body{margin:0;background:var(--bg);color:var(--ink);"
    "font:16px/1.6 system-ui,-apple-system,'Segoe UI',Roboto,'Helvetica Neue',Arial,'Noto Sans SC',sans-serif}"
    "main{max-width:1100px;margin:0 auto;padding:20px max(16px,env(safe-area-inset-right)) 48px max(16px,env(safe-area-inset-left))}"
    "header{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:6px 0}"
    "h1{font-size:clamp(20px,4vw,26px);margin:0;display:flex;align-items:center;gap:10px}"
    "h2{font-size:clamp(17px,3vw,20px);margin-top:0}"
    "section,details{padding:16px;margin:14px 0;background:#fff;border-radius:12px;border:1px solid var(--line)}"
    "summary{cursor:pointer;font-weight:700}"
    "label{display:block;margin:10px 0}"
    "input,select,textarea,button{display:block;padding:11px;font:inherit;border:1px solid #aebcc6;"
    "border-radius:8px;max-width:100%;min-height:44px}"
    "input,textarea{width:100%}"
    "button{background:var(--brand);border-color:var(--brand);color:#fff;cursor:pointer}"
    "button:hover{filter:brightness(1.08)}"
    "a{color:var(--brand)}"
    "small{color:var(--muted)}"
    "article+article{border-top:1px solid var(--line);margin-top:16px;padding-top:16px}"
    "footer{margin:26px 0 0;padding-top:14px;border-top:1px solid var(--line);color:var(--muted);"
    "font-size:14px;display:flex;flex-wrap:wrap;gap:8px;justify-content:space-between}"
    ".cols{display:grid;gap:14px;grid-template-columns:1fr}"
    "@media(min-width:820px){.cols{grid-template-columns:1fr 1fr}}"
    "@media(max-width:560px){main{padding-top:14px;padding-bottom:40px}section,details{padding:14px}}"
    "@media print{footer{display:none}}"
)

APP_JS = ('if("serviceWorker" in navigator){addEventListener("load",()=>'
          'navigator.serviceWorker.register("/sw.js").catch(()=>{}))}')
# 极简 Service Worker：只为“添加到主屏幕”，不缓存任何内容，避免影响 3D 展厅与视频拖动。
SW_JS = ("self.addEventListener('install',()=>self.skipWaiting());\n"
         "self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));\n"
         "self.addEventListener('fetch',()=>{});\n")

_ICONS = {}


def shell_css():
    return (":root{--brand:%s;--bg:#f4f7f9;--ink:#162c3c;--line:#dfe6eb;--muted:#526570}"
            % BRAND["theme_color"]) + SHELL_CSS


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

    def reply(self, status, body, cookie=None):
        footer = ""
        if BRAND["footer"] or BRAND["powered_by"]:
            footer = ("<footer><span>" + escape(BRAND["footer"]) + "</span><span>"
                      + escape(BRAND["powered_by"]) + "</span></footer>")
        page = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">'
                '<meta name="color-scheme" content="light">'
                f'<meta name="theme-color" content="{escape(BRAND["theme_color"])}">'
                '<meta name="apple-mobile-web-app-capable" content="yes">'
                f'<meta name="apple-mobile-web-app-title" content="{escape(BRAND["product_name"])}">'
                f'<title>{escape(BRAND["product_name"])}</title>'
                '<link rel="manifest" href="/manifest.webmanifest">'
                '<link rel="apple-touch-icon" href="/icon-192.png">'
                f'<style>{shell_css()}</style>'
                '<main>' + body + footer + '</main>'
                '<script src="/app.js" defer></script></html>').encode()
        self.send_response(status)
        external = (getattr(self.server, "external_origin", None) or "").lower()
        if cookie:
            secure = "; Secure" if external.startswith("https://") else ""
            self.send_header("Set-Cookie", cookie + "; HttpOnly; SameSite=Strict; Path=/" + secure)
        if status == 303:
            self.send_header("Location", "/library" if self.path.startswith("/library/") else "/")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if external.startswith("https://"):
            self.send_header("Strict-Transport-Security", "max-age=31536000")
        self.send_header("Content-Security-Policy",
                         "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                         "img-src 'self' data: blob:; media-src 'self' blob:; connect-src 'self' blob: data:; "
                         "manifest-src 'self'; worker-src 'self'; form-action 'self'; "
                         "frame-ancestors 'none'; base-uri 'none'")
        self.send_header("Content-Length", str(len(page)))
        self.end_headers()
        self.wfile.write(page)

    def handle_request(self, post):
        external = getattr(self.server, "external_origin", None)
        port = self.server.server_port
        # A local run answers to both loopback spellings; a published server answers to its origin only.
        allowed = {external.lower()} if external else {f"http://127.0.0.1:{port}", f"http://localhost:{port}"}
        host = self.headers.get("Host", "")
        sent = self.headers.get("Origin", "")
        # Browsers serialise an opaque origin as the word "null": they do that
        # when they upgrade a request to https themselves, and in-app browsers
        # (WeChat, QQ, some compatibility modes) send it for ordinary posts.
        # The request is still aimed at our own address, and the session cookie
        # is SameSite=Strict, so it cannot act for a visitor of another site;
        # a request that declares itself cross-site is refused all the same.
        opaque = sent.lower() == "null" and self.headers.get("Sec-Fetch-Site", "").lower() != "cross-site"
        # Host and Origin hold a scheme/host pair, which is case-insensitive; proxies may not lowercase it.
        if (not any(urlsplit(o).netloc.lower() == host.lower() for o in allowed)
                or (post and sent.lower() not in allowed and not opaque)):
            # The operator needs to see what actually arrived; the visitor only gets a hint.
            self.log_error("Rejected request: Host=%s Origin=%s FetchSite=%s", host or "(none)",
                           sent or "(none)", self.headers.get("Sec-Fetch-Site", "") or "(none)")
            if external:
                raise Notice(403, "请求来源不正确，请从配置的工作台地址打开。")
            if post and not sent:
                raise Notice(403, f"浏览器没有发送来源信息（Origin），通常是用 IE 内核或兼容模式浏览器打开造成的。"
                                  f"请改用 Chrome 或 Edge 打开 http://127.0.0.1:{port} 。")
            raise Notice(403, f"请求来源不正确，请从 http://127.0.0.1:{port} 或 http://localhost:{port} 打开。")
        if not post and self.path == "/health":
            return self.reply(200, BUILD_ID)
        if not post and self.path == "/favicon.ico":
            self.send_response(204)
            self.send_header("Cache-Control", "max-age=604800")
            self.end_headers()
            return
        if not post and (self.path in ("/app.js", "/sw.js", "/manifest.webmanifest")
                         or re.fullmatch(r"/icon-(192|512)\.png", self.path)):
            return brand_asset(self, self.path)
        jar = http.cookies.SimpleCookie()
        jar.load(self.headers.get("Cookie", ""))
        token = hashlib.sha256((jar["sid"].value if "sid" in jar else "").encode()).hexdigest()
        cookie = None
        with database() as db:
            user = db.execute("""select u.* from sessions s join users u on u.id=s.user
                                 left join companies c on c.id=u.company where s.token=? and s.expires>?
                                 and u.enabled=1 and (u.company is null or c.enabled=1)""", (token, time.time())).fetchone()
            if self.path.startswith(("/scene/","/assets/")):
                return scene.handle(self,db,studio.scene_actor(db,user,self.path),post)
            if not post and self.path.startswith("/media/"):
                return library.deliver(self,db,studio.media_actor(user),number({"id":self.path[7:]},"id"))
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
                return scene.send(self,json.dumps({"id":aid}).encode(),"application/json")
            if not post:
                if self.path != "/":
                    raise Notice(404, "页面不存在。")
                titles = {"platform": BRAND["platform_name"], "admin": BRAND["workbench_name"],
                          "member": BRAND["hall_name"]}
                title = titles[user["role"]] if user else BRAND["hall_name"]
                return self.reply(200, f"<header><h1>{brand_logo()}{escape(title)}</h1>"
                                       + (form("logout", "", "退出") if user else "")
                                       + "</header>" + home(db, user))
            if self.headers.get_content_type() != "application/x-www-form-urlencoded":
                raise Notice(415, "表单格式不正确。")
            size = self.headers.get("Content-Length", "")
            if not size.isdecimal() or len(size)>7 or int(size)>1_000_000:
                raise Notice(413, "表单过大。")
            try:
                data = dict((k,v[0]) for k,v in parse_qs(self.read_body(int(size)).decode(), max_num_fields=12).items())
            except ValueError:
                raise Notice(400, "表单格式不正确。") from None
            if self.path == "/login":
                login = field(data, "login", 48)
                row = db.execute("""select u.* from users u left join companies c on c.id=u.company
                                    where u.login=? and u.enabled=1 and (u.company is null or c.enabled=1)""", (login,)).fetchone()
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
            elif self.path in ("/release","/account","/company-state","/new-admin"):
                operate(db,user,self.path,data)
            else:
                create_record(db,user,self.path[1:],data)
        self.reply(303, "", cookie)

    def dispatch(self, post):
        self._body_read = 0
        try:
            self.handle_request(post)
        except (Notice,scene.SceneError,library.LibraryError) as e:
            self.fail(post, e.status, section("操作未完成", escape(e) + ' <a href="/">返回工作台</a>'))
        except sqlite3.IntegrityError:
            self.fail(post, 409, section("无法保存", '名称或账号重复，或所选项目已不存在。<a href="/">返回</a>'))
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
        pwd = getpass.getpass("密码（至少 12 位，输入时不显示）：")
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
