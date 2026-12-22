import http.client
import json
import tempfile
import threading
import time
import unittest
import contextlib
import io
import os
import re
import sys
from unittest import mock
from PIL import Image
from pathlib import Path
from urllib.parse import quote, urlencode

import workbench as w
import maintenance
import domains
import ed25519
import hosts
import license
import metrics
import plans
import portal
import seo
import struct
import subprocess
import sqlite3
import tts
import zipfile
from contextlib import closing


class PilotServer(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "pilot.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()
        self.password = "pass-123456"
        with w.database() as db:
            w.add_user(db, "platform", self.password, "platform")
        self.server = w.ThreadingHTTPServer(("127.0.0.1", 0), w.Handler)
        thread = threading.Thread(target=self.server.serve_forever)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, cookie="", data=None, status=200, origin=None, rev=None, headers=None, binary=False):
        port = self.server.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("GET" if data is None else "POST", "/" + path,
                         data if data is None or isinstance(data,bytes) else urlencode(data), {
                             "Cookie": cookie, "Origin": origin or f"http://127.0.0.1:{port}",
                             "If-Match":str(rev),
                             "Content-Type": "application/x-www-form-urlencoded",**(headers or {})})
            res = conn.getresponse()
            body = res.read()
            if not binary:
                body=body.decode()
            self.assertEqual(res.status, status, body)
            return (res.getheader("Set-Cookie") or "").split(";")[0], body
        finally:
            conn.close()

    def resp(self, path, host="127.0.0.1", method="GET", data=None, headers=None):
        port = self.server.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            local = host in ("127.0.0.1", "localhost")
            sent = {"Host": f"127.0.0.1:{port}" if local else host,
                    "Origin": f"http://127.0.0.1:{port}" if local else f"https://{host}"}
            sent.update(headers or {})
            body = urlencode(data) if data is not None else None
            if data is not None:
                sent["Content-Type"] = "application/x-www-form-urlencoded"
            conn.request(method, "/" + path, body, sent)
            res = conn.getresponse()
            return res.status, dict(res.getheaders()), res.read().decode()
        finally:
            conn.close()

    def login(self, name):
        return self.request("login", data={"login":name,"password":self.password}, status=303)[0]

    def publish_template(self, root):
        with w.database() as db:
            hid = db.execute("select hall from template_designs order by template desc limit 1").fetchone()[0]
        self.request(f"scene/{hid}-publish",root,b"",rev=0)


class PilotTest(PilotServer):
    def test_brand_shell_and_pwa_assets(self):
        _, home = self.request("workbench")
        self.assertIn('/manifest.webmanifest', home)
        self.assertIn('name="theme-color"', home)
        self.assertIn('<link rel="stylesheet" href="/app.css">', home)
        self.assertIn('<script src="/app.js"', home)
        _, css = self.request("app.css")
        self.assertIn("--brand:#6d5cff", css)
        self.assertIn("min-height:44px", css)
        self.assertIn("@media", css)
        _, manifest = self.request("manifest.webmanifest")
        self.assertIn('"theme_color": "#6d5cff"', manifest)
        _, app = self.request("app.js")
        self.assertIn("serviceWorker", app)
        _, sw = self.request("sw.js")
        self.assertIn("fetch", sw)
        _, icon = self.request("icon-192.png", binary=True)
        self.assertTrue(icon.startswith(b"\x89PNG\r\n\x1a\n"), icon[:8])

    def test_error_page_keeps_the_section_hook(self):
        # library.js reads the first <section> of an error response to show the reason.
        _, body = self.request("no-such-page", status=404)
        self.assertIn("<section", body)
        self.assertIn("返回工作台", body)

    def test_brand_footer_and_theme_follow_the_config(self):
        original = dict(w.BRAND)
        self.addCleanup(w.BRAND.update, original)
        w.BRAND.update(footer="© 示例公司", powered_by="技术支持：示例科技", theme_color="#0a7d4f")
        _, body = self.request("workbench")
        self.assertIn("© 示例公司", body)
        self.assertIn("技术支持：示例科技", body)
        _, css = self.request("app.css")
        self.assertIn("--brand:#0a7d4f", css)

    def test_platform_installs_license_and_assigns_plan(self):
        seed = ed25519.create_seed()
        public = license.b64encode(ed25519.publickey(seed))
        body = json.dumps({"v": 1, "customer": "Acme Ltd", "plan": "pro", "expires": "2099-12-31",
                           "max_companies": 2}, sort_keys=True, separators=(",", ":")).encode()
        token = license.b64encode(body) + "." + license.b64encode(ed25519.sign(body, seed))
        root = self.login("platform")
        with mock.patch.object(w, "LICENSE_PUBLIC_KEY", public):
            self.request("company", root, {"name": "alpha", "login": "alpha",
                                           "password": self.password}, 303)
            self.request("license", root, {"token": token[:-4] + "AAAA"}, 400)  # tampered
            self.request("license", root, {"token": token}, 303)
            self.assertIn("Acme Ltd", self.request("workbench", root)[1])
            self.request("assign-plan", root, {"company": 1, "code": "trial"}, 303)
            self.assertIn("试用版", self.request("workbench", root)[1])
            self.request("company", root, {"name": "bravo", "login": "bravo",
                                           "password": self.password}, 303)
            self.request("company", root, {"name": "charlie", "login": "charlie",
                                           "password": self.password}, 409)  # licence cap: 2

    def test_plan_limits_are_enforced_over_http(self):
        root = self.login("platform")
        self.request("company", root, {"name": "alpha", "login": "alpha",
                                       "password": self.password}, 303)
        self.request("template", root, {"name": "Industrial", "description": "Factory",
                                        "source": "standard"}, 303)
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("assign-plan", root, {"company": 1, "code": "trial"}, 303)
        alpha = self.login("alpha")
        self.request("hall", alpha, {"name": "Hall One", "template": 1}, 303)
        self.request("hall", alpha, {"name": "Hall Two", "template": 1}, 409)   # trial: 1 hall
        self.request("member", alpha, {"login": "mem1", "password": self.password}, 303)
        self.request("member", alpha, {"login": "mem2", "password": self.password}, 303)
        self.request("member", alpha, {"login": "mem3", "password": self.password}, 409)  # trial: 2

    def test_company_boundary_and_snapshot(self):
        root = self.login("platform")
        for name in ("alpha","bravo"):
            self.request("company", root, {"name":name,"login":name,"password":self.password},303)
        self.request("template",root,{"name":"Industrial","description":"Factory","source":"standard"},303)
        self.publish_template(root)
        grant = {"company":1,"template":1,"mode":"allow"}
        self.request("grant",root,grant,303)
        a,b = self.login("alpha"),self.login("bravo")
        self.assertIn("Industrial",self.request("workbench",a)[1])
        self.assertNotIn("Industrial",self.request("workbench",b)[1])
        hall = {"company":1,"name":"Alpha Hall","template":1}
        self.request("hall",b,hall,403)
        self.request("hall",a,hall,303)
        self.request("member",a,{"login":"visitor","password":self.password},303)
        viewer = self.login("visitor")
        self.assertNotIn("Alpha Hall",self.request("workbench",viewer)[1])
        self.request("hall",viewer,hall,403)
        self.request("grant",a,grant,403)
        self.request("grant",root,dict(grant,mode="deny"),303)
        self.request("hall",a,dict(hall,name="Second"),403)
        self.assertIn("Alpha Hall",self.request("workbench",a)[1])
        self.assertNotIn("Alpha Hall",self.request("workbench",b)[1])

        with w.database() as db:
            row = db.execute("select draft from halls where company=1").fetchone()
            self.assertEqual(json.loads(row["draft"]),json.loads((w.ROOT/"standard.json").read_text("utf-8")))
        w.initialize()
        self.assertIn("Alpha Hall",self.request("workbench", self.login("alpha"))[1])

    def test_digital_guide_badge_platform_size_tenant_content(self):
        """导购胸牌：平台超管调大小/位置，企业管理员只能换图片与文字；发布版带上。"""
        root = self.login("platform")
        for name in ("alpha", "bravo"):
            self.request("company", root, {"name": name, "login": name, "password": self.password}, 303)
        self.request("template", root, {"name": "Industrial", "description": "Factory",
                                        "source": "standard"}, 303)
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("assign-plan", root, {"company": 1, "code": "trial"}, 303)
        alpha, bravo = self.login("alpha"), self.login("bravo")
        self.request("hall", alpha, {"name": "Alpha Hall", "template": 1}, 303)
        with w.database() as db:
            hall = db.execute("select id from halls where company=1").fetchone()[0]
            template_hall = db.execute("select hall from template_designs order by template desc limit 1").fetchone()[0]

        # 平台超管：能看到并能改大小/位置
        _, page = self.request("guide", root)
        self.assertIn('name="badgeWidth"', page)
        self.request("guide", root, {"hall": template_hall, "name": "小艾", "gender": "female",
                                     "badgeTitle": "技术顾问", "badgeFinish": "silver",
                                     "badgeWidth": 92, "badgeHeight": 40, "badgeX": 10,
                                     "badgeY": -6, "badgeZ": 8, "followLogo": "1", "badge": ""}, 303)
        with w.database() as db:
            g = json.loads(db.execute("select draft from halls where id=?", (template_hall,)).fetchone()[0])["guide"]
        self.assertEqual([g[k] for k in ("badgeWidth", "badgeHeight", "badgeX", "badgeY", "badgeZ")],
                         [92, 40, 10, -6, 8])
        self.assertFalse(g["strap"])

        # 企业管理员：页面看不到大小/位置，只能换内容
        _, page = self.request("guide", alpha)
        self.assertIn("数字人导购", page)
        self.assertIn("/guide.js", page)
        self.assertNotIn('name="badgeWidth"', page)
        self.assertNotIn('name="badgeX"', page)
        self.assertIn("大小与位置由平台统一设置", page)
        _, other = self.request("guide", bravo)
        self.assertNotIn("Alpha Hall", other)                      # 只能看到自家展厅
        self.request("member", alpha, {"login": "viewer", "password": self.password}, 303)
        viewer = self.login("viewer")
        self.request("guide", viewer, status=403)                  # 会员不能配置

        # 企业管理员保存：文字生效；即使伪造 badgeWidth 也改不了尺寸/位置
        self.request("guide", alpha, {"hall": hall, "name": "小艾", "gender": "female",
                                      "badgeTitle": "技术顾问", "badgeFinish": "white",
                                      "badgeWidth": "999", "badgeHeight": "999", "badgeX": "40",
                                      "badgeY": "40", "badgeZ": "40", "followLogo": "1", "badge": ""}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select draft from halls where id=?", (hall,)).fetchone()[0])
        guide = cfg["guide"]
        self.assertEqual(guide["badgeTitle"], "技术顾问")            # 内容改了
        self.assertEqual([guide[k] for k in ("badgeWidth", "badgeHeight", "badgeX", "badgeY", "badgeZ")],
                         [85, 37, 0, 0, 0])                        # 尺寸/位置保持平台默认
        self.assertFalse(guide["strap"])                           # 挂带默认关闭（企业也不能开）
        self.assertNotIn("badge", cfg.get("resources") or {})

        # 换胸牌图片：走企业素材库（企业自己的配额）
        image = io.BytesIO()
        Image.new("RGB", (8, 8), (12, 34, 56)).save(image, "PNG")
        raw = image.getvalue()
        _, body = self.request("library/upload", alpha, raw, 200,
                               headers={"X-Filename": "badge.png", "Content-Type": "image/png"})
        asset = json.loads(body)["id"]
        self.request("guide", alpha, {"hall": hall, "name": "小艾", "gender": "female",
                                      "badgeTitle": "技术顾问", "badgeFinish": "white",
                                      "followLogo": "1", "badge": asset}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select draft from halls where id=?", (hall,)).fetchone()[0])
        self.assertEqual(cfg["resources"]["badge"], asset)
        self.assertFalse(cfg["guide"]["followLogo"])
        # 别人的素材不能挂到自家展厅
        _, body = self.request("library/upload", bravo, raw, 200,
                               headers={"X-Filename": "other.png", "Content-Type": "image/png"})
        self.request("guide", alpha, {"hall": hall, "badgeTitle": "技术顾问", "badgeFinish": "white",
                                      "badge": json.loads(body)["id"]}, 400)

        # 清除胸牌图片 → 回到跟随展厅 Logo
        self.request("guide", alpha, {"hall": hall, "badgeTitle": "技术顾问", "badgeFinish": "white",
                                      "followLogo": "1", "badge": "0"}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select draft from halls where id=?", (hall,)).fetchone()[0])
        self.assertNotIn("badge", cfg["resources"])
        self.assertTrue(cfg["guide"]["followLogo"])

        # 语音音色：男声 / 多音色 随展厅配置保存，并跟着发布版交给访客
        with w.database() as db:
            cfg = json.loads(db.execute("select draft from halls where id=?", (hall,)).fetchone()[0])
            rev = db.execute("select revision from hall_state where hall=?", (hall,)).fetchone()[0]
        cfg.setdefault("guide", {}).update({"gender": "male", "timbre": "steady_m",
                                            "rate": 1.2, "pitch": 0.8})
        self.request(f"scene/{hall}-config", alpha, json.dumps(cfg).encode(), 200, rev=rev)
        with w.database() as db:
            voice = json.loads(db.execute("select draft from halls where id=?", (hall,)).fetchone()[0])["guide"]
        self.assertEqual(voice["timbre"], "steady_m")     # 男声：沉稳男声
        self.assertEqual(voice["gender"], "male")
        self.assertEqual(voice["rate"], 1.2)
        self.assertEqual(voice["pitch"], 0.8)

        # 发布后访客页面把 guide 一起带上（场景启动时读它）
        with w.database() as db:
            rev = db.execute("select revision from hall_state where hall=?", (hall,)).fetchone()[0]
        self.request(f"scene/{hall}-publish", alpha, b"", rev=rev)
        _, live = self.request(f"scene/{hall}-live", alpha)
        self.assertIn("startGuide", live)
        self.assertIn("guide_cfg_v1", live)
        self.assertIn("badgeTitle", live)
        self.assertIn("\\u6280\\u672f\\u987e\\u95ee", live)   # 技术顾问（JSON 转义后的存法）
        self.assertIn("steady_m", live)                        # 沉稳男声音色随发布版下发
        self.assertIn('"timbre"', live)

    def test_base_library_badge_rig_is_inherited_by_new_templates(self):
        """基础库：平台在 /scene/base-edit 调好胸牌装配，新建模板直接继承；企业不能改。"""
        import bases
        root = self.login("platform")
        # 基础库已由 initialize 从 standard.json 播种
        with w.database() as db:
            self.assertIsNotNone(bases.text(db))
        # 基础库页面：平台可开，企业被拒
        _, page = self.request("base", root)
        self.assertIn("基础库", page)
        self.assertIn("/scene/base-edit", page)
        self.request("company", root, {"name": "alpha", "login": "alpha", "password": self.password}, 303)
        alpha = self.login("alpha")
        self.request("base", alpha, status=403)
        self.request("scene/base-edit", alpha, status=403)
        # 平台在基础库里改胸牌装配（男女各一套）
        with w.database() as db:
            rev = bases.revision(db)
        payload = {"version": 7, "layout": [],
                   "guide": {"badgeTitle": "产品顾问", "strap": False,
                             "rig": {"female": {"attach": "bip01spine2", "pos": [1, 2, 3], "rot": [4, 5, 6],
                                                "size": [90, 40], "set": True},
                                     "male": {"attach": "bip01spine3", "pos": [7, 8, 9], "rot": [10, 11, 12],
                                              "size": [95, 42], "set": True}}}}
        self.request("scene/base-config", root, json.dumps(payload).encode(), 200, rev=rev)
        with w.database() as db:
            saved = json.loads(bases.text(db))
        self.assertEqual(saved["guide"]["rig"]["female"]["attach"], "bip01spine2")
        self.assertEqual(saved["guide"]["rig"]["male"]["size"], [95, 42])
        # 新建模板 → 继承基础库（含胸牌装配）
        self.request("template", root, {"name": "Industrial", "description": "Factory",
                                        "source": "standard"}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select config from templates order by id desc limit 1").fetchone()[0])
        self.assertEqual(cfg["guide"]["rig"]["female"]["pos"], [1, 2, 3])
        self.assertEqual(cfg["guide"]["rig"]["male"]["attach"], "bip01spine3")
        # 企业新建展厅同样继承
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("assign-plan", root, {"company": 1, "code": "trial"}, 303)
        self.request("hall", alpha, {"name": "Alpha Hall", "template": 1}, 303)
        with w.database() as db:
            draft = json.loads(db.execute("select draft from halls where company=1").fetchone()[0])
        self.assertEqual(draft["guide"]["rig"]["female"]["size"], [90, 40])

    def test_base_library_default_glass_is_inherited(self):
        """基础库：平台设「默认玻璃」（展台玻璃预设），新建模板/展厅继承；企业不能改。"""
        import bases
        root = self.login("platform")
        with w.database() as db:
            self.assertEqual(bases.glass(db), "default")          # 播种自 standard.json
        # 平台把它设成「磨砂玻璃」
        self.request("base", root, {"glass": "frosted"}, 303)
        with w.database() as db:
            self.assertEqual(bases.glass(db), "frosted")
        page = self.request("base", root)[1]
        self.assertIn("展台玻璃", page)
        self.assertIn("磨砂玻璃", page)
        # 非法预设被拒；只提交地面（旧表单）时玻璃保持原值
        self.request("base", root, {"glass": "bogus"}, 400)
        self.request("base", root, {"floor": "marble_dark"}, 303)
        with w.database() as db:
            self.assertEqual(bases.floor(db), "marble_dark")
            self.assertEqual(bases.glass(db), "frosted")
        # 企业不能改
        self.request("company", root, {"name": "alpha", "login": "alpha", "password": self.password}, 303)
        alpha = self.login("alpha")
        self.request("base", alpha, {"glass": "clear"}, status=403)
        # 新建模板 → 继承默认玻璃；企业新建展厅同样继承
        self.request("template", root, {"name": "Glass Hall", "description": "g", "source": "standard"}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select config from templates order by id desc limit 1").fetchone()[0])
        self.assertEqual((cfg.get("v3") or {}).get("glass"), "frosted")
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("assign-plan", root, {"company": 1, "code": "trial"}, 303)
        self.request("hall", alpha, {"name": "Alpha Hall", "template": 1}, 303)
        with w.database() as db:
            draft = json.loads(db.execute("select draft from halls where company=1").fetchone()[0])
        self.assertEqual((draft.get("v3") or {}).get("glass"), "frosted")

    def test_base_library_entrance_text_is_inherited(self):
        """基础库：入口门头「公司名称立体字」的大小/立体度可设，新建模板继承；企业不能改。"""
        import bases
        root = self.login("platform")
        self.request("base", root, {"entrance_form": "1", "entrance_use": "1",
                                    "entrance_size": "420", "entrance_depth": "120"}, 303)
        with w.database() as db:
            ent = (bases.config(db) or {}).get("entrance") or {}
        self.assertEqual(ent.get("size"), 0.42)
        self.assertEqual(ent.get("depth"), 0.12)
        self.assertIs(ent.get("use"), True)
        page = self.request("base", root)[1]
        self.assertIn("entrance_size", page)
        self.assertIn("公司名称立体字", page)
        # 取消勾选「显示」：仍记住大小/立体度，只关显示
        self.request("base", root, {"entrance_form": "1", "entrance_size": "300",
                                    "entrance_depth": "80"}, 303)
        with w.database() as db:
            ent = (bases.config(db) or {}).get("entrance") or {}
        self.assertIs(ent.get("use"), False)
        self.assertEqual(ent.get("size"), 0.30)
        # 新建模板（standard 源）继承基础库的入口文字设定
        self.request("template", root, {"name": "Entrance Hall", "description": "e", "source": "standard"}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select config from templates order by id desc limit 1").fetchone()[0])
        self.assertEqual((cfg.get("entrance") or {}).get("size"), 0.30)
        # 企业不能改基础库
        self.request("company", root, {"name": "beta", "login": "beta", "password": self.password}, 303)
        beta = self.login("beta")
        self.request("base", beta, {"entrance_form": "1", "entrance_size": "500"}, status=403)

    def test_company_application_approved_and_rejected(self):
        """匿名提交企业申请；平台审核通过会开通企业并写入资料、创建管理员账号。"""
        root = self.login("platform")
        with w.database() as db:           # 门户最小种子：分类/场景/解决方案各一个
            portal.save_industry(db, "测试行业", 0)
            portal.save_category(db, 1, "测试展馆", "test-hall", "#155679", 0)
            portal.save_scenario(db, "测试场景", 0)
            portal.save_solution(db, "测试方案", 0)
        # 1) 匿名提交（带多选的分类 / 场景 / 解决方案）
        self.request("join", "", {"name": "申请人公司", "contact": "张工", "phone": "13800000000",
                                  "summary": "做工业水处理的", "pc1": "1", "ps1": "1", "po1": "1"}, 200)
        with w.database() as db:
            app = db.execute("select id,name,contact,categories,scenarios,solutions from applications").fetchone()
        self.assertEqual(app["contact"], "张工")
        self.assertEqual(app["categories"], "[1]")
        # 2) 后台能看到；匿名不能审核；重复提交 409；邮箱格式校验
        self.assertIn("申请人公司", self.request("workbench", root)[1])
        self.request("company-apply", "", {"id": str(app["id"]), "action": "approve", "login": "x"}, 403)
        self.request("join", "", {"name": "申请人公司", "contact": "张工", "phone": "13800000001"}, 409)
        self.request("join", "", {"name": "别家公司", "contact": "李工", "phone": "13800000002", "email": "bad"}, 400)
        # 3) 通过：建企业 + 管理员 + 资料（联系人来自申请，未发布到门户）
        out = self.request("company-apply", root, {"id": str(app["id"]), "action": "approve",
                                                   "name": "申请人公司", "login": "applicant",
                                                   "password": self.password, "category": "1",
                                                   "summary": "审核时补充的简介"}, 200)[1]
        self.assertIn("已开通", out)
        with w.database() as db:
            cid = db.execute("select id from companies where name='申请人公司'").fetchone()[0]
            prof = db.execute("""select category,summary,contact,portal from company_profiles
                                 where company=?""", (cid,)).fetchone()
            self.assertEqual((prof["category"], prof["summary"], prof["contact"], prof["portal"]),
                             (1, "审核时补充的简介", "张工", 0))
            self.assertIsNotNone(db.execute("select 1 from users where login='applicant' and company=?",
                                            (cid,)).fetchone())
            st = db.execute("select status,company from applications where id=?", (app["id"],)).fetchone()
            self.assertEqual((st["status"], st["company"]), ("approved", cid))
        applicant = self.login("applicant")
        self.assertIn("申请人公司", self.request("workbench", applicant)[1])
        # 4) 自动生成密码：只在审核结果里显示一次，可用它登录
        self.request("join", "", {"name": "自动密码公司", "contact": "王工", "phone": "13800000003"}, 200)
        with w.database() as db:
            aid2 = db.execute("select id from applications where name='自动密码公司'").fetchone()[0]
        out2 = self.request("company-apply", root, {"id": str(aid2), "action": "approve",
                                                    "name": "自动密码公司", "login": "autopwd",
                                                    "password": "", "category": ""}, 200)[1]
        pwd = re.search(r"密码：([^\s<]+)", out2)
        self.assertIsNotNone(pwd, out2)
        cookie, _body = self.request("login", data={"login": "autopwd",
                                                    "password": pwd.group(1)}, status=303)
        self.request("workbench", cookie, status=200)
        # 5) 驳回：企业不会被创建
        self.request("join", "", {"name": "驳回公司", "contact": "李工", "phone": "13800000004"}, 200)
        with w.database() as db:
            aid3 = db.execute("select id from applications where name='驳回公司'").fetchone()[0]
        out3 = self.request("company-apply", root, {"id": str(aid3), "action": "reject",
                                                    "note": "资料不全"}, 200)[1]
        self.assertIn("已驳回", out3)
        with w.database() as db:
            self.assertIsNone(db.execute("select id from companies where name='驳回公司'").fetchone())
            self.assertEqual(db.execute("select status from applications where id=?", (aid3,)).fetchone()[0],
                             "rejected")
        # 6) 平台可在「企业资料」里补全老企业的联系人
        self.request("portal-profile", root, {"company": "1", "category": "1", "summary": "补全测试",
                                              "contact": "补全联系人", "portal": "0"}, 303)
        with w.database() as db:
            self.assertEqual(db.execute("select contact from company_profiles where company=1").fetchone()[0],
                             "补全联系人")

    def test_join_phone_required_and_login_by_phone(self):
        """申请加入：手机号必填；提交后弹窗脚本；通过后可用手机号登录，密码留空=初始 123456。"""
        root = self.login("platform")
        self.request("join", "", {"name": "手机必填公司", "contact": "张工"}, 400)          # 缺手机号被拒
        _, done = self.request("join", "", {"name": "手机必填公司", "contact": "张工",
                                            "phone": "13900000001"}, 200)
        self.assertIn("join.js", done)                 # 「申请已提交」页带弹窗脚本
        self.request("join.js")                        # 同源弹窗脚本可访问
        with w.database() as db:
            aid = db.execute("select id from applications where name='手机必填公司'").fetchone()[0]
        self.request("company-apply", root, {"id": str(aid), "action": "approve",
                                             "name": "手机必填公司"}, 200)   # 登录名/密码都留空
        with w.database() as db:
            u = db.execute("""select login,phone from users where company=
                              (select id from companies where name='手机必填公司')""").fetchone()
            self.assertEqual(u["phone"], "13900000001")
        byphone = self.request("login", data={"login": "13900000001", "password": "123456"}, status=303)[0]
        self.request("workbench", byphone, status=200)

    def test_phone_editable_and_login_by_phone(self):
        """企业管理员可给账号补/改手机号（不退出登录），平台也能改；之后可用手机号登录。"""
        root = self.login("platform")
        self.request("company", root, {"name": "手机编辑公司", "login": "phonedit",
                                       "password": self.password}, 303)
        admin = self.login("phonedit")
        with w.database() as db:
            uid = db.execute("select id from users where login='phonedit'").fetchone()[0]
            self.assertEqual(db.execute("select phone from users where id=?", (uid,)).fetchone()[0], "")
        self.request("account", admin, {"id": str(uid), "action": "phone", "phone": "13612345678"}, 303)
        self.request("workbench", admin, status=200)                  # 改自己手机号不清会话
        byphone = self.request("login", data={"login": "13612345678", "password": self.password}, status=303)[0]
        self.request("workbench", byphone, status=200)
        self.request("account", admin, {"id": str(uid), "action": "phone", "phone": "abc"}, 400)
        self.request("account", root, {"id": str(uid), "action": "phone", "phone": "13700001111"}, 303)
        uni = self.request("login", data={"login": "13700001111", "password": self.password}, status=303)[0]
        self.request("workbench", uni, status=200)
        self.request("login", data={"login": "13612345678", "password": self.password}, status=401)

    def test_premium_template_charges_points_on_hall_creation(self):
        """高级模板：企业用它新建展厅时扣对应积分；余额不足则拒绝。"""
        root = self.login("platform")
        self.request("company", root, {"name": "点企", "login": "pts", "password": self.password}, 303)
        self.request("template", root, {"name": "高级厅模板", "description": "p", "source": "standard",
                                        "premium": "1", "points": "40"}, 303)
        self.publish_template(root)
        with w.database() as db:
            tid = db.execute("select id from templates order by id desc limit 1").fetchone()[0]
            cid = db.execute("select id from companies where name='点企'").fetchone()[0]
            self.assertEqual(int(db.execute("select points from templates where id=?", (tid,)).fetchone()[0]), 40)
        self.request("grant", root, {"company": cid, "template": tid, "mode": "allow"}, 303)
        pts = self.login("pts")
        with w.database() as db:                       # 清空余额 → 不足，拒绝建展厅
            w.points.add(db, cid, -w.points.balance(db, cid), "adjust", "test")
        self.request("hall", pts, {"name": "高级展厅", "template": tid}, 403)
        with w.database() as db:                       # 充到刚好 40 → 扣费成功
            w.points.add(db, cid, 40, "adjust", "test")
        self.request("hall", pts, {"name": "高级展厅", "template": tid}, 303)
        with w.database() as db:
            self.assertEqual(w.points.balance(db, cid), 0)
            self.assertEqual(db.execute("select count(*) from point_log where company=? and service='template'",
                                        (cid,)).fetchone()[0], 1)

    def test_failed_creation_and_session_boundary(self):
        root = self.login("platform")
        data = {"name":"Trial","login":"platform","password":self.password}
        self.request("company",root,data,409)
        self.request("company",root,dict(data,login="trial"),403,origin="http://other.invalid")
        self.request("company","",data,403)
        self.assertNotIn("Trial", self.request("workbench",root)[1])
        self.request("logout",root,{},303)
        self.request("company",root,data,403)
        self.request("workbench.sqlite3",status=404)

    def test_logo_publication_and_conflict(self):
        root = self.login("platform")
        for company in ("alpha","bravo"):
            self.request("company",root,{"name":company,"login":company,"password":self.password},303)
        a,b = self.login("alpha"),self.login("bravo")
        self.request("member",a,{"login":"visitor","password":self.password},303)
        member = self.login("visitor")
        self.request("template",root,{"name":"Standard","description":"Example","source":"standard"},303)
        self.publish_template(root)
        self.request("grant",root,{"company":1,"template":1,"mode":"allow"},303)
        self.request("hall",a,{"template":1,"name":"Alpha Hall"},303)
        def image(color):
            buf = io.BytesIO()
            Image.new("RGB",(30,20),color).save(buf,"JPEG")
            return buf.getvalue()
        def state(mode,who):
            page = self.request("scene/2-"+mode,who)[1]
            return json.loads(re.search(r'id="hallState">(.*?)</script>',page).group(1))
        def upload(who,data,rev,status):
            return self.request("scene/2-logo",who,data,status,rev=rev)[1]
        self.request("scene/2-live",member,status=404)
        self.request("scene/2-preview",member,status=403)
        self.request("scene/2-edit",b,status=404)
        upload(member,image("red"),0,403)
        upload(a,b"not an image",0,400)
        saved = json.loads(upload(a,image("red"),0,200))
        self.assertEqual(state("edit",self.login("alpha"))["logo"],saved["logo"])
        self.assertEqual(state("preview",a)["rev"],1)
        self.request("scene/2-publish",a,b"",200,rev=1)
        upload(a,image("blue"),1,200)
        upload(a,image("green"),1,409)
        self.request("scene/2-publish",a,b"",409,rev=1)
        self.assertEqual(state("live",member)["logo"],saved["logo"])
        self.assertIn("Alpha Hall",self.request("workbench",member)[1])
        self.request("scene/2-live",b,status=404)
        self.request("scene/2-publish",a,b"",200,rev=2)
        self.assertEqual(state("live",member)["logo"],state("preview",a)["logo"])

    def test_asset_quota_group_and_publication(self):
        root=self.login("platform")
        for name in ("alpha","bravo"):
            self.request("company",root,{"name":name,"login":name,"password":self.password},303)
        a,b=self.login("alpha"),self.login("bravo")
        self.request("member",a,{"login":"visitor","password":self.password},303)
        m=self.login("visitor")
        self.request("template",root,{"name":"Template","description":"Example","source":"standard"},303)
        self.publish_template(root)
        self.request("grant",root,{"company":1,"template":1,"mode":"allow"},303)
        self.request("hall",a,{"template":1,"name":"Hall"},303)
        def image(color):
            buf=io.BytesIO()
            Image.new("RGB",(4,3),color).save(buf,"PNG")
            return buf.getvalue()
        data=image("blue")
        def upload(who,data,status=200):
            return self.request("library/upload",who,data,status,headers={"X-Filename":"sample.png"})[1]
        aid=json.loads(upload(a,data))["id"]
        second=json.loads(upload(b,data))["id"]
        self.assertNotEqual(aid,second)
        self.request("quota",root,{"company":1,"mib":0},303)
        self.assertEqual(json.loads(upload(a,data))["id"],aid)
        upload(a,image("green"),409)
        upload(m,data,403)
        self.request("library/group",a,{"name":"Parts"},303)
        self.request("library/group-file",a,{"asset":aid,"group":1,"mode":"add"},303)
        self.assertIn('data-groups="1"',self.request("library",a)[1])
        page = self.request("library",a)[1]
        for hook in ('id="upload"', 'id="kind"', 'id="grp"', 'id="sort"', 'id="unused"',
                     'id="files"', '/library/ui.js', '<link rel="stylesheet" href="/app.css">'):
            self.assertIn(hook, page)  # library.js drives the page through these hooks
        self.request("library/group-file",b,{"asset":second,"group":1,"mode":"add"},404)
        self.request(f"media/{aid}",m,status=404)
        cfg=json.loads((w.ROOT/"standard.json").read_text("utf-8"))
        def bind(ref,rev,status):
            cfg["resources"]=ref
            return self.request("scene/2-config",a,json.dumps(cfg).encode(),status,rev=rev)
        bind({"D1-1":second},0,404)
        bind({"D1-1":aid},0,200)
        self.request("library/delete",a,{"asset":aid},409)
        self.request("scene/2-publish",a,b"",rev=1)
        self.assertEqual(self.request(f"media/{aid}",m,status=206,headers={"Range":"bytes=2-6"},binary=True)[1],data[2:7])
        self.request(f"media/{aid}",b,status=404)
        bind({},0,409)
        bind({},1,200)
        self.request("library/delete",a,{"asset":aid},409)
        self.request("scene/2-publish",a,b"",rev=2)
        self.request(f"media/{aid}",m,status=404)
        self.request("library/delete",a,{"asset":aid},409)
        self.request("release",a,{"id":2,"current":3,"action":"delete"},303)
        self.request("library/delete",a,{"asset":aid},303)
        with w.database() as db:
            self.assertEqual(w.library.usage(db,1),(0,0))

    def test_concurrent_quota_boundary(self):
        from concurrent.futures import ThreadPoolExecutor
        with w.database() as db:
            db.execute("insert into companies(name) values('A')")
            db.execute("insert into quotas values(1,7)")
        def write(data):
            try:
                with w.database() as db:
                    db.execute("begin immediate")
                    w.library.store(db,1,"sample","image","image/png",data)
                return True
            except w.library.LibraryError as e:
                self.assertEqual(e.status,409)
                return False
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(write,[b"1234567",b"7654321"])),[False,True])
        with w.database() as db:
            self.assertEqual(w.library.usage(db,1),(7,7))

    def test_release_restore_and_backup(self):
        root=self.login("platform")
        for name in ("alpha","bravo"):
            self.request("company",root,{"name":name,"login":name,"password":self.password},303)
        a,b=self.login("alpha"),self.login("bravo")
        self.request("member",a,{"login":"visitor","password":self.password},303)
        m=self.login("visitor")
        self.request("template",root,{"name":"Template","description":"Example","source":"standard"},303)
        self.publish_template(root)
        self.request("grant",root,{"company":1,"template":1,"mode":"allow"},303)
        self.request("hall",a,{"template":1,"name":"Hall"},303)
        def image(color):
            buf=io.BytesIO()
            Image.new("RGB",(4,3),color).save(buf,"PNG")
            return buf.getvalue()
        def logo(who,mode):
            page=self.request("scene/2-"+mode,who)[1]
            return json.loads(re.search(r'id="hallState">(.*?)</script>',page).group(1))["logo"]
        for i,col in enumerate(("red","blue","green")):
            self.request("scene/2-logo",a,image(col),rev=i)
            if i<2:self.request("scene/2-publish",a,b"",rev=i+1)
            if i==0: first=logo(m,"live")
        draft=logo(a,"edit")
        data={"id":2,"current":3,"action":"restore"}
        self.assertIn(first,self.request("scene/version-2",a)[1])
        self.request("scene/version-2",m,status=403)
        self.request("scene/version-2",b,status=404)
        self.request("release",m,data,403)
        self.request("release",b,data,404)
        self.request("release",a,data,303)
        self.assertEqual(logo(m,"live"),first)
        self.assertEqual(logo(a,"edit"),draft)
        self.request("scene/2-publish",a,b"",409,rev=3)
        self.request("release",a,data,409)
        archive=w.DB.parent/"backup.sqlite"; restored=w.DB.parent/"restored"/"workbench.sqlite3"
        counts=maintenance.copy_verified(w.DB,archive)
        self.assertEqual((counts["releases"],counts["media"]),(3,3))
        maintenance.copy_verified(archive,restored)
        with self.assertRaises(FileExistsError):maintenance.copy_verified(archive,restored)
        original=w.DB
        try:
            w.DB=restored
            w.initialize()
            self.request("scene/2-edit",a,status=401)
            self.assertEqual(logo(self.login("visitor"),"live"),first)
            self.assertEqual(logo(self.login("alpha"),"edit"),draft)
        finally:
            w.DB=original
        with closing(sqlite3.connect(archive)) as db:
            db.execute("update media set sha='invalid' where id=(select min(id) from media)")
            db.commit()
        bad=w.DB.parent/"invalid.sqlite"
        with self.assertRaises(ValueError):maintenance.copy_verified(archive,bad)
        self.assertFalse(bad.exists())

    def test_existing_live_migration(self):
        old=w.DB
        self.addCleanup(setattr,w,"DB",old)
        w.DB=old.parent/"stage3.sqlite"
        with w.database() as db:
            db.executescript(w.SCHEMA+w.scene.STATE+w.library.SCHEMA)
            db.execute("insert into companies(name) values('A')")
            db.execute("insert into templates(name,description,config) values('T','D','{}')")
            db.execute("insert into halls(company,template,name,draft) values(1,1,'H','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(1,3,2,'{}')")
            asset=w.library.store(db,1,"sample","image","image/png",b"fixture")
            w.library.place(db,1,"live","logo",asset)
        w.initialize()
        w.initialize()
        with w.database() as db:
            self.assertEqual([tuple(r) for r in db.execute("select hall,revision,active from releases where hall=1")],[(1,2,1)])
            self.assertEqual(db.execute("select asset from placements where version='v1'").fetchone()[0],asset)

    def test_account_scope_and_company_suspension(self):
        root=self.login("platform")
        for name in ("alpha","bravo"):
            self.request("company",root,{"name":name,"login":name,"password":self.password},303)
        a,b=self.login("alpha"),self.login("bravo")
        self.request("member",a,{"login":"visitor","password":self.password},303)
        m=self.login("visitor")
        disable={"id":4,"action":"disable"}
        self.request("account",b,disable,403)
        self.request("account",m,disable,403)
        self.request("account",root,{"id":1,"action":"disable"},403)
        self.request("account",a,disable,303)
        self.request("scene/1-live",m,status=401)
        self.request("login",data={"login":"visitor","password":self.password},status=401)
        self.request("account",a,dict(disable,action="enable"),303)
        m=self.login("visitor")
        self.request("account",a,dict(disable,action="reset",password="reset-pass-1"),303)
        self.request("scene/1-live",m,status=401)
        self.request("login",data={"login":"visitor","password":self.password},status=401)
        self.request("login",data={"login":"visitor","password":"reset-pass-1"},status=303)
        self.request("company-state",root,{"id":1,"action":"disable"},303)
        self.request("member",a,{"login":"test","password":self.password},403)
        self.request("login",data={"login":"alpha","password":self.password},status=401)
        self.request("company-state",root,{"id":1,"action":"enable"},303)
        self.login("alpha")
        self.request("new-admin",root,{"id":1,"login":"replacement","password":self.password},303)
        self.assertIn("企业工作台",self.request("workbench",self.login("replacement"))[1])

    def test_proxy_origin(self):
        self.server.external_origin="https://showroom.example.test"
        self.request("health",status=403)
        headers={"Host":"showroom.example.test"}
        self.request("health",headers=headers)
        self.request("login",data={"login":"platform","password":self.password},headers=headers,status=403)
        sid,_=self.request("login",data={"login":"platform","password":self.password},
                           headers=headers,origin=self.server.external_origin,status=303)
        self.assertIn("平台管理",self.request("workbench",sid,headers=headers)[1])

    def raw_login(self, host, origin, **extra):
        conn = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=5)
        try:
            conn.request("POST", "/login", urlencode({"login": "platform", "password": self.password}),
                         {"Host": host, "Origin": origin, "Content-Type": "application/x-www-form-urlencoded", **extra})
            res = conn.getresponse()
            res.read()
            return res.status, res.getheader("Set-Cookie") or ""
        finally:
            conn.close()

    def test_https_origin_cookie_is_secure(self):
        self.server.external_origin = "https://showroom.example.test"
        status, cookie = self.raw_login("showroom.example.test", "https://showroom.example.test")
        self.assertEqual(status, 303)
        self.assertIn("Secure", cookie)
        self.assertIn("HttpOnly", cookie)

    def test_public_ip_origin_without_tls(self):
        # A server without a domain is reached as http://IP; the session cookie must stay usable.
        self.server.external_origin = "http://203.0.113.10"
        self.request("health", status=403)
        self.request("health", headers={"Host": "203.0.113.10"})
        self.assertEqual(self.raw_login("203.0.113.10", "http://other.invalid")[0], 403)
        self.assertEqual(self.raw_login("203.0.113.10", "http://203.0.113.10:8092")[0], 403)
        status, cookie = self.raw_login("203.0.113.10", "http://203.0.113.10")
        self.assertEqual(status, 303)
        self.assertNotIn("Secure", cookie)
        self.assertIn("SameSite=Strict", cookie)

    def test_domain_is_case_insensitive(self):
        # Host names ignore case; a proxy may forward the spelling the operator typed.
        self.server.external_origin = "https://3d.savewater.net.cn"
        self.request("health", headers={"Host": "3D.SAVEWATER.NET.CN"})
        status, cookie = self.raw_login("3D.SAVEWATER.NET.CN", "https://3D.SAVEWATER.NET.CN")
        self.assertEqual(status, 303)
        self.assertIn("Secure", cookie)
        self.assertEqual(self.raw_login("3d.savewater.net.cn", "https://other.invalid")[0], 403)

    def test_localhost_alias(self):
        # Locally people type localhost; both loopback spellings must work, other ports must not.
        port = self.server.server_port
        self.request("health", headers={"Host": f"localhost:{port}"})
        status, cookie = self.raw_login(f"localhost:{port}", f"http://localhost:{port}")
        self.assertEqual(status, 303)
        self.assertNotIn("Secure", cookie)
        self.assertEqual(self.raw_login(f"localhost:{port + 1}", f"http://localhost:{port + 1}")[0], 403)
        self.assertEqual(self.raw_login(f"127.0.0.1:{port}", "http://other.invalid")[0], 403)
        # A published server must not gain the alias.
        self.server.external_origin = "https://3d.savewater.net.cn"
        self.assertEqual(self.raw_login(f"localhost:{port}", f"http://localhost:{port}")[0], 403)

    def test_refused_post_still_reaches_the_browser(self):
        # The server used to answer before reading the upload, so the browser
        # saw a reset connection instead of the explanation.
        port = self.server.server_port
        body = urlencode({"login": "platform", "password": "x" * 400000})
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
        try:
            conn.request("POST", "/login", body, {"Host": f"127.0.0.1:{port}",
                                                  "Origin": "http://other.invalid",
                                                  "Content-Type": "application/x-www-form-urlencoded"})
            res = conn.getresponse()
            text = res.read().decode()
        finally:
            conn.close()
        self.assertEqual(res.status, 403)
        self.assertIn("请求来源不正确", text)

    def test_null_origin_from_in_app_browser(self):
        # In-app browsers (WeChat, QQ) and browser-side http->https upgrades send "null".
        self.server.external_origin = "https://3d.savewater.net.cn"
        status, cookie = self.raw_login("3d.savewater.net.cn", "null")
        self.assertEqual(status, 303)
        self.assertIn("Secure", cookie)
        self.assertEqual(self.raw_login("3d.savewater.net.cn", "null", **{"Sec-Fetch-Site": "cross-site"})[0], 403)
        self.assertEqual(self.raw_login("154.219.115.100", "null")[0], 403)
        self.assertEqual(self.raw_login("3d.savewater.net.cn", "https://evil.example.com")[0], 403)
        # The same leniency cannot be used to reach a local instance under another name.
        self.server.external_origin = None
        self.assertEqual(self.raw_login(f"localhost:{self.server.server_port}", "http://evil.example.com")[0], 403)

    def test_missing_origin_is_refused_with_a_hint(self):
        # Old (IE-kernel) browsers omit Origin on same-origin form posts; refuse, but say why.
        port = self.server.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/login", urlencode({"login": "platform", "password": self.password}),
                         {"Host": f"127.0.0.1:{port}", "Content-Type": "application/x-www-form-urlencoded"})
            res = conn.getresponse()
            body = res.read().decode()
        finally:
            conn.close()
        self.assertEqual(res.status, 403)
        self.assertIn("Chrome", body)
        self.server.external_origin = "https://3d.savewater.net.cn"
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            conn.request("POST", "/login", urlencode({"login": "platform", "password": self.password}),
                         {"Host": "3d.savewater.net.cn", "Content-Type": "application/x-www-form-urlencoded"})
            res = conn.getresponse()
            body = res.read().decode()
        finally:
            conn.close()
        self.assertEqual(res.status, 403)
        self.assertNotIn("Chrome", body)  # a public server does not leak its address to wrong callers


class DeployConfigTest(unittest.TestCase):
    def test_origin_validation(self):
        self.assertEqual(w.check_origin("https://showroom.example.com"), "https://showroom.example.com")
        self.assertEqual(w.check_origin(" http://203.0.113.10:8080 "), "http://203.0.113.10:8080")
        self.assertEqual(w.check_origin("http://[2001:db8::1]"), "http://[2001:db8::1]")
        self.assertEqual(w.check_origin("https://3D.SAVEWATER.NET.CN"), "https://3d.savewater.net.cn")
        self.assertEqual(w.check_origin("HTTPS://3D.SaveWater.Net.CN"), "https://3d.savewater.net.cn")
        for bad in ("http://203.0.113.10/path", "http://203.0.113.10:0", "http://203.0.113.10:70000",
                    "ftp://203.0.113.10", "https://user@host", "203.0.113.10", ""):
            self.assertIsNone(w.check_origin(bad), bad)
        self.assertIsNone(w.check_origin("http://203.0.113.10", https_only=True))
        self.assertIsNone(w.check_origin("HTTP://203.0.113.10", https_only=True))

    def test_data_dir_default(self):
        # Point SHOWROOM_CONFIG at a missing file so a developer's own config/showroom.ini
        # cannot change what these defaults resolve to.
        missing = str(w.ROOT / "config" / ".absent-for-tests.ini")
        with mock.patch.dict(os.environ, {"SHOWROOM_DATA_DIR": "/var/lib/showroom",
                                          "SHOWROOM_CONFIG": missing}, clear=True):
            self.assertEqual(w.data_dir_default(), Path("/var/lib/showroom"))
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": "/tmp/local", "SHOWROOM_CONFIG": missing},
                             clear=True):
            self.assertEqual(w.data_dir_default(), Path("/tmp/local") / "ShowroomV2")

    def test_config_file_and_environment_precedence(self):
        with tempfile.TemporaryDirectory(dir=w.ROOT) as tmp:
            path = Path(tmp) / "showroom.ini"
            path.write_text("[server]\nport = 9100\norigin = https://Brand.Example.com\n"
                            "[brand]\nproduct_name = 客户展厅\ntheme_color = #ABCDEF\nfooter = © 客户公司\n",
                            encoding="utf-8")
            with mock.patch.dict(os.environ, {"SHOWROOM_CONFIG": str(path)}, clear=True):
                values = w.config()
                self.assertEqual(values["server"]["port"], "9100")
                self.assertEqual(values["server"]["origin"], "https://Brand.Example.com")
                brand = w.settings.brand(values)
                self.assertEqual(brand["product_name"], "客户展厅")
                self.assertEqual(brand["theme_color"], "#abcdef")
                self.assertEqual(brand["footer"], "© 客户公司")
            # Environment variables must beat the file (systemd / CI overrides).
            with mock.patch.dict(os.environ, {"SHOWROOM_CONFIG": str(path), "SHOWROOM_PORT": "9200",
                                              "SHOWROOM_PRODUCT_NAME": "环境展厅"}, clear=True):
                values = w.config()
                self.assertEqual(values["server"]["port"], "9200")
                self.assertEqual(w.settings.brand(values)["product_name"], "环境展厅")

    def test_brand_rejects_unsafe_values(self):
        values = {"brand": dict(w.settings.DEFAULTS["brand"], theme_color="javascript:alert(1)",
                                logo_url="javascript:alert(1)", product_name="   ")}
        brand = w.settings.brand(values)
        self.assertEqual(brand["theme_color"], "#6d5cff")
        self.assertEqual(brand["logo_url"], "")
        self.assertEqual(brand["product_name"], "企业展厅")
        good = w.settings.brand({"brand": dict(w.settings.DEFAULTS["brand"],
                                               logo_url="https://cdn.example.com/logo.png")})
        self.assertEqual(good["logo_url"], "https://cdn.example.com/logo.png")


class _StubUpload:
    """Minimal stand-in for the request handler used by library.upload()."""

    def __init__(self, headers, body):
        self.headers = headers
        self.body = body
        self._body_read = 0

    def read_body(self, size):
        self._body_read += size
        return self.body


class PortalModelTest(unittest.TestCase):
    """门户的数据模型：地区树、示例数据幂等、搜索口径、资源白名单。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "portal.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()

    def test_regions_are_three_levels_and_inclusive(self):
        with w.database() as db:
            self.assertEqual(len(portal.regions(db, level=1)), 34)
            gd = db.execute("select id from regions where name='广东省'").fetchone()[0]
            sz = portal.add_region(db, "深圳市", gd)
            ns = portal.add_region(db, "南山区", sz)
            self.assertEqual(portal.region_label(db, ns), "广东省 / 深圳市 / 南山区")
            self.assertEqual(sorted(portal.descendant_ids(db, gd)), sorted([gd, sz, ns]))
            with self.assertRaises(portal.PortalError):
                portal.add_region(db, "第四级", ns)

    def test_demo_data_is_idempotent_and_regions_do_not_duplicate(self):
        with w.database() as db:
            portal.load_demo(db)
            first = len(portal.categories(db))
            portal.load_demo(db)
            self.assertEqual(len(portal.categories(db)), first)
            self.assertEqual(len(portal.industries(db)), 2)
            self.assertEqual(len(portal.regions(db, level=1)), 34)
            self.assertEqual(len(portal.solutions(db)), 5)          # 示例解决方案也幂等
            self.assertEqual(len(portal.scenarios(db)), 5)

    def test_search_hides_disabled_and_unpublished_companies(self):
        with w.database() as db:
            portal.save_industry(db, "I", 0)
            portal.save_category(db, 1, "C", "c", "#155679", 0)
            db.execute("insert into companies(name,enabled) values('On',1)")
            db.execute("insert into companies(name,enabled) values('Off',0)")
            portal.save_profile(db, 1, 1, 1, None, "s", "", "", True)
            portal.save_profile(db, 2, 1, 1, None, "s", "", "", True)
            self.assertEqual([r["name"] for r in portal.search(db)], ["On"])
            portal.save_profile(db, 1, 1, 1, None, "s", "", "", False)
            self.assertEqual(portal.search(db), [])
            self.assertEqual([r["name"] for r in portal.search(db, q="nothing")], [])

    def test_solutions_are_a_second_tag_dimension(self):
        with w.database() as db:
            portal.save_industry(db, "智能装备", 0)
            portal.save_category(db, 1, "工业机器人", "robot", "#155679", 0)
            portal.save_solution(db, "整线交付", 0)
            portal.save_solution(db, "备件服务", 1)
            portal.save_scenario(db, "汽车产线", 0)
            db.execute("insert into companies(name,enabled) values('A',1)")
            portal.save_profile(db, 1, 1, 1, None, "", "", "", True)
            portal.set_solutions(db, 1, [1])
            portal.set_scenarios(db, 1, [1])
            self.assertEqual([r["name"] for r in portal.solutions(db)], ["整线交付", "备件服务"])
            self.assertEqual(portal.company_solutions(db, 1), [1])
            self.assertEqual([r["name"] for r in portal.search(db, solution=1)], ["A"])
            self.assertEqual([r["name"] for r in portal.search(db, solution=2)], [])
            # 两个维度互不影响，且能同时用
            self.assertEqual([r["name"] for r in portal.search(db, scenario=1, solution=1)], ["A"])
            self.assertEqual([r["name"] for r in portal.search(db, scenario=2)], [])
            row = portal.search(db, solution=1)[0]
            self.assertEqual(row["scenario_names"], "汽车产线")
            self.assertEqual(row["solution_names"], "整线交付")

    def test_tour_booths_follow_portal_publication_and_plan(self):
        # 只有公开到门户、且套餐含 `tour` 的已启用企业才有 3D 展位
        with w.database() as db:
            portal.save_industry(db, "智能装备", 0)
            portal.save_category(db, 1, "工业机器人", "robot", "#155679", 0)
            for name, enabled in (("Open", 1), ("Trial", 1), ("Basic", 1), ("Pro", 1),
                                  ("Private", 1), ("Off", 0)):
                db.execute("insert into companies(name,enabled) values(?,?)", (name, enabled))
            for company, portal_flag in ((1, 1), (2, 1), (3, 1), (4, 1), (5, 0), (6, 1)):
                portal.save_profile(db, company, 1, 1, None, "", "", "", bool(portal_flag))
            plans.assign(db, 2, "trial")
            plans.assign(db, 3, "basic")
            plans.assign(db, 4, "pro")
            plans.assign(db, 5, "pro")
            plans.assign(db, 6, "pro")
            self.assertEqual([r["name"] for r in portal.tour_booths(db, 1)], ["Open", "Pro"])
            self.assertEqual(portal.tour_slugs(db), {"robot"})
            plans.assign(db, 1, "basic")
            self.assertEqual([r["name"] for r in portal.tour_booths(db, 1)], ["Pro"])
            plans.assign(db, 4, "trial")
            self.assertEqual(portal.tour_booths(db, 1), [])
            self.assertEqual(portal.tour_slugs(db), set())
            db.execute("update categories set enabled=0 where id=1")
            self.assertEqual(portal.tour_slugs(db), set())

    def test_assets_are_a_whitelist(self):
        self.assertIsNotNone(portal.public_asset_path("/portal/assets/hdri/manifest.json"))
        self.assertIsNotNone(portal.public_asset_path("/portal/assets/ktx2/build/three.module.js"))
        self.assertIsNotNone(portal.public_asset_path("/portal/assets/rocketbox/web/business-female-01.glb"))
        self.assertIsNone(portal.public_asset_path("/media/1"))
        self.assertIsNone(portal.public_asset_path("/portal/assets/../deploy/install.sh"))
        self.assertIsNone(portal.public_asset_path("/portal/assets/nope.js"))
        # three-bridge.js 是生成出来的虚拟文件，由 static() 特判，不在 ASSETS 里
        self.assertIsNone(portal.public_asset_path("/portal/assets/ktx2/build/three-bridge.js"))


def sample_png(color="red", size=(8, 8)):
    buffer = io.BytesIO()
    Image.new("RGB", size, color).save(buffer, "PNG")
    return buffer.getvalue()


class PortalSeedMixin:
    """One published company with one portal-published hall, plus a member account."""

    def seed_portal(self):
        with w.database() as db:
            portal.save_industry(db, "智能装备", 0)
            portal.save_category(db, 1, "工业机器人", "robot", "#155679", 0)
            portal.save_scenario(db, "汽车产线", 0)
            portal.save_solution(db, "整线交付", 0)
            db.execute("insert into companies(name,enabled) values('Acme',1)")
            db.execute("insert into companies(name,enabled) values('Hidden',1)")
            portal.save_profile(db, 1, 1, 1, None, "做机器人的", "https://a.example", "0755", True)
            portal.set_scenarios(db, 1, [1])
            portal.set_solutions(db, 1, [1])
            db.execute("insert into templates(name,description,config) values('T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(9,1,1,'Acme Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(9,1,1,'{}')")
            portal.set_hall_portal(db, 9, True)
            db.execute("insert into halls(id,company,template,name,draft) values(10,1,1,'Private Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(10,1,1,'{}')")
            # 形象墙 Logo：Logo 墙直接用这个
            logo = w.library.store(db, 1, "Logo.png", "image", "image/png", sample_png("red"))
            w.library.place(db, 9, "live", "logo", logo)
            w.add_user(db, "acme", self.password, "member", 1)
            w.add_user(db, "boss", self.password, "admin", 1)
        return 9


    def test_tenant_fills_english_profile_and_portal_switches(self):
        """企业后台填英文名/简介/口号 → 英文模式门户显示英文；留空回退中文。"""
        self.seed_portal()                      # 已建好 boss(企业管理员) 与 acme(普通会员)
        boss = self.login("boss")
        # 企业管理员在自己后台填英文（平台后台也能补，各自独立）
        self.request("profile-en", boss, {"name_en": "Acme Robotics", "summary_en": "Robot lines",
                                          "motto_en": "Never closes"}, 303)
        with w.database() as db:
            self.assertEqual(db.execute("select name_en from companies where id=1").fetchone()[0],
                             "Acme Robotics")
            self.assertEqual(db.execute("select summary_en from company_profiles where company=1").fetchone()[0],
                             "Robot lines")
            self.assertEqual(db.execute("select motto_en from company_intro where company=1").fetchone()[0],
                             "Never closes")
        # 英文模式：墙面显示英文企业名；栏目页显示英文企业名 + 英文简介；中文模式仍中文
        _, en = self.request("portal/wall", "", headers={"Cookie": "lang=en"})
        self.assertIn("Acme Robotics", en)
        _, en_cat = self.request("portal/c/robot", "", headers={"Cookie": "lang=en"})
        self.assertIn("Acme Robotics", en_cat)
        self.assertIn("Robot lines", en_cat)
        _, zh = self.request("portal/c/robot", "")
        self.assertIn("做机器人的", zh)
        self.assertNotIn("Robot lines", zh)
        # 片头页：英文口号（中文模式回退中文简介首行）
        _, en_intro = self.request("portal/intro/9", "", headers={"Cookie": "lang=en"})
        self.assertIn("Never closes", en_intro)
        # 校验与权限：超长被拒；普通会员不能填；清空后回退中文
        member = self.login("acme")
        self.request("profile-en", member, {"name_en": "X"}, 403)              # 普通会员不能填
        self.request("profile-en", boss, {"name_en": "x" * 130}, 400)          # 超长被拒
        self.request("profile-en", "", status=403)                             # 匿名被拒
        self.request("profile-en", boss, {"name_en": "", "summary_en": "", "motto_en": ""}, 303)
        _, zh2 = self.request("portal/wall", "")
        self.assertIn("Acme", zh2)

class PortalTest(PortalSeedMixin, PilotServer):
    """行业门户：匿名可读、展厅匿名可进、资源白名单、后台配置。"""

    def test_entrance_is_anonymous_and_carries_the_3d_payload(self):
        self.seed_portal()
        _, body = self.request("portal", "")
        self.assertIn("工业机器人", body)
        self.assertIn("/portal/c/robot", body)
        self.assertIn('<script type="module" src="/portal.js">', body)
        self.assertIn('id="portalData"', body)
        self.assertIn('id="heroNote"', body)          # 无 WebGL 时的降级提示
        self.assertIn("分类导航", body)                # 列表同时是降级入口
        # 入口全屏化：3D 园区占满宽度与约 90% 首屏高度，分类导航收成纤细胶囊条
        self.assertIn('<body class="portal portal-entry">', body)
        self.assertIn('class="portal-dock"', body)
        self.assertIn('class="cat-strip"', body)
        self.assertIn('class="cat-tour"', body)      # 已开通 3D 展位的分类直达漫游
        # 3D 园区 hero 的全部 DOM 钩子（portal.mjs 依赖，缺一会静默失效）
        for hook in ('id="hero"', 'id="portal3d"', 'id="heroOverview"', 'id="heroLabels"',
                     'id="heroCard"', 'id="heroCardTitle"', 'id="heroInfo"', 'id="heroInfoClose"',
                     'id="heroInfoList"', 'id="heroInfoGo"', 'id="heroHint"', 'id="heroCtrls"',
                     'id="heroHome"', 'id="heroRoam"', 'id="heroIn"', 'id="heroOut"'):
            self.assertIn(hook, body)
        self.assertIn('class="hero-card off"', body)   # 初始隐藏，由脚本按场景指向展馆
        self.assertIn('class="hero-info"', body)       # 初始不展开，点击展馆/标签才出现
        self.assertIn('id="heroOverviewPanel"', body)  # 服务端渲染的总览面板
        self.assertIn('id="heroOverviewPanel" hidden', body)   # 匿名默认收起

    def test_home_redirects_to_the_portal_and_login_opens_the_overview(self):
        self.seed_portal()
        status, headers, _ = self.resp("")
        self.assertEqual(status, 302)                      # 首页默认走 /portal
        self.assertEqual(headers.get("Location"), "/portal")
        status, headers, _ = self.resp("login", method="POST",
                                       data={"login": "platform", "password": self.password})
        self.assertEqual(status, 303)
        self.assertEqual(headers.get("Location"), "/portal")   # 登录后直接回到门户
        cookie = headers["Set-Cookie"].split(";")[0]
        _, page = self.request("portal", cookie)
        self.assertIn('data-signed-in="1"', page)
        self.assertIn('id="heroOverviewPanel"', page)
        self.assertNotIn('id="heroOverviewPanel" hidden', page)   # 登录后服务端已展开
        payload = json.loads(re.search(r'id="portalData">(.*?)</script>', page, re.S).group(1))
        self.assertTrue(payload["signedIn"])
        self.assertTrue(payload["overview"]["open"])
        # 匿名门户不自动展开
        _, anon = self.request("portal", "")
        self.assertNotIn('"signedIn": true', anon)

    def test_platform_configures_every_home_section(self):
        self.seed_portal()
        payload = {"key": "categories", "title": "行业分类", "sort": "1", "enabled": "1"}
        self.request("portal-section", "", payload, 403)   # 匿名不能改
        root = self.login("platform")
        _, admin = self.request("portal-admin", root)
        self.assertIn("首页栏目", admin)
        self.assertIn("portal-section", admin)
        self.assertIn("3D 展馆园区", admin)
        self.assertIn("企业 Logo 墙", admin)
        # 改标题 / 排序 / 停用
        self.request("portal-section", root, payload, 303)
        self.request("portal-section", root, {"key": "solutions", "title": "解决方案导航",
                                              "sort": "2", "enabled": "1"}, 303)
        self.request("portal-section", root, {"key": "wall", "title": "参展企业", "sort": "0"}, 303)
        self.request("portal-section", root, {"key": "overview", "title": "展馆目录",
                                              "sort": "20", "enabled": "1"}, 303)
        self.request("portal-section", root, {"key": "hint", "title": "拖动查看园区",
                                              "sort": "70", "enabled": "1"}, 303)
        _, page = self.request("portal", "")
        self.assertIn("行业分类", page)
        self.assertNotIn("分类导航", page)               # 改标题后旧文案不再出现
        self.assertIn("解决方案导航", page)
        self.assertNotIn("按解决方案浏览", page)
        self.assertNotIn("企业 Logo 墙", page)           # 已停用
        self.assertNotIn("/portal/wall", page)
        self.assertIn("展馆目录", page)
        self.assertNotIn("展区总览", page)
        self.assertIn("拖动查看园区", page)
        self.assertLess(page.index('data-section="categories"'), page.index('data-section="solutions"'))
        # 停用 3D 园区后只剩紧凑顶部栏，不再输出 3D 钩子
        self.request("portal-section", root, {"key": "hero", "title": "3D 展馆园区", "sort": "10"}, 303)
        _, plain = self.request("portal", "")
        self.assertNotIn('id="portal3d"', plain)
        self.assertNotIn('id="heroOverview"', plain)
        self.assertIn('class="portal-topbar"', plain)
        # 非法栏目 / 空标题被拒
        self.request("portal-section", root, {"key": "nope", "title": "X", "sort": "0"}, 400)
        self.request("portal-section", root, {"key": "hint", "title": "", "sort": "0"}, 400)

    def test_platform_uploads_the_portal_brand_logo(self):
        self.seed_portal()
        boundary = "----showroom-brand"
        png = sample_png("red")
        body = ((f"--{boundary}\r\nContent-Disposition: form-data; name=\"logo\"; filename=\"logo.png\"\r\n"
                 f"Content-Type: image/png\r\n\r\n").encode() + png + f"\r\n--{boundary}--\r\n".encode())
        self.request("portal-logo", "", b"x", 403)                 # 匿名不能上传
        root = self.login("platform")
        self.assertIn("门户品牌", self.request("portal-admin", root)[1])
        self.request("portal-logo", root, body, 303,
                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        # 门户首页左上角变成 Logo
        _, page = self.request("portal", "")
        self.assertIn('class="hero-brand logo"', page)
        self.assertIn('src="/portal/brand/logo.png"', page)
        _, served = self.request("portal/brand/logo.png", "", binary=True)
        self.assertTrue(served.startswith(b"\x89PNG\r\n\x1a\n"), served[:8])
        self.assertIn("portal-brand-preview", self.request("portal-admin", root)[1])
        # 非图片被拒
        bad = ((f"--{boundary}\r\nContent-Disposition: form-data; name=\"logo\"; filename=\"x.txt\"\r\n"
                f"Content-Type: text/plain\r\n\r\nhello\r\n--{boundary}--\r\n").encode())
        self.request("portal-logo", root, bad, 400,
                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
        # 恢复为文字品牌
        self.request("portal-logo-remove", root, {}, 303)
        _, page = self.request("portal", "")
        self.assertNotIn('class="hero-brand logo"', page)
        self.assertIn('<div class="hero-brand"><i></i>', page)
        self.request("portal/brand/logo.png", "", status=404)

    def test_cinematic_intro_then_hall(self):
        self.seed_portal()
        status, headers, _ = self.resp("portal/company/1")   # 企业页入口改成片头
        self.assertEqual(status, 302)
        self.assertEqual(headers.get("Location"), "/portal/intro/9")
        _, intro = self.request("portal/intro/9", "")
        self.assertIn("window.SITE", intro)
        self.assertIn("/portal/hall/9", intro)             # 自动进入 + CTA
        self.request("portal/intro/10", "", status=404)    # 未发布到门户
        with w.database() as db:
            portal.save_intro(db, 1, "片头口号", "#2b7fb8", 4, True)
        _, intro = self.request("portal/intro/9", "")
        self.assertIn("片头口号", intro)
        self.assertIn("#2b7fb8", intro)
        self.assertIn("4000", intro)
        with w.database() as db:
            portal.save_intro(db, 1, "", "", 3, False)
        self.request("portal/intro/9", "", status=302)     # 停用后直接进厅

    def test_category_and_company_pages_with_search(self):
        self.seed_portal()
        _, body = self.request("portal/c/robot", "")
        self.assertIn("Acme", body)
        self.assertNotIn("Hidden", body)             # 未发布到门户
        _, filtered = self.request("portal/c/robot?q=zzz", "")
        self.assertIn("没有匹配", filtered)
        _, searched = self.request("portal/c/robot?scenario=1", "")
        self.assertIn("Acme", searched)
        _, company = self.request("portal/company/1?full=1", "")
        self.assertIn("做机器人的", company)
        self.assertIn("/portal/hall/9", company)
        self.assertIn("汽车产线", company)
        self.request("portal/company/2", status=404)   # 没有门户资料的隐藏企业

    def test_tour_page_is_a_3d_booth_avenue_reachable_from_category_and_home(self):
        self.seed_portal()
        _, home = self.request("portal", "")
        self.assertIn("/portal/tour/robot", home)             # 入口分类卡片直达 3D 漫游
        _, category = self.request("portal/c/robot", "")
        self.assertIn("进入 3D 展馆漫游", category)
        self.assertIn('href="/portal/tour/robot"', category)
        _, tour = self.request("portal/tour/robot", "")
        self.assertIn('id="tour3d"', tour)
        self.assertIn('id="tourData"', tour)
        self.assertIn('<script type="module" src="/portal/tour.js">', tour)
        self.assertIn('id="tourNote"', tour)                  # 无 WebGL 时的降级提示
        # 全屏漫游舞台 + 参考风格 SVG 玻璃按钮（不再用文字三角字符）
        self.assertIn('<body class="portal tour-entry">', tour)
        self.assertIn('id="tourAuto"', tour)
        self.assertIn('class="tour-btn-label"', tour)
        self.assertIn('data-move="forward"', tour)
        self.assertIn('data-turn="left"', tour)
        self.assertNotIn("▲ 前进", tour)
        self.assertIn("漫游展位企业（1 家）", tour)
        self.assertIn('"name": "Acme"', tour)
        self.assertIn('"/portal/logo/1.png"', tour)
        self.assertIn('"/portal/company/1"', tour)
        self.assertIn('"total": 1', tour)
        self.assertNotIn("Hidden", tour)                      # 未公开 / 未授权企业不进 3D 数据
        _, script = self.request("portal/tour.js", "")
        self.assertIn("/portal/assets/ktx2/build/three.module.js", script)
        self.assertIn('getElementById("tour3d")', script)
        self.request("portal/tour/nope", "", status=404)
        with w.database() as db:
            portal.save_category(db, 1, "工业机器人", "robot", "#155679", 0, enabled=False, ident=1)
        self.request("portal/tour/robot", "", status=404)     # 停用分类
        with w.database() as db:
            db.execute("update categories set enabled=1 where id=1")
            db.execute("update industries set enabled=0 where id=1")
        self.request("portal/tour/robot", "", status=404)     # 停用行业

    def test_tour_booths_follow_plan_and_never_leak_unpublished_companies(self):
        self.seed_portal()
        with w.database() as db:
            db.execute("insert into companies(name,enabled) values('Beta',1)")
            portal.save_profile(db, 3, 1, 1, None, "做备件的", "", "", True)
            plans.assign(db, 3, "basic")
            plans.assign(db, 1, "basic")
        _, category = self.request("portal/c/robot", "")
        self.assertIn("Acme", category)                       # 分类列表仍展示所有公开企业
        self.assertIn("Beta", category)
        self.assertNotIn('href="/portal/tour/robot"', category)
        self.assertIn("专业版及以上套餐", category)             # 无展位时提示套餐
        self.assertNotIn("/portal/tour/robot", self.request("portal", "")[1])
        _, empty = self.request("portal/tour/robot", "")
        self.assertNotIn('id="tourData"', empty)
        self.assertNotIn("Acme", empty)
        self.assertIn("专业版及以上套餐", empty)
        self.assertIn("noindex,follow", empty)
        self.assertNotIn("/portal/tour/robot</loc>", self.request("sitemap.xml", "")[1])
        with w.database() as db:
            plans.assign(db, 1, "pro")                        # Acme 升级后开放展位
        _, tour = self.request("portal/tour/robot", "")
        self.assertIn('"name": "Acme"', tour)
        self.assertNotIn('"name": "Beta"', tour)              # 基础版 / 未公开企业不进 3D 场景
        self.assertNotIn("Hidden", tour)
        self.assertIn("另有 1 家公开企业未开通 3D 展位", tour)
        self.assertIn("/portal/tour/robot</loc>", self.request("sitemap.xml", "")[1])
        self.assertIn('href="/portal/tour/robot"', self.request("portal/c/robot", "")[1])
        self.assertIn("/portal/tour/robot", self.request("portal", "")[1])

    def test_public_hall_is_anonymous_and_read_only(self):
        self.seed_portal()
        _, page = self.request("portal/hall/9", "")          # 匿名直接走进展厅
        self.assertIn("返回门户", page)
        self.assertIn("/media/", page)                       # 引擎会去取企业素材
        self.request("portal/hall/10", "", status=404)        # 没勾选「发布到门户」
        self.request("portal/hall/999", "", status=404)

    def test_anonymous_media_follows_the_published_hall(self):
        self.seed_portal()
        blob = b"\x89PNG\r\n\x1a\n" + b"x" * 40
        with w.database() as db:
            live = w.library.store(db, 1, "poster.png", "image", "image/png", blob)
            w.library.place(db, 9, "live", "D1-1", live)
        with w.database() as db:
            draft = w.library.store(db, 1, "draft.png", "image", "image/png", blob + b"d")
            w.library.place(db, 9, "draft", "D2-1", draft)
        with w.database() as db:
            hidden = w.library.store(db, 1, "hidden.png", "image", "image/png", blob + b"h")
            w.library.place(db, 10, "live", "D1-1", hidden)   # 展厅 10 未发布到门户
        _, served = self.request(f"media/{live}", binary=True)
        self.assertEqual(served, blob)
        self.request(f"media/{draft}", status=403)        # 只在草稿里，不算公开
        self.request(f"media/{hidden}", status=403)       # 所在展厅没发布到门户
        self.request("media/999", status=403)

    def test_portal_assets_serve_the_engine_but_not_tenant_data(self):
        self.seed_portal()
        _, three = self.request("portal/assets/ktx2/build/three.module.js", "")
        self.assertIn("WebGLRenderer", three)
        _, hdri = self.request("portal/assets/hdri/manifest.json", "")
        self.assertIn("items", hdri)
        _, bridge = self.request("portal/assets/ktx2/build/three-bridge.js", "")
        self.assertIn("__V3_THREE", bridge)
        self.request("portal/assets/ktx2/addons/loaders/KTX2Loader.js", "")   # 引擎依赖链
        self.request("portal/assets/rocketbox/web/business-male-01.glb", "", binary=True)
        # Rocketbox 真实动作片段（Microsoft, MIT）随运行时发布：两个性别的 GLB + 官方 index.json
        for name in ("rocketbox-anims-female.glb", "rocketbox-anims-male.glb", "index.json"):
            body = self.request(f"portal/assets/rocketbox/anim/{name}", "", binary=True)[1]
            self.assertGreater(len(body), 1000 if name.endswith(".glb") else 500)
        meta = json.loads(self.request("portal/assets/rocketbox/anim/index.json", "")[1])
        self.assertEqual(meta["fps"], 30)
        self.assertEqual(len(meta["clips"]), 25)
        names = [c["name"] for c in meta["clips"]]
        self.assertIn("walk", names)
        walk = next(c for c in meta["clips"] if c["name"] == "walk")
        self.assertGreater(walk["speed"]["female"], 0)      # walk 原速（脚不打滑靠它对齐）
        self.request("portal/assets/../deploy/install.sh", "", status=404)
        self.request("portal/assets/nope.js", "", status=404)
        # 运行时程序资源匿名可读（门户访客本就取同一批文件）；租户素材仍受保护（见 media 用例）。
        self.request("assets/ktx2/build/three.module.js", "", status=200)
        # 门户 3D 园区/展馆漫游用的效果图与写实贴图（首页总览、展馆门头/电视/灯箱）。
        for name in ("campus-hero.jpg", "hall-hero.jpg", "facade-glass.jpg"):
            body = self.request(f"portal/assets/ktx2/portal-tex/{name}", "", binary=True)[1]
            self.assertTrue(body.startswith(b"\xff\xd8\xff"), name)
        for name in ("tree-a.png", "shrub-a.png"):
            body = self.request(f"portal/assets/ktx2/portal-tex/{name}", "", binary=True)[1]
            self.assertTrue(body.startswith(b"\x89PNG\r\n\x1a\n"), name)

    def test_customer_mode_click_only_media_and_no_panel(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        # 客户只读态点非媒体对象（前台/墙/地面/绿植/沙发等）不弹面板、不画选择轮廓、不飞镜头
        self.assertIn("body.locked #card{display:none!important}", src)
        self.assertIn("function customerMedia(i){", src)
        cm = src.split("function customerMedia(i){", 1)[1].split("\n  }", 1)[0]
        self.assertIn("if(kc(i))return!0", cm)                # 2D/3D 展品
        self.assertIn('i.userData.code==="F6"', cm)           # 沙盘
        self.assertIn("e.userData.img||e.userData.video", cm)  # 有图/视频的墙面
        self.assertIn('e.name==="screen_surface"', cm)        # 屏幕
        self.assertIn('if(LOCKED){Sn.hidden=!0,Sn.innerHTML="";return}', src)   # 客户态不出卡片
        self.assertIn("Qt=(!LOCKED&&", src)                   # 客户态不创建选中轮廓
        self.assertIn("return LOCKED&&!customerMedia(t)?null:t", src)           # 画布拾取过滤
        self.assertIn("if(!t||(LOCKED&&!customerMedia(t)))return;", src)        # 标注点击过滤
        self.seed_portal()
        _, page = self.request("portal/hall/9", "")            # 匿名只读展厅注入 locked 与新逻辑
        self.assertIn("window.__PRESET={locked:true}", page)
        self.assertIn("function customerMedia(i){", page)

    def test_logo_wall_filters_and_shows_logos(self):
        self.seed_portal()
        _, page = self.request("portal/wall", "")
        self.assertIn("Logo 墙", page)
        self.assertIn('class="wall"', page)
        self.assertIn('<img src="/portal/logo/1.png"', page)
        self.assertIn("Acme", page)
        self.assertNotIn("Hidden", page)                     # 未发布到门户的不出现
        self.assertIn("整线交付", page)                       # 解决方案标签
        self.assertIn('action="/portal/wall"', page)
        # 按解决方案 / 场景 / 关键词筛选
        self.assertIn("Acme", self.request("portal/wall?solution=1", "")[1])
        self.assertNotIn("Acme", self.request("portal/wall?solution=9", "")[1])
        self.assertIn("Acme", self.request("portal/wall?scenario=1", "")[1])
        self.assertIn("Acme", self.request("portal/wall?category=1", "")[1])
        self.assertNotIn("Acme", self.request("portal/wall?q=zzz", "")[1])
        # 筛选后的页面不参与收录
        self.assertIn("noindex,follow", self.request("portal/wall?solution=1", "")[1])
        self.assertNotIn("noindex", self.request("portal/wall", "")[1])

    def test_logo_endpoint_serves_the_uploaded_logo_or_a_monogram(self):
        self.seed_portal()
        _, uploaded = self.request("portal/logo/1.png", binary=True)
        self.assertEqual(uploaded, sample_png("red"))        # 企业上传的形象墙 Logo
        with w.database() as db:                             # 没有 Logo 的企业 -> 首字方块
            db.execute("insert into companies(name,enabled) values('Gamma',1)")
            portal.save_profile(db, 3, 1, 1, None, "", "", "", True)
        _, mono = self.request("portal/logo/3.png", binary=True)
        self.assertTrue(mono.startswith(b"\x89PNG\r\n\x1a\n"), mono[:8])
        # 英文模式下 localized() 返回 dict：首字方块 Logo 也必须正常出图（曾因按 [0] 取值报 KeyError）
        _, en_mono = self.request("portal/logo/3.png", binary=True, headers={"Cookie": "lang=en"})
        self.assertTrue(en_mono.startswith(b"\x89PNG\r\n\x1a\n"), en_mono[:8])
        self.request("portal/logo/2.png", status=404)         # 未公开的企业不可枚举

    def test_roam_joystick_is_translucent_and_auto_dims(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        rule = src.split("#rmJoy{", 1)[1].split("}", 1)[0]
        self.assertNotIn("backdrop-filter", rule)            # 不再对摇杆做昂贵的背景模糊
        self.assertIn("opacity:.5", rule)
        self.assertIn("#rmJoy.idle{opacity:.2}", src)        # 松手 4 秒后自动变淡
        self.assertIn("#rmJoy.act{opacity:.95}", src)        # 按住时恢复清晰
        self.assertIn('classList.toggle("idle"', src)
        self.assertIn("translate3d(", src)                   # 摇杆帽走合成层

    def test_roam_approach_popup_removed(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        self.assertNotIn("rmHot", src)                        # 走近物体不再弹提示条（含走近/查看按钮）
        self.assertNotIn("hotT", src)                         # 不再每帧检测靠近对象
        self.assertIn('id="rmSet"', src)                      # 漫游设置等其他界面保留
        self.seed_portal()
        page = self.request("portal/hall/9", "")[1]
        self.assertNotIn("rmHot", page)

    def test_exhibits_spin_only_on_turntable_and_optional_showcase(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        # 方形/圆形展台展品不自转；C4 旋转展台由展台自身转动；C3 玻璃展柜按配置旋转/静止
        self.assertNotIn("data-exspin", src)                  # 展品面板不再提供统用「自动旋转」
        self.assertIn("data-c3spin", src)                     # C3 玻璃展柜配置提供旋转/静止
        setup = src.split("function exhibitSetup(slot,group){", 1)[1].split("\n  }", 1)[0]
        self.assertIn('stand.userData.code==="C3"&&stand.userData.showcaseSpin===true', setup)
        self.assertIn("exhibitSpinSet(group,true)", setup)
        self.assertIn("group.userData.spinSpeed=0", setup)
        self.assertIn('t.name="turntable",t.userData.spin=!0', src)   # C4 旋转展台保留自转
        self.assertIn("tg.forEach(t=>t.rotation.y+=e*.35)", src)
        # 配置持久化：C3 layout 写入 spin，加载时兼容旧 exhibits[].spin
        self.assertIn('...(t.userData.code==="C3"?{spin:t.userData.showcaseSpin===true}:{})', src)
        self.assertIn("t.userData.showcaseSpin=on", src)
        self.seed_portal()
        page = self.request("portal/hall/9", "")[1]
        self.assertIn("data-c3spin", page)
        self.assertIn("exhibitSpinSet", page)

    def test_guide_tour_title_used_as_display_name_and_case_guard(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        self.assertNotIn('id="dispName"', src)                # 不再单独维护物体显示名称
        self.assertNotIn("displayNames", src)
        self.assertNotIn("userData.displayName", src)
        self.assertIn("tourNotes:c.tourNotes||{}", src)       # 讲解标题随配置保存/发布
        self.assertIn('display: String(note(o.userData.uid).title || "").trim()', src)
        self.assertIn("gdName", src)                          # 导购列表主名称（讲解标题）
        self.assertIn("gdType", src)                          # 设备类型小字变淡
        self.assertIn(".gdList .gdType{font-size:12px;color:#86868b", src)
        self.assertIn('<small class="gdType">- ${esc(p.name)}</small>', src)
        self.assertIn("selectNote(uid)", src)                 # 点击物体同步「选择展项」
        self.assertIn("ShowroomGuide.selectNote(i.userData.uid)", src)
        scene_js = (w.ROOT / "scene.js").read_text("utf-8")
        self.assertIn("if(!obj)return;", scene_js)            # 旧配置残留 case1..case10 不再报错
        self.assertIn("已不存在的部件", scene_js)
        self.seed_portal()
        page = self.request("portal/hall/9", "")[1]
        self.assertNotIn("displayNames", page)
        self.assertIn("gdType", page)
        self.assertIn("selectNote", page)
        self.assertIn("tourNotes:c.tourNotes||{}", page)

    def test_sand_table_is_display_position(self):
        src = (w.ROOT / "runtime" / "scene.html").read_text("utf-8")
        self.assertIn("const ROAM_CLICK = /^(C[1-4]|D[1-4]|F6)$/", src)
        self.assertIn("const TOUR_CODES = /^(C[1-4]|D[1-4]|F6)$/", src)
        self.assertIn("const want = /^(C[1-4]|D[1-4]|F6)$/", src)
        self.assertIn("Di.filter(o=>/^(C[1-4]|D[1-4]|F6)$/.test", src)
        self.assertIn('if (!best && o.userData && o.userData.code === "F6")', src)
        sm = src.split("Sm=[[", 1)[1].split("Cr={}", 1)[0]
        cgrp = sm.split('["C",', 1)[1].split('["D",', 1)[0]
        fgrp = sm.split('["F",', 1)[1]
        self.assertIn('"F6"', cgrp)                           # 沙盘归入「展示位」分类
        self.assertNotIn('"F6"', fgrp)
        self.seed_portal()
        page = self.request("portal/hall/9", "")[1]
        self.assertIn("|F6)$/", page)

    def test_portal_inner_pages_brand_logo_links_home(self):
        self.seed_portal()
        with w.database() as db:
            portal.save_portal_logo(db, sample_png("red"), "image/png", "logo")
        self.assertNotIn('class="brand-home"', self.request("portal", "")[1])
        for path in ("portal/c/robot", "portal/wall", "portal/solution/1",
                     "portal/tour/robot", "portal/company/1?full=1"):
            page = self.request(path, "")[1]
            self.assertIn('<a class="brand-home" href="/portal" aria-label="返回首页" '
                          'title="返回首页"><img class="brand-mark"', page, path)

    def test_solution_topic_page_and_links(self):
        self.seed_portal()
        with w.database() as db:
            portal.save_solution(db, "备件服务", 1)
            db.execute("insert into companies(name,enabled) values('Beta',1)")
            portal.save_profile(db, 3, 1, 1, None, "做备件的", "", "", True)
            portal.set_solutions(db, 3, [2])
        _, page = self.request("portal/solution/1", "")
        self.assertIn("解决方案：整线交付", page)
        self.assertIn("Acme", page)
        self.assertNotIn("Beta", page)                      # 别家企业的解决方案不串进来
        self.assertNotIn("Hidden", page)
        self.assertIn('action="/portal/solution/1"', page)
        self.assertIn('name="solution" value="1"', page)    # 固定在当前解决方案
        self.assertNotIn("全部解决方案", page)
        self.assertIn('"@type":"CollectionPage"', page)
        self.assertIn("/portal/company/1", page)
        self.assertIn("整线交付", page)
        # 其余维度可在专题内继续收窄
        self.assertIn("Acme", self.request("portal/solution/1?scenario=1", "")[1])
        search = "portal/solution/1?q=" + quote("机器")
        self.assertIn("Acme", self.request(search, "")[1])
        empty = self.request("portal/solution/1?q=zzz", "")[1]
        self.assertNotIn("Acme", empty)
        self.assertIn("暂时没有公开的企业", empty)
        self.assertIn("noindex,follow", self.request(search, "")[1])
        self.assertNotIn("noindex", page)
        # 另一解决方案只列自己的企业；不存在 / 停用 404
        other = self.request("portal/solution/2", "")[1]
        self.assertIn("Beta", other)
        self.assertNotIn("Acme", other)
        self.request("portal/solution/99", "", status=404)
        with w.database() as db:
            portal.save_solution(db, "停用方案", 2, enabled=False, ident=3)
        self.request("portal/solution/3", "", status=404)
        # 入口、Logo 墙、企业页都能走到专题页
        self.assertIn("/portal/solution/1", self.request("portal", "")[1])
        self.assertIn("按解决方案浏览", self.request("portal", "")[1])
        self.assertIn("/portal/solution/1", self.request("portal/wall", "")[1])
        self.assertIn('href="/portal/solution/1"', self.request("portal/company/1?full=1", "")[1])

    def test_share_images_are_isometric_jpeg_covers(self):
        self.seed_portal()
        for path in ("portal/share/portal.png", "portal/share/wall.png",
                     "portal/share/category/robot.png", "portal/share/solution/1.png",
                     "portal/share/company/1.png"):
            _, data = self.request(path, "", binary=True)
            self.assertTrue(data.startswith(b"\xff\xd8\xff"), path)   # JPEG
            image = Image.open(io.BytesIO(data))
            self.assertEqual(image.size, (1200, 630), path)
            image.close()
        # 未公开 / 停用 / 不存在的一律 404（不能拿来枚举私有企业）
        self.request("portal/share/company/2.png", "", status=404)
        self.request("portal/share/company/999.png", "", status=404)
        self.request("portal/share/category/nope.png", "", status=404)
        self.request("portal/share/solution/999.png", "", status=404)
        with w.database() as db:
            portal.save_solution(db, "停用方案", 1, enabled=False, ident=2)
            portal.save_category(db, 1, "停用分类", "off", "#155679", 1, enabled=False, ident=2)
        self.request("portal/share/solution/2.png", "", status=404)
        self.request("portal/share/category/off.png", "", status=404)

    def test_share_image_cache_refreshes_when_content_changes(self):
        self.seed_portal()
        first = self.request("portal/share/category/robot.png", "", binary=True)[1]
        same = self.request("portal/share/category/robot.png", "", binary=True)[1]
        self.assertEqual(first, same)                      # 命中缓存，字节完全一致
        with w.database() as db:
            portal.save_category(db, 1, "机器人", "robot", "#7a2f4f", 0, ident=1)
        changed = self.request("portal/share/category/robot.png", "", binary=True)[1]
        self.assertNotEqual(first, changed)                # 主题色/名称变了会重画

    def test_portal_admin_page_is_platform_only(self):
        self.request("portal-admin", "", status=403)
        root = self.login("platform")
        _, body = self.request("portal-admin", root)
        self.assertIn("行业门户配置", body)
        self.assertIn("首页栏目", body)
        self.assertIn("分类（每个分类 = 一座 3D 展览馆）", body)

    def test_platform_configures_the_portal_over_http(self):
        root = self.login("platform")
        self.request("portal-industry", root, {"name": "智能装备", "sort": "1", "enabled": "1"}, 303)
        self.request("portal-category", root, {"industry": "1", "name": "工业机器人", "slug": "robot",
                                               "theme": "#2b7fb8", "sort": "0", "enabled": "1"}, 303)
        self.request("portal-scenario", root, {"name": "汽车产线", "sort": "0", "enabled": "1"}, 303)
        self.request("portal-region", root, {"name": "深圳市"}, 303)
        detail = self.request("portal-admin", root)[1]
        self.assertIn("robot", detail)
        self.assertIn("汽车产线", detail)
        self.assertIn("深圳市", detail)
        # 非法输入被拒绝
        self.request("portal-category", root, {"industry": "1", "name": "X", "slug": "Bad Slug!",
                                               "theme": "#2b7fb8"}, 400)
        self.request("portal-category", root, {"industry": "1", "name": "X", "slug": "x",
                                               "theme": "red"}, 400)
        # 分类与行业不一致
        with w.database() as db:
            portal.save_industry(db, "绿色建材", 5)
            portal.save_category(db, 2, "节能门窗", "window", "#155679", 0)
            db.execute("insert into companies(name,enabled) values('Acme',1)")
        self.request("portal-profile", root, {"company": "1", "industry": "1", "category": "2",
                                              "portal": "1"}, 400)
        # 载入示例数据
        self.request("portal-demo", root, {}, 303)
        self.assertIn("数控机床", self.request("portal-admin", root)[1])

    def test_company_profile_publishes_and_powers_the_directory(self):
        root = self.login("platform")
        with w.database() as db:
            portal.save_industry(db, "智能装备", 0)
            portal.save_category(db, 1, "工业机器人", "robot", "#155679", 0)
            portal.save_scenario(db, "汽车产线", 0)
            db.execute("insert into companies(name,enabled) values('Acme',1)")
        self.request("portal-profile", root, {"company": "1", "industry": "1", "category": "1",
                                              "sc1": "1", "summary": "做机器人的",
                                              "site": "https://a.example", "portal": "1"}, 303)
        _, body = self.request("portal/c/robot", "")
        self.assertIn("Acme", body)
        self.assertIn("汽车产线", body)
        # 取消「发布到门户」后立即从目录消失
        self.request("portal-profile", root, {"company": "1", "industry": "1", "category": "1"}, 303)
        self.assertNotIn("Acme", self.request("portal/c/robot", "")[1])
        # 门户资料字段上限
        self.request("portal-profile", root, {"company": "1", "summary": "x" * 601}, 400)


class HostsTest(unittest.TestCase):
    """Host 解析：一个部署多个域名时，请求到底属于谁。"""

    def test_shape_on_a_published_server(self):
        canonical, base = "https://3d.abc.com", "abc.com"
        self.assertEqual(hosts.shape("3d.abc.com", canonical, base), ("platform", None))
        self.assertEqual(hosts.shape("3D.ABC.COM:8443", canonical, base), ("platform", None))
        self.assertEqual(hosts.shape("abc.com", canonical, base), ("portal", None))
        self.assertEqual(hosts.shape("www.abc.com", canonical, base), ("portal", None))
        self.assertEqual(hosts.shape("acme.abc.com", canonical, base), ("slug", "acme"))
        self.assertEqual(hosts.shape("market.abc.com", canonical, base), ("market", None))
        self.assertEqual(hosts.shape("a.b.abc.com", canonical, base), ("unknown", None))
        self.assertEqual(hosts.shape("portal.abc.com", canonical, base), ("unknown", None))
        # 不在根域下的一律先当作「可能是独立域名」，由调用方查库确认
        self.assertEqual(hosts.shape("evil.example.com", canonical, base), ("domain", "evil.example.com"))
        self.assertEqual(hosts.shape("evil.example.com", canonical, ""), ("domain", "evil.example.com"))

    def test_shape_without_a_base_domain(self):
        canonical = "https://showroom.example.test"
        self.assertEqual(hosts.shape("showroom.example.test", canonical, ""), ("platform", None))
        self.assertEqual(hosts.shape("127.0.0.1:8092", canonical, ""), ("domain", "127.0.0.1"))
        self.assertEqual(hosts.shape("", canonical, ""), ("reject", None))

    def test_local_shape_keeps_the_port(self):
        self.assertEqual(hosts.shape_local("127.0.0.1:8092", 8092), ("platform", None))
        self.assertEqual(hosts.shape_local("localhost:8092", 8092), ("platform", None))
        self.assertEqual(hosts.shape_local("localhost:8093", 8092), ("reject", None))
        self.assertEqual(hosts.shape_local("acme.abc.com", 8092), ("reject", None))

    def test_slug_and_domain_validation(self):
        for good in ("acme", "acme-2", "a1", "Acme"):
            self.assertTrue(hosts.valid_slug(good), good)
        for bad in ("www", "portal", "assets", "market", "a", "-acme", "acme-", "ac me", "ac_me", ""):
            self.assertFalse(hosts.valid_slug(bad), bad)
        self.assertTrue(hosts.valid_public_domain("showroom.acme.com"))
        self.assertTrue(hosts.valid_public_domain("SHOWROOM.ACME.COM"))
        for bad in ("localhost", "127.0.0.1", "internal", "a.b", "x" * 70 + ".com", "", "www"):
            self.assertFalse(hosts.valid_public_domain(bad), bad)

    def test_same_origin_compares_as_sent(self):
        self.assertTrue(hosts.same_origin("https://acme.abc.com", "acme.abc.com", "https://3d.abc.com"))
        self.assertTrue(hosts.same_origin("https://ACME.abc.com", "ACME.abc.com", "https://3d.abc.com"))
        # 端口与协议不一致就拒绝——与单域名时代的严格程度一致
        self.assertFalse(hosts.same_origin("http://acme.abc.com", "acme.abc.com", "https://3d.abc.com"))
        self.assertFalse(hosts.same_origin("http://203.0.113.10:8092", "203.0.113.10", "http://203.0.113.10"))
        self.assertFalse(hosts.same_origin("", "acme.abc.com", "https://3d.abc.com"))
        self.assertFalse(hosts.same_origin("null", "acme.abc.com", "https://3d.abc.com"))
        self.assertTrue(hosts.same_origin("http://localhost:8092", "localhost:8092", ""))


class DomainsTest(unittest.TestCase):
    """二级域名与独立域名：校验、唯一性、验证流程与 SSRF 防护。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "domains.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()
        self.addCleanup(domains.invalidate)
        with w.database() as db:
            db.execute("insert into companies(name,enabled) values('Acme',1)")
            db.execute("insert into companies(name,enabled) values('Beta',1)")

    def test_slug_is_validated_and_unique(self):
        with w.database() as db:
            self.assertEqual(domains.set_slug(db, 1, "ACME", "abc.com"), "acme")
            self.assertEqual(domains.company_by_slug(db, "acme"), 1)
            for bad in ("acme", "www", "a", "abc.com"):
                with self.assertRaises(domains.DomainError, msg=bad):
                    domains.set_slug(db, 2, bad, "abc.com")
            self.assertEqual(domains.set_slug(db, 1, "", "abc.com"), "")
            self.assertIsNone(domains.company_by_slug(db, "acme"))
            # 停用的企业不解析
            domains.set_slug(db, 2, "beta", "abc.com")
            db.execute("update companies set enabled=0 where id=2")
            self.assertIsNone(domains.company_by_slug(db, "beta"))

    def test_custom_domain_lifecycle(self):
        with w.database() as db:
            token = domains.add_domain(db, 1, "Showroom.Acme.Test", "abc.com")
            self.assertEqual(len(token), 32)
            self.assertIsNone(domains.company_by_domain(db, "showroom.acme.test"))   # 还没有验证
            with self.assertRaises(domains.DomainError):
                domains.verify(db, 1, "showroom.acme.test", fetch=lambda d: "wrong", resolve=lambda d: True)
            with self.assertRaises(domains.DomainError):
                domains.verify(db, 1, "showroom.acme.test", fetch=lambda d: token, resolve=lambda d: False)
            with self.assertRaises(domains.DomainError):
                domains.verify(db, 2, "showroom.acme.test", fetch=lambda d: token, resolve=lambda d: True)
            self.assertTrue(domains.verify(db, 1, "showroom.acme.test",
                                           fetch=lambda d: token, resolve=lambda d: True))
            self.assertEqual(domains.company_by_domain(db, "showroom.acme.test"), 1)
            self.assertTrue(domains.verify(db, 1, "showroom.acme.test"))             # 已验证则直接通过
            domains.remove_domain(db, 1, "showroom.acme.test")
            self.assertIsNone(domains.company_by_domain(db, "showroom.acme.test"))

    def test_custom_domain_rejects_unsafe_input(self):
        with w.database() as db:
            for bad in ("localhost", "127.0.0.1", "internal", "abc.com", "acme.abc.com",
                        "x" * 70 + ".com"):
                with self.assertRaises(domains.DomainError, msg=bad):
                    domains.add_domain(db, 1, bad, "abc.com")
            domains.add_domain(db, 1, "ok.example.com", "abc.com")
            with self.assertRaises(domains.DomainError):
                domains.add_domain(db, 1, "ok.example.com", "abc.com")

    def test_private_addresses_are_never_fetched(self):
        self.assertFalse(domains._resolvable_public("127.0.0.1"))
        self.assertFalse(domains._resolvable_public("localhost"))
        self.assertFalse(domains._resolvable_public("no-such-host.invalid"))


class DomainTest(PilotServer):
    """多域名的端到端行为：裸域/子域名/独立域名/规范地址各看到什么。"""

    def setUp(self):
        super().setUp()
        self.base = mock.patch.object(w, "BASE_DOMAIN", "abc.com")
        self.base.start()
        self.addCleanup(self.base.stop)
        self.addCleanup(domains.invalidate)
        self.server.external_origin = "https://3d.abc.com"

    def req(self, path, cookie="", data=None, status=200, host="3d.abc.com", **kwargs):
        return self.request(path, cookie, data, status, origin=f"https://{host}",
                            headers={"Host": host, **(kwargs.pop("headers", None) or {})}, **kwargs)

    def seed(self):
        with w.database() as db:
            db.execute("insert into companies(name,enabled) values('Acme',1)")
            domains.set_slug(db, 1, "acme")
            db.execute("insert into templates(name,description,config) values('T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(9,1,1,'Acme Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(9,1,1,'{}')")
            portal.set_hall_portal(db, 9, True)
            # 自家另一个线上展厅：没有发布到门户
            db.execute("insert into halls(id,company,template,name,draft) values(10,1,1,'Acme Draft Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(10,1,1,'{}')")
            # 别家企业的展厅，独立站上不可见
            db.execute("insert into companies(name,enabled) values('Beta',1)")
            db.execute("insert into halls(id,company,template,name,draft) values(11,2,1,'Beta Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(11,1,1,'{}')")
            portal.set_hall_portal(db, 11, True)

    def test_canonical_host_is_the_workbench(self):
        self.seed()
        status, headers, _ = self.resp("", host="3d.abc.com")
        self.assertEqual(status, 302)                       # 首页默认进入行业门户
        self.assertEqual(headers.get("Location"), "/portal")
        _, page = self.req("workbench")
        self.assertIn("登录展厅", page)          # 工作台固定走 /workbench
        self.assertNotIn("portalData", page)     # 不是行业门户

    def test_base_and_www_show_the_industry_portal(self):
        self.seed()
        for host in ("abc.com", "www.abc.com"):
            status, headers, _ = self.resp("", host=host)
            self.assertEqual(status, 302)
            self.assertEqual(headers.get("Location"), "/portal")
            self.assertIn("portalData", self.req("portal", host=host)[1])

    def test_tenant_domain_is_a_standalone_site(self):
        self.seed()
        _, page = self.req("", host="acme.abc.com")
        self.assertIn("Acme", page)
        self.assertIn("/portal/hall/9", page)
        self.assertIn("/portal/hall/10", page)      # 未发布到门户的自家线上展厅也列出
        self.assertNotIn("portalData", page)
        self.assertNotIn("浏览行业门户", page)
        self.assertNotIn("返回门户", page)
        # 独立站不展示门户目录：这些地址一律回到企业主页
        for path in ("portal", "portal/wall", "portal/c/robot", "portal/solution/1", "portal/company/1"):
            status, headers, _ = self.resp(path, host="acme.abc.com")
            self.assertEqual((status, headers.get("Location")), (302, "/"), path)
        # 自家未发布到门户的展厅仍可浏览，且返回企业主页
        _, hall = self.req("portal/hall/10", host="acme.abc.com")
        self.assertIn("返回企业主页", hall)
        self.assertNotIn("返回门户", hall)
        # 别家企业的展厅在独立站上不可见
        self.req("portal/hall/11", host="acme.abc.com", status=404)

    def test_tenant_media_serves_its_own_unpublished_hall(self):
        self.seed()
        blob = b"\x89PNG\r\n\x1a\n" + b"x" * 40
        with w.database() as db:
            aid = w.library.store(db, 1, "p.png", "image", "image/png", blob)
            w.library.place(db, 10, "live", "D1-1", aid)
        self.assertEqual(self.req(f"media/{aid}", host="acme.abc.com", binary=True)[1], blob)
        self.req(f"media/{aid}", status=403)                 # 未发布到门户：门户侧仍不可读

    def test_unknown_and_foreign_hosts(self):
        self.seed()
        self.req("", status=404, host="nope.abc.com")       # 根域下但没这家企业
        self.req("", status=404, host="a.b.abc.com")        # 多级子域名
        self.req("", status=403, host="evil.example.com")   # 完全不是我们的域名
        self.req("", status=403, host="127.0.0.1")

    def test_verified_custom_domain_resolves_the_tenant(self):
        self.seed()
        with w.database() as db:
            token = domains.add_domain(db, 1, "showroom.acme.test", "abc.com")
        self.req("", status=403, host="showroom.acme.test")           # 未验证 -> 不是我们的域名
        with w.database() as db:
            domains.verify(db, 1, "showroom.acme.test",
                           fetch=lambda d: token, resolve=lambda d: True)
        self.assertIn("Acme", self.req("", host="showroom.acme.test")[1])

    def test_tenant_admin_changes_the_subdomain(self):
        self.seed()
        with w.database() as db:
            w.add_user(db, "acme", self.password, "admin", 1)
        root = self.req("login", data={"login": "acme", "password": self.password}, status=303)[0]
        _, page = self.req("domain", root, host="acme.abc.com")
        self.assertIn("门户域名", page)
        self.assertIn("acme.abc.com", page)
        self.req("company-slug", root, {"slug": "acme-cn"}, 303, host="acme.abc.com")
        self.req("", host="acme-cn.abc.com")                 # 新地址生效
        self.req("", status=404, host="acme.abc.com")         # 旧地址失效
        self.req("company-slug", root, {"slug": "www"}, 400, host="acme-cn.abc.com")  # 保留名
        self.req("domain", "", status=403, host="acme-cn.abc.com")                    # 需登录

    def test_platform_sets_the_subdomain_when_opening_a_company(self):
        root = self.req("login", data={"login": "platform", "password": self.password}, status=303)[0]
        self.req("company", root, {"name": "Acme", "login": "acme", "password": self.password,
                                   "slug": "acme"}, 303)
        self.req("", host="acme.abc.com")
        # 简称重复要整笔回滚：Beta 不能被建出来
        self.req("company", root, {"name": "Beta", "login": "beta", "password": self.password,
                                   "slug": "acme"}, 409)
        with w.database() as db:
            self.assertEqual(db.execute("select count(*) from companies where id>0").fetchone()[0], 1)

    def test_platform_manages_tenant_domains_with_checks(self):
        self.seed()
        with w.database() as db:
            w.add_user(db, "acme", self.password, "admin", 1)
        root = self.req("login", data={"login": "platform", "password": self.password}, status=303)[0]
        acme = self.req("login", data={"login": "acme", "password": self.password}, status=303)[0]
        self.req("portal-slug", "", {"company": "1", "slug": "acme2"}, 403)    # 匿名
        self.req("portal-slug", acme, {"company": "1", "slug": "acme2"}, 403)  # 企业管理员也不能代管
        self.req("portal-slug", root, {"company": "999", "slug": "acme2"}, 404)
        self.req("portal-slug", root, {"company": "1", "slug": "www"}, 400)    # 保留名
        self.req("portal-slug", root, {"company": "1", "slug": "acme2"}, 303)
        with w.database() as db:
            self.assertEqual(domains.slug_of(db, 1), "acme2")
        page = self.req("portal-admin", root)[1]
        self.assertIn("门户域名", page)
        self.assertIn("acme2.abc.com", page)
        # 检测二级域名：未解析 / 已解析但不可访问 / 正常
        with mock.patch.object(domains, "_resolvable_public", lambda h: False):
            self.req("portal-slug-check", root, {"company": "1"}, 400)
        with mock.patch.object(domains, "_resolvable_public", lambda h: True), \
             mock.patch.object(domains, "_probe", lambda h: False):
            self.req("portal-slug-check", root, {"company": "1"}, 400)
        with mock.patch.object(domains, "_resolvable_public", lambda h: True), \
             mock.patch.object(domains, "_probe", lambda h: True):
            self.req("portal-slug-check", root, {"company": "1"}, 303)
        with w.database() as db:
            self.assertTrue(domains.check_of(db, 1, "acme2.abc.com")["ok"])
        # 代管独立域名：添加 / 重复 / 验证 / 移除
        self.req("portal-domain", root, {"company": "1", "domain": "showroom.acme.test"}, 303)
        self.req("portal-domain", root, {"company": "1", "domain": "showroom.acme.test"}, 409)
        with w.database() as db:
            token = domains.token_of(db, 1, "showroom.acme.test")
        self.req("portal-domain-verify", root, {"company": "1", "domain": "showroom.acme.test"}, 400)
        with mock.patch.object(domains, "_resolvable_public", lambda d: True), \
             mock.patch.object(domains, "_fetch", lambda d: token):
            self.req("portal-domain-verify", root, {"company": "1", "domain": "showroom.acme.test"}, 303)
        with w.database() as db:
            self.assertEqual(domains.company_by_domain(db, "showroom.acme.test"), 1)
        self.req("portal-domain-remove", root, {"company": "1", "domain": "showroom.acme.test"}, 303)
        with w.database() as db:
            self.assertEqual(domains.domains_of(db, 1), [])

    def test_custom_domain_flow_over_http(self):
        self.seed()
        with w.database() as db:
            w.add_user(db, "acme", self.password, "admin", 1)
        root = self.req("login", data={"login": "acme", "password": self.password}, status=303)[0]
        self.req("company-domain", root, {"domain": "showroom.acme.test"}, 303, host="acme.abc.com")
        _, page = self.req("domain", root, host="acme.abc.com")
        self.assertIn("showroom.acme.test", page)
        self.assertIn("待验证", page)
        with w.database() as db:
            self.assertIn("showroom.acme.test", {r["domain"] for r in domains.domains_of(db, 1)})
        # 根域下的地址不能当独立域名
        self.req("company-domain", root, {"domain": "acme.abc.com"}, 400, host="acme.abc.com")
        self.req("company-domain-remove", root, {"domain": "showroom.acme.test"}, 303, host="acme.abc.com")
        with w.database() as db:
            self.assertEqual(domains.domains_of(db, 1), [])


def _glb():
    """A minimal valid GLB 2.0 (embedded mesh, no external uri) accepted by library.inspect_file."""
    doc = {"asset": {"version": "2.0"}, "meshes": [{"primitives": []}], "buffers": [{"byteLength": 4}]}
    body = json.dumps(doc, separators=(",", ":")).encode()
    pad = (-len(body)) % 4
    chunk = len(body) + pad
    return (struct.pack("<4sII", b"glTF", 2, 12 + 8 + chunk) + struct.pack("<II", chunk, 0x4E4F534A)
            + body + b" " * pad)


class SandTableConfigTest(unittest.TestCase):
    """沙盘内容状态（预设场景 / 隐藏图层 / 自定义模型素材）的配置校验。"""

    def setUp(self):
        self.base = json.loads((w.ROOT / "standard.json").read_text("utf-8"))

    def check(self, **changes):
        return w.scene.checked_config(json.dumps(dict(self.base, **changes)).encode())

    def test_presets_and_hidden_layers_round_trip(self):
        for preset in ("default", "industry", "green", "custom", "none"):
            cfg, refs = self.check(sandTables={"F6-1": {"preset": preset, "hidden": ["roads", "green"]}})
            self.assertEqual(cfg["sandTables"]["F6-1"], {"preset": preset, "hidden": ["roads", "green"]})
            self.assertEqual(refs, {})
        cfg, refs = self.check(sandTables={"F6-1": {"preset": "green"}})
        self.assertEqual(cfg["sandTables"]["F6-1"]["preset"], "green")

    def test_custom_model_reference(self):
        cfg, refs = self.check(resources={"F6-1": 7}, sandTables={"F6-1": {"preset": "custom"}})
        self.assertEqual(refs, {"F6-1": 7})
        cfg, refs = self.check(resources={"C1-1": 7, "badge": 8})
        self.assertEqual(refs, {"C1-1": 7, "badge": 8})

    def test_invalid_sand_tables_rejected(self):
        for bad in ({"F6-1": {"preset": "desert"}}, {"F6-1": {"hidden": ["roads", "sky"]}},
                    {"F6-1": {"preset": "green", "hidden": "roads"}}, {"F7-1": {"preset": "green"}},
                    {"F6-0": {"preset": "green"}}, {"F6": {"preset": "green"}},
                    {"F6-1": "green"}, "green", [], {"F6-1": {"preset": "green", "hidden": ["roads"] * 6}}):
            with self.assertRaises(w.scene.SceneError, msg=repr(bad)):
                self.check(sandTables=bad)


class SandTableBindingTest(PilotServer):
    """沙盘自定义模型走 resources.F6-1：只允许模型，且只有沙盘席位接受模型。"""

    def test_model_binds_to_sand_table_only(self):
        root = self.login("platform")
        self.request("company", root, {"name": "alpha", "login": "alpha", "password": self.password}, 303)
        a = self.login("alpha")
        self.request("template", root, {"name": "Template", "description": "Example", "source": "standard"}, 303)
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("hall", a, {"template": 1, "name": "Hall"}, 303)
        with w.database() as db:
            aid = w.library.store(db, 1, "sand.glb", "model", "model/gltf-binary", _glb())
        cfg = json.loads((w.ROOT / "standard.json").read_text("utf-8"))

        def bind(ref, rev, status, **extra):
            return self.request("scene/2-config", a, json.dumps(dict(cfg, resources=ref, **extra)).encode(), status, rev=rev)

        bind({"F6-1": aid}, 0, 200, sandTables={"F6-1": {"preset": "custom"}})
        bind({"F5-1": aid}, 1, 400)                                   # 会议桌不是模型席位
        bind({"F6-1": aid}, 1, 400, sandTables={"F6-1": {"preset": "desert"}})
        with w.database() as db:
            slots = [r[0] for r in db.execute("select slot from placements where hall=2 and version='draft'")]
        self.assertIn("F6-1", slots)


class ScreenChannelTest(PilotServer):
    """电视机多频道：D4 屏幕可挂接多个视频，频道素材都写入 placements，非法配置拒绝。"""

    def test_screen_channels_config_and_placements(self):
        root = self.login("platform")
        self.request("company", root, {"name": "alpha", "login": "alpha", "password": self.password}, 303)
        a = self.login("alpha")
        self.request("template", root, {"name": "Template", "description": "Example", "source": "standard"}, 303)
        self.publish_template(root)
        self.request("grant", root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("hall", a, {"template": 1, "name": "Hall"}, 303)
        with w.database() as db:
            v1 = w.library.store(db, 1, "one.mp4", "video", "video/mp4", b"video-one")
            v2 = w.library.store(db, 1, "two.mp4", "video", "video/mp4", b"video-two")
            img = w.library.store(db, 1, "still.png", "image", "image/png", b"png-bytes")
        cfg = json.loads((w.ROOT / "standard.json").read_text("utf-8"))
        body = dict(cfg, resources={"D4-1": v1}, screenChannels={"D4-1": [v1, v2]})
        self.request("scene/2-config", a, json.dumps(body).encode(), 200, rev=0)
        with w.database() as db:
            rows = {r["slot"]: r["asset"] for r in db.execute(
                "select slot,asset from placements where hall=2 and version='draft'")}
            self.assertEqual(rows.get("D4-1"), v1)
            self.assertEqual(rows.get("D4-1#2"), v2)
            draft = json.loads(db.execute("select draft from halls where id=2").fetchone()[0])
            self.assertEqual(draft["screenChannels"]["D4-1"], [v1, v2])
        # 非 D4 展位不能设频道；频道里只能放视频；列表不能为空或重复
        for bad in ({"D4-1": [v1, img]}, {"C1-1": [v1, v2]}, {"D4-1": []}, {"D4-1": [v1, v1]}):
            self.request("scene/2-config", a, json.dumps(dict(cfg, resources={"D4-1": v1}, screenChannels=bad)).encode(),
                         400, rev=1)


class MarketTest(PilotServer):
    """素材市场：外部素材提供者供货、平台审核、企业下载进背包；企业不能上架。"""

    def image(self):
        buf = io.BytesIO()
        Image.new("RGB", (16, 16), (10, 120, 200)).save(buf, "PNG")
        return buf.getvalue()

    def upload(self, who, name, data, mime):
        _, body = self.request("library/upload", who, data, 200,
                               headers={"X-Filename": name, "Content-Type": mime})
        return json.loads(body)["id"]

    def test_provider_supplies_and_tenant_downloads(self):
        root = self.login("platform")
        for name, login in (("Alpha", "alpha"), ("Bravo", "bravo")):
            self.request("company", root, {"name": name, "login": login, "password": self.password}, 303)
        alpha, bravo = self.login("alpha"), self.login("bravo")
        with w.database() as db:
            alpha_id = db.execute("select id from companies where name='Alpha'").fetchone()[0]
            bravo_id = db.execute("select id from companies where name='Bravo'").fetchone()[0]
        # 匿名可读市场首页
        _, page = self.request("market")
        self.assertIn("素材市场", page)
        # 平台官方素材（company 0）：封面图片 + 源模型
        cover = self.upload(root, "cover.png", self.image(), "image/png")
        official = self.upload(root, "official.glb", _glb(), "model/gltf-binary")
        # 提供者自助注册 → 未审核不能登录、不在企业列表
        self.request("market/join", data={"name": "Star Studio", "login": "star",
                                          "password": self.password}, status=200)
        with w.database() as db:
            pid = db.execute("select id from companies where kind='provider'").fetchone()[0]
            self.assertLess(pid, 0)
            self.assertIsNone(db.execute("select 1 from companies where id>0 and name='Star Studio'").fetchone())
        self.request("login", data={"login": "star", "password": self.password}, status=401)
        self.request("market/provider", root, {"company": pid, "action": "approve"}, 303)
        star = self.login("star")
        # 上架页：既可从素材库选，也可直接上传（同源脚本可访问）
        _, me = self.request("market/me", star)
        self.assertIn('data-upload-target="asset"', me)
        self.assertIn("/upload.js", me)
        self.request("market/upload.js", star)
        # 提供者上传自己的素材并上架 → 待审核，且不出现在目录里
        pfile = self.upload(star, "supplier.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", star, {"category": "wall", "title": "模块化展墙",
                                             "asset": pfile, "cover": "0", "license": "free"}, 303)
        with w.database() as db:
            item = db.execute("select id,status,company,author from market_items order by id desc").fetchone()
        self.assertEqual(item["status"], "pending")
        self.assertEqual(item["company"], pid)
        self.assertNotIn("模块化展墙", self.request("market")[1])
        # 平台审核通过 → 公开可见，可单独预览
        self.request("market/item-action", root, {"item": item["id"], "action": "publish"}, 303)
        self.assertIn("模块化展墙", self.request("market")[1])
        self.assertIn("模块化展墙", self.request(f"market/item/{item['id']}")[1])
        self.request(f"market/view/{item['id']}")                       # 单件 3D 预览页
        _, view = self.request(f"market/view/{item['id']}")
        self.assertIn("hallState", view)                               # 真正进了 3D 引擎页，而不是 404
        self.request(f"media/{pfile}")                                 # 匿名也能取：公开市场条目的源文件
        # 企业下载 → 进背包 + 计入素材库配额
        self.request("market/download", alpha, {"item": item["id"]}, 303)
        with w.database() as db:
            got = db.execute("select asset from market_downloads where item=? and company=?",
                             (item["id"], alpha_id)).fetchone()
            copied = db.execute("select company from media where id=?", (got["asset"],)).fetchone()[0]
        self.assertEqual(copied, alpha_id)
        self.assertIn("模块化展墙", self.request("market/pack", alpha)[1])
        # 官方条目（平台 company 0）也能下架给企业
        self.request("market/publish", root, {"category": "style", "title": "官方造型墙",
                                              "asset": official, "cover": cover, "license": "free",
                                              "action": "live"}, 303)
        self.assertIn("官方造型墙", self.request("market")[1])
        # 套餐：试用版不含市场下载；套餐类型必须匹配
        self.request("assign-plan", root, {"company": bravo_id, "code": "trial"}, 303)
        self.request("market/download", bravo, {"item": item["id"]}, 403)
        self.request("assign-plan", root, {"company": alpha_id, "code": "provider_free"}, 400)

    def test_provider_is_kept_out_of_the_enterprise_workbench(self):
        root = self.login("platform")
        self.request("market/join", data={"name": "Studio", "login": "studio",
                                          "password": self.password}, status=200)
        with w.database() as db:
            pid = db.execute("select id from companies where kind='provider'").fetchone()[0]
        self.request("market/provider", root, {"company": pid, "action": "approve"}, 303)
        studio = self.login("studio")
        self.request("workbench", studio, status=302)                    # 提供者被送回市场
        self.request("hall", studio, {"name": "不该出现", "template": 1}, 403)
        self.request("market/me", studio)                                # 提供者中心可用


    def test_authorised_item_uses_a_white_list(self):
        root = self.login("platform")
        for name, login in (("Alpha", "alpha"), ("Bravo", "bravo")):
            self.request("company", root, {"name": name, "login": login, "password": self.password}, 303)
        alpha, bravo = self.login("alpha"), self.login("bravo")
        with w.database() as db:
            bravo_id = db.execute("select id from companies where name='Bravo'").fetchone()[0]
        asset = self.upload(root, "auth.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "wall", "title": "授权展墙", "asset": asset,
                                              "cover": "0", "license": "authorized", "action": "live"}, 303)
        with w.database() as db:
            item = db.execute("select id from market_items where title='授权展墙'").fetchone()[0]
        # 不在白名单：下载被拒；后台能看到白名单编辑区
        self.request("market/download", bravo, {"item": item}, 403)
        admin = self.request("market/admin", root)[1]
        self.assertIn("授权白名单", admin)
        self.assertIn("尚未授权任何企业", admin)
        # 加入白名单后可下载；后台显示该企业
        self.request("market/grant", root, {"item": item, "company": bravo_id, "action": "add"}, 303)
        self.request("market/download", bravo, {"item": item}, 303)
        self.assertIn("Bravo", self.request("market/admin", root)[1])
        # 移除后又被拒
        self.request("market/grant", root, {"item": item, "company": bravo_id, "action": "remove"}, 303)
        self.request("market/download", bravo, {"item": item}, 403)
        # 只有平台能改白名单
        self.request("market/grant", alpha, {"item": item, "company": bravo_id, "action": "add"}, 403)
        # 免费条目不会出现白名单编辑区
        free = self.upload(root, "free.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "style", "title": "免费造型", "asset": free,
                                              "cover": "0", "license": "free", "action": "live"}, 303)
        with w.database() as db:
            free_item = db.execute("select id from market_items where title='免费造型'").fetchone()[0]
        self.request("market/download", bravo, {"item": free_item}, 303)


    def test_place_item_into_my_hall(self):
        root = self.login("platform")
        with w.database() as db:
            db.execute("insert into companies(id,name,enabled) values(1,'Alpha',1)")
            db.execute("insert into companies(id,name,enabled) values(2,'Bravo',1)")
            w.add_user(db, "alpha", self.password, "admin", 1)
            w.add_user(db, "bravo", self.password, "admin", 2)
            w.points.add(db, 1, 500, "adjust", "test")
            w.points.add(db, 2, 500, "adjust", "test")
            db.execute("insert into templates(id,name,description,config) values(1,'T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(7,1,1,'Alpha Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(7,3,3,'{}')")
        alpha, bravo = self.login("alpha"), self.login("bravo")
        asset = self.upload(root, "place.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "character", "title": "放入用模型", "asset": asset,
                                              "cover": "0", "license": "free", "action": "live"}, 303)
        with w.database() as db:
            item = db.execute("select id from market_items where title='放入用模型'").fetchone()[0]
        # 企业管理员在条目页能看到「放入我的展厅」，放入后草稿写入 + revision +1
        self.assertIn("放入我的展厅", self.request(f"market/item/{item}", alpha)[1])
        self.request("market/place", alpha, {"item": item, "hall": 7, "uid": "C1-1"}, 303)
        with w.database() as db:
            cfg = json.loads(db.execute("select draft from halls where id=7").fetchone()[0])
            rev = db.execute("select revision from hall_state where hall=7").fetchone()[0]
            pack = db.execute("select asset from market_downloads where item=? and company=1", (item,)).fetchone()
        self.assertEqual(rev, 4)                                   # 编辑器的 If-Match 语义：+1
        self.assertEqual(cfg["resources"]["C1-1"], pack["asset"])
        # 别人的展厅 / 非法部件位 / 无权限 都被挡
        self.request("market/place", alpha, {"item": item, "hall": 8, "uid": "C1-1"}, 404)
        self.request("market/place", alpha, {"item": item, "hall": 7, "uid": "bad"}, 400)
        self.request("market/place", bravo, {"item": item, "hall": 7, "uid": "C1-1"}, 404)
        self.request("market/place", root, {"item": item, "hall": 7, "uid": "C1-1"}, 403)


    def test_new_version_notice_in_the_pack(self):
        root = self.login("platform")
        with w.database() as db:
            db.execute("insert into companies(id,name,enabled) values(1,'Alpha',1)")
            w.add_user(db, "alpha", self.password, "admin", 1)
            w.points.add(db, 1, 500, "adjust", "test")
        alpha = self.login("alpha")
        asset = self.upload(root, "v.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "wall", "title": "会迭代的模型", "asset": asset,
                                              "cover": "0", "license": "free", "action": "live"}, 303)
        with w.database() as db:
            item = db.execute("select id from market_items where title='会迭代的模型'").fetchone()[0]
            self.assertEqual(db.execute("select version from market_items where id=?", (item,)).fetchone()[0], 1)
        self.request("market/download", alpha, {"item": item}, 303)
        self.assertNotIn("有新版本", self.request("market/pack", alpha)[1])
        # 发新版 → 背包出现提示与一键更新
        self.request("market/item-action", root, {"item": item, "action": "bump"}, 303)
        pack = self.request("market/pack", alpha)[1]
        self.assertIn("有新版本 V2", pack)
        self.assertIn("更新到最新版", pack)
        # 一键更新后提示消失，下载记录里的版本跟上
        self.request("market/download", alpha, {"item": item}, 303)
        self.assertNotIn("有新版本", self.request("market/pack", alpha)[1])
        with w.database() as db:
            rev = db.execute("select rev from market_downloads where item=? and company=1", (item,)).fetchone()[0]
        self.assertEqual(rev, 2)
        # 非作者/非平台不能发新版
        self.request("market/item-action", alpha, {"item": item, "action": "bump"}, 403)


    def test_enterprises_rate_downloaded_items(self):
        root = self.login("platform")
        for name, login in (("Alpha", "alpha"), ("Bravo", "bravo")):
            self.request("company", root, {"name": name, "login": login, "password": self.password}, 303)
        alpha, bravo = self.login("alpha"), self.login("bravo")
        asset = self.upload(root, "rated.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "style", "title": "可评分造型", "asset": asset,
                                              "cover": "0", "license": "free", "action": "live"}, 303)
        with w.database() as db:
            item = db.execute("select id from market_items where title='可评分造型'").fetchone()[0]
        # 未下载 / 未登录 / 平台账号 都不能评分
        self.request("market/rate", alpha, {"item": item, "stars": 5}, 403)
        self.request("market/rate", data={"item": item, "stars": 5}, status=403)
        self.request("market/rate", root, {"item": item, "stars": 5}, 403)
        self.assertIn("尚无评分", self.request(f"market/item/{item}")[1])
        # 企业的详情页此时没有打分按钮（要下载之后才有）
        self.assertNotIn("value=\"4\"", self.request(f"market/item/{item}", alpha)[1])
        self.request("market/download", alpha, {"item": item}, 303)
        self.request("market/download", bravo, {"item": item}, 303)
        self.request("market/rate", alpha, {"item": item, "stars": 4}, 303)
        self.request("market/rate", bravo, {"item": item, "stars": 2}, 303)
        with w.database() as db:
            avg, n = db.execute("select avg(stars),count(*) from market_ratings where item=?", (item,)).fetchone()
        self.assertEqual((round(avg, 1), n), (3.0, 2))
        detail = self.request(f"market/item/{item}")[1]
        self.assertIn("3.0", detail)
        self.assertIn("★", detail)
        self.assertIn("你已评 4 星", self.request(f"market/item/{item}", alpha)[1])
        # 非法星级被拒；重新打分覆盖旧票
        self.request("market/rate", alpha, {"item": item, "stars": 0}, 400)
        self.request("market/rate", alpha, {"item": item, "stars": 6}, 400)
        self.request("market/rate", alpha, {"item": item, "stars": 1}, 303)
        with w.database() as db:
            self.assertEqual(db.execute("select avg(stars) from market_ratings where item=?",
                                        (item,)).fetchone()[0], 1.5)
        # 排序控件：默认热门，可切评分/最新/标题
        home = self.request("market")[1]
        self.assertIn("评分最高", home)
        self.assertIn("1.5", home)
        self.assertIn("最新上架", self.request("market?s=new")[1])
        self.assertIn("标题", self.request("market?s=name")[1])


    def test_market_item_english_fields(self):
        """市场条目支持英文字段：英文模式显示英文，中文模式显示中文。"""
        root = self.login("platform")
        asset = self.upload(root, "en.glb", _glb(), "model/gltf-binary")
        self.request("market/publish", root, {"category": "style", "title": "双语条目",
                                              "title_en": "Bilingual item", "summary": "中文简介",
                                              "summary_en": "English summary", "tags": "测试",
                                              "tags_en": "test", "asset": asset, "cover": "0",
                                              "license": "free", "action": "live"}, 303)
        with w.database() as db:
            row = db.execute("""select id,title,title_en,summary,summary_en,tags,tags_en
                                 from market_items order by id desc limit 1""").fetchone()
        self.assertEqual(row["title_en"], "Bilingual item")
        self.assertEqual(row["summary_en"], "English summary")
        self.assertEqual(row["tags_en"], "test")
        # 英文模式取英文、中文模式取中文
        self.assertIn("Bilingual item", self.request("market", "", headers={"Cookie": "lang=en"})[1])
        self.assertNotIn("Bilingual item", self.request("market")[1])
        self.assertIn("双语条目", self.request("market")[1])
        en_item = self.request(f"market/item/{row['id']}", "", headers={"Cookie": "lang=en"})[1]
        self.assertIn("English summary", en_item)
        self.assertNotIn("中文简介", en_item)
        zh_item = self.request(f"market/item/{row['id']}")[1]
        self.assertIn("中文简介", zh_item)
        self.assertNotIn("English summary", zh_item)


class PointsTest(PilotServer):
    """积分：新企业赠送、价目可改、扣分与流水、余额不足拒绝、提供者收益、平台调整。"""

    def test_points_wallet_charges_and_rewards(self):
        root = self.login("platform")
        # 新开通企业赠送起始积分
        self.request("company", root, {"name": "Alpha", "login": "alpha", "password": self.password}, 303)
        with w.database() as db:
            cid = db.execute("select id from companies where name='Alpha'").fetchone()[0]
            self.assertEqual(w.points.balance(db, cid), w.points.START)
        alpha = self.login("alpha")
        page = self.request("points", alpha)[1]
        self.assertIn("我的积分", page)
        self.assertIn("服务价目", page)
        self.request("points", "", status=403)                              # 匿名不能看
        # 价目：把「首次下载市场素材」改贵，余额不足时拒绝并提示
        self.request("points-admin", root, {"action": "service", "code": "market",
                                           "name": "首次下载市场素材", "cost": "60", "enabled": "1"}, 303)
        with w.database() as db:
            self.assertEqual(w.points.cost(db, "market"), 60)
            with self.assertRaises(w.points.PointError) as caught:
                w.points.charge(db, cid, "market", "alpha", "too expensive")
            self.assertEqual(caught.exception.status, 403)
            self.assertIn("积分不足", str(caught.exception))
        # 平台发放 → 扣分 → 流水
        self.request("points-admin", root, {"action": "adjust", "company": str(cid),
                                            "delta": "500", "note": "测试发放"}, 303)
        with w.database() as db:
            self.assertEqual(w.points.balance(db, cid), 550)
            w.points.charge(db, cid, "market", "alpha", "买一件")
            self.assertEqual(w.points.balance(db, cid), 490)
            self.assertEqual(int(w.points.log(db, cid)[0]["delta"]), -60)
        # 平台扣除不能扣成负数；普通企业账号不能调整
        with w.database() as db:
            with self.assertRaises(w.points.PointError):
                w.points.adjust(db, {"role": "admin", "login": "alpha", "company": cid}, cid, 10)
        self.request("points-admin", root, {"action": "adjust", "company": str(cid),
                                            "delta": "-600", "note": "超扣"}, 409)
        # 提供者收益：条目被首次下载给提供者加分
        with w.database() as db:
            w.points.add(db, -1, 0, "adjust", "test")                       # 建一个提供者钱包
            w.points.reward(db, -1, "market_reward", "alpha", "条目被下载")
            self.assertEqual(w.points.balance(db, -1), w.points.cost(db, "market_reward"))
        # 服务单价填 0 ＝ 免费：余额为 0 也能消费
        self.request("points-admin", root, {"action": "service", "code": "offline",
                                           "name": "离线打包下载", "cost": "0", "enabled": "1"}, 303)
        with w.database() as db:
            self.assertEqual(w.points.cost(db, "offline"), 0)
            w.points.charge(db, cid, "offline", "alpha")                    # 不抛错
        # 中文/英文都能显示积分管理
        _, admin = self.request("workbench", root)
        self.assertIn("积分管理", admin)
        _, en = self.request("workbench", root, headers={"Cookie": "lang=en; " + root})
        self.assertIn("Points admin", en)


class PresentTest(PilotServer):
    """一端控多端演示：后台页、前 3 次免费、之后扣分、控制/客户页、机位同步、结束。"""

    def setUp(self):
        super().setUp()
        with w.database() as db:
            db.execute("insert into companies(id,name,enabled) values(1,'Alpha',1)")
            db.execute("insert into companies(id,name,enabled) values(2,'Beta',1)")
            db.execute("insert into templates(id,name,description,config) values(1,'T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(7,1,1,'Alpha Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(7,1,1,'{}')")
            w.add_user(db, "alpha", self.password, "admin", 1)
            w.add_user(db, "bravo", self.password, "admin", 2)
            w.points.add(db, 1, 500, "adjust", "test")
            w.points.add(db, 2, 500, "adjust", "test")
            db.execute("insert into halls(id,company,template,name,draft) values(8,2,1,'Beta Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(8,1,1,'{}')")

    def test_present_free_trials_points_pages_and_sync(self):
        alpha = self.login("alpha")
        # 后台页只给企业管理员；匿名不行
        self.request("present", "", status=403)
        page = self.request("present", alpha)[1]
        self.assertIn("开始一场演示", page)
        self.assertIn("免费体验剩余", page)
        self.assertIn("一端控多端演示", page)
        with w.database() as db:
            self.assertEqual(w.present.free_left(db, 1), w.present.FREE)
        # 前 3 次免费体验
        for _ in range(3):
            self.request("present-start", alpha, {"hall": "7"}, status=303)
        with w.database() as db:
            rows = db.execute("select code,charged from present_sessions where company=1 order by id").fetchall()
            self.assertEqual(len(rows), 3)
            self.assertEqual([int(r["charged"]) for r in rows], [0, 0, 0])
            self.assertEqual(w.present.free_left(db, 1), 0)
            code = rows[0]["code"]
        # 控制页：本企业可开、别家企业 404、匿名 403
        self.request(f"present/control/{code}", alpha)
        self.request(f"present/control/{code}", self.login("bravo"), status=404)
        self.request(f"present/control/{code}", "", status=403)
        # 客户页与场景页匿名可读；场景页带上外部机位接口
        view = self.request(f"present/view/{code}")[1]
        self.assertIn(f'portal/scene/{code}', view)
        self.assertIn("/present/client.js", view)
        scene_body = self.request(f"portal/scene/{code}")[1]
        self.assertIn("ShowroomCam", scene_body)
        # 上传机位 → 客户端轮询读到 revision 与 state（只在变化时更新）
        self.request("present/state", alpha, {"code": code, "p": "1,2,3", "t": "0,1,0", "f": "42"})
        state = json.loads(self.request(f"present/state/{code}")[1])
        self.assertFalse(state["end"])
        self.assertEqual(state["rev"], 1)
        self.assertEqual(state["state"]["p"], [1.0, 2.0, 3.0])
        self.assertEqual(state["state"]["f"], 42.0)
        self.assertNotIn("state", json.loads(self.request(f"present/state/{code}?since=1")[1]))
        # 数字人状态：控制端上报后，客户端也拿得到（副屏数字人会跟着走 / 跟着讲）
        self.request("present/state", alpha, {"code": code, "p": "1,2,3", "t": "0,1,0", "f": "42",
                                              "g": json.dumps({"on": 1, "x": 3, "z": -2, "y": 0.5,
                                                               "fx": 0.5, "fz": 0.9, "m": "walk", "s": 0.6})})
        guide = json.loads(self.request(f"present/state/{code}")[1])["state"]["g"]
        self.assertEqual((guide["on"], guide["x"], guide["z"], guide["m"]), (1, 3.0, -2.0, "walk"))
        self.assertEqual((guide["y"], guide["s"]), (0.5, 0.6))
        # 坏的数字人数据不会报错，只是被丢掉（不污染状态）
        self.request("present/state", alpha, {"code": code, "p": "1,2,3", "t": "0,1,0", "g": "not-json"})
        self.assertNotIn("g", json.loads(self.request(f"present/state/{code}")[1])["state"])
        # 只有控制端能上传：别家企业 404、匿名 403、坏数据 400
        self.request("present/state", self.login("bravo"),
                     {"code": code, "p": "1,2,3", "t": "0,1,0"}, status=404)
        self.request("present/state", "", {"code": code, "p": "1,2,3", "t": "0,1,0"}, status=403)
        self.request("present/state", alpha, {"code": code, "p": "bad", "t": "0,1,0"}, status=400)
        # 第 4 次开始收费（默认 20）
        with w.database() as db:
            before = w.points.balance(db, 1)
            price = w.points.cost(db, "present")
        self.request("present-start", alpha, {"hall": "7"}, status=303)
        with w.database() as db:
            self.assertEqual(w.points.balance(db, 1), before - price)
            row = db.execute("select charged from present_sessions where company=1 order by id desc limit 1").fetchone()
            self.assertEqual(int(row["charged"]), price)
        # 单价调高到余额不足 → 直接拒绝（不会扣成负数）
        admin = self.login("platform")
        self.request("points-admin", admin, {"action": "service", "code": "present",
                                             "name": "一端控多端演示（超出免费次数）",
                                             "cost": "500", "enabled": "1"}, status=303)
        self.request("present-start", alpha, {"hall": "7"}, status=403)
        self.request("points-admin", admin, {"action": "service", "code": "present",
                                             "name": "一端控多端演示（超出免费次数）",
                                             "cost": "20", "enabled": "1"}, status=303)
        # 结束演示：客户页显示已结束、场景页 410、轮询 end、只有本企业管理员能结束
        self.request("present-stop", alpha, {"code": code}, status=303)
        ended_view = self.request(f"present/view/{code}")[1]
        self.assertIn("演示已结束", ended_view)
        self.assertNotIn("presentFrame", ended_view)
        self.request(f"portal/scene/{code}", status=410)
        self.assertTrue(json.loads(self.request(f"present/state/{code}")[1])["end"])
        self.request("present-stop", "", {"code": code}, status=403)
        # 平台后台能一眼看到演示总览
        self.assertIn("一端控多端演示", self.request("workbench", admin)[1])


class TtsTest(PilotServer):
    """可选在线语音（edge-tts）：清单/开关/回落；缺依赖或未启用时都不报错。"""

    def test_voice_catalog(self):
        import settings as st
        info = tts.catalog()
        self.assertEqual(len(info["voices"]), 8)
        self.assertIn(info["default"], {v["name"] for v in info["voices"]})
        self.assertEqual({v["gender"] for v in info["voices"]}, {"male", "female"})
        self.assertTrue({"晓晓", "云希", "云健"} <= {v["label"] for v in info["voices"]})
        self.assertEqual(tts.clean_text("x" * 5000), "x" * tts.MAX_CHARS)   # 限长，防滥用
        self.assertEqual(tts._signed(10, "%"), "+10%")
        self.assertEqual(tts._signed(-5, "Hz"), "-5Hz")
        self.assertEqual(st.DEFAULTS["tts"]["enabled"], "0")               # 默认关闭

    def test_invoices_are_anonymous_and_gated(self):
        # 清单可匿名读取（含可用性），合成默认关闭 → 503，前端自动回退本机语音
        _, body = self.request("tts/voices", headers={"Accept": "application/json"})
        info = json.loads(body)
        self.assertEqual(len(info["voices"]), 8)
        self.assertFalse(info["enabled"])
        self.request("tts", data=json.dumps({"text": "你好"}).encode(), status=503,
                     headers={"Content-Type": "application/json"})

    def test_bad_payload_is_rejected(self):
        old = dict(w._SETTINGS.get("tts") or {})
        w._SETTINGS["tts"] = dict(old, enabled="1")
        self.addCleanup(lambda: w._SETTINGS.__setitem__("tts", old))
        self.request("tts", data=b"not json", status=400, headers={"Content-Type": "application/json"})


    def test_breaker_cools_down_after_repeated_failures(self):
        tts._BREAK[0], tts._BREAK[1] = 0.0, 0
        self.addCleanup(lambda: (tts._BREAK.__setitem__(0, 0.0), tts._BREAK.__setitem__(1, 0)))
        self.assertFalse(tts.breaker_open())
        for _ in range(3):
            tts.note_failure()
        self.assertTrue(tts.breaker_open())        # 连续失败就熔断，请求直接回退本机语音
        tts.note_success()
        self.assertEqual(tts._BREAK[1], 0)


class PackageTest(PilotServer):
    """高级会员增值服务：把已发布展厅打包成离线本机展示包。"""

    def setUp(self):
        super().setUp()
        with w.database() as db:
            db.execute("insert into companies(id,name,enabled) values(1,'Alpha',1)")
            db.execute("insert into companies(id,name,enabled) values(2,'Beta',1)")
            db.execute("insert into templates(id,name,description,config) values(1,'T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(7,1,1,'Alpha Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(7,1,1,'{}')")
            self.media = w.library.store(db, 1, "p.png", "image", "image/png",
                                         b"\x89PNG\r\n\x1a\n" + b"x" * 40)
            w.library.place(db, 7, "live", "D1-1", self.media)
            w.add_user(db, "alpha", self.password, "admin", 1)
            w.add_user(db, "bravo", self.password, "admin", 2)
            w.points.add(db, 1, 500, "adjust", "test", "测试用积分")
            w.points.add(db, 2, 500, "adjust", "test", "测试用积分")
            db.execute("insert into halls(id,company,template,name,draft) values(8,2,1,'Beta Hall','{}')")
            db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(8,1,1,'{}')")

    def test_offline_package_follows_the_plan_feature(self):
        self.request("export/hall/7", status=403)              # 匿名不能下载
        alpha = self.login("alpha")
        self.assertIn("下载离线包", self.request("workbench", alpha)[1])   # 未分配套餐 = 不受限
        body = self.request("export/hall/7", alpha, binary=True)[1]
        self.assertTrue(body.startswith(b"PK"), body[:8])
        with zipfile.ZipFile(io.BytesIO(body)) as bundle:
            names = set(bundle.namelist())
            index = bundle.read("index.html").decode()
        for name in ("index.html", "start.py", "启动.bat", "start.sh", "README.txt",
                     f"media/{self.media}", "assets/ktx2/build/three.module.js",
                     "assets/ktx2/build/three-bridge.js"):          # 服务端生成的桥接文件必须一起打包
            self.assertIn(name, names)
        self.assertIn("本机展示", index)
        self.assertNotIn("返回门户", index)
        self.assertNotIn("/workbench", index)
        # 双击打开也要能用：资源前缀是随包相对路径，不能残留 ../assets/ 或绝对 /media/
        self.assertNotIn("../assets/", index)
        self.assertNotIn("/media/", index)
        self.assertIn("'assets/ktx2/", index)
        self.assertNotIn("/lang.js", index)
        self.assertNotIn("/manifest.webmanifest", index)
        # 别家企业 / 平台账号 / 基础版套餐都不能下载
        self.request("export/hall/7", self.login("bravo"), status=404)
        self.request("export/hall/8", alpha, status=404)
        self.request("export/hall/7", self.login("platform"), status=403)
        with w.database() as db:
            plans.assign(db, 1, "basic")
        self.request("export/hall/7", alpha, status=403)
        with w.database() as db:
            plans.assign(db, 1, "pro")
        self.assertTrue(self.request("export/hall/7", alpha, binary=True)[1].startswith(b"PK"))

    def test_package_application_is_recorded_and_decided(self):
        alpha = self.login("alpha")
        page = self.request("workbench", alpha)[1]
        self.assertIn("增值服务 · 展厅离线打包", page)
        self.assertIn("提交申请", page)
        self.request("package-apply", "", {"note": "x"}, 403)              # 匿名不能申请
        self.request("package-apply", alpha, {"note": "x" * 501}, 400)     # 说明过长
        self.request("package-apply", alpha, {"note": "希望年底前交付离线包"}, 303)
        page = self.request("workbench", alpha)[1]
        self.assertIn("待平台审批", page)
        # 平台审批：企业账号不能决定，非法输入被拒
        root = self.login("platform")
        admin = self.request("workbench", root)[1]
        self.assertIn("离线打包申请", admin)
        self.assertIn("Alpha", admin)
        self.request("package-decide", alpha, {"id": "1", "status": "approved"}, 403)
        self.request("package-decide", root, {"id": "999", "status": "approved"}, 404)
        self.request("package-decide", root, {"id": "1", "status": "bogus"}, 400)
        self.request("package-decide", root, {"id": "1", "status": "approved",
                                              "decision": "同意，年底前安排"}, 303)
        page = self.request("workbench", alpha)[1]
        self.assertIn("平台已通过", page)
        self.assertIn("同意，年底前安排", page)
        with w.database() as db:
            self.assertEqual(db.execute("select status from package_requests where company=1").fetchone()[0],
                             "approved")
            actions = {r[0] for r in db.execute("select action from operations where action like ?", ("%离线打包%",))}
        self.assertIn("申请离线打包", actions)
        self.assertIn("审批离线打包", actions)
        # 审批只留痕：基础版仍然不能下载
        with w.database() as db:
            plans.assign(db, 1, "basic")
        self.request("export/hall/7", alpha, status=403)


    def test_device_preview_page_is_tenant_scoped(self):
        """设备预览：手机（安卓/苹果）× 横竖屏、iPad 横竖屏、桌面窗口，各自带小图标切换。"""
        alpha = self.login("alpha")
        self.assertIn("/preview/7", self.request("workbench", alpha)[1])
        _, page = self.request("preview/7", alpha)
        self.assertIn("手机 / iPad 预览", page)
        marks = ('data-device="phone"', 'data-device="tablet"', 'data-device="desktop"',
                 'data-os="android"', 'data-os="ios"',
                 'data-orient="portrait"', 'data-orient="landscape"',
                 'dev-winbar', 'dev-notch', 'dev-hole', 'dev-hbar',
                 'device=phone&pr=2&guest=1')
        for mark in marks:
            self.assertIn(mark, page)
        # 企业管理员预览的是当前草稿（发布后客户看到的就是它），并带草稿修订号做自动同步
        self.assertIn('<iframe id="devIframe" src="/scene/7-preview?device=phone&pr=2&guest=1&r=', page)
        self.assertIn('id="devStage" data-hall="7" data-rev=', page)
        self.assertIn('id="devSync"', page)
        self.assertIn("id=\"devReload\"", page)
        _, appjs = self.request("app.js", alpha)          # 自动同步逻辑在 /app.js 里
        self.assertIn("'/preview/'+hid+'-rev'", appjs)    # 轮询草稿修订号
        self.assertIn("devSync", appjs)
        self.assertIn("rev", json.loads(self.request("preview/7-rev", alpha)[1]))
        self.request("preview/7-rev", self.login("bravo"), status=404)
        self.assertEqual(page.count("data-for="), 3)      # 手机 / iPad / 桌面 各一组小图标
        self.request("preview/7", "", status=403)
        self.request("preview/7", self.login("bravo"), status=403)
        # 预览 iframe 会带 ?device=&pr=：展厅路由不能被 404
        _, scene = self.request("scene/7-live?device=phone&pr=2", alpha)
        self.assertIn("hallState", scene)
        # 访客页：右侧小三角 + 展开的横向工具条（风格 / 灯光 / 画质）
        for mark in ('id="visToolsBtn"', 'id="visTools"', "__visTools", "#visToolsBtn",
                     "vtGroup", "vtParent", "vtKids", "vtChip", "#themes .theme",
                     "[data-lp]", "qualityGroup", "brandMobile",
                     "#mZones{display:none!important}"):
            self.assertIn(mark, scene)
        self.assertNotIn('data-lang-toggle', scene)          # 访客页不显示语言切换
        self.assertNotIn("\\u6027\\u80fd", scene)             # 「性能」这一组整组去掉
        # 设计室不受影响：有小三角的反面 —— 仍然有语言切换与部件面板
        _, edit = self.request("scene/7-edit", alpha)
        self.assertNotIn('id="visToolsBtn"', edit)
        self.assertIn('data-lang-toggle', edit)
        # 编辑器「布置素材」面板：既要能选素材库，也要能直接从本地上传
        self.assertIn('id="resourceFile"', edit)
        self.assertIn('id="resourceUpload"', edit)
        self.assertIn("直接上传", edit)


class SeoTest(PortalSeedMixin, PilotServer):
    """SEO：标题与描述、canonical、结构化数据、robots.txt、sitemap.xml。"""

    def test_portal_pages_have_titles_descriptions_and_jsonld(self):
        self.seed_portal()
        _, home = self.request("portal", "")
        self.assertIn("<title>", home)
        self.assertIn('name="description"', home)
        self.assertIn('rel="canonical"', home)
        self.assertIn("application/ld+json", home)
        self.assertIn('"@type":"WebSite"', home)
        _, category = self.request("portal/c/robot", "")
        self.assertIn('"@type":"CollectionPage"', category)
        self.assertIn("/portal/company/1", category)
        _, company = self.request("portal/company/1?full=1", "")
        self.assertIn('"@type":"Organization"', company)
        self.assertIn('"telephone":"0755"', company)
        self.assertIn('"@type":"ItemList"', company)
        self.assertIn('property="og:image"', home)
        self.assertIn('/portal/share/portal.png', home)
        self.assertIn('name="twitter:card" content="summary_large_image"', home)
        self.assertIn('/portal/share/category/robot.png', category)
        self.assertIn('/portal/share/solution/1.png', self.request("portal/solution/1", "")[1])
        self.assertIn('/portal/share/company/1.png', company)
        self.assertIn('/portal/share/wall.png', self.request("portal/wall", "")[1])
        tour = self.request("portal/tour/robot", "")[1]
        self.assertIn('"@type":"CollectionPage"', tour)
        self.assertIn("/portal/company/1", tour)
        self.assertIn('/portal/share/category/robot.png', tour)   # 漫游沿用分类分享图
        self.assertIn('name="twitter:card" content="summary_large_image"', tour)
        self.assertIn('rel="canonical"', tour)
        self.assertNotIn("application/ld+json", self.request("portal/company/2", status=404)[1])

    def test_search_results_and_workbench_are_noindex(self):
        self.seed_portal()
        self.assertIn('content="noindex,follow"', self.request("portal/c/robot?q=x", "")[1])
        self.assertNotIn("noindex", self.request("portal/c/robot", "")[1])
        self.assertIn("noindex,nofollow", self.request("workbench")[1])          # 工作台登录页
        root = self.login("platform")
        self.assertIn("noindex,nofollow", self.request("portal-admin", root)[1])
        self.assertIn("noindex,nofollow", self.request("domain", self.login("boss"))[1])

    def test_robots_txt_by_host(self):
        self.seed_portal()
        _, platform = self.request("robots.txt")
        self.assertIn("Disallow: /", platform)
        self.assertNotIn("Allow: /", platform)
        with mock.patch.object(w, "BASE_DOMAIN", "abc.com"):
            self.server.external_origin = "https://3d.abc.com"
            _, portal = self.request("robots.txt", "", headers={"Host": "abc.com"})
        self.assertIn("Allow: /", portal)
        self.assertIn("Disallow: /portal-admin", portal)
        self.assertIn("Disallow: /workbench", portal)
        self.assertIn("Disallow: /media/", portal)
        self.assertIn("Disallow: /portal/tour.js", portal)

    def test_sitemap_lists_every_public_page(self):
        self.seed_portal()
        with w.database() as db:
            portal.save_solution(db, "备件服务", 1)          # 没有公开企业的解决方案不进 sitemap
        _, xml = self.request("sitemap.xml", "")
        self.assertIn("<urlset", xml)
        self.assertIn("/portal</loc>", xml)
        self.assertIn("/portal/c/robot</loc>", xml)
        self.assertIn("/portal/tour/robot</loc>", xml)
        self.assertIn("/portal/solution/1</loc>", xml)
        self.assertNotIn("/portal/solution/2</loc>", xml)
        self.assertIn("/portal/company/1</loc>", xml)
        self.assertIn("/portal/hall/9</loc>", xml)
        self.assertNotIn("/portal/hall/10</loc>", xml)      # 未发布到门户
        self.assertNotIn("/portal/company/2</loc>", xml)    # 未公开企业

    def test_sitemap_uses_the_portal_base_domain(self):
        self.seed_portal()
        with mock.patch.object(w, "BASE_DOMAIN", "abc.com"):
            self.server.external_origin = "https://3d.abc.com"
            headers = {"Host": "abc.com"}
            _, xml = self.request("sitemap.xml", "", headers=headers)
            _, robots = self.request("robots.txt", "", headers=headers)
        self.assertIn("https://abc.com/portal</loc>", xml)
        self.assertIn("Sitemap: https://abc.com/sitemap.xml", robots)


class MetricsModelTest(unittest.TestCase):
    """访问统计的聚合、爬虫过滤与清理。"""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "metrics.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()

    def test_records_aggregate_per_day(self):
        with w.database() as db:
            for _ in range(3):
                metrics.record(db, "portal")
            metrics.record(db, "company", 7)
            metrics.record(db, "hall", 9)
            metrics.record(db, "tour", "robot")
            self.assertEqual(metrics.totals(db, 30),
                             {"portal": 3, "category": 0, "tour": 1, "solution": 0, "company": 1,
                              "hall": 1, "wall": 0})
            self.assertEqual(metrics.top(db, "hall")[0]["target"], "9")
            self.assertEqual(metrics.top(db, "tour")[0]["target"], "robot")
            with self.assertRaises(ValueError):
                metrics.record(db, "bogus")

    def test_bot_filter(self):
        self.assertTrue(metrics.is_bot("Mozilla/5.0 (compatible; Googlebot/2.1)"))
        self.assertTrue(metrics.is_bot("curl/8.0"))
        self.assertFalse(metrics.is_bot("Mozilla/5.0 (iPhone; CPU iPhone OS 17_0)"))
        self.assertFalse(metrics.is_bot(""))

    def test_series_fills_missing_days(self):
        with w.database() as db:
            metrics.record(db, "portal")
            days, counts = metrics.series(db, 5, "portal")
            self.assertEqual(len(days), 5)
            self.assertEqual(sum(counts), 1)
            self.assertEqual(counts[-1], 1)

    def test_prune_drops_old_rows(self):
        with w.database() as db:
            metrics.record(db, "portal", day="2000-01-01")
            metrics.record(db, "portal")
            metrics.prune(db)
            self.assertEqual(metrics.totals(db, 30)["portal"], 1)

    def test_company_totals_and_series(self):
        with w.database() as db:
            db.execute("insert into companies(name,enabled) values('Acme',1)")
            db.execute("insert into templates(name,description,config) values('T','t','{}')")
            db.execute("insert into halls(id,company,template,name,draft) values(9,1,1,'H','{}')")
            metrics.record(db, "company", 1)
            metrics.record(db, "hall", 9)
            metrics.record(db, "hall", 9)
            data = metrics.for_company(db, 1, 30)
            self.assertEqual((data["total"], data["company"], data["halls"][9]), (3, 1, 2))
            days, counts = metrics.for_company_series(db, 1, 3)
            self.assertEqual((len(days), sum(counts)), (3, 3))


class MetricsTest(PortalSeedMixin, PilotServer):
    """流量看板：计数、爬虫不过数、企业与平台各看各的。"""

    def wait_views(self, expected, timeout=3.0):
        """有界等待浏览计数。

        计数写在请求事务里，而事务是在响应写完之后才提交的，所以客户端拿到响应时
        计数并不保证已经可见（对访客而言是瞬时完成，但严格来说最终一致）。
        这里等到预期值出现，或超时后把实际值返回，交给断言报错。
        """
        deadline = time.time() + timeout
        while True:
            with w.database() as db:
                totals = metrics.totals(db, 30)
                data = metrics.for_company(db, 1, 30)
            if totals == expected or time.time() > deadline:
                return totals, data
            time.sleep(0.02)

    def test_public_views_are_counted_but_crawlers_are_not(self):
        self.seed_portal()
        self.request("portal", "")
        self.request("portal", "")
        self.request("portal", "", headers={"User-Agent": "Googlebot/2.1"})
        self.request("portal/c/robot", "")
        self.request("portal/tour/robot", "")
        self.request("portal/company/1?full=1", "")
        self.request("portal/hall/9", "")
        self.request("portal/wall", "")
        self.request("portal/solution/1", "")
        expected = {"portal": 2, "category": 1, "tour": 1, "solution": 1, "company": 1,
                    "hall": 1, "wall": 1}
        totals, data = self.wait_views(expected)
        self.assertEqual(totals, expected)
        self.assertEqual((data["company"], data["halls"][9]), (1, 1))

    def test_tenant_sees_only_its_own_numbers(self):
        self.seed_portal()
        with w.database() as db:
            db.execute("insert into companies(name,enabled) values('Other',1)")
            metrics.record(db, "company", 2)
            metrics.record(db, "company", 1)
        self.request("stats", "", status=403)               # 匿名
        self.request("stats", self.login("acme"), status=403)   # 会员也不行
        _, page = self.request("stats", self.login("boss"))
        self.assertIn("门户流量", page)
        self.assertIn("Acme Hall", page)                     # 自己的展厅列表
        self.assertNotIn("Other", page)

    def test_platform_dashboard_shows_the_portal_totals(self):
        self.seed_portal()
        with w.database() as db:
            for _ in range(4):
                metrics.record(db, "portal")
            metrics.record(db, "category", "robot")
            metrics.record(db, "tour", "robot")
            metrics.record(db, "solution", 1)
            metrics.record(db, "hall", 9)
        root = self.login("platform")
        _, page = self.request("portal-admin", root)
        self.assertIn("访问统计（门户）", page)
        self.assertIn("4", page)                             # 门户首页次数
        self.assertIn("工业机器人", page)                     # 分类按名称显示
        self.assertIn("3D 漫游", page)                        # 新增统计类别（分类漫游）
        self.assertIn("解决方案页", page)                     # 新增统计类别
        self.assertIn("整线交付", page)
        self.assertIn("Acme Hall", page)


class CommercialTest(unittest.TestCase):
    """Offline licence (Ed25519) and tenant plans."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "commerce.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()
        self.seed = ed25519.create_seed()
        self.public = license.b64encode(ed25519.publickey(self.seed))

    def token(self, **fields):
        payload = {"v": 1, "customer": "Acme", "plan": "pro", "expires": "2099-12-31"}
        payload.update(fields)
        body = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        return license.b64encode(body) + "." + license.b64encode(ed25519.sign(body, self.seed))

    def test_ed25519_matches_rfc8032(self):
        seed = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        self.assertEqual(ed25519.publickey(seed).hex(),
                         "d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        signature = ed25519.sign(b"", seed)
        self.assertEqual(signature.hex(),
                         "e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e06522490155"
                         "5fb8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertTrue(ed25519.verify(ed25519.publickey(seed), b"", signature))
        self.assertFalse(ed25519.verify(ed25519.publickey(seed), b"x", signature))
        self.assertFalse(ed25519.verify(ed25519.publickey(seed), b"",
                                        signature[:-1] + bytes([signature[-1] ^ 1])))

    def test_license_round_trip_and_rejections(self):
        token = self.token(max_companies=5)
        self.assertEqual(license.verify(token, self.public)["customer"], "Acme")
        with w.database() as db:
            license.store_token(db, token)
            state = license.status(db, self.public, "")
            self.assertEqual((state["state"], state["max_companies"]), ("valid", 5))
            other = license.b64encode(ed25519.publickey(ed25519.create_seed()))
            self.assertEqual(license.status(db, other, "")["state"], "invalid")
            body, signature = token.split(".")
            tampered = license.b64encode(json.dumps({"v": 1, "customer": "Evil", "plan": "pro",
                                                     "expires": "2099-12-31"}).encode()) + "." + signature
            license.store_token(db, tampered)
            self.assertEqual(license.status(db, self.public, "")["state"], "invalid")
            license.store_token(db, self.token(expires="2000-01-01"))
            self.assertEqual(license.status(db, self.public, "")["state"], "expired")
            license.store_token(db, "")
            self.assertEqual(license.status(db, self.public, "")["state"], "none")

    def test_license_needs_a_public_key(self):
        with self.assertRaises(license.LicenseError):
            license.verify(self.token(), "")
        self.assertIsNone(license.public_key_bytes("not-a-key"))

    def test_plan_limits_features_and_quota(self):
        with w.database() as db:
            db.execute("insert into companies(name) values('Alpha')")
            db.execute("insert into companies(name) values('Beta')")
        with w.database() as db:
            # No plan -> unrestricted (matches the pre-commerce behaviour).
            self.assertIsNone(plans.limits(db, 1)["max_halls"])
            self.assertTrue(plans.allows(db, 1, "model"))
            self.assertTrue(plans.allows(db, 1, "tour"))
            plans.assign(db, 1, "trial")
            limits = plans.limits(db, 1)
            self.assertEqual((limits["quota_mib"], limits["max_halls"], limits["max_members"]),
                             (512, 1, 2))
            self.assertFalse(plans.allows(db, 1, "video"))
            self.assertFalse(plans.allows(db, 1, "brand"))
            self.assertFalse(plans.allows(db, 1, "tour"))
            self.assertEqual(plans.quota_limit(db, 1), 512 * 1024 ** 2)
            self.assertEqual(w.library.usage(db, 1)[1], 512 * 1024 ** 2)
            plans.assign(db, 1, "basic")
            self.assertFalse(plans.allows(db, 1, "tour"))
            plans.assign(db, 1, "pro")
            self.assertTrue(plans.allows(db, 1, "model"))
            self.assertTrue(plans.allows(db, 1, "history"))
            self.assertTrue(plans.allows(db, 1, "tour"))
            plans.assign(db, 2, "ultimate")
            self.assertTrue(plans.allows(db, 2, "tour"))
            # An explicit platform quota override still wins over the plan.
            db.execute("insert into quotas values(1, 999)")
            self.assertEqual(w.library.usage(db, 1)[1], 999)
            plans.assign(db, 1, "")
            self.assertIsNone(plans.quota_limit(db, 1))
            with self.assertRaises(ValueError):
                plans.assign(db, 1, "nope")

    def test_plan_save_drops_unknown_features(self):
        with w.database() as db:
            plans.save(db, "custom", "自定义", 100, 2, 3, ["video", "tour", "bogus"])
            self.assertEqual(json.loads(plans.get(db, "custom")["features"]), ["tour", "video"])

    def test_upload_is_gated_by_plan_features(self):
        with w.database() as db:
            db.execute("insert into companies(name) values('Alpha')")
            plans.assign(db, 1, "trial")
        clip = (24).to_bytes(4, "big") + b"ftyp" + b"\x00" * 16
        handler = _StubUpload({"Content-Length": str(len(clip)), "X-Filename": "clip.mp4"}, clip)
        user = {"role": "admin", "company": 1, "login": "alpha"}
        with w.database() as db:
            with self.assertRaises(w.library.LibraryError) as caught:
                w.library.upload(handler, db, user)
            self.assertEqual(caught.exception.status, 403)
            plans.assign(db, 1, "pro")
        handler = _StubUpload({"Content-Length": str(len(clip)), "X-Filename": "clip.mp4"}, clip)
        with w.database() as db:
            self.assertTrue(w.library.upload(handler, db, user) > 0)

    def test_license_cli_show_set_remove(self):
        licence_file = Path(w.DB.parent) / "acme.license"
        licence_file.write_text(self.token(), encoding="utf-8")
        with mock.patch.object(w, "LICENSE_PUBLIC_KEY", self.public):
            with mock.patch.object(sys, "argv", ["maintenance.py", "license", "set"]):
                with self.assertRaises(ValueError):
                    maintenance.main()  # no file given
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["maintenance.py", "license", "set", str(licence_file)]), \
                 contextlib.redirect_stdout(out):
                maintenance.main()
            self.assertIn("已安装", out.getvalue())
            with w.database() as db:
                self.assertEqual(license.status(db, self.public, "")["state"], "valid")
            out = io.StringIO()
            with mock.patch.object(sys, "argv", ["maintenance.py", "license", "show"]), \
                 contextlib.redirect_stdout(out):
                maintenance.main()
            self.assertIn("Acme", out.getvalue())
            with mock.patch.object(sys, "argv", ["maintenance.py", "license", "remove"]), \
                 contextlib.redirect_stdout(io.StringIO()):
                maintenance.main()
            with w.database() as db:
                self.assertEqual(license.status(db, self.public, "")["state"], "none")

    def test_vendor_tool_keygen_issue_verify(self):
        tool = str(w.ROOT / "tools" / "issue-license.py")
        with tempfile.TemporaryDirectory(dir=w.ROOT) as tmp:
            seed_file = Path(tmp) / "vendor.key"
            public_file = Path(tmp) / "vendor.pub"
            lic_file = Path(tmp) / "customer.license"
            # 强制子进程用 cp1252 输出（英文版 Windows 控制台的默认编码）：工具必须自己把标准输出
            # 切成 UTF-8，否则打印中文会崩——这样这条用例在任何平台上都能守住这个回归。
            env = {**os.environ, "PYTHONIOENCODING": "cp1252"}
            generated = subprocess.run([sys.executable, tool, "keygen",
                                        "--out-seed", str(seed_file),
                                        "--out-public", str(public_file)],
                                       capture_output=True, env=env)
            self.assertEqual(generated.returncode, 0, generated.stderr)
            public = public_file.read_text(encoding="utf-8").strip()
            self.assertEqual(len(public), 43)
            self.assertEqual(len(seed_file.read_text(encoding="utf-8").strip()), 64)
            issued = subprocess.run([sys.executable, tool, "issue", "--seed", str(seed_file),
                                     "--customer", "Acme Ltd", "--plan", "pro", "--days", "30",
                                     "--max-companies", "7", "--out", str(lic_file)],
                                    capture_output=True, env=env)
            self.assertEqual(issued.returncode, 0, issued.stderr)
            checked = subprocess.run([sys.executable, tool, "verify",
                                      "--public-file", str(public_file),
                                      "--license", str(lic_file)], capture_output=True, env=env)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            self.assertEqual(license.verify(lic_file.read_text(encoding="utf-8").strip(),
                                            public)["max_companies"], 7)

    def test_create_platform_admin_once(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        target = Path(tmp.name) / "data" / "workbench.sqlite3"
        old = w.DB
        w.DB = target
        self.addCleanup(setattr, w, "DB", old)
        password = "pass-123456"

        def run():
            with contextlib.redirect_stdout(io.StringIO()), \
                 mock.patch.object(sys, "argv", ["maintenance.py", "create-platform-admin", "root", "--password-stdin"]), \
                 mock.patch.object(sys, "stdin", io.StringIO(password + "\n")):
                maintenance.main()

        run()
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("select login,role from users").fetchall(), [("root", "platform")])
            self.assertEqual(db.execute("select count(*) from operations").fetchone()[0], 1)
        with self.assertRaises(ValueError):
            run()
        with closing(sqlite3.connect(target)) as db:
            self.assertEqual(db.execute("select count(*) from users").fetchone()[0], 1)

    def test_unattended_bootstrap(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "boot.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()
        out = io.StringIO()
        with w.database() as db, mock.patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(out):
            w.ensure_platform_admin(db, False)
        self.assertIn("create-platform-admin", out.getvalue())
        with w.database() as db:
            self.assertEqual(db.execute("select count(*) from users").fetchone()[0], 0)
        env = {"SHOWROOM_ADMIN_LOGIN": "root", "SHOWROOM_ADMIN_PASSWORD": "pass-123456"}
        with w.database() as db, mock.patch.dict(os.environ, env, clear=True), contextlib.redirect_stdout(io.StringIO()):
            w.ensure_platform_admin(db, False)
            w.ensure_platform_admin(db, True)  # already present: must not prompt or duplicate
        with w.database() as db:
            self.assertEqual([tuple(r) for r in db.execute("select login from users where role='platform'")], [("root",)])

class BlobReadTest(unittest.TestCase):
    """read_blob() replaces blobopen(), which does not exist before Python 3.11."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=w.ROOT)
        self.addCleanup(tmp.cleanup)
        old = w.DB
        w.DB = Path(tmp.name) / "blobs.sqlite3"
        self.addCleanup(setattr, w, "DB", old)
        w.initialize()
        with w.database() as db:
            db.execute("insert into companies(name) values('A')")
            self.data = bytes(range(256)) * 100 + b"tail"  # 25_604 bytes, not chunk aligned
            self.aid = w.library.store(db, 1, "sample.bin", "image", "application/octet-stream", self.data)

    def read(self, offset, length, chunk=128 * 1024):
        with w.database() as db:
            return b"".join(w.library.read_blob(db, self.aid, offset, length, chunk=chunk))

    def test_whole_blob_regardless_of_chunk_size(self):
        self.assertEqual(self.read(0, len(self.data)), self.data)
        self.assertEqual(self.read(0, len(self.data), chunk=7), self.data)
        self.assertEqual(self.read(0, len(self.data), chunk=1), self.data)

    def test_offset_length_and_end_of_blob(self):
        self.assertEqual(self.read(2, 5), self.data[2:7])
        self.assertEqual(self.read(len(self.data) - 2, 100), self.data[-2:])
        self.assertEqual(self.read(len(self.data) + 10, 40), b"")
        self.assertEqual(self.read(0, 0), b"")

    def test_missing_row_reads_nothing(self):
        with w.database() as db:
            self.assertEqual(b"".join(w.library.read_blob(db, self.aid + 999, 0, 16)), b"")


if __name__ == "__main__":
    unittest.main()
