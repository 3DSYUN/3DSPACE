"""Published snapshots reuse immutable tenant assets; drafts remain independent."""
import html

SCHEMA = """
create table if not exists releases(
 id integer primary key autoincrement, hall integer not null references halls,
 revision integer not null, config text not null, active integer not null,
 actor text not null, created text not null default current_timestamp);
create unique index if not exists one_active_release on releases(hall) where active=1;
create table if not exists operations(id integer primary key, at text not null default current_timestamp,
 company integer references companies, actor text not null, action text not null, target text not null);
"""

def audit(db,company,actor,action,target):
    db.execute("insert into operations(company,actor,action,target) values(?,?,?,?)",(company,actor,action,str(target)))

def record(db,hid,actor):
    db.execute("update releases set active=0 where hall=? and active=1",(hid,))
    rid=db.execute("""insert into releases(hall,revision,config,active,actor)
        select hall,live_revision,live_config,1,? from hall_state where hall=?""",(actor,hid)).lastrowid
    db.execute("insert into placements select hall,?,slot,asset from placements where hall=? and version='live'",(f"v{rid}",hid))
    return rid

def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")
    if "enabled" not in {r[1] for r in db.execute("pragma table_info(users)")}:
        db.execute("alter table users add column enabled integer not null default 1")
    if "enabled" not in {r[1] for r in db.execute("pragma table_info(companies)")}:
        db.execute("alter table companies add column enabled integer not null default 1")
    for row in db.execute("""select hall from hall_state s where live_revision is not null
                             and not exists(select 1 from releases r where r.hall=s.hall)""").fetchall():
        record(db,row[0],"升级时保留")

def controls(db,hid):
    rows=db.execute("select id,active,actor,created from releases where hall=? order by id desc",(hid,)).fetchall()
    if not rows:
        return ""
    current=next(r["id"] for r in rows if r["active"])
    parts=[]
    for r in rows:
        rid=r["id"]
        parts.append(f'<p><a href="/scene/version-{rid}">预览 V{rid}</a> · {r["created"]} UTC · {html.escape(r["actor"])}</p>')
        if r["active"]:
            parts.append("<small>当前线上版</small>")
        else:
            parts.append(f'<form method="post" action="/release"><input type="hidden" name="id" value="{rid}">'
                         f'<input type="hidden" name="current" value="{current}">'
                         '<button name="action" value="restore">恢复为线上版（保留草稿）</button></form>'
                         f'<details><summary>清理 V{rid}</summary><form method="post" action="/release">'
                         f'<input type="hidden" name="id" value="{rid}"><input type="hidden" name="current" value="{current}">'
                         '<button name="action" value="delete">确认永久删除此历史版本</button></form></details>')
    return "<details><summary>发布历史与回退</summary>"+"".join(parts)+"</details>"
