"""高级会员增值服务：把企业**已发布展厅**打包成可离线、单机展示的自包含 ZIP。

包内是一次性交付的完整现场，不需要平台、不需要网络：

    index.html            只读 3D 展厅页（返回链接改为「本机展示」）
    assets/…              引擎与演示资源（runtime/ 白名单原样打包）
    media/<id>            该展厅线上版本引用到的图片 / 模型 / 视频
    start.py              纯标准库的单文件本地服务
    启动.bat / start.sh    一键启动（自动打开浏览器）
    README.txt            使用说明

权限：企业管理员本人 + 套餐功能 `package`（专业版 / 旗舰版默认包含）。
"""
import io
import re
import zipfile
from pathlib import Path

import bases
import releases
import scene
import ui

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
# 引擎运行时依赖：three/KTX2、HDRI 环境、演示道具模型。整包约 15 MiB，足够离线开箱即用。
BUNDLE_DIRS = ("ktx2", "hdri", "rocketbox")
FEATURE = "package"
OFFLINE_NAV = '<span style="color:#5a6c90">本机展示</span>'

# 增值服务申请：审批只留痕，下载仍以套餐 package 为准。每家企业保留最新一条申请。
SCHEMA = """
create table if not exists package_requests(
 id integer primary key autoincrement,
 company integer not null unique references companies on delete cascade,
 actor text not null, note text not null default '',
 status text not null default 'pending',
 decision text not null default '', decided_by text, decided_at text,
 at text not null default current_timestamp);
"""

STATUS_LABELS = {"pending": "待平台审批", "approved": "平台已通过", "rejected": "平台已驳回"}


def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")


def apply(db, company, actor, note):
    """提交或更新该企业的离线打包申请（重置为待审批）。"""
    db.execute("""insert into package_requests(company,actor,note) values(?,?,?)
                  on conflict(company) do update set actor=excluded.actor, note=excluded.note,
                  status='pending', decision='', decided_by=null, decided_at=null,
                  at=current_timestamp""", (company, actor, note))


def request_of(db, company):
    return db.execute("select * from package_requests where company=?", (company,)).fetchone()


def requests(db):
    return db.execute("""select r.*, c.name as company_name from package_requests r
                         join companies c on c.id=r.company
                         order by (r.status='pending') desc, r.at desc, r.id desc""").fetchall()


def decide(db, rid, status, actor, decision):
    if status not in ("approved", "rejected"):
        raise ValueError("status")
    return db.execute("""update package_requests set status=?, decision=?, decided_by=?,
                         decided_at=current_timestamp where id=?""",
                      (status, decision, actor, rid)).rowcount

START_PY = r'''#!/usr/bin/env python3
"""展厅离线包：本机只读服务（纯标准库，无需安装任何依赖）。"""
import http.server
import mimetypes
import threading
import webbrowser
from pathlib import Path

BASE = Path(__file__).resolve().parent
EXTRA = {".glb": "model/gltf-binary", ".gltf": "model/gltf+json", ".wasm": "application/wasm",
         ".ktx2": "image/ktx2", ".hdr": "application/octet-stream",
         ".js": "text/javascript", ".mjs": "text/javascript", ".bin": "application/octet-stream"}


def mime(path):
    return EXTRA.get(path.suffix.lower()) or mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def resolve(root, rel):
    target = (root / rel).resolve()
    try:
        target.relative_to(root.resolve())
    except ValueError:
        return None
    return target if target.is_file() else None


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_file(self, path, ctype=None):
        try:
            data = path.read_bytes()
        except OSError:
            return self.send_error(404, "Not found")
        self.send_response(200)
        self.send_header("Content-Type", ctype or mime(path))
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        route = self.path.split("?", 1)[0]
        if route in ("/", "/index.html"):
            return self.send_file(BASE / "index.html", "text/html; charset=utf-8")
        if route.startswith("/assets/"):
            path = resolve(BASE / "assets", route[len("/assets/"):])
            return self.send_file(path) if path else self.send_error(404, "Not found")
        if route.startswith("/media/"):
            name = route[len("/media/"):].split("/")[0]
            if name.isdigit():
                path = resolve(BASE / "media", name)
                return self.send_file(path) if path else self.send_error(404, "Not found")
        self.send_error(404, "Not found")


def serve():
    server = None
    for port in range(8090, 8100):
        try:
            server = http.server.ThreadingHTTPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            continue
    if server is None:
        raise SystemExit("本机 8090-8099 端口都被占用，请关闭占用的程序后重试。")
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    print("展厅离线包已启动：%s" % url)
    print("浏览结束后按 Ctrl+C 关闭。")
    threading.Timer(0.8, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    serve()
'''

LAUNCH_BAT = ('@echo off\r\n'
              'cd /d "%~dp0"\r\n'
              'where py >nul 2>nul && (py start.py) || (python start.py)\r\n'
              'pause\r\n')

LAUNCH_SH = ('#!/bin/sh\n'
             'cd "$(dirname "$0")"\n'
             'python3 start.py || python start.py\n')

README = """展厅离线展示包
================

1. 把整个文件夹解压到本机任意目录（不要只复制单个文件）。
2. Windows 双击「启动.bat」；macOS / Linux 运行「start.sh」。
   需要本机已安装 Python 3（https://www.python.org/downloads/）。
3. 浏览器会自动打开 http://127.0.0.1:8090/ ；关闭命令行窗口即结束展示。
   也可以直接双击 index.html 打开（已改成随包相对路径，无需服务器即可看展）。

说明：
- 本包是**只读**的展厅快照，不连接平台、不上传任何数据。
- 素材与 3D 引擎都在本目录内，可离线运行。
"""


def offline_paths(document):
    """把离线页面里的资源前缀改成随包相对路径（../assets/ → assets/，/media/ → media/）。"""
    if isinstance(document, bytes):
        text = document.decode("utf-8")
        out = _offline_paths_text(text).encode("utf-8")
        return out
    return _offline_paths_text(document)


def _offline_paths_text(text):
    for a, b in (("'../assets/", "'assets/"), ('"../assets/', '"assets/'),
                 ("'../media/", "'media/"), ('"../media/', '"media/'),
                 ("'/media/", "'media/"), ('"/media/', '"media/'),
                 ("`/media/", "`media/"), ("/media/${", "media/${")):
        text = text.replace(a, b)
    # 离线包不做语言切换，也不存在 /lang.js、favicon 这些站点文件
    for tag in ('<script src="/lang.js"></script>', '<link rel="icon" href="/favicon.ico">',
                '<link rel="manifest" href="/manifest.webmanifest">',
                '<link rel="apple-touch-icon" href="/icon-192.png">'):
        text = text.replace(tag, "")
    return text


def media_rows(db, hall):
    return db.execute("""select distinct m.id,m.mime,m.data from media m
                         join placements p on p.asset=m.id
                         where p.hall=? and p.version='live' and p.slot!='logo'
                         order by m.id""", (hall,)).fetchall()


def build(db, company, hall):
    """Return (zip bytes, safe filename). Raises scene.SceneError for 404 / 403."""
    row, assets = scene.hall_live(db, hall, company=company)
    document, _policy = scene.scene_html(None, row, "live", assets, portal=True, nav=OFFLINE_NAV,
                                          company=scene.hall_company_name(db, hall),
                                          base_entrance=bases.entrance(db))
    # 在线页面用 ../assets/ 是为了从 /portal/hall/<id> 回到 /portal/assets/；
    # 离线包解压后 index.html 就躺在 assets/ 旁边，用相对路径才能「双击直接打开」。
    document = offline_paths(document)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        bundle.writestr("index.html", document)
        bundle.writestr("start.py", START_PY)
        bundle.writestr("启动.bat", LAUNCH_BAT)
        bundle.writestr("start.sh", LAUNCH_SH)
        bundle.writestr("README.txt", README)
        # KTX2Loader 会 import ../../build/three-bridge.js：在线时由服务端生成，
        # 离线包里必须一起带上，否则压缩贴图（材质）加载失败。
        bundle.writestr("assets/ktx2/build/three-bridge.js", scene.ktx2_three_bridge())
        for name in BUNDLE_DIRS:
            base = RUNTIME / name
            if not base.is_dir():
                continue
            for path in sorted(base.rglob("*")):
                if path.is_file():
                    bundle.writestr("assets/" + path.relative_to(RUNTIME).as_posix(), path.read_bytes())
        for media in media_rows(db, hall):
            bundle.writestr(f"media/{media['id']}", media["data"])
    return buffer.getvalue(), f"showroom-{hall}.zip"


def download(h, db, user, path):
    """GET /export/hall/<id>：企业管理员下载本企业已发布展厅的离线包。"""
    if not user or user["role"] != "admin" or not user["company"]:
        raise scene.SceneError(403, "仅企业管理员可下载展厅离线包。")
    match = re.fullmatch(r"/export/hall/([1-9]\d{0,14})", path.split("?", 1)[0])
    if not match:
        raise scene.SceneError(404, "页面不存在。")
    company = user["company"]
    import plans
    import points
    if not plans.allows(db, company, FEATURE):
        raise scene.SceneError(403, "展厅离线打包是专业版及以上套餐的增值服务，请先在平台分配套餐。")
    row = db.execute("select name from halls where id=? and company=?", (int(match[1]), company)).fetchone()
    hall_name = row["name"] if row else ""
    try:
        points.charge(db, company, "offline", user["login"], f'展厅 {match[1]} {hall_name}')
    except points.PointError as exc:
        raise scene.SceneError(exc.status, str(exc)) from None
    db.commit()                      # 先把扣分落库，再开始打包
    data, filename = build(db, company, int(match[1]))
    releases.audit(db, company, user["login"], "下载离线包", f'{match[1]} / {hall_name}')
    h.send_response(200)
    h.send_header("Content-Type", "application/zip")
    h.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    h.wfile.write(data)


def _status(row):
    return STATUS_LABELS.get(row["status"], row["status"]) if row else "尚未申请"


def panel(db, company, allowed):
    """企业工作台的增值服务卡片：套餐状态 + 申请状态 + 申请表单。"""
    req = request_of(db, company)
    bits = []
    if allowed:
        bits.append(ui.pills([("离线打包", "套餐已包含")]))
    else:
        bits.append(ui.hint("当前套餐不含离线打包：升级到专业版及以上后即可下载（提交申请不影响权限）。"))
    if req:
        bits.append(f'<p><b>申请状态</b>：{ui.escape(_status(req))}'
                    f' · 提交于 {ui.escape(req["at"])} UTC</p>')
        if req["decision"]:
            bits.append(ui.hint("平台备注：" + req["decision"]))
        if req["decided_by"]:
            bits.append(ui.hint(f'审批人：{req["decided_by"]} · {ui.escape(req["decided_at"] or "")} UTC'))
    else:
        bits.append(ui.hint("还没有提交过离线打包申请；申请只用于平台登记与跟进，不影响套餐权限。"))
    note = ui.escape(req["note"] if req else "")
    button = "更新申请" if req and req["status"] == "pending" else "提交申请"
    bits.append(ui.form("package-apply",
                        '<label>需求说明（可选，≤500 字）<textarea name="note" rows="3" maxlength="500">'
                        + note + "</textarea></label>", button))
    return ui.section("增值服务 · 展厅离线打包", "".join(bits))


def admin_panel(db):
    """平台管理：离线打包申请的审批列表。"""
    rows = requests(db)
    if not rows:
        return ui.section("离线打包申请", ui.hint("还没有企业提交申请。"))
    cards = []
    for r in rows:
        bits = [f'<b>{ui.escape(r["company_name"])}</b> · {ui.escape(_status(r))}'
                f' · {ui.escape(r["at"])} UTC',
                f'<p>{ui.escape(r["note"] or "（无说明）")}</p>']
        if r["decision"]:
            bits.append(ui.hint(f'审批备注：{r["decision"]}'
                                + (f'（{r["decided_by"]} · {r["decided_at"]} UTC）' if r["decided_by"] else "")))
        if r["status"] == "pending":
            bits.append('<form method="post" action="/package-decide">'
                        f'<input type="hidden" name="id" value="{r["id"]}">'
                        '<label>审批备注（可选，≤300 字）<input name="decision" maxlength="300"></label>'
                        '<button name="status" value="approved">通过</button> '
                        '<button name="status" value="rejected">驳回</button></form>')
        cards.append(ui.card("".join(bits)))
    return ui.section("离线打包申请", ui.grid(cards, 2))
