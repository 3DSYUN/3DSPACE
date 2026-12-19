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
        with w.database() as db:
            cfg["v3"]["floor"] = scene.bases.floor(db)   # 地板材质由基础库统一
        self.assertEqual(copied["v3"], cfg["v3"])
        self.assertEqual(copied["architecture"]["grilles"][0]["finish"], "walnut")
        # Enterprise may retune lighting and realism...
        copied["v3"] = {"quality": "clean", "floor": "marble_white", "lights": {"level": .6}}
        self.save(self.alpha, 2, copied, 0)
        preview = self.state(self.alpha, "scene/2-preview")["config"]["v3"]
        self.assertEqual(preview["quality"], "clean")
        self.assertEqual(preview["lights"]["level"], .6)
        # ...but the floor material is a platform base-library item, so the forged one is ignored.
        with w.database() as db:
            base_floor = scene.bases.floor(db)
        self.assertEqual(preview["floor"], base_floor)
        # ...but the grille finish belongs to the locked building.
        locked = json.loads(json.dumps(copied))
        locked["architecture"]["grilles"][0]["finish"] = "black"
        self.save(self.alpha, 2, locked, 1, 403)

    def test_v4_settings_persist(self):
        cfg = self.state(self.root, f"scene/{self.design}-edit")["config"]
        cfg["v3"] = {"quality":"real","planar":True,"dynamicShadows":True,"tileU":2.5,"tileV":.5,"tileRotation":45,"grilleVisible":False,"grilleGlow":.4,"materialOverrides":{"m12345678":"steel"},"lights":{"main":True,"cct":3500,"level":1.3}}
        self.save(self.root,self.design,cfg,0)
        with w.database() as db:
            cfg["v3"]["floor"] = scene.bases.floor(db)   # 地板材质由基础库统一写入
        self.assertEqual(self.state(self.root,f"scene/{self.design}-edit")["config"]["v3"],cfg["v3"])
        self.assertEqual(self.state(self.root,f"scene/{self.design}-preview")["config"]["v3"],cfg["v3"])
        for key in ("planar","dynamicShadows","grilleVisible"):
            with self.assertRaises(ValueError): scene.check_v3({key:1})

    def test_floor_material_comes_from_the_base_library(self):
        """地板材质是平台基础库项：平台在 /base 设一次，模板与企业展厅只继承、不能覆盖。"""
        template = self.state(self.root, f"scene/{self.design}-edit")["config"]
        self.assertIn("floor", template["v3"])
        self.request("base", self.root, {"floor": "terrazzo"}, 303)
        self.request("base", self.root, {"floor": "<b>gold</b>"}, 400)
        self.assertEqual(self.state(self.root, f"scene/{self.design}-edit")["config"]["v3"]["floor"], "terrazzo")
        self.assertEqual(self.state(self.root, f"scene/{self.design}-preview")["config"]["v3"]["floor"], "terrazzo")
        self.request(f"scene/{self.design}-publish", self.root, b"", rev=0)
        self.request("grant", self.root, {"company": 1, "template": 1, "mode": "allow"}, 303)
        self.request("hall", self.alpha, {"template": 1, "name": "Floors"}, 303)
        self.assertEqual(self.state(self.alpha, "scene/2-edit")["config"]["v3"]["floor"], "terrazzo")
        # 企业伪造地板材质：保存成功，但渲染 / 预览一律回到基础库的值。
        forged = self.state(self.alpha, "scene/2-edit")["config"]
        forged["v3"]["floor"] = "marble_dark"
        self.save(self.alpha, 2, forged, 0)
        self.assertEqual(self.state(self.alpha, "scene/2-edit")["config"]["v3"]["floor"], "terrazzo")
        self.assertEqual(self.state(self.alpha, "scene/2-preview")["config"]["v3"]["floor"], "terrazzo")
        # 平台换基础库：全平台即时生效。
        self.request("base", self.root, {"floor": "marble_white"}, 303)
        self.assertEqual(self.state(self.alpha, "scene/2-preview")["config"]["v3"]["floor"], "marble_white")
        # 只有基础库编辑器保留自己的值（可改）。
        self.assertEqual(self.state(self.root, "scene/base-edit")["config"]["v3"]["floor"], "marble_white")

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
        self.assertEqual(self.raw(wasm, "")[0], 401)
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
