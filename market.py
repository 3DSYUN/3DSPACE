"""素材市场（Marketplace）：由**外部素材提供者**供货，企业只消费。

角色（三种，账号体系分开）：
  * 素材提供者（Provider）：market.<根域> 自助注册的**独立会员**，不属于任何企业、没有展厅；
    有自己的作品库/背包（上传+上架+下载统计），上架需平台审核。
  * 企业（Tenant）：只从市场**下载**素材进自己的素材库（背包），用于自家展厅；不能上架。
  * 平台：官方条目、审核、授权白名单、下架治理。

与现有体系同源：
  * 提供者 = 一个 kind='provider' 的 company（**负 id**，天然被 `id>0` 的企业列表排除），
    复用 library（素材存储/配额/sha 去重）与 plans（提供者套餐）；用户角色仍是 'admin'。
  * 企业下载由 library.copy_asset 复制进企业素材库（计入套餐配额、沿用现有权限校验）。
  * 「背包」= market_downloads + 各自素材库的视图，不新增第二套存储。

入口：market.<根域> 独立站点；本机开发用规范地址下的 /market。
"""
import hashlib
import json
import re
import secrets
from pathlib import Path
from urllib.parse import unquote_plus

import i18n
import library
import points
import plans
import ui

ROOT = Path(__file__).resolve().parent

CATEGORIES = (
    ("style", "基础造型"),
    ("wall", "墙壁与空间"),
    ("character", "人物与数字人"),
    ("material", "材质与贴图"),
    ("fixture", "展具与陈列"),
    ("other", "其他"),
)
CATEGORY_NAMES = dict(CATEGORIES)
LICENSES = (("free", "免费下载"), ("authorized", "需授权（白名单）"), ("private", "仅自己可见"))
LICENSE_NAMES = dict(LICENSES)
STATUS_NAMES = {"draft": "草稿", "pending": "待审核", "live": "已上架", "rejected": "已驳回"}
MAX_TITLE, MAX_SUMMARY, MAX_TAGS = 40, 400, 80

SCHEMA = """
create table if not exists market_items(
 id integer primary key autoincrement,
 company integer not null default 0,
 author text not null default '',
 category text not null default 'other',
 title text not null,
 summary text not null default '',
 summary_en text not null default '',
 tags text not null default '',
 tags_en text not null default '',
 title_en text not null default '', 
 license text not null default 'free',
 status text not null default 'pending',
 asset integer not null references media,
 cover integer references media,
 version integer not null default 1,
 downloads integer not null default 0,
 created text not null default current_timestamp,
 updated text not null default current_timestamp);
create index if not exists market_items_status on market_items(status, category);
create table if not exists market_files(
 item integer not null references market_items on delete cascade,
 asset integer not null references media,
 primary key(item, asset));
create table if not exists market_grants(
 item integer not null references market_items on delete cascade,
 company integer not null,
 mode text not null default 'allow',
 primary key(item, company));
create table if not exists market_downloads(
 item integer not null references market_items on delete cascade,
 company integer not null,
 asset integer not null references media,
 actor text not null default '',
 rev integer not null default 1,
 at text not null default current_timestamp,
 primary key(item, company));
create table if not exists market_ratings(
 item integer not null references market_items on delete cascade,
 company integer not null,
 actor text not null default '',
 stars integer not null default 0,
 at text not null default current_timestamp,
 primary key(item, company));
create table if not exists market_reviews(
 id integer primary key autoincrement,
 item integer not null,
 actor text not null default '',
 decision text not null,
 note text not null default '',
 at text not null default current_timestamp);
"""


class MarketError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def migrate(db):
    db.executescript(SCHEMA)
    # 多语言：老库补英文列（只加列，不动数据）
    for column, spec in (("title_en", "text not null default ''"),
                         ("summary_en", "text not null default ''"),
                         ("tags_en", "text not null default ''")):
        if column not in {r[1] for r in db.execute("pragma table_info(market_items)")}:
            db.execute("alter table market_items add column %s %s" % (column, spec))


# ------------------------------------------------------------------ 工具 -
def localized(item, *fields):
    """英文模式下把有值的 *_en 换成英文（空回退中文）。"""
    if item is None or i18n.lang() != "en":
        return item
    data = dict(item)
    for field in fields:
        en = (data.get(field + "_en") or "").strip()
        if en:
            data[field] = en
    return data


def localized_rows(rows, *fields):
    return [localized(row, *fields) for row in rows]


def author_text(author):
    """署名：空着或写着「平台官方」时，那是平台角色标签（随语言翻译）；否则是作者自己的署名（原文保留）。"""
    return "平台官方" if (author or "").strip() in ("", "平台官方") else ui.user_text(author)


def fmt_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{int(n)} B" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return "0 B"


def clean(value, limit, required=True, fallback=""):
    text = re.sub(r"[\x00-\x1f<>&\"'`]", "", str(value or "")).strip()[:limit]
    if required and not text:
        raise MarketError(400, "请填写有效内容。")
    return text or fallback


def param(path, key, limit=80):
    raw = path.split("?", 1)[1] if "?" in path else ""
    for pair in raw.split("&"):
        name, _, value = pair.partition("=")
        if name == key:
            return unquote_plus(value)[:limit]
    return ""


def _int(value):
    try:
        number = int(value or 0)
    except (TypeError, ValueError):
        return 0
    return number if -2 ** 53 <= number <= 2 ** 53 else 0


def password_hash(password):
    """与 workbench.digest 同参数，登录可互通（market 不能反向 import workbench）。"""
    if not 6 <= len(password) <= 12:
        raise MarketError(400, "密码长度须为 6–12 个字符。")
    salt = secrets.token_hex(16)
    return salt + ":" + hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=16384, r=8, p=1).hex()


def next_provider_id(db):
    """素材提供者用负 id：企业(正 id) 的列表查询天然把它们排除在外。"""
    row = db.execute("select min(id) as low from companies").fetchone()
    low = int(row["low"]) if row and row["low"] is not None else 0
    return min(0, low) - 1


# ------------------------------------------------------------------ 角色 -
def is_platform(user):
    return bool(user) and user["role"] == "platform"


def company_kind(db, company):
    if not company:
        return ""
    row = db.execute("select kind from companies where id=?", (company,)).fetchone()
    return (row[0] or "tenant") if row else ""


def company_of(user):
    return user["company"] if user else None


def is_provider(db, user):
    return company_kind(db, company_of(user)) == "provider"


def author_name(db, user):
    if is_platform(user):
        return "平台官方"
    row = db.execute("select name from companies where id=?", (company_of(user),)).fetchone()
    return (row[0] if row else "") or "素材提供者"


# ------------------------------------------------------------------ 权限 -
def may_download(db, user, item):
    """条目授权 + 套餐开关。返回 (ok, 原因)。"""
    company = company_of(user)
    if not company or company_kind(db, company) != "tenant":
        return False, "请用企业账号登录后再下载。"
    if not plans.allows(db, company, "market_download"):
        return False, "当前套餐不含「市场下载」，请联系平台管理员升级。"
    if item["license"] == "authorized" and item["company"] != company:
        row = db.execute("select mode from market_grants where item=? and company=?",
                         (item["id"], company)).fetchone()
        if (row["mode"] if row else "deny") != "allow":
            return False, "该条目需要作者授权，请联系平台管理员。"
    return True, ""


def can_view(db, user, item):
    if is_platform(user):
        return True
    if item["license"] == "private":
        return item["company"] == company_of(user)
    return True


def downloaded(db, company, item_id):
    if not company:
        return None
    return db.execute("select asset,rev,at from market_downloads where item=? and company=?",
                      (item_id, company)).fetchone()


def item_row(db, item_id):
    return localized(db.execute("""select i.*, m.size, m.mime, m.kind as file_kind, m.name as file_name
                         from market_items i join media m on m.id=i.asset where i.id=?""",
                      (item_id,)).fetchone(), "title", "summary", "tags")


SORTS = (("popular", "热门（下载最多）"), ("rating", "评分最高"), ("new", "最新上架"), ("name", "标题"))
_ORDER = {"popular": "i.downloads desc, i.id desc",
          "rating": "rating desc, ratings desc, i.downloads desc, i.id desc",
          "new": "i.created desc, i.id desc",
          "name": "i.title asc, i.id desc"}


def visible_items(db, user, category="", search="", sort="popular"):
    company = company_of(user)
    where = ["i.status='live'", "(i.license<>'private' or i.company=? or ?)"]
    args = [company or -1, 1 if is_platform(user) else 0]
    if category:
        where.append("i.category=?")
        args.append(category)
    if search:
        where.append("(i.title like ? or i.summary like ? or i.tags like ? or i.author like ?)")
        like = f"%{search}%"
        args += [like, like, like, like]
    order = _ORDER.get(sort or "popular", _ORDER["popular"])
    return localized_rows(db.execute("""select i.*, m.size, m.mime, m.kind as file_kind, m.name as file_name,
                                (select count(*) from market_ratings r where r.item=i.id) as ratings,
                                (select coalesce(avg(r.stars),0) from market_ratings r where r.item=i.id) as rating
                         from market_items i join media m on m.id=i.asset
                         where """ + " and ".join(where) + " order by " + order, args).fetchall(),
                          "title", "summary", "tags")


def own_items(db, company):
    return localized_rows(db.execute("""select i.*, m.size, m.name as file_name from market_items i
                         join media m on m.id=i.asset where i.company=? order by i.id desc""",
                      (company,)).fetchall(), "title", "summary", "tags")


def pack_rows(db, company):
    return localized_rows(db.execute("""select d.item,d.asset,d.actor,d.rev,d.at,
                                i.title,i.title_en,i.category,i.company,i.license,i.version,i.cover,
                                m.size,m.kind
                         from market_downloads d
                         join market_items i on i.id=d.item
                         join media m on m.id=d.asset
                         where d.company=? order by d.at desc, d.item desc""",
                      (company,)).fetchall(), "title")


# ------------------------------------------------------------------ 动作 -
def acquire(db, user, item, company):
    """（在已打开的事务内）把条目复制进企业素材库并登记背包，返回新资产 id。

    积分：**首次**下载扣企业的分，并给素材提供者记「提供者收益」；
    重新下载（版本更新）不再扣分 —— 素材只算一次钱。
    """
    first = downloaded(db, company, item["id"]) is None
    if first:
        try:
            points.charge(db, company, "market", user["login"],
                          f'市场条目 #{int(item["id"])} {item["title"]}')
        except points.PointError as exc:
            raise MarketError(exc.status, str(exc)) from None
    asset = library.copy_asset(db, item["company"], item["asset"], company)
    db.execute("""insert into market_downloads(item,company,asset,actor,rev,at)
                  values(?,?,?,?,?,current_timestamp)
                  on conflict(item,company) do update set asset=excluded.asset,
                  actor=excluded.actor, rev=excluded.rev, at=current_timestamp""",
               (item["id"], company, asset, user["login"], item["version"]))
    db.execute("update market_items set downloads=downloads+1 where id=?", (item["id"],))
    if first:
        # 提供者收益：平台官方条目（company=0）不记
        points.reward(db, item["company"], "market_reward", user["login"],
                      f'条目被首次下载 #{int(item["id"])}')
    return asset


def download(db, user, item_id):
    item = item_row(db, item_id)
    if not item or item["status"] != "live":
        raise MarketError(404, "该条目不可下载。")
    ok, why = may_download(db, user, item)
    if not ok:
        raise MarketError(403, why)
    company = company_of(user)
    db.execute("begin immediate")
    try:
        asset = acquire(db, user, item, company)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return asset


UID = re.compile(r"[A-F][1-4]-[1-9]\d{0,6}")


def place_into_hall(db, user, item_id, hall_id, uid):
    """企业管理员：把市场条目放入自家展厅的某个部件位（写入草稿并 +1 revision）。"""
    if not user or user["role"] != "admin":
        raise MarketError(403, "请用企业管理员账号放入展厅。")
    company = company_of(user)
    if company_kind(db, company) != "tenant":
        raise MarketError(403, "请用企业账号放入展厅。")
    item = item_row(db, item_id)
    if not item or item["status"] != "live":
        raise MarketError(404, "该条目不可下载。")
    ok, why = may_download(db, user, item)
    if not ok:
        raise MarketError(403, why)
    uid = (uid or "").strip().upper()
    if not UID.fullmatch(uid):
        raise MarketError(400, "请填写有效的部件位（如 C1-1 / D1-1 / A1-1）。")
    row = db.execute("select id,draft from halls where id=? and company=?", (hall_id, company)).fetchone()
    if not row:
        raise MarketError(404, "展厅不存在，或不属于你的企业。")
    try:
        cfg = json.loads(row["draft"] or "{}")
    except ValueError:
        cfg = {}
    if not isinstance(cfg, dict):
        cfg = {}
    db.execute("begin immediate")
    try:
        asset = acquire(db, user, item, company)
        refs = cfg.get("resources") if isinstance(cfg.get("resources"), dict) else {}
        refs[uid] = asset
        cfg["resources"] = refs
        db.execute("update halls set draft=? where id=?", (json.dumps(cfg, ensure_ascii=False), hall_id))
        db.execute("update hall_state set revision=coalesce(revision,0)+1 where hall=?", (hall_id,))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return asset


def register(db, data):
    """素材提供者自助注册：建一个负 id 的 provider company（enabled=0 待审核）+ 管理员账号。"""
    name = clean(data.get("name"), MAX_TITLE)
    login = (data.get("login") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.-]{3,48}", login):
        raise MarketError(400, "登录名需为 3–48 位英文字母、数字、点、横线或下划线。")
    if db.execute("select 1 from users where login=?", (login,)).fetchone():
        raise MarketError(409, "该登录名已被占用。")
    if db.execute("select 1 from companies where name=?", (name,)).fetchone():
        raise MarketError(409, "该名称已被占用。")
    cid = next_provider_id(db)
    db.execute("begin immediate")
    try:
        db.execute("insert into companies(id,name,enabled,plan,kind) values(?,?,0,?, 'provider')",
                   (cid, name, "provider_free"))
        db.execute("insert into users(login,password,role,company,enabled) values(?,?,'admin',?,1)",
                   (login, password_hash(data.get("password") or ""), cid))
        db.commit()
    except Exception:
        db.rollback()
        raise
    return cid


def create_item(db, user, data):
    """上架：平台（官方，源文件来自 company 0）或提供者（源文件来自自己），提供者需审核。"""
    if is_platform(user):
        source, status = 0, ("live" if data.get("action") == "live" else "draft")
        author = clean(data.get("author"), MAX_TITLE, False, "平台官方")
    elif is_provider(db, user):
        source, status = company_of(user), "pending"
        author = clean(data.get("author"), MAX_TITLE, False, author_name(db, user))
    else:
        raise MarketError(403, "只有平台或素材提供者可以上架。")
    asset = _int(data.get("asset"))
    if not db.execute("select 1 from media where id=? and company=?", (asset, source)).fetchone():
        raise MarketError(400, "请选择你自己素材库里的源文件。")
    cover = _int(data.get("cover"))
    if cover and not db.execute("select 1 from media where id=? and company=?", (cover, source)).fetchone():
        cover = 0
    category = data.get("category") if data.get("category") in CATEGORY_NAMES else "other"
    license_ = data.get("license") if data.get("license") in LICENSE_NAMES else "free"
    item = db.execute("""insert into market_items(company,author,category,title,title_en,summary,
                         summary_en,tags,tags_en,license,status,asset,cover)
                         values(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (source, author, category, clean(data.get("title"), MAX_TITLE),
                       clean(data.get("title_en"), MAX_TITLE, False),
                       clean(data.get("summary"), MAX_SUMMARY, False),
                       clean(data.get("summary_en"), MAX_SUMMARY, False),
                       clean(data.get("tags"), MAX_TAGS, False),
                       clean(data.get("tags_en"), MAX_TAGS, False),
                       license_, status, asset, cover or None)).lastrowid
    db.execute("insert into market_files(item,asset) values(?,?) on conflict do nothing", (item, asset))
    return item


def item_action(db, user, item_id, action, note=""):
    item = item_row(db, item_id)
    if not item:
        raise MarketError(404, "条目不存在。")
    owner = is_provider(db, user) and item["company"] == company_of(user)
    if action == "delete" and (is_platform(user) or owner):
        db.execute("delete from market_items where id=?", (item_id,))
        return "已删除条目。"
    if action == "bump" and (is_platform(user) or owner):
        db.execute("update market_items set version=version+1, updated=current_timestamp where id=?", (item_id,))
        return "已发布新版本（版本号 +1）。"
    if is_platform(user):
        target = {"publish": "live", "unpublish": "draft", "reject": "rejected"}.get(action)
        if not target:
            raise MarketError(400, "未知操作。")
        db.execute("update market_items set status=?, updated=current_timestamp where id=?", (target, item_id))
        if action in ("publish", "reject"):
            db.execute("insert into market_reviews(item,actor,decision,note) values(?,?,?,?)",
                       (item_id, user["login"], target, clean(note, 200, False)))
        return "已更新条目状态。"
    if owner:
        target = {"submit": "pending", "withdraw": "draft"}.get(action)
        if not target:
            raise MarketError(400, "未知操作。")
        db.execute("update market_items set status=?, updated=current_timestamp where id=?", (target, item_id))
        return "已提交审核。" if action == "submit" else "已下架（仅自己可见）。"
    raise MarketError(403, "无权操作该条目。")


def set_provider(db, user, company_id, action):
    if not is_platform(user):
        raise MarketError(403, "仅平台管理员可审核素材提供者。")
    if company_kind(db, company_id) != "provider":
        raise MarketError(404, "该账号不是素材提供者。")
    if action == "approve":
        db.execute("update companies set enabled=1 where id=?", (company_id,))
        db.execute("insert into market_reviews(item,actor,decision,note) values(0,?,?,?)",
                   (user["login"], "provider", "通过提供者审核"))
        return "已通过。"
    if action == "disable":
        db.execute("update companies set enabled=0 where id=?", (company_id,))
        return "已停用。"
    raise MarketError(400, "未知操作。")


# ------------------------------------------------------------ 授权白名单 -
def grants_of(db, item_id):
    return db.execute("""select g.company, g.mode, c.name from market_grants g
                         left join companies c on c.id=g.company
                         where g.item=? order by g.company""", (item_id,)).fetchall()


def set_grant(db, user, item_id, company, action):
    """平台给「需授权」条目加/移除企业白名单。"""
    if not is_platform(user):
        raise MarketError(403, "仅平台管理员可设置授权。")
    if not item_row(db, item_id):
        raise MarketError(404, "条目不存在。")
    if company_kind(db, company) != "tenant":
        raise MarketError(400, "只能授权给企业账号。")
    if action == "add":
        db.execute("""insert into market_grants(item,company,mode) values(?,?, 'allow')
                      on conflict(item,company) do update set mode='allow'""", (item_id, company))
        return "已加入授权白名单。"
    if action == "remove":
        db.execute("delete from market_grants where item=? and company=?", (item_id, company))
        return "已移除授权。"
    raise MarketError(400, "未知操作。")


def grant_block(db, item, L):
    """后台条目卡上的白名单编辑区（只对「需授权」条目显示）。"""
    if item["license"] != "authorized":
        return ""
    tenants = db.execute("select id,name from companies where id>0 and kind='tenant' order by name").fetchall()
    rows = grants_of(db, item["id"])
    label = lambda r: ui.escape(r["name"] or ("#" + str(r["company"])))
    have = "、".join(label(r) for r in rows) or "（尚未授权任何企业）"
    opts = "".join(f'<option value="{int(t["id"])}">{ui.escape(t["name"])}</option>' for t in tenants)
    block = (f'<p class="muted">授权白名单：{have}</p>'
             f'<form method="post" action="{L}/grant" class="mkInline">'
             f'<input type="hidden" name="item" value="{int(item["id"])}">'
             f'<input type="hidden" name="action" value="add">'
             f'<select name="company">{opts}</select> <button>加入白名单</button></form>')
    if rows:
        ropts = "".join(f'<option value="{int(r["company"])}">{label(r)}</option>' for r in rows)
        block += (f'<form method="post" action="{L}/grant" class="mkInline">'
                  f'<input type="hidden" name="item" value="{int(item["id"])}">'
                  f'<input type="hidden" name="action" value="remove">'
                  f'<select name="company">{ropts}</select> <button class="ghost">移除</button></form>')
    return block


def rating_of(db, item_id):
    """条目均分（0 表示还没人评分）与评分人数。"""
    row = db.execute("select count(*) as n, avg(stars) as avg from market_ratings where item=?",
                     (item_id,)).fetchone()
    return float(row["avg"] or 0), int(row["n"] or 0)


def my_rating(db, company, item_id):
    row = db.execute("select stars from market_ratings where item=? and company=?",
                     (item_id, company)).fetchone()
    return int(row["stars"]) if row else 0


def stars_text(avg, n=5):
    full = int(round(avg))
    return "★" * full + "☆" * (n - full)


def rating_text(avg, count):
    return f'{stars_text(avg)} {avg:.1f}（{int(count)} 人评分）' if count else "尚无评分"


def set_rating(db, user, item_id, stars):
    """企业账号给已下载的条目评分（1–5 星，一企一票，可改）。"""
    if not user:
        raise MarketError(403, "请先登录企业账号再评分。")
    company = company_of(user)
    if company_kind(db, company) != "tenant":
        raise MarketError(403, "只有企业账号可以评分。")
    item = item_row(db, item_id)
    if not item or item["status"] != "live":
        raise MarketError(404, "该条目不存在或未上架。")
    if not downloaded(db, company, item_id):
        raise MarketError(403, "下载使用之后才可以评分。")
    if stars not in (1, 2, 3, 4, 5):
        raise MarketError(400, "请打 1–5 星。")
    db.execute("""insert into market_ratings(item,company,actor,stars,at)
                  values(?,?,?,?,current_timestamp)
                  on conflict(item,company) do update set stars=excluded.stars,
                  actor=excluded.actor, at=current_timestamp""",
               (item_id, company, user["login"], stars))
    return "感谢评分！"


def rating_block(db, user, item, L):
    """详情页的评分区：显示均分；下载过的企业可打分。"""
    avg, count = rating_of(db, item["id"])
    head = f'<p><b>{rating_text(avg, count)}</b></p>'
    if not user:
        return ui.section("评分", head + ui.hint("登录并下载后即可评分。"))
    company = company_of(user)
    if company_kind(db, company) != "tenant":
        return ui.section("评分", head)
    if not downloaded(db, company, item["id"]):
        return ui.section("评分", head + ui.hint("下载使用之后才可以评分。"))
    mine = my_rating(db, company, item["id"])
    btns = "".join(f'<button name="stars" value="{k}" class="btn ghost">{"★" * k}</button>' for k in (1, 2, 3, 4, 5))
    note = f'你已评 {mine} 星，可重新打分。' if mine else "尚未评分。"
    return ui.section("评分", head
                      + f'<form method="post" action="{L}/rate" class="mkInline">'
                      + f'<input type="hidden" name="item" value="{int(item["id"])}">{btns}</form>'
                      + ui.hint(note))


def pack_card(r, local):
    """背包卡片：条目发过新版（version > 下载时的 rev）时给出提示与一键更新。"""
    L = "/market" if local else ""
    newer = int(r["version"]) > int(r["rev"])
    return ui.card(_thumb(r, local) +
                   f'<h3>{ui.user_text(r["title"])}</h3>'
                   f'<p>来源：{"平台官方" if r["company"] == 0 else "素材提供者"}</p>'
                   f'<p>{LICENSE_NAMES[r["license"]]} · {fmt_size(r["size"])}</p>'
                   f'<p>下载：{ui.escape(r["actor"])} · {ui.escape(r["at"])} UTC · 你下载的是 V{int(r["rev"])}'
                   + (f' · <b>有新版本 V{int(r["version"])}</b>' if newer else "") + '</p>'
                   + (f'<form method="post" action="{L}/download" class="mkInline">'
                      f'<input type="hidden" name="item" value="{int(r["item"])}">'
                      f'<button class="btn">更新到最新版 V{int(r["version"])}</button></form>' if newer else "")
                   + f'<div><a class="btn ghost" href="/workbench">在编辑器里使用</a>'
                     f' <a class="btn ghost" href="{L}/view/{int(r["item"])}">3D 预览</a></div>', cls="mkCard")


# ------------------------------------------------------------------ 页面 -
def header(user, local, db=None, title="素材市场"):
    L = "/market" if local else ""
    bits = [ui.btn("市场首页", L + "/")]
    if user:
        bits.append(ui.btn("我的背包", L + "/pack"))
    if user and db is not None and is_provider(db, user):
        bits.append(ui.btn("我的作品", L + "/me"))
    if is_platform(user):
        bits.append(ui.btn("市场后台", L + "/admin"))
    if user:
        bits.append(f'<form method="post" action="/logout" class="mkInline">'
                    f'<button class="btn ghost">{ui.escape(user["login"])} · 退出</button></form>')
    else:
        bits += [ui.btn("登录", L + "/login"), ui.btn("成为提供者", L + "/join", ghost=True)]
    return ui.page_header(title, "".join(bits))


def style():
    return ('<style>.mkCards{gap:18px}.mkCard{padding:12px}'
            '.mkThumb{width:100%;aspect-ratio:4/3;object-fit:cover;border-radius:10px;background:#eef1f5;display:block}'
            '.mkCard h3{margin:8px 0 4px;font-size:15px}'
            '.mkCard p{margin:2px 0;color:#6e6e73;font-size:13px}'
            '.mkForm{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end}'
            '.mkForm label{min-width:170px}'
            '.mkThumbHalf{max-width:52%;margin:0 auto 6px}\n            .mkDetail{display:flex;gap:18px;align-items:flex-start}\n            .mkDetailView{flex:0 1 460px;max-width:520px;min-width:260px}\n            .mkDetailInfo{flex:1 1 340px;min-width:260px}\n            @media(max-width:820px){.mkDetail{flex-direction:column}.mkDetailView{flex:1 1 auto;max-width:100%}}\n                        .mkFrame{height:min(52vh,420px);border:0;border-radius:12px;background:#0f1116;display:block}'
            '.mkInline{display:inline}.mkInline button{cursor:pointer}'
            '</style>')


def _thumb(item, local, cls="mkThumb"):
    L = "/market" if local else ""
    if item["cover"]:
        return f'<img class="{cls}" loading="lazy" alt="" src="{L}/asset/{int(item["cover"])}">'
    return ('<div class="mkThumb" style="display:flex;align-items:center;justify-content:center;'
            'color:#94a3b8;font-size:14px">暂无封面</div>')


def _tags(text):
    return "".join(f'<span class="pill">{ui.escape(t)}</span>' for t in (text or "").split())


def card_for(db, user, item, local):
    L = "/market" if local else ""
    have = downloaded(db, company_of(user), item["id"])
    action = ('<span class="pill">已下载</span>' if have else
              f'<a class="btn" href="{L}/item/{int(item["id"])}">查看 / 下载</a>')
    return ui.card(_thumb(item, local) +
                   f'<h3>{ui.user_text(item["title"])}</h3>'
                   f'<div>{ui.pill(CATEGORY_NAMES[item["category"]])} {ui.pill(LICENSE_NAMES[item["license"]])} {_tags(item["tags"])}</div>'
                   f'<p>{author_text(item["author"])} · {fmt_size(item["size"])} · {int(item["downloads"])} 次下载</p>'
                   f'<p>{rating_text(float(item["rating"] or 0), int(item["ratings"] or 0))}</p>'
                   f'<div>{action}</div>', cls="mkCard")


def asset_options(db, company, images_only=False, pick="请先在素材库上传素材"):
    rows = library.catalog(db, company)
    if images_only:
        rows = [r for r in rows if r["kind"] == "image"]
    if not rows:
        return f'<option value="0">{ui.escape(pick)}</option>'
    return "".join(f'<option value="{int(r["id"])}">{ui.escape(r["name"])} · {ui.escape(r["kind"])} · {fmt_size(r["size"])}</option>'
                   for r in rows)


def publish_form(db, user, local, note=""):
    L = "/market" if local else ""
    company = 0 if is_platform(user) else company_of(user)
    cat_html = "".join(f'<option value="{k}">{ui.escape(n)}</option>' for k, n in CATEGORIES)
    lic_html = "".join(f'<option value="{k}">{ui.escape(n)}</option>' for k, n in LICENSES)
    return (ui.hint(note) + f'<form method="post" action="{L}/publish" class="mkForm">'
            f'<label>分类<select name="category">{cat_html}</select></label>'
            f'<label>标题<input name="title" maxlength="{MAX_TITLE}" required></label>'
            f'<label>作者署名<input name="author" maxlength="{MAX_TITLE}" value="{ui.escape(author_name(db, user))}"></label>'
            f'<label>标签（空格分隔）<input name="tags" maxlength="{MAX_TAGS}"></label>'
            f'<label>英文标题（留空=中文标题）<input name="title_en" maxlength="{MAX_TITLE}"></label>'
            f'<label>英文标签（空格分隔，留空=中文标签）<input name="tags_en" maxlength="{MAX_TAGS}"></label>'
            f'<label>英文简介（留空=中文简介）<textarea name="summary_en" rows="2"></textarea></label>'
            f'<label>授权<select name="license">{lic_html}</select></label>'
            f'<label>源文件<select name="asset">{asset_options(db, company, pick="先在素材库上传文件")}</select></label>'
            f'<label>或直接上传源文件<input type="file" data-upload-target="asset" accept=".png,.jpg,.jpeg,.webp,.mp4,.webm,.glb"></label>'
            f'<label>封面（图片）<select name="cover">{asset_options(db, company, True, "可留空")}</select></label>'
            f'<label>或直接上传封面<input type="file" data-upload-target="cover" accept=".png,.jpg,.jpeg,.webp"></label>'
            f'<label>简介<textarea name="summary" rows="2"></textarea></label>'
            + ('<p class="actions"><button name="action" value="live">直接上架</button>'
               '<button name="action" value="draft" class="ghost">存草稿</button></p>'
               if is_platform(user) else
               '<p class="actions"><button>提交审核</button></p>')
            + '</form>'
            + f'<output id="mkUploadOut" role="status"></output><script src="{L}/upload.js" defer></script>'
            + '<script src="/i18n.js" defer></script>')


def home_page(db, user, local, category="", search="", sort="popular"):
    items = visible_items(db, user, category, search, sort)
    L = "/market" if local else ""
    picks = "".join(f'<option value="{k}"{" selected" if k == category else ""}>{ui.escape(n)}</option>'
                    for k, n in CATEGORIES)
    filters = (f'<form method="get" action="{L}/" class="mkForm">'
               f'<label>分类<select name="c"><option value="">全部</option>{picks}</select></label>'
               f'<label>搜索<input name="q" type="search" maxlength="40" value="{ui.escape(search)}"></label>'
               f'<label>排序<select name="s">'
               + "".join(f'<option value="{k}"{" selected" if k == sort else ""}>{ui.escape(n)}</option>'
                         for k, n in SORTS)
               + '</select></label>'
               f'<button>筛选</button></form>')
    cards = "".join(card_for(db, user, i, local) for i in items)
    body = (ui.pills([("条目", str(len(items))), ("分类", CATEGORY_NAMES.get(category, "全部")),
                      ("身份", "平台" if is_platform(user) else
                       ("素材提供者" if is_provider(db, user) else ("企业" if user else "访客")))])
            + ui.section("挑选素材",
                         filters + (ui.grid(cards, cols=4, cls="mkCards") if cards else
                                    ui.hint("还没有已上架的条目。素材提供者可先注册账号，再到「我的作品」上架。")))
            + ui.actions(ui.btn("成为素材提供者", L + "/join", ghost=True) if not user else ""))
    return header(user, local, db) + style() + body


def item_page(db, user, local, item_id):
    item = item_row(db, item_id)
    if not item or item["status"] != "live" or not can_view(db, user, item):
        raise MarketError(404, "该条目不存在或未上架。")
    L = "/market" if local else ""
    have = downloaded(db, company_of(user), item["id"])
    ok, why = may_download(db, user, item)
    preview = f'<a class="btn ghost" href="{L}/view/{int(item["id"])}">3D 预览 / 查看</a>'
    if have:
        action = ui.hint(f'已下载到你的背包（素材 #{int(have["asset"])}）。可在「我的背包」或素材库里使用。')
    elif ok:
        action = (f'<form method="post" action="{L}/download" class="mkInline">'
                  f'<input type="hidden" name="item" value="{int(item["id"])}"><button class="btn">下载到我的背包</button></form>')
    else:
        link = "" if user else f' <a href="{L}/login">登录</a>'
        action = ui.hint(why) + (f'<p>{link}</p>' if link else "")
    files = db.execute("""select f.asset, m.name, m.kind, m.size from market_files f
                          join media m on m.id=f.asset where f.item=? order by m.id""", (item["id"],)).fetchall()
    rows = "".join(f'<tr><td>{ui.escape(f["name"])}</td><td>{ui.escape(f["kind"])}</td>'
                   f'<td>{fmt_size(f["size"])}</td></tr>' for f in files)
    # 左：预览（模型给可拖动 3D，图片给原图）；右：全部信息与提示
    if item["file_kind"] == "model":
        viewer = (f'<iframe class="mkFrame" title="3D 预览" loading="lazy" '
                  f'src="{L}/view/{int(item["id"])}"></iframe>')
    else:
        viewer = _thumb(item, local, "mkThumb")
    place = ""
    if user and user["role"] == "admin" and company_kind(db, company_of(user)) == "tenant":
        halls = db.execute("select id,name,draft from halls where company=? order by id",
                           (company_of(user),)).fetchall()
        uids = set()
        for hh in halls:
            try:
                for it in (json.loads(hh["draft"] or "{}").get("layout") or []):
                    if isinstance(it, dict) and it.get("instance"):
                        uids.add(str(it["instance"]))
            except ValueError:
                pass
        hopts = "".join(f'<option value="{int(hh["id"])}">{ui.escape(hh["name"])}</option>' for hh in halls)
        dopts = "".join(f'<option value="{ui.escape(u)}"></option>' for u in sorted(uids))
        place = (ui.section("放入我的展厅",
                            ui.hint("选一个展厅与部件位（如 C1-1 圆形展台、D1-1 画面墙位），会写入该展厅草稿；"
                                    "编辑器刷新后即可看到，再点「发布」就上线。")
                            + f'<form method="post" action="{L}/place" class="mkForm">'
                            + f'<input type="hidden" name="item" value="{int(item["id"])}">'
                            + f'<label>展厅<select name="hall">{hopts}</select></label>'
                            + f'<label>部件位<input name="uid" list="mkUids" required placeholder="C1-1"></label>'
                            + f'<datalist id="mkUids">{dopts}</datalist>'
                            + '<p class="actions"><button>放入展厅</button></p></form>'))
    info = ui.card(f'<h3>{ui.user_text(item["title"])}</h3>'
                   + ui.pills([("分类", CATEGORY_NAMES[item["category"]]),
                               ("授权", LICENSE_NAMES[item["license"]]),
                               ("作者", author_text(item["author"])),
                               ("下载", str(int(item["downloads"]))),
                               ("评分", rating_text(*rating_of(db, item["id"]))),
                               ("版本", f'V{int(item["version"])}')])
                   + f'<p>{ui.user_text(item["summary"]) or "（暂无简介）"}</p>'
                   + f'<div>{_tags(item["tags"])}</div>'
                   + ui.actions(preview, action), cls="mkCard")
    body = ('<div class="mkDetail">'
            + f'<div class="mkDetailView">{viewer}</div>'
            + f'<div class="mkDetailInfo">{info}{rating_block(db, user, item, L)}{place}'
            + ui.section("包含文件",
                         f'<table class="table"><thead><tr><th>文件</th><th>类型</th><th>大小</th></tr></thead>'
                         f'<tbody>{rows}</tbody></table>')
            + ui.actions(ui.btn("返回市场", L + "/")) + '</div></div>')
    return header(user, local, db) + style() + body


def pack_page(db, user, local):
    if company_kind(db, company_of(user)) != "tenant":
        raise MarketError(403, "请用企业账号登录后查看背包。")
    L = "/market" if local else ""
    rows = pack_rows(db, company_of(user))
    used = sum(int(r["size"]) for r in rows)
    cards = "".join(pack_card(r, local) for r in rows)
    body = (ui.pills([("已下载", str(len(rows))), ("占用", fmt_size(used)),
                      ("积分", str(points.balance(db, company_of(user))))])
            + ui.section("我的背包",
                         ui.hint("从市场下载的素材已进入你的素材库（与上传的素材共用同一份空间配额），可在编辑器里直接使用。"
                                 "首次下载会按价目扣积分（重新下载／版本更新不再扣）；积分明细在平台工作台的「积分与明细」。")
                         + (ui.grid(cards, cols=4, cls="mkCards") if cards else ui.hint("背包是空的，去市场挑一件吧。")))
            + ui.actions(ui.btn("回市场继续挑", L + "/")))
    return header(user, local, db, title="我的背包") + style() + body


def provider_page(db, user, local):
    if not is_provider(db, user):
        raise MarketError(403, "请用素材提供者账号登录。")
    L = "/market" if local else ""
    company = company_of(user)
    used, limit = library.usage(db, company)
    enabled = db.execute("select enabled from companies where id=?", (company,)).fetchone()
    state = "审核通过" if enabled and enabled[0] else "待平台审核（通过后才能上架）"
    earned = points.balance(db, company)
    items = own_items(db, company)
    cards = "".join(ui.card(_thumb(i, local) + f'<h3>{ui.escape(i["title"])}</h3>'
                           f'<p>{CATEGORY_NAMES[i["category"]]} · {LICENSE_NAMES[i["license"]]} · '
                           f'{STATUS_NAMES.get(i["status"], i["status"])} · {int(i["downloads"])} 次下载</p>'
                           f'<form method="post" action="{L}/item-action" class="mkInline">'
                           f'<input type="hidden" name="item" value="{int(i["id"])}">'
                           f'<button name="action" value="submit">提交审核</button><button name="action" value="bump">发新版</button>'
                           f'<button name="action" value="withdraw" class="ghost">下架</button>'
                           f'<button name="action" value="delete" class="ghost">删除</button></form>', cls="mkCard")
                   for i in items)
    body = (ui.pills([("账号状态", state), ("已用空间", f'{fmt_size(used)} / {fmt_size(limit)}'),
                      ("已上架", str(sum(1 for i in items if i["status"] == "live"))),
                      ("总下载", str(sum(int(i["downloads"]) for i in items))),
                      ("积分", str(earned))])
            + ui.section("上传素材", ui.hint("素材文件在「素材库」里上传（可传图片 / 视频 / GLB 模型），上传后回到这里上架。"
                                            "条目被企业首次下载会按「提供者收益」给你加积分。")
                         + ui.actions(ui.btn("打开素材库上传", "/library")))
            + ui.section("新增条目", publish_form(db, user, local, "提交后进入平台审核，通过后才公开。"))
            + ui.section("我的作品", ui.grid(cards, cols=2, cls="mkCards") if cards else ui.hint("还没有作品。")))
    return header(user, local, db, title="我的作品 · 素材提供者") + style() + body


def admin_page(db, user, local):
    if not is_platform(user):
        raise MarketError(403, "仅平台管理员可管理市场。")
    L = "/market" if local else ""
    pending = db.execute("""select i.*, c.name as who from market_items i
                            left join companies c on c.id=i.company
                            where i.status='pending' order by i.id""").fetchall()
    queue = "".join(ui.card(f'<h3>{ui.escape(i["title"])}</h3>'
                            f'<p>来自：{ui.escape(i["who"] or "平台")} · {CATEGORY_NAMES[i["category"]]} · '
                            f'{LICENSE_NAMES[i["license"]]}</p>'
                            f'<form method="post" action="{L}/item-action" class="mkInline">'
                            f'<input type="hidden" name="item" value="{int(i["id"])}">'
                            f'<button name="action" value="publish">通过并上架</button>'
                            f'<button name="action" value="reject" class="ghost">驳回</button></form>', cls="mkCard")
                    for i in pending)
    providers = db.execute("""select c.id,c.name,c.enabled,u.login from companies c
                              join users u on u.company=c.id where c.kind='provider' order by c.id""").fetchall()
    plist = "".join(f'<p>{ui.escape(p["name"])} · {ui.escape(p["login"])} · '
                    f'{"已通过" if p["enabled"] else "待审核"} '
                    f'<form method="post" action="{L}/provider" class="mkInline">'
                    f'<input type="hidden" name="company" value="{int(p["id"])}">'
                    f'<button name="action" value="approve">通过</button>'
                    f'<button name="action" value="disable" class="ghost">停用</button></form></p>'
                    for p in providers)
    items = db.execute("""select i.*, m.size, c.name as who from market_items i
                          join media m on m.id=i.asset
                          left join companies c on c.id=i.company order by i.id desc""").fetchall()
    listed = "".join(ui.card(f'<h3>{ui.escape(i["title"])}</h3>'
                             f'<p>{ui.escape(i["who"] or "平台官方")} · {CATEGORY_NAMES[i["category"]]} · '
                             f'{LICENSE_NAMES[i["license"]]} · {STATUS_NAMES.get(i["status"], i["status"])} · {fmt_size(i["size"])}</p>'
                             f'<form method="post" action="{L}/item-action" class="mkInline">'
                             f'<input type="hidden" name="item" value="{int(i["id"])}">'
                             f'<button name="action" value="publish">上架</button><button name="action" value="bump">发新版</button>'
                             f'<button name="action" value="unpublish" class="ghost">下架</button>'
                             f'<button name="action" value="delete" class="ghost">删除</button></form>'
                             + grant_block(db, i, L), cls="mkCard")
                     for i in items)
    body = (ui.section("待审核（素材提供者提交）", ui.grid(queue, cols=2, cls="mkCards") if queue else ui.hint("暂无待审核条目。"))
            + ui.section("素材提供者", plist or ui.hint("还没有提供者注册。"))
            + ui.section("官方发布", publish_form(db, user, local, "源文件与封面都来自平台素材库（company 0）。"))
            + ui.section("全部条目", ui.grid(listed, cols=2, cls="mkCards") if listed else ui.hint("还没有条目。")))
    return header(user, local, db, title="市场后台") + style() + body


def join_page(db, user, local):
    L = "/market" if local else ""
    body = ui.card('<h3>成为素材提供者</h3>'
                   + f'<form method="post" action="{L}/join">'
                   + ui.input_box("name", "工作室 / 店铺名称", limit=MAX_TITLE)
                   + ui.input_box("login", "登录名（3–48 位英文/数字）", limit=48)
                   + ui.input_box("password", "密码（6–12 位）", "password", 12)
                   + '<p class="actions"><button>注册并提交审核</button></p></form>'
                   + ui.hint("注册后由平台审核；通过后即可上传素材并上架。企业账号无需注册，直接用原账号登录下载。"), cls="mkCard")
    return header(None, local, db, title="素材提供者注册") + style() + body


def join_done_page(db, local):
    L = "/market" if local else ""
    return (header(None, local, db, title="已提交审核") + style()
            + ui.card('<h3>已提交，等待平台审核</h3>'
                      + ui.hint("平台通过后即可用该账号登录，上传素材并上架。")
                      + ui.actions(ui.btn("返回市场", L + "/")), cls="mkCard"))


def login_page(db, user, local):
    body = ui.card('<h3>登录市场</h3>'
                   '<form method="post" action="/login">'
                   + ui.input_box("login", "登录账号", limit=48)
                   + ui.input_box("password", "密码", "password", 128)
                   + '<p class="actions"><button>登录</button></p></form>'
                   + ui.hint("企业与素材提供者共用登录；企业下载素材，提供者管理作品。"), cls="mkCard")
    return header(None, local, db, title="登录") + style() + body


# ------------------------------------------------------------------ 文件 / 入口 -
def _stream(h, db, row, public=False):
    return library.stream(h, db, row, public=public)


def safe_asset(db, user, aid, cover_only=False):
    row = db.execute("select id,name,kind,mime,size,company from media where id=?", (aid,)).fetchone()
    if not row:
        raise MarketError(404, "文件不存在。")
    if is_platform(user) or row["company"] == company_of(user):
        return row
    if db.execute("select 1 from market_items where cover=? and status='live'", (aid,)).fetchone():
        return row
    live = db.execute("""select i.* from market_files f join market_items i on i.id=f.item
                         where f.asset=? and i.status='live' limit 1""", (aid,)).fetchone()
    if not live or cover_only:
        raise MarketError(404, "文件不存在。")
    ok, _why = may_download(db, user, live)
    if not ok:
        raise MarketError(403, "该文件需要先获得下载授权。")
    return row


def host_path(path):
    raw = path.split("?", 1)[0]
    if raw == "/market":
        return "/", True
    if raw.startswith("/market/"):
        return raw[7:], True
    return raw, False


def is_market_request(host_kind, path):
    if host_kind == "market":
        return True
    return host_kind == "platform" and host_path(path)[1]


def get(h, db, user, local):
    import scene
    path, _ = host_path(h.path)
    if path == "/upload.js":
        # 上架表单的「直接上传」脚本（同源静态资源，配合 page CSP 的 script-src 'self'）
        return scene.send(h, (ROOT / "market_upload.js").read_bytes(), "text/javascript", cache="no-store")
    if path.startswith("/assets/"):
        # 本机预览页是 /market/view/<id>（深一层），引擎的 ../assets/ 会解析到 /market/assets/…：
        # 统一按公开运行时资源直接发送，别让 KTX2/贴图 404 或要登录。
        return scene.serve_asset(h, path)
    if path in ("/", ""):
        return h.reply(200, home_page(db, user, local, param(h.path, "c", 20), param(h.path, "q", 40),
                                      param(h.path, "s", 12)),
                       body_class="market", seo={"title": "素材市场 · 3D 数字展厅"})
    if path == "/login":
        return h.reply(200, login_page(db, user, local), body_class="market",
                       seo={"title": "登录 · 素材市场", "robots": "noindex,nofollow"})
    if path == "/join":
        return h.reply(200, join_page(db, user, local), body_class="market",
                       seo={"title": "成为素材提供者 · 素材市场"})
    if path == "/pack":
        return h.reply(200, pack_page(db, user, local), body_class="market",
                       seo={"title": "我的背包 · 素材市场", "robots": "noindex,nofollow"})
    if path == "/me":
        return h.reply(200, provider_page(db, user, local), body_class="market",
                       seo={"title": "我的作品 · 素材提供者", "robots": "noindex,nofollow"})
    if path == "/admin":
        return h.reply(200, admin_page(db, user, local), body_class="market",
                       seo={"title": "市场后台 · 平台管理", "robots": "noindex,nofollow"})
    if path == "/workbench":
        ext = (getattr(h.server, "external_origin", None) or "").rstrip("/")
        return h.redirect(ext + "/workbench" if ext else "/", 302)
    match = re.fullmatch(r"/item/([1-9]\d{0,14})", path)
    if match:
        return h.reply(200, item_page(db, user, local, int(match.group(1))), body_class="market",
                       seo={"title": "素材详情 · 素材市场"})
    match = re.fullmatch(r"/view/([1-9]\d{0,14})", path)
    if match:
        item = item_row(db, int(match.group(1)))
        if not item or item["status"] != "live" or not can_view(db, user, item):
            raise MarketError(404, "该条目不存在或未上架。")
        if item["file_kind"] != "model":
            raise h.redirect(("/market" if local else "") + f'/asset/{int(item["cover"] or item["asset"])}', 302)
        return scene.asset_preview(h, db, item["asset"], item["title"], guest=True)
    match = re.fullmatch(r"/asset/([1-9]\d{0,14})", path)
    if match:
        return _stream(h, db, safe_asset(db, user, int(match.group(1)), cover_only=True), public=True)
    match = re.fullmatch(r"/file/([1-9]\d{0,14})", path)
    if match:
        row = safe_asset(db, user, int(match.group(1)))
        return _stream(h, db, row, public=row["kind"] == "image")
    raise MarketError(404, "页面不存在。")


def post(h, db, user, data, local):
    path, _ = host_path(h.path)
    L = "/market" if local else ""
    if path == "/download":
        download(db, user, _int(data.get("item")))
        return h.redirect(L + "/pack", 303)
    if path == "/join":
        register(db, data)
        return h.reply(200, join_done_page(db, local), body_class="market",
                       seo={"title": "已提交审核 · 素材市场", "robots": "noindex,nofollow"})
    if path == "/publish":
        create_item(db, user, data)
        db.commit()
        return h.redirect(L + ("/admin" if is_platform(user) else "/me"), 303)
    if path == "/item-action":
        item_action(db, user, _int(data.get("item")), data.get("action") or "", data.get("note") or "")
        db.commit()
        return h.redirect(L + ("/admin" if is_platform(user) else "/me"), 303)
    if path == "/place":
        hall = _int(data.get("hall"))
        place_into_hall(db, user, _int(data.get("item")), hall, data.get("uid") or "")
        return h.redirect("/scene/%d-edit" % hall, 303)
    if path == "/rate":
        set_rating(db, user, _int(data.get("item")), _int(data.get("stars")))
        db.commit()
        return h.redirect(L + "/item/" + str(_int(data.get("item"))), 303)
    if path == "/grant":
        set_grant(db, user, _int(data.get("item")), _int(data.get("company")), data.get("action") or "")
        db.commit()
        return h.redirect(L + "/admin", 303)
    if path == "/provider":
        set_provider(db, user, _int(data.get("company")), data.get("action") or "")
        db.commit()
        return h.redirect(L + "/admin", 303)
    raise MarketError(404, "页面不存在。")
