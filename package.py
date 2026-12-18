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

import releases
import scene

ROOT = Path(__file__).resolve().parent
RUNTIME = ROOT / "runtime"
# 引擎运行时依赖：three/KTX2、HDRI 环境、演示道具模型。整包约 15 MiB，足够离线开箱即用。
BUNDLE_DIRS = ("ktx2", "hdri", "rocketbox")
FEATURE = "package"
OFFLINE_NAV = '<span style="color:#5a6c90">本机展示</span>'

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

说明：
- 本包是**只读**的展厅快照，不连接平台、不上传任何数据。
- 素材与 3D 引擎都在本目录内，可离线运行。
"""


def media_rows(db, hall):
    return db.execute("""select distinct m.id,m.mime,m.data from media m
                         join placements p on p.asset=m.id
                         where p.hall=? and p.version='live' and p.slot!='logo'
                         order by m.id""", (hall,)).fetchall()


def build(db, company, hall):
    """Return (zip bytes, safe filename). Raises scene.SceneError for 404 / 403."""
    row, assets = scene.hall_live(db, hall, company=company)
    document, _policy = scene.scene_html(None, row, "live", assets, portal=True, nav=OFFLINE_NAV)
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as bundle:
        bundle.writestr("index.html", document)
        bundle.writestr("start.py", START_PY)
        bundle.writestr("启动.bat", LAUNCH_BAT)
        bundle.writestr("start.sh", LAUNCH_SH)
        bundle.writestr("README.txt", README)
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
    if not plans.allows(db, company, FEATURE):
        raise scene.SceneError(403, "展厅离线打包是专业版及以上套餐的增值服务，请先在平台分配套餐。")
    data, filename = build(db, company, int(match[1]))
    row = db.execute("select name from halls where id=? and company=?", (int(match[1]), company)).fetchone()
    releases.audit(db, company, user["login"], "下载离线包", f'{match[1]} / {row["name"] if row else ""}')
    h.send_response(200)
    h.send_header("Content-Type", "application/zip")
    h.send_header("Content-Disposition", f'attachment; filename="{filename}"')
    h.send_header("Content-Length", str(len(data)))
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    h.end_headers()
    h.wfile.write(data)
