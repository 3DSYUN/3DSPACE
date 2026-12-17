"""Private platform design halls; companies clone only their published snapshots."""
import json
import re

import library


COMPANY = 0  # Normal tenants are assigned positive IDs. No account belongs here.


def register(db, tid, name, cfg, legacy=False):
    hid = db.execute("insert into halls(company,template,name,draft) values(?,?,?,?)",
                     (COMPANY, tid, name, cfg)).lastrowid
    db.execute("insert into template_designs(template,hall) values(?,?)", (tid, hid))
    db.execute("insert into hall_state(hall,live_revision,live_config) values(?,?,?)",
               (hid, 0 if legacy else None, cfg if legacy else None))
    return hid


def migrate(db):
    # releases.migrate has acquired the write transaction. Old templates were immediately usable.
    if not db.execute("select 1 from sqlite_master where type='table' and name='template_designs'").fetchone():
        db.execute("""create table template_designs(template integer primary key references templates,
                      hall integer not null unique references halls)""")
        name = "平台模板设计室"
        while db.execute("select 1 from companies where name=?", (name,)).fetchone():
            name += "·"
        db.execute("insert into companies(id,name,enabled) values(?,?,0)", (COMPANY, name))
        for tid, title, cfg in db.execute("select id,name,config from templates").fetchall():
            register(db, tid, title, cfg, legacy=True)


def media_actor(user):
    if user and user["role"] == "platform":
        return {**dict(user), "role": "admin", "company": COMPANY, "studio": True, "templateDesign": True}
    return user


def scene_actor(db, user, path):
    if not user or user["role"] != "platform":
        return user
    if re.fullmatch(r"/scene/model-[1-9]\d{0,14}", path):
        return media_actor(user)
    m = re.fullmatch(r"/scene/([1-9]\d{0,14})-(?:edit|preview|config|publish|logo)", path)
    if m and db.execute("""select 1 from template_designs d join halls h on h.id=d.hall
                           where d.hall=? and h.company=? and h.template=d.template""",
                        (int(m[1]), COMPANY)).fetchone():
        return media_actor(user)
    return user


def published(db, hid):
    # Retain the original catalog column for migration/backup consumers.
    db.execute("""update templates set config=(select live_config from hall_state where hall=?)
                  where id=(select template from template_designs where hall=?)""", (hid, hid))


def clone(db, company, tid, name):
    if company == COMPANY:
        raise library.LibraryError(403, "设计室不能创建企业副本。")
    db.execute("begin immediate")
    source = db.execute("""select d.hall,s.live_config from grants g join template_designs d on d.template=g.template
                           join hall_state s on s.hall=d.hall where g.company=? and g.template=?
                           and s.live_revision is not null""", (company, tid)).fetchone()
    if not source:
        raise library.LibraryError(403, "模板尚未发布或未获授权，请返回刷新。")
    cfg = json.loads(source["live_config"])
    hid = db.execute("insert into halls(company,template,name,draft) values(?,?,?,?)",
                     (company, tid, name, "{}")).lastrowid
    remapped = {}
    refs = {}
    for slot, aid in db.execute("select slot,asset from placements where hall=? and version='live'", (source["hall"],)):
        if aid not in remapped:
            remapped[aid] = library.copy_asset(db, COMPANY, aid, company)
        local = remapped[aid]
        library.place(db, hid, "draft", slot, local)
        if slot != "logo":
            refs[slot] = local
    # Legacy JSON may contain arbitrary tenant-local IDs. Only published placements confer ownership.
    if refs or "resources" in cfg:
        cfg["resources"] = refs
    db.execute("update halls set draft=? where id=?", (json.dumps(cfg, ensure_ascii=False), hid))
    return hid
