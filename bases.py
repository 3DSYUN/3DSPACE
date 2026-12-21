"""平台基础库（Platform base library）。

新建模板/展厅从这里继承，包含空间、灯光、素材引用，以及**数字人胸牌的装配规格**
（挂接点骨骼 + 相对该骨骼的位移/旋转/尺寸，男女各一套）。

存储为单行（key='standard'）的完整展厅配置 JSON（与 standard.json 同格式，version 7）。
"""

import json
import time

KEY = "standard"
NAME = "标准配置"


def migrate(db):
    db.execute("""create table if not exists bases(
        key text primary key,
        name text not null,
        config text not null,
        revision integer not null default 0,
        updated real not null default 0)""")


def seed(db, standard_text):
    """首次运行时用 standard.json 播种基础库（已存在则不动）。"""
    if db.execute("select 1 from bases where key=?", (KEY,)).fetchone():
        return False
    db.execute("insert into bases(key,name,config,revision,updated) values(?,?,?,?,?)",
               (KEY, NAME, standard_text, 0, time.time()))
    return True


def row(db):
    return db.execute("select key,name,config,revision,updated from bases where key=?", (KEY,)).fetchone()


def text(db):
    r = row(db)
    return r["config"] if r else None


def config(db):
    raw = text(db)
    return json.loads(raw) if raw else None


FLOORS = ("keep", "marble_white", "marble_dark", "terrazzo")


def floor(db):
    """基础库里的地板材质：平台统一设定，模板/展厅只继承、不能覆盖。"""
    v3 = (config(db) or {}).get("v3")
    value = v3.get("floor") if isinstance(v3, dict) else None
    return value if value in FLOORS else "keep"


WALLS = ("theme", "paint_white", "paint_warm", "paint_gray", "paint_deep", "paint_black",
         "art_clay", "art_green", "art_blue", "microcement", "wood_oak", "wood_walnut", "wood_gray",
         "stone_white", "stone_gray", "terrazzo_wall", "metal_brush", "metal_black",
         "fabric_gray", "fabric_blue", "brick_white", "gloss_panel")


def wall(db):
    """基础库里的墙面材质：新建模板/展厅的默认值。"""
    v3 = (config(db) or {}).get("v3")
    value = v3.get("wall") if isinstance(v3, dict) else None
    return value if value in WALLS else "theme"


GLASSES = ("default", "clear", "ultra", "frosted", "gray", "bronze", "blue", "reeded", "mirror")


def glass(db):
    """基础库里的展台玻璃预设：新建模板/展厅的默认值。取值同 3D 运行时的玻璃预设。"""
    v3 = (config(db) or {}).get("v3")
    value = v3.get("glass") if isinstance(v3, dict) else None
    return value if value in GLASSES else "default"


def entrance(db):
    """基础库里的入口门头「公司名称立体字」设定（use/size/depth）；没有则空。
    展厅自己没配时由运行时回落到这里，因此平台改一次即对全部展厅生效。"""
    ent = (config(db) or {}).get("entrance")
    return ent if isinstance(ent, dict) else {}


def guide(db):
    """基础库里的数字人装配（rig / strap 等）；没有则返回空字典。"""
    cfg = config(db) or {}
    g = cfg.get("guide")
    return g if isinstance(g, dict) else {}


def revision(db):
    r = row(db)
    return int(r["revision"]) if r else 0


def save(db, config_text):
    """保存基础配置（编辑器自动保存/发布都走这里），返回新修订号。"""
    db.execute("update bases set config=?, revision=revision+1, updated=? where key=?",
               (config_text, time.time(), KEY))
    return revision(db)
