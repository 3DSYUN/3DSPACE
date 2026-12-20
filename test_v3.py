import json
import re

import scene
import workbench as w
from test_workbench import PilotServer


class V3Test(PilotServer):
    """Lighting/realism is tenant content; grille finish is template structure."""

    def setUp(self):
        super().setUp()
        self.root = self.login("platform")
        self.request("company", self.root, {"name": "alpha", "login": "alpha", "password": self.password}, 303)
        self.alpha = self.login("alpha")
        self.request("template", self.root, {"name": "T", "description": "D", "source": "standard"}, 303)
        with w.database() as db:
            self.design = db.execute("select hall from template_designs").fetchone()[0]

    def state(self, who, path):
        page = self.request(path, who)[1]
        return json.loads(re.search(r'id="hallState">(.*?)</script>', page).group(1))

    def save(self, who, hall, cfg, rev, status=200):
        self.request(f"scene/{hall}-config", who, json.dumps(cfg).encode(), status, rev=rev)

    def test_settings_validation(self):
        good = {"quality": "auto", "floor": "marble_dark", "reflect": 1.2, "gloss": .1, "metal": 1,
                "lights": {"on": True, "level": 1.4, "cct": 3000, "spacing": 2.5, "main": False}}
        scene.check_v3(good)
        for bad in ({"quality": "ultra"}, {"floor": "<b>"}, {"reflect": 9}, {"gloss": 0}, {"extra": 1},
                    {"lights": {"cct": 10000}}, {"lights": {"on": 1}}, {"lights": []}, [], {"metal": True}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scene.check_v3(bad)

    def test_enterprise_edits_lighting_but_not_grille_finish(self):
        cfg = self.state(self.root, f"scene/{self.design}-edit")["config"]
        cfg["architecture"] = {"rooms": [{"points": [[0, 0], [8, 0], [8, 6], [0, 6]]},
                                         {"points": [[8, 0], [12, 0], [12, 6], [8, 6]]}],
                               "doors": [{"a": [8, 2], "b": [8, 3.4]}],
                               "grilles": [{"a": [2, 3], "b": [4, 3], "height": 2, "finish": "walnut"}]}
        cfg["v3"] = {"quality": "real", "lights": {"cct": 3000}}
        bad = json.loads(json.dumps(cfg))
        bad["architecture"]["grilles"][0]["finish"] = "gold"
        self.save(self.root, self.design, bad, 0, 400)
        bad = dict(cfg, v3={"quality": "ultra"})
        self.save(self.root, self.design, bad, 0, 400)
        self.save(self.root, self.design, cfg, 0)
        self.request(f"scene/{self.design}-publish", self.root, b"", rev=1)
        self.request("grant", self.root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("hall", self.alpha, {"template": 1, "name": "Copy"}, 303)
        copied = self.state(self.alpha, "scene/2-edit")["config"]
        self.assertEqual(copied["v3"], cfg["v3"])
        self.assertEqual(copied["architecture"]["grilles"][0]["finish"], "walnut")
        # Enterprise may retune lighting and realism...
        copied["v3"] = {"quality": "clean", "floor": "marble_white", "lights": {"level": .6}}
        self.save(self.alpha, 2, copied, 0)
        preview = self.state(self.alpha, "scene/2-preview")["config"]["v3"]
        self.assertEqual(preview["quality"], "clean")
        self.assertEqual(preview["lights"]["level"], .6)
        # 地面材质改为「部件库 → A1 地板」按模板/展厅各自设置，企业自己选的就生效。
        self.assertEqual(preview["floor"], "marble_white")
        # ...but the grille finish belongs to the locked building.
        locked = json.loads(json.dumps(copied))
        locked["architecture"]["grilles"][0]["finish"] = "black"
        self.save(self.alpha, 2, locked, 1, 403)

    def test_v4_settings_persist(self):
        cfg = self.state(self.root, f"scene/{self.design}-edit")["config"]
        cfg["v3"] = {"quality":"real","floor":"oak","floorTint":0xcdae86,"planar":True,"dynamicShadows":True,"tileU":2.5,"tileV":.5,"tileRotation":45,"grilleVisible":False,"grilleGlow":.4,"materialOverrides":{"m12345678":"steel"},"lights":{"main":True,"cct":3500,"level":1.3}}
        self.save(self.root,self.design,cfg,0)
        self.assertEqual(self.state(self.root,f"scene/{self.design}-edit")["config"]["v3"],cfg["v3"])
        self.assertEqual(self.state(self.root,f"scene/{self.design}-preview")["config"]["v3"],cfg["v3"])
        for key in ("planar","dynamicShadows","grilleVisible"):
            with self.assertRaises(ValueError): scene.check_v3({key:1})

    def test_floor_material_is_per_hall_with_base_default(self):
        """地面材质：基础库只提供默认值，每个模板/展厅都能在 A1 地板里各自更换。"""
        _, page = self.request("base", self.root)
        for key in ("terrazzo", "marble_white", "marble_dark", "granite_dark", "microcement",
                    "screed", "epoxy_gray", "epoxy_blue", "epoxy_green", "oak", "walnut",
                    "carpet_gray", "carpet_blue", "polish_tile", "keep"):
            self.assertIn(f'value="{key}"', page)
        self.request("base", self.root, {"floor": "polish_tile", "wall": "paint_white"}, 303)
        self.request("base", self.root, {"floor": "<b>gold</b>"}, 400)
        # 新建模板（standard 源）继承基础库的默认地面
        self.request("template", self.root, {"name": "Floors", "description": "D", "source": "standard"}, 303)
        with w.database() as db:
            hall = db.execute("""select d.hall from template_designs d join templates t on t.id=d.template
                                 order by t.id desc limit 1""").fetchone()[0]
        self.assertEqual(self.state(self.root, f"scene/{hall}-edit")["config"]["v3"]["floor"], "polish_tile")
        # 模板自己换材质 + 颜色微调 + 花纹大小：允许并保存
        cfg = self.state(self.root, f"scene/{hall}-edit")["config"]
        cfg["v3"].update({"floor": "epoxy_blue", "floorTint": 0x35526e, "tileU": .5, "tileV": .5})
        self.save(self.root, hall, cfg, 0)
        out = self.state(self.root, f"scene/{hall}-preview")["config"]["v3"]
        self.assertEqual(out["floor"], "epoxy_blue")
        self.assertEqual(out["floorTint"], 0x35526e)
        # 发布给企业：企业展厅继承模板的地面，再自己换成别的
        self.request(f"scene/{hall}-publish", self.root, b"", rev=1)
        self.request("grant", self.root, {"company": 1, "template": 2, "mode": "allow"}, 303)
        self.request("hall", self.alpha, {"template": 2, "name": "Floors"}, 303)
        with w.database() as db:
            hid = db.execute("select max(id) from halls").fetchone()[0]
        self.assertEqual(self.state(self.alpha, f"scene/{hid}-edit")["config"]["v3"]["floor"], "epoxy_blue")
        cfg2 = self.state(self.alpha, f"scene/{hid}-edit")["config"]
        cfg2["v3"].update({"floor": "carpet_gray", "tileU": 1.5, "tileV": 1.5, "tileRotation": 45})
        self.save(self.alpha, hid, cfg2, 0)
        out2 = self.state(self.alpha, f"scene/{hid}-preview")["config"]["v3"]
        self.assertEqual(out2["floor"], "carpet_gray")
        self.assertEqual(out2["tileU"], 1.5)
        self.assertEqual(out2["tileRotation"], 45)
        # 基础库默认值不受影响
        self.assertEqual(self.state(self.root, "scene/base-edit")["config"]["v3"]["floor"], "polish_tile")

    def test_floor_panel_and_material_validation(self):
        """A1 地板面板随页面下发；材质与颜色/花纹数值都会被校验。"""
        page = self.request(f"scene/{self.design}-edit", self.root)[1]
        for mark in ("ShowroomSurfacePanel", "sfSw", "data-sf", "sftint",
                     "floorSample", "floorPreset", "wallSample", "wallPreset", "applyWall",
                     "glasses", "glassPreset", "applyGlass",
                     "\u5730\u9762", "\u5899\u9762", "\u73bb\u7483", "A1:", "A2:", "C3:"):
            self.assertIn(mark, page)
        scene.check_v3({"floor": "polish_tile", "floorTint": 0xffffff, "tileU": .5, "tileV": 3,
                        "tileRotation": 90, "wall": "metal_brush", "wallTint": 0xb9bdc2,
                        "wallTile": 2, "wallGloss": .4,
                        "glass": "reeded", "glassTint": 0xdce6ea, "glassOpacity": .5})
        for bad in ({"floor": "wood"}, {"floorTint": -1}, {"floorTint": 1.5}, {"floorTint": "x"},
                    {"floorTint": 0x1000000}, {"tileU": 0}, {"tileRotation": 999},
                    {"wall": "wood2"}, {"wallTint": 1.5}, {"wallTile": 0}, {"wallGloss": 2},
                    {"glass": "crystal"}, {"glassTint": -2}, {"glassOpacity": 2}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                scene.check_v3(bad)

    def test_wall_material_is_per_part_with_base_default(self):
        """墙面材质：A2 墙面模块里按模板/展厅各自设置；基础库提供默认值。"""
        _, page = self.request("base", self.root)
        for key in ("theme", "paint_white", "paint_gray", "art_clay", "art_green", "microcement",
                    "wood_oak", "wood_walnut", "stone_white", "terrazzo_wall", "metal_brush",
                    "metal_black", "fabric_gray", "brick_white", "gloss_panel"):
            self.assertIn(f'value="{key}"', page)
        self.assertEqual(self.state(self.root, "scene/base-edit")["config"]["v3"].get("wall", "theme"), "theme")
        # 平台改默认墙面 → 新模板继承
        self.request("base", self.root, {"floor": "terrazzo", "wall": "wood_oak"}, 303)
        self.request("base", self.root, {"floor": "terrazzo", "wall": "<b>x</b>"}, 400)
        self.request("template", self.root, {"name": "Walls", "description": "D", "source": "standard"}, 303)
        with w.database() as db:
            hall = db.execute("""select d.hall from template_designs d join templates t on t.id=d.template
                                 order by t.id desc limit 1""").fetchone()[0]
        self.assertEqual(self.state(self.root, f"scene/{hall}-edit")["config"]["v3"]["wall"], "wood_oak")
        # 模板自己换墙面 + 颜色 + 花纹大小 + 光泽：允许并保存
        cfg = self.state(self.root, f"scene/{hall}-edit")["config"]
        cfg["v3"].update({"wall": "metal_brush", "wallTint": 0xb9bdc2, "wallTile": 1.5, "wallGloss": .35})
        self.save(self.root, hall, cfg, 0)
        out = self.state(self.root, f"scene/{hall}-preview")["config"]["v3"]
        self.assertEqual(out["wall"], "metal_brush")
        self.assertEqual(out["wallTint"], 0xb9bdc2)
        self.assertEqual(out["wallTile"], 1.5)
        self.assertEqual(out["wallGloss"], .35)
        # 企业展厅继承模板的墙面，再自己换成别的
        self.request(f"scene/{hall}-publish", self.root, b"", rev=1)
        self.request("grant", self.root, {"company": 1, "template": 2, "mode": "allow"}, 303)
        self.request("hall", self.alpha, {"template": 2, "name": "Walls"}, 303)
        with w.database() as db:
            hid = db.execute("select max(id) from halls").fetchone()[0]
        self.assertEqual(self.state(self.alpha, f"scene/{hid}-edit")["config"]["v3"]["wall"], "metal_brush")
        cfg2 = self.state(self.alpha, f"scene/{hid}-edit")["config"]
        cfg2["v3"].update({"wall": "art_green", "wallTint": 0x8fa39b})
        self.save(self.alpha, hid, cfg2, 0)
        got = self.state(self.alpha, f"scene/{hid}-preview")["config"]["v3"]
        self.assertEqual(got["wall"], "art_green")
        self.assertEqual(got["wallTint"], 0x8fa39b)
        # 基础库默认不受影响
        self.assertEqual(self.state(self.root, "scene/base-edit")["config"]["v3"]["wall"], "wood_oak")

    def test_showcase_glass_material(self):
        """C3 玻璃展柜：玻璃材质 / 颜色 / 透明度按展厅保存。"""
        page = self.request(f"scene/{self.design}-edit", self.root)[1]
        for key, name in (("clear", "\u900f\u660e\u73bb\u7483"), ("ultra", "\u8d85\u767d\u73bb\u7483"),
                          ("frosted", "\u78e8\u7802\u73bb\u7483"), ("gray", "\u7070\u73bb"),
                          ("bronze", "\u8336\u73bb"), ("blue", "\u84dd\u73bb"),
                          ("reeded", "\u957f\u8679\u73bb\u7483"), ("mirror", "\u955c\u9762\u73bb\u7483")):
            self.assertIn(f'{key}:{{n:"{name}"', page)     # V3_GLASS 预设表
        cfg = self.state(self.root, f"scene/{self.design}-edit")["config"]
        cfg["v3"].update({"glass": "frosted", "glassTint": 0xe6edf1, "glassOpacity": 0.55})
        self.save(self.root, self.design, cfg, 0)
        out = self.state(self.root, f"scene/{self.design}-preview")["config"]["v3"]
        self.assertEqual(out["glass"], "frosted")
        self.assertEqual(out["glassTint"], 0xe6edf1)
        self.assertEqual(out["glassOpacity"], 0.55)
        # 回到原样：清掉三项
        cfg2 = self.state(self.root, f"scene/{self.design}-edit")["config"]
        cfg2["v3"].update({"glass": "default", "glassTint": 0, "glassOpacity": 0})
        self.save(self.root, self.design, cfg2, 1)
        got = self.state(self.root, f"scene/{self.design}-preview")["config"]["v3"]
        self.assertEqual((got["glass"], got["glassTint"], got["glassOpacity"]), ("default", 0, 0))

    def test_runtime_bundles_v3_module(self):
        page = self.request(f"scene/{self.design}-edit", self.root)[1]
        self.assertIn("window.ShowroomV3=", page)
        self.assertIn("v3ArcWallGeometry", page)
        self.assertLess(page.index("v3ArcWallGeometry"), page.index("window.ShowroomV3="))


class DeliveryTest(PilotServer):
    """Faster delivery: gzip, conditional caching, no duplicate Three.js, quiet favicon."""

    def raw(self, path, cookie, headers=None):
        import http.client
        port = self.server.server_port
        conn = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        conn.request("GET", path, headers={"Cookie": cookie, **(headers or {})})
        res = conn.getresponse()
        return res.status, dict(res.getheaders()), res.read()

    def test_gzip_etag_bridge_and_favicon(self):
        import gzip
        root = self.login("platform")
        self.request("template", root, {"name": "T", "description": "D", "source": "standard"}, 303)
        gz = {"Accept-Encoding": "gzip, deflate, br"}
        status, head, body = self.raw("/scene/1-edit", root, gz)
        self.assertEqual((status, head.get("Content-Encoding")), (200, "gzip"))
        page = gzip.decompress(body)
        self.assertIn(b"window.ShowroomV3=", page)
        self.assertLess(len(body), len(page) * .4)
        self.assertEqual(head.get("Cache-Control"), "no-store")
        # Identity clients (and the existing tests) still receive plain bytes.
        self.assertNotIn("Content-Encoding", self.raw("/scene/1-edit", root)[1])
        wasm = "/assets/ktx2/addons/libs/basis/basis_transcoder.wasm"
        status, head, body = self.raw(wasm, root, gz)
        self.assertEqual(status, 200)
        self.assertIn("max-age", head["Cache-Control"])
        self.assertEqual(gzip.decompress(body), (w.ROOT / "runtime" / wasm[8:]).read_bytes())
        self.assertEqual(self.raw(wasm, root, {"If-None-Match": head["ETag"]})[0], 304)
        # 运行时程序资源（three.js / KTX2 / HDRI / 数字人模型）匿名可读：
        # 门户访客本来就能在 /portal/assets/ 下取到同一批文件；租户素材仍走 /media（见 media 用例）。
        self.assertEqual(self.raw(wasm, "")[0], 200)
        # Large binaries are only compressed when it saves at least 10 %, and always round-trip exactly.
        path = "/assets/rocketbox/web/business-male-01.glb"
        status, head, body = self.raw(path, root, gz)
        data = (w.ROOT / "runtime" / path[8:]).read_bytes()
        self.assertEqual(gzip.decompress(body) if head.get("Content-Encoding") else body, data)
        self.assertLess(len(body), len(data) * .9 + 1) if head.get("Content-Encoding") else None
        loader = self.raw("/assets/ktx2/addons/loaders/KTX2Loader.js", root)[2]
        self.assertIn(b"three-bridge.js", loader)
        self.assertNotIn(b"three.module.js", loader)
        status, head, bridge = self.raw("/assets/ktx2/build/three-bridge.js", root)
        self.assertEqual((status, head["Content-Type"]), (200, "text/javascript"))
        self.assertIn(b"RGBA_ASTC_6x6_Format=37812", bridge)
        self.assertLess(len(bridge), 4096)
        self.assertEqual(self.raw("/favicon.ico", "")[0], 204)
