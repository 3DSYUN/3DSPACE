"""门户访问统计：按天聚合的浏览量，够用、轻、无个人数据。

- 只记「哪一天 / 哪一类页面 / 哪一个对象 / 多少次」，不存 IP、不存 UA、不存完整 URL。
- 爬虫按 User-Agent 过滤，免得搜索引擎抓一遍就把数字顶上去。
- 数据保留 `KEEP_DAYS` 天，启动时顺手清理。
"""
import datetime
import re

SCHEMA = """
create table if not exists portal_views(
 day text not null, kind text not null, target text not null, hits integer not null default 0,
 primary key(day, kind, target));
create index if not exists portal_views_kind on portal_views(kind, target);
"""

# 页面类别：门户首页 / 分类页 / 3D 展馆漫游 / 解决方案专题页 / 企业主页 / 展厅 / Logo 墙
KINDS = ("portal", "category", "tour", "solution", "company", "hall", "wall")
LABELS = {"portal": "门户首页", "category": "分类页", "tour": "3D 漫游",
          "solution": "解决方案页", "company": "企业主页", "hall": "展厅", "wall": "Logo 墙"}

KEEP_DAYS = 400

_BOT = re.compile(r"bot|spider|crawl|slurp|bingpreview|facebookexternalhit|whatsapp|telegram|"
                  r"headless|phantom|monitor|uptime|pingdom|curl|wget|python-requests|httpx|"
                  r"go-http|java/|libwww|scrapy", re.I)


def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")
    prune(db)


def today():
    return datetime.date.today().isoformat()


def is_bot(user_agent):
    return bool(_BOT.search(user_agent or ""))


def record(db, kind, target="", day=None):
    """+1 浏览。调用方通常在请求的写事务里，开销就是一条 upsert。"""
    if kind not in KINDS:
        raise ValueError(f"未知的统计类别：{kind}")
    db.execute("""insert into portal_views(day,kind,target,hits) values(?,?,?,1)
                  on conflict(day,kind,target) do update set hits=hits+1""",
               (day or today(), kind, str(target)))


def record_view(h, db, kind, target=""):
    """请求级入口：自动跳过爬虫。"""
    if is_bot(h.headers.get("User-Agent", "")):
        return
    record(db, kind, target)


def prune(db, keep=KEEP_DAYS):
    cutoff = (datetime.date.today() - datetime.timedelta(days=keep)).isoformat()
    db.execute("delete from portal_views where day < ?", (cutoff,))


def _since(days):
    return (datetime.date.today() - datetime.timedelta(days=max(1, days) - 1)).isoformat()


def totals(db, days=30):
    """各类别的合计：{'portal': 12, 'hall': 3, ...}"""
    rows = db.execute("""select kind,sum(hits) as hits from portal_views where day>=?
                         group by kind""", (_since(days),))
    got = {r["kind"]: r["hits"] for r in rows}
    return {kind: got.get(kind, 0) for kind in KINDS}


def series(db, days=30, kind=None, target=None):
    """按天的时间序列，缺失的日期补 0，方便直接画出来。"""
    where, params = ["day>=?"], [_since(days)]
    if kind:
        where.append("kind=?")
        params.append(kind)
    if target is not None:
        where.append("target=?")
        params.append(str(target))
    got = {r["day"]: r["hits"] for r in
           db.execute("select day,sum(hits) as hits from portal_views where " + " and ".join(where)
                      + " group by day", params)}
    start = datetime.date.fromisoformat(_since(days))
    return [(start + datetime.timedelta(days=i)).isoformat()
            for i in range(days)], [got.get((start + datetime.timedelta(days=i)).isoformat(), 0)
                                    for i in range(days)]


def top(db, kind, days=30, limit=10, targets=None):
    """某类页面里浏览量最高的对象。targets 可以限定到自己的展厅。"""
    where, params = ["kind=?", "day>=?"], [kind, _since(days)]
    if targets is not None:
        ids = [str(t) for t in targets]
        if not ids:
            return []
        where.append("target in (" + ",".join("?" * len(ids)) + ")")
        params += ids
    params.append(max(1, int(limit)))
    return db.execute("select target,sum(hits) as hits from portal_views where " + " and ".join(where)
                      + " group by target order by hits desc limit ?", params).fetchall()


def for_company(db, company, days=30):
    """某企业的数字：企业主页 + 它名下每个展厅。"""
    halls = [r[0] for r in db.execute("select id from halls where company=?", (company,))]
    where = ["day>=?"]
    params = [_since(days)]
    clauses = ["(kind='company' and target=?)"]
    params.append(str(company))
    if halls:
        clauses.append("(kind='hall' and target in (" + ",".join("?" * len(halls)) + "))")
        params += [str(h) for h in halls]
    where.append("(" + " or ".join(clauses) + ")")
    rows = db.execute("select kind,target,sum(hits) as hits from portal_views where "
                      + " and ".join(where) + " group by kind,target", params).fetchall()
    total = sum(r["hits"] for r in rows)
    company_hits = sum(r["hits"] for r in rows if r["kind"] == "company")
    hall_hits = {int(r["target"]): r["hits"] for r in rows if r["kind"] == "hall"}
    return {"total": total, "company": company_hits, "halls": hall_hits, "hall_ids": halls}


def for_company_series(db, company, days=14):
    """某企业按天的浏览量（企业主页 + 它的展厅），缺失日期补 0。"""
    halls = [r[0] for r in db.execute("select id from halls where company=?", (company,))]
    clauses = ["(kind='company' and target=?)"]
    params = [_since(days), str(company)]
    if halls:
        clauses.append("(kind='hall' and target in (" + ",".join("?" * len(halls)) + "))")
        params += [str(h) for h in halls]
    got = {r["day"]: r["hits"] for r in db.execute(
        "select day,sum(hits) as hits from portal_views where day>=? and ("
        + " or ".join(clauses) + ") group by day", params)}
    start = datetime.date.fromisoformat(_since(days))
    stamps = [(start + datetime.timedelta(days=i)).isoformat() for i in range(days)]
    return stamps, [got.get(stamp, 0) for stamp in stamps]
