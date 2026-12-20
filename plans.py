"""套餐：把空间配额、数量上限和功能开关打成一个档位，按企业分配。

未分配套餐的企业不额外受限（与旧版行为一致）；显式分配后才按套餐约束。
"""
import json

# 可被套餐控制的能力（图片素材始终可用，不在此列）。
FEATURES = {
    "video": "视频素材",
    "model": "三维模型（GLB）",
    "history": "发布历史与回退",
    "brand": "自定义 Logo 形象墙",
    "tour": "分类 3D 展馆漫游（3D 展位）",
    "package": "展厅离线打包（本机独立展示）",
    "market_download": "从素材市场下载素材",
    "market_publish": "在素材市场上架素材（素材提供者）",
}

# 内置档位：code, 名称, 空间MiB, 展厅上限, 会员上限, 功能, 类型
CATALOG = [
    ("trial", "试用版", 512, 1, 2, [], "tenant"),
    ("basic", "基础版", 5120, 3, 10, ["video"], "tenant"),
    ("pro", "专业版", 20480, 10, 50, ["video", "model", "history", "brand", "tour", "package",
                                      "market_download"], "tenant"),
    ("ultimate", "旗舰版", 102400, 50, 200, ["video", "model", "history", "brand", "tour", "package",
                                             "market_download"], "tenant"),
    # 素材提供者（外部注册会员）：只供货、不开展厅，空间即上传配额
    ("provider_free", "提供者 · 免费", 1024, 0, 0, ["market_publish", "model", "video"], "provider"),
    ("provider_pro", "提供者 · 专业", 20480, 0, 0, ["market_publish", "model", "video"], "provider"),
]

SCHEMA = """
create table if not exists plans(
 code text primary key, name text not null, quota_mib integer not null,
 max_halls integer not null, max_members integer not null, features text not null,
 kind text not null default 'tenant');
"""


def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")
    if "plan" not in {r[1] for r in db.execute("pragma table_info(companies)")}:
        db.execute("alter table companies add column plan text")
    if "kind" not in {r[1] for r in db.execute("pragma table_info(companies)")}:
        # 企业(tenant) 为正 id；素材提供者(provider) 用负 id，天然被 id>0 的列表排除。
        db.execute("alter table companies add column kind text not null default 'tenant'")
    if "kind" not in {r[1] for r in db.execute("pragma table_info(plans)")}:
        db.execute("alter table plans add column kind text not null default 'tenant'")
    for code, name, quota, halls, members, features, kind in CATALOG:
        db.execute("""insert into plans(code,name,quota_mib,max_halls,max_members,features,kind)
                      values(?,?,?,?,?,?,?) on conflict(code) do nothing""",
                   (code, name, quota, halls, members, json.dumps(features), kind))


def catalog(db, kind=None):
    if kind:
        return db.execute("select * from plans where kind=? order by quota_mib, code", (kind,)).fetchall()
    return db.execute("select * from plans order by kind, quota_mib, code").fetchall()


def kind_of(db, code):
    if not code:
        return ""
    row = db.execute("select kind from plans where code=?", (code,)).fetchone()
    return (row[0] or "tenant") if row else ""


def get(db, code):
    if not code:
        return None
    return db.execute("select * from plans where code=?", (code,)).fetchone()


def plan_code(db, company):
    row = db.execute("select plan from companies where id=?", (company,)).fetchone()
    return (row[0] or "") if row else ""


def assign(db, company, code):
    if code and not get(db, code):
        raise ValueError("套餐不存在。")
    if code:
        row = db.execute("select kind from companies where id=?", (company,)).fetchone()
        company_kind = (row[0] or "tenant") if row else "tenant"
        if kind_of(db, code) != company_kind:
            raise ValueError("套餐类型与账号类型不匹配。")
    db.execute("update companies set plan=? where id=?", (code or None, company))


def save(db, code, name, quota_mib, max_halls, max_members, features):
    db.execute("""insert into plans(code,name,quota_mib,max_halls,max_members,features) values(?,?,?,?,?,?)
                  on conflict(code) do update set name=excluded.name, quota_mib=excluded.quota_mib,
                  max_halls=excluded.max_halls, max_members=excluded.max_members, features=excluded.features""",
               (code, name, quota_mib, max_halls, max_members,
                json.dumps(sorted(set(features) & set(FEATURES)))))


def plan_of(db, company):
    """The assigned plan row, or None when the tenant is unrestricted."""
    return get(db, plan_code(db, company))


def limits(db, company):
    """Effective limits for a tenant. None means 'no plan assigned -> unrestricted'."""
    plan = plan_of(db, company)
    if not plan:
        return {"plan": "", "name": "未分配套餐", "quota_mib": None, "max_halls": None,
                "max_members": None, "features": set(FEATURES)}
    return {"plan": plan["code"], "name": plan["name"], "quota_mib": plan["quota_mib"],
            "max_halls": plan["max_halls"], "max_members": plan["max_members"],
            "features": set(json.loads(plan["features"]))}


def features(db, company):
    return limits(db, company)["features"]


def allows(db, company, feature):
    return feature in features(db, company)


def quota_limit(db, company):
    """Plan quota in bytes, or None when no plan is assigned.

    Guarded so it can be called before plans.migrate() has created the table
    (for example from library.migrate()'s own legacy logo import).
    """
    if not db.execute("select 1 from sqlite_master where type='table' and name='plans'").fetchone():
        return None
    if "plan" not in {r[1] for r in db.execute("pragma table_info(companies)")}:
        return None
    plan = plan_of(db, company)
    return None if not plan else plan["quota_mib"] * 1024 ** 2


def used(db, company):
    halls = db.execute("select count(*) from halls where company=?", (company,)).fetchone()[0]
    members = db.execute("select count(*) from users where company=? and role='member'",
                         (company,)).fetchone()[0]
    return {"halls": halls, "members": members}
