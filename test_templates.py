import io
import json
import re
from contextlib import closing
from PIL import Image

import workbench as w
import maintenance
from test_workbench import PilotServer


class TemplateTest(PilotServer):
    def setUp(self):
        super().setUp()
        self.platform = self.login("platform")
        for name in ("alpha","bravo"):
            self.request("company", self.platform, {"name":name,"login":name,"password":self.password},303)
        self.alpha, self.bravo = self.login("alpha"), self.login("bravo")
        self.request("template",self.platform,{"name":"Pilot","description":"Example","source":"standard"},303)
        with w.database() as db:
            self.design = db.execute("select hall from template_designs").fetchone()[0]

    def grant(self, company=1, mode="allow", status=303):
        self.request("grant",self.platform,{"template":1,"company":company,"mode":mode},status)

    def design_action(self, action, data, revision, status=200):
        self.request(f"scene/{self.design}-{action}",self.platform,data,status,rev=revision)

    def state(self, user, path):
        page=self.request(path,user)[1]
        return json.loads(re.search(r'id="hallState">(.*?)</script>',page).group(1))

    def test_platform_scope_and_publish_gate(self):
        self.grant(status=409)
        w.initialize()
        self.grant(status=409)
        self.assertNotIn("Pilot",self.request("workbench",self.alpha)[1])
        self.assertIn("平台模板素材库",self.request("library",self.platform)[1])
        self.request(f"scene/{self.design}-edit",self.alpha,status=404)
        self.request(f"scene/{self.design}-preview",status=401)
        self.state(self.platform,f"scene/{self.design}-preview")
        self.design_action("publish",b"",0)
        for actor in (self.platform,self.alpha):
            self.request(f"scene/{self.design}-live",actor,status=404)
        self.request("scene/version-1",self.platform,status=403)
        self.request("scene/version-1",self.alpha,status=404)
        self.grant()
        self.request("hall",self.bravo,{"template":1,"name":"X"},403)
        self.request("hall",self.alpha,{"template":1,"name":"X"},303)
        self.request("scene/2-edit",self.platform,status=403)
        self.request("quota",self.platform,{"company":0,"mib":1},400)
        self.request("new-admin",self.platform,{"id":0,"login":"studio","password":self.password},400)
        self.request("company-state",self.platform,{"id":0,"action":"enable"},400)
        self.grant(company=0,status=400)
        self.grant(mode="deny")
        self.request("hall",self.alpha,{"template":1,"name":"Y"},403)
        self.state(self.alpha,"scene/2-edit")

    def test_snapshot_assets_rollback_and_independence(self):
        def image(color):
            buf=io.BytesIO()
            Image.new("RGB",(6,4),color).save(buf,"PNG")
            return buf.getvalue()
        def upload(who,data):
            return json.loads(self.request("library/upload",who,data,headers={"X-Filename":"sample.png"})[1])["id"]
        blue,red=image("blue"),image("red")
        aid=upload(self.platform,blue)
        tenant_aid=upload(self.alpha,blue)
        upload(self.bravo,red)
        self.request(f"media/{aid}",self.alpha,status=404)
        self.request(f"media/{tenant_aid}",self.platform,status=404)
        self.request(f"media/{aid}",status=403)
        self.assertEqual(self.request(f"media/{aid}",self.platform,binary=True)[1],blue)
        cfg=self.state(self.platform,f"scene/{self.design}-edit")["config"]
        cfg["resources"]={"D1-1":tenant_aid}
        self.design_action("config",json.dumps(cfg).encode(),0,404)
        cfg["resources"]={"D1-1":aid,"D2-1":aid}
        self.design_action("config",json.dumps(cfg).encode(),0)
        self.design_action("logo",red,1)
        self.design_action("publish",b"",2)
        self.grant()
        self.grant(2)
        cfg["resources"]={}
        self.design_action("config",json.dumps(cfg).encode(),2)
        with w.database() as db:
            old_logo=db.execute("select asset from placements where hall=? and version='live' and slot='logo'",(self.design,)).fetchone()[0]
            red_bytes=db.execute("select data from media where id=?",(old_logo,)).fetchone()[0]
            # A fresh tenant can fit the first asset, but not both; partial inserts must roll back.
            db.execute("insert into quotas values(?,?)",(2,len(red)+max(len(blue),len(red_bytes))))
        self.request("hall",self.bravo,{"template":1,"name":"Too big"},409)
        with w.database() as db:
            self.assertEqual(db.execute("select count(*) from halls where company=2").fetchone()[0],0)
            self.assertEqual(w.library.usage(db,2)[0],len(red))
        self.request("hall",self.alpha,{"template":1,"name":"First"},303)
        self.request("quota",self.platform,{"company":1,"mib":0},303)
        self.request("hall",self.alpha,{"template":1,"name":"Second"},303)
        self.design_action("publish",b"",3)
        self.request("hall",self.alpha,{"template":1,"name":"Third"},303)
        with w.database() as db:
            halls=list(db.execute("select id,draft from halls where company=1 order by id"))
            refs=[json.loads(h["draft"])["resources"] for h in halls]
            self.assertEqual(refs,[{"D1-1":tenant_aid,"D2-1":tenant_aid}]*2+[{}])
            self.assertEqual(w.library.usage(db,1)[0],len(blue)+len(red_bytes))
            self.assertFalse(db.execute("""select 1 from placements p join halls h on h.id=p.hall join media m on m.id=p.asset
                                          where h.company!=m.company""").fetchone())
            copied=db.execute("select asset from placements where hall=? and slot='logo'",(halls[0]["id"],)).fetchone()[0]
        self.assertNotEqual(copied,old_logo)
        self.assertEqual(self.request(f"media/{copied}",self.alpha,binary=True)[1],red_bytes)
        self.request("library/delete",self.platform,{"asset":aid},409)  # historical release pins its bytes
        self.request("library/delete",self.platform,{"asset":copied},404)
        self.request("scene/2-config",self.alpha,json.dumps(cfg).encode(),rev=0)
        self.assertEqual(self.state(self.alpha,"scene/3-preview")["config"]["resources"],refs[1])

    def test_migrated_grants_survive_restarts(self):
        original=w.DB
        self.addCleanup(setattr,w,"DB",original)
        w.DB=original.parent/"old.db"
        cfg='{"version":7,"layout":[],"theme":"legacy"}'
        with w.database() as db:
            db.executescript(w.SCHEMA)
            db.execute("insert into companies(name) values('A')")
            db.execute("insert into templates(name,description,config) values('Old','D',?)",(cfg,))
            db.execute("insert into grants values(1,1)")
        w.initialize()
        w.initialize()
        with w.database() as db:
            hid=w.studio.clone(db,1,1,"Copied")
            self.assertEqual(json.loads(db.execute("select draft from halls where id=?",(hid,)).fetchone()[0]),json.loads(cfg))
            self.assertEqual(db.execute("select count(*) from template_designs").fetchone()[0],1)

    def test_building_locked_while_exhibits_remain_editable(self):
        path=f"scene/{self.design}-edit"
        cfg=self.state(self.platform,path)["config"]
        cfg["architecture"]={"rooms":[{"points":[[0,0],[4,0],[4,4],[0,4]]}],
                             "doors":[{"a":[1,0],"b":[2,0]}]}
        self.design_action("config",json.dumps(cfg).encode(),0)
        self.design_action("publish",b"",1)
        self.grant()
        self.request("hall",self.alpha,{"template":1,"name":"Copy"},303)
        copied=self.state(self.alpha,"scene/2-edit")["config"]
        self.assertEqual(copied["architecture"],cfg["architecture"])
        for change in ({"removedParts":["A2-1"]},{"architecture":dict(cfg["architecture"],doors=[])}):
            self.request("scene/2-config",self.alpha,json.dumps(dict(copied,**change)).encode(),403,rev=0)
        copied["removedParts"]=["D1-1"]
        self.request("scene/2-config",self.alpha,json.dumps(copied).encode(),rev=0)
        cfg["architecture"]["doors"]=[]
        self.design_action("config",json.dumps(cfg).encode(),1)
        self.design_action("publish",b"",2)
        self.assertEqual(self.state(self.alpha,"scene/2-preview")["config"],copied)
        backup=w.DB.parent/"layout-backup.sqlite3"
        restored=w.DB.parent/"restored-layout"/"workbench.sqlite3"
        maintenance.copy_verified(w.DB,backup)
        maintenance.copy_verified(backup,restored)
        with closing(maintenance.readonly(restored)) as db:
            row=db.execute("""select s.live_config,h.draft from template_designs d
                              join hall_state s on s.hall=d.hall join halls h on h.template=d.template
                              where h.company=1""").fetchone()
            self.assertEqual(json.loads(row[0])["architecture"]["doors"],[])
            self.assertEqual(json.loads(row[1]),copied)
