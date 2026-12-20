"""Tenant-owned immutable files and draft/published references."""
import hashlib
import html
import io
import json
import re
import struct
from pathlib import Path
from urllib.parse import unquote

from PIL import Image, UnidentifiedImageError

import plans
import ui

MIB = 1024**2
DEFAULT_LIMIT = 512 * MIB
KINDS = {"image":"图片","video":"视频","model":"三维模型"}
SCHEMA = """
create table if not exists quotas(company integer primary key references companies, bytes integer not null check(bytes>=0));
create table if not exists media(id integer primary key, company integer not null references companies,
 name text not null, kind text not null, mime text not null, sha text not null, size integer not null,
 data blob not null, unique(company,sha));
create table if not exists media_groups(id integer primary key,company integer not null references companies,name text not null,unique(company,name));
create table if not exists memberships(asset integer references media on delete cascade,grp integer references media_groups on delete cascade,primary key(asset,grp));
create table if not exists placements(hall integer references halls,version text not null,slot text not null,asset integer not null references media,
 primary key(hall,version,slot));
create index if not exists placement_assets on placements(asset);
"""

class LibraryError(Exception):
    def __init__(self,status,message):
        self.status=status
        super().__init__(message)

def usage(db,c):
    used = db.execute("select coalesce(sum(size),0) from media where company=?", (c,)).fetchone()[0]
    q = db.execute("select bytes from quotas where company=?", (c,)).fetchone()
    if q is not None:
        return used, q[0]
    # An explicit platform override wins; otherwise the tenant's plan quota applies.
    plan_limit = plans.quota_limit(db, c)
    return used, DEFAULT_LIMIT if plan_limit is None else plan_limit

def store(db,c,name,kind,mime,data,*,migrate=False):
    # Caller holds a write transaction across duplicate lookup, quota check and insert.
    sha = hashlib.sha256(data).hexdigest()
    row = db.execute("select id from media where company=? and sha=?", (c,sha)).fetchone()
    if row:
        return row[0]
    used,limit = usage(db,c)
    if not migrate and used+len(data)>limit:
        raise LibraryError(409,"企业空间不足，请删除未引用的素材或联系平台管理员扩容。")
    return db.execute("insert into media(company,name,kind,mime,sha,size,data) values(?,?,?,?,?,?,?)",
                      (c,name,kind,mime,sha,len(data),data)).lastrowid

def place(db,hid,version,slot,aid):
    db.execute("insert into placements values(?,?,?,?) on conflict(hall,version,slot) do update set asset=excluded.asset",
               (hid,version,slot,aid))

def copy_asset(db, source, aid, destination):
    """Clone inside the caller's write transaction without loading large videos into Python."""
    row=db.execute("select sha,size from media where id=? and company=?", (aid,source)).fetchone()
    if not row:
        raise LibraryError(409,"模板素材不可用，未创建副本。")
    same=db.execute("select id from media where company=? and sha=?", (destination,row["sha"])).fetchone()
    if same:
        return same[0]
    used,limit=usage(db,destination)
    if used+row["size"]>limit:
        raise LibraryError(409,"企业空间不足，未创建展厅或复制素材。")
    return db.execute("""insert into media(company,name,kind,mime,sha,size,data)
                         select ?,name,kind,mime,sha,size,data from media where id=? and company=?""",
                      (destination,aid,source)).lastrowid

def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")
    rows=db.execute("""select s.hall,h.company,s.logo,s.live_logo from hall_state s join halls h on h.id=s.hall
                       where s.logo is not null or s.live_logo is not null""")
    for r in rows:
        for field,version in [("logo","draft"),("live_logo","live")]:
            if r[field]:
                a=store(db,r["company"],"Logo.png","image","image/png",r[field],migrate=True)
                place(db,r["hall"],version,"logo",a)
        db.execute("update hall_state set logo=null,live_logo=null where hall=?",(r["hall"],))

def inspect_file(name,data):
    if not re.fullmatch(r"[\w .()+\-]{1,140}",name) or name.startswith("."):
        raise LibraryError(400,"文件名请使用文字、数字、空格、点、横线或括号。")
    ext=Path(name).suffix.lower()
    if ext in (".png",".jpg",".jpeg",".webp"):
        try:
            with Image.open(io.BytesIO(data),formats=["PNG","JPEG","WEBP"]) as im:
                if im.width*im.height>16_000_000 or getattr(im,"is_animated",False):
                    raise LibraryError(400,"请使用 1600 万像素以内的静态图片。")
                im.load()
                return "image",Image.MIME[im.format]
        except (ValueError,OSError,UnidentifiedImageError,Image.DecompressionBombError):
            raise LibraryError(400,"图片无法解码。") from None
    if ext==".mp4" and len(data)>=16 and data[4:8]==b"ftyp" and 8<=int.from_bytes(data[:4],"big")<=len(data):
        return "video","video/mp4"
    if ext==".webm" and data.startswith(b"\x1aE\xdf\xa3") and b"webm" in data[:256]:
        return "video","video/webm"
    if ext==".glb" and len(data)>=24:
        try:
            magic,version,length,jlen,jtype=struct.unpack_from("<4sIIII",data)
            if (magic,version,length,jtype)!=(b"glTF",2,len(data),0x4e4f534a) or jlen>len(data)-20:
                raise ValueError()
            obj=json.loads(data[20:20+jlen])
            if obj["asset"]["version"]!="2.0" or not obj["meshes"] or any("uri" in entry for key in ("images","buffers") for entry in obj.get(key,[])):
                raise ValueError()
            return "model","model/gltf-binary"
        except (ValueError,TypeError,KeyError,RecursionError):
            raise LibraryError(400,"需要内嵌网格和纹理的 GLB 2.0 文件。") from None
    raise LibraryError(400,"不支持该格式或文件头无效。支持 PNG、JPEG、WebP、MP4、WebM 和 GLB。")

def catalog(db,c):
    return [dict(r) for r in db.execute("select id,name,kind,size from media where company=? order by id desc",(c,))]

def capacity(n):
    if n<MIB:
        return f"{n:,} B" if n<1024 else f"{n/1024:.1f} KiB"
    return f"{n/MIB:.2f} MiB"

def library_page(db,c,platform=False):
    esc=html.escape
    used,limit=usage(db,c)
    groups=list(db.execute("select id,name from media_groups where company=? order by name",(c,)))
    gopts="".join(f'<option value="{g["id"]}">{esc(g["name"])}</option>' for g in groups)
    files=catalog(db,c)
    groupmap={}
    for r in db.execute("""select m.asset,g.id,g.name from memberships m join media_groups g on g.id=m.grp where g.company=?""",(c,)):
        groupmap.setdefault(r["asset"],[]).append(r)
    refs={}
    for r in db.execute("""select p.asset,h.name,p.version,p.slot from placements p join halls h on h.id=p.hall where h.company=?""",(c,)):
        label={"draft":"草稿","live":"已发布"}.get(r["version"],r["version"].upper())
        refs.setdefault(r["asset"],[]).append(f'{r["name"]} / {label} / {r["slot"]}')
    summary=" · ".join(f'{label} {len(items)} 项（{capacity(sum(x["size"] for x in items))}）'
        for kind,label in KINDS.items() for items in [[x for x in files if x["kind"]==kind]])
    cards=[]
    for x in files:
        aid=x["id"]; gs=groupmap.get(aid,[]); ref=refs.get(aid,[])
        manage=f'<input type="hidden" name="asset" value="{aid}">'
        groupform=(f'<form method="post" action="/library/group-file">{manage}<select name="group">{gopts}</select>'
                   '<button name="mode" value="add">加入组</button><button name="mode" value="remove">移出组</button></form>') if groups else ""
        url=f'/media/{aid}' if x["kind"]!="model" else f'/scene/model-{aid}'
        cards.append(f'<details data-size="{x["size"]}" data-id="{aid}" data-used="{int(bool(ref))}" data-kind="{x["kind"]}" data-groups="{" ".join(str(g["id"]) for g in gs)}"><summary>{esc(x["name"])} · {KINDS[x["kind"]]} · {capacity(x["size"])}</summary>'
                     f'<p><a href="{url}" target="_blank" rel="noopener">预览</a> · {esc("、".join(g["name"] for g in gs) or "未分组")}</p>'
                     f'<p>引用：{esc("；".join(ref) or "无")}</p>{groupform}'
                     + ("" if ref else f'<form method="post" action="/library/delete">{manage}<button>删除未引用文件</button></form>')+'</details>')
    header = ui.page_header(("平台模板" if platform else "企业") + "素材库",
                            '<a href="/workbench">返回工作台</a>')
    space = (f'<p class="muted">空间：{capacity(used)} / {capacity(limit)}</p>'
             f'<p class="muted">{summary}</p>')
    upload = ('<section><h2>上传素材</h2><label>图片、视频或 GLB（单文件 ≤ 64 MiB）'
              '<input type="file" id="upload" accept=".png,.jpg,.jpeg,.webp,.mp4,.webm,.glb"></label>'
              '<output role="status"></output></section>')
    groupnew = ui.details("新建资源组", '<form method="post" action="/library/group">'
                          '<label>资源组名称<input required name="name" maxlength="80"></label>'
                          '<button>创建</button></form>')
    filters = ui.details("筛选与排序", '<div class="toolbar">'
               '<label>分类<select id="kind"><option value="">全部分类</option>'
               + "".join(f'<option value="{k}">{v}</option>' for k, v in KINDS.items())
               + '</select></label><label>资源组<select id="grp"><option value="">全部资源组</option>'
               + gopts + '</select></label>'
               '<label>排序<select id="sort"><option value="id">最新上传</option>'
               '<option value="size">空间占用最大</option></select></label>'
               '<label class="check"><input id="unused" type="checkbox"> 仅看未引用</label>'
               '</div>')
    return (header + space + upload + groupnew + filters
            + '<div id="files" class="grid cols-2">'
            + ("".join(cards) or '<p class="muted">尚无素材。</p>')
            + '</div><script src="/library/ui.js"></script>')

def number(data,k):
    s=data.get(k,"")
    if not re.fullmatch(r"\d{1,15}",s):
        raise LibraryError(400,"数值无效。")
    return int(s)

def manage(db,user,path,data):
    if path=="quota":
        if not user or user["role"]!="platform":
            raise LibraryError(403,"仅平台管理员可调整配额。")
        n=number(data,"mib")
        if number(data,"company")<=0:
            raise LibraryError(400,"请选择企业。")
        if n>1024*1024:
            raise LibraryError(400,"最大配额为 1 TiB。")
        db.execute("insert into quotas values(?,?) on conflict(company) do update set bytes=excluded.bytes",(number(data,"company"),n*MIB))
        return
    if not user or user["role"]!="admin":
        raise LibraryError(403,"没有素材管理权限。")
    c=user["company"]
    db.execute("begin immediate")
    if path=="/library/group":
        name=data.get("name","").strip()
        if not 1<=len(name)<=80:
            raise LibraryError(400,"资源组名称需要 1–80 个字。")
        db.execute("insert into media_groups(company,name) values(?,?)",(c,name))
        return
    a=number(data,"asset")
    if not db.execute("select 1 from media where id=? and company=?",(a,c)).fetchone():
        raise LibraryError(404,"素材不存在。")
    if path=="/library/delete":
        if db.execute("select 1 from placements where asset=?",(a,)).fetchone():
            raise LibraryError(409,"素材仍被草稿、线上版或保留的历史版本引用，不能删除。")
        db.execute("delete from media where id=?",(a,))
    elif path=="/library/group-file":
        g=number(data,"group")
        if not db.execute("select 1 from media_groups where id=? and company=?",(g,c)).fetchone():
            raise LibraryError(404,"资源组不存在。")
        if data.get("mode")=="add":
            db.execute("insert into memberships values(?,?) on conflict do nothing",(a,g))
        elif data.get("mode")=="remove":
            db.execute("delete from memberships where asset=? and grp=?",(a,g))
        else:
            raise LibraryError(400,"无效的分组操作。")
    else:
        raise LibraryError(404,"操作不存在。")

def upload(h,db,user):
    if not user or user["role"]!="admin":
        raise LibraryError(403,"仅企业管理员可上传素材。")
    size=h.headers.get("Content-Length","")
    if not re.fullmatch(r"\d{1,9}",size) or not 1<=int(size)<=64*MIB:
        raise LibraryError(413,"单文件需在 1 字节至 64 MiB 之间。")
    name=unquote(h.headers.get("X-Filename",""))
    data=h.read_body(int(size))
    if len(data)!=int(size):
        raise LibraryError(400,"上传未完成。")
    kind,mime=inspect_file(name,data)
    if kind in ("video","model") and not plans.allows(db,user["company"],kind):
        raise LibraryError(403,"当前套餐不含视频素材。" if kind=="video" else "当前套餐不含三维模型。")
    db.execute("begin immediate")
    aid=store(db,user["company"],name,kind,mime,data)
    db.commit()
    return aid

def read_blob(db,aid,offset,length,chunk=4*1024*1024):
    """Yield up to ``length`` bytes of a media blob, starting at ``offset``.

    sqlite3.Connection.blobopen() only exists on Python 3.11+, so read through
    SQL instead: same streaming behaviour, and the server also runs on 3.10.
    Each substr() call costs a few milliseconds whatever its size, so read in
    large blocks: 4 MiB keeps a 32 MiB video under 0.1 s and bounds memory.
    """
    left=length
    while left>0:
        block=db.execute("select substr(data,?,?) from media where id=?",
                         (offset+1,min(left,chunk),aid)).fetchone()
        block=block[0] if block and block[0] is not None else b""
        if not block:
            return
        yield block
        offset+=len(block)
        left-=len(block)

def stream(h,db,row,public=False):
    """Send one media blob with Range support. The caller has already decided access."""
    aid=row["id"]; size=row["size"]
    first,last=0,size-1
    segment=h.headers.get("Range")
    if segment:
        m=re.fullmatch(r"bytes=(\d{0,14})-(\d{0,14})",segment)
        if not m or not any(m.groups()):
            raise LibraryError(416,"无效的读取范围。")
        if m[1]:
            first=int(m[1]);last=min(last,int(m[2])) if m[2] else last
        else:
            first=max(0,size-int(m[2]))
        if first>last:
            raise LibraryError(416,"读取范围超出文件。")
    h.send_response(206 if segment else 200)
    h.send_header("Content-Type",row["mime"])
    h.send_header("Accept-Ranges","bytes")
    if segment:
        h.send_header("Content-Range",f"bytes {first}-{last}/{size}")
    h.send_header("Content-Length",str(last-first+1))
    # Portal visitors may share content through caches, so keep that copy short-lived.
    h.send_header("Cache-Control","public, max-age=300" if public else "private, no-store")
    h.send_header("X-Content-Type-Options","nosniff")
    h.send_header("Content-Security-Policy","default-src 'none'; media-src 'self'; img-src 'self'")
    h.end_headers()
    for chunk in read_blob(db,aid,first,last-first+1):
        h.wfile.write(chunk)

def deliver(h,db,user,aid):
    if not user or user["role"] not in ("admin","member"):
        raise LibraryError(403,"请使用企业账号。")
    r=db.execute("""select id,mime,size from media m where id=? and company=? and
                   (?='admin' or exists(select 1 from placements p join halls h on h.id=p.hall
                     where h.company=m.company and p.asset=m.id and p.version='live'))""",(aid,user["company"],user["role"])).fetchone()
    if not r:
        raise LibraryError(404,"素材不可访问。")
    return stream(h,db,r)

def deliver_public(h,db,aid):
    """Anonymous read for the 行业门户：only files referenced by the *live* version of a hall
    its owner explicitly published to the portal, or by a **live market item** (public catalog).
    Everything else keeps returning 403."""
    guard = db.execute("select 1 from sqlite_master where type='table' and name='market_items'").fetchone()
    market = (" or exists(select 1 from market_items i where i.status='live'"
              " and (i.asset=m.id or i.cover=m.id))") if guard else ""
    r=db.execute("""select m.id,m.mime,m.size from media m where m.id=? and (exists(
                      select 1 from placements p join hall_portal hp on hp.hall=p.hall
                        join hall_state s on s.hall=p.hall join halls h on h.id=p.hall
                      where p.asset=m.id and p.version='live' and hp.published=1
                        and s.live_revision is not null and h.company=m.company)""" + market + ")",
                  (aid,)).fetchone()
    if not r:
        raise LibraryError(403,"素材不可访问。")
    return stream(h,db,r,public=True)

def deliver_tenant(h,db,company,aid):
    """Anonymous read on an enterprise's own domain (独立站): files referenced by any live
    hall of that enterprise, even when the hall is not published to the portal."""
    r=db.execute("""select m.id,m.mime,m.size from media m where m.id=? and m.company=? and exists(
                      select 1 from placements p join hall_state s on s.hall=p.hall
                        join halls h on h.id=p.hall
                      where p.asset=m.id and p.version='live' and h.company=m.company
                        and s.live_revision is not null)""",(aid,company)).fetchone()
    if not r:
        raise LibraryError(403,"素材不可访问。")
    return stream(h,db,r,public=True)
