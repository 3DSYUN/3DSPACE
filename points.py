"""积分管理（Points）：企业与素材提供者的积分钱包。

规则
----
* **消费**（单价由平台配置，可随时改）：离线打包下载、**首次**下载市场素材、
  一端控多端演示（超出免费次数）……以后新增值服务只要加一行价目即可。
* **获得**：素材提供者的条目被企业**首次**下载时，按「提供者收益」记入提供者账户；
  平台管理员也可以手动发放 / 扣除。
* **余额不足**：消费动作直接拒绝，并提示联系平台管理员（不会悄悄扣成负数）。
* 重新下载同一条目（版本更新）不再扣分：素材只算一次钱。

存储
----
``point_services``  价目表（code / name / cost / enabled）
``point_accounts``  每个企业（含负 id 的提供者）一行余额
``point_log``       流水（谁在什么时候因为什么加/减了多少）
"""

import ui

escape = ui.escape

KEY = "points"

# 新开通企业 / 审核通过的企业，赠送的起始积分（平台可在价目里把单价清零＝不收费）
START = 50

# 默认价目（平台可在「积分管理」里改）
DEFAULTS = (
    ("offline", "离线打包下载", 10),
    ("market", "首次下载市场素材", 5),
    ("market_reward", "提供者收益（每件被首次下载）", 2),
    ("present", "一端控多端演示（超出免费次数）", 20),
)

SCHEMA = """
create table if not exists point_services(
 code text primary key, name text not null, cost integer not null default 0,
 enabled integer not null default 1, updated text not null default current_timestamp);
create table if not exists point_accounts(
 company integer primary key, balance integer not null default 0,
 updated text not null default current_timestamp);
create table if not exists point_log(
 id integer primary key autoincrement, company integer not null,
 delta integer not null, service text not null default '',
 note text not null default '', actor text not null default '',
 at text not null default current_timestamp);
create index if not exists point_log_company on point_log(company, id desc);
"""


class PointError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def migrate(db):
    db.executescript(SCHEMA)
    # 默认价目：已存在就不动（平台改过的价格不会被覆盖）
    for code, name, price in DEFAULTS:
        db.execute("insert or ignore into point_services(code,name,cost) values(?,?,?)",
                   (code, name, price))


# ------------------------------------------------------------------ 读取 -
def catalog(db, only_enabled=False):
    sql = "select * from point_services" + (" where enabled=1" if only_enabled else "") + " order by code"
    return db.execute(sql).fetchall()


def service_name(db, code):
    row = db.execute("select name from point_services where code=?", (code,)).fetchone()
    return row["name"] if row else code


def cost(db, code):
    """某项服务的单价；未启用或不存在按 0（不收费）。"""
    row = db.execute("select cost,enabled from point_services where code=?", (code,)).fetchone()
    return int(row["cost"]) if row and row["enabled"] else 0


def balance(db, company):
    row = db.execute("select balance from point_accounts where company=?", (company,)).fetchone()
    return int(row["balance"]) if row else 0


def log(db, company=None, limit=50):
    if company is None:
        return db.execute("select * from point_log order by id desc limit ?",
                          (max(1, min(int(limit), 500)),)).fetchall()
    return db.execute("select * from point_log where company=? order by id desc limit ?",
                      (company, max(1, min(int(limit), 500)))).fetchall()


def accounts(db, limit=200):
    """有积分记录或余额的企业（含提供者），供平台后台一览。"""
    return db.execute("""select a.company, a.balance, a.updated,
                                (select name from companies c where c.id=a.company) as name,
                                (select kind from companies c where c.id=a.company) as kind
                         from point_accounts a order by a.balance desc limit ?""",
                      (max(1, min(int(limit), 500)),)).fetchall()


# ------------------------------------------------------------------ 页面 -
def _log_rows(db, company):
    out = []
    for r in log(db, company):
        sign = "+" if r["delta"] > 0 else ""
        out.append(f'<p>{escape(str(r["at"]))} UTC · <b>{sign}{int(r["delta"])}</b> · '
                   f'{escape(service_name(db, r["service"]) if r["service"] != "adjust" else "平台调整")}'
                   + (f' · {escape(r["note"])}' if r["note"] else "")
                   + (f' · {escape(r["actor"])}' if r["actor"] else "") + "</p>")
    return "".join(out)


def price_table(db, only_enabled=True):
    rows = []
    for s in catalog(db, only_enabled=only_enabled):
        if only_enabled and not int(s["enabled"]):
            continue
        rows.append(f'<p>{escape(s["name"])}：'
                    + ("免费" if int(s["cost"]) <= 0 else f'<b>{int(s["cost"])}</b> 积分 / 次') + "</p>")
    return "".join(rows) or ui.hint("平台还没有配置积分服务。")


def name_of(db, company):
    row = db.execute("select name,kind from companies where id=?", (company,)).fetchone()
    if not row:
        return f"#{company}"
    return row["name"] + ("（提供者）" if row["kind"] == "provider" else "")


def page(db, user):
    """企业后台：余额 + 服务价目 + 最近流水。"""
    company = user["company"]
    if not company:
        return ui.hint("平台管理员没有积分账户；积分属于企业与素材提供者。")
    return (ui.section("我的积分",
                       ui.pills([("余额", f"{balance(db, company)} 积分")])
                       + ui.hint("积分用于增值服务：离线打包下载、首次下载市场素材、"
                                 "一端控多端演示等；余额不足请联系平台管理员充值。")
                       + ui.actions(ui.btn("打开企业素材库", "/library", ghost=True),
                                    ui.btn("返回工作台", "/workbench", ghost=True)), cls="lead")
            + ui.section("服务价目", price_table(db))
            + ui.section("最近流水", _log_rows(db, company) or ui.hint("还没有积分记录。")))


def admin_section(db, user):
    """平台后台：价目设置 + 手动发放/扣除 + 账户一览 + 全站流水。"""
    rows = []
    for s in catalog(db):
        fields = (f'<input type="hidden" name="code" value="{escape(s["code"])}">'
                  f'<label>名称<input name="name" maxlength="40" value="{escape(s["name"])}"></label>'
                  f'<label>单价<input name="cost" type="number" min="0" max="100000" '
                  f'value="{int(s["cost"])}"></label>'
                  f'<label class="check"><input type="checkbox" name="enabled" value="1"'
                  f'{" checked" if int(s["enabled"]) else ""}> 启用</label>'
                  '<input type="hidden" name="action" value="service">')
        rows.append(ui.form("points-admin", fields, "保存价目"))
    listed = accounts(db)
    names = "".join(
        f'<p><b>{escape(r["name"] or ("#" + str(r["company"])))}</b>'
        + ("（提供者）" if r["kind"] == "provider" else "")
        + f' · {int(r["balance"])} 积分 · {escape(str(r["updated"]))} UTC</p>' for r in listed)
    options = "".join(f'<option value="{int(r["company"])}">'
                      f'{escape(r["name"] or ("#" + str(r["company"])))}'
                      f'{"（提供者）" if r["kind"] == "provider" else ""}</option>' for r in listed)
    adjust = (ui.form("points-admin",
                      '<input type="hidden" name="action" value="adjust">'
                      + f'<label>账号<select name="company">{options}</select></label>'
                      + ui.input_box("delta", "数量（正数发放 / 负数扣除）", "number",
                                     limit=9, required=False)
                      + ui.input_box("note", "备注（可选）", limit=120, required=False),
                      "确认调整")
                  if options else ui.hint("还没有积分账户：开通企业，或让企业下载一次市场素材即可。"))
    history = "".join(
        f'<p>{escape(str(r["at"]))} UTC · {escape(name_of(db, r["company"]))}'
        f' · {"+" if int(r["delta"]) > 0 else ""}{int(r["delta"])}'
        f' · {escape(service_name(db, r["service"]) if r["service"] != "adjust" else "平台调整")}'
        + (f' · {escape(r["note"])}' if r["note"] else "") + "</p>" for r in log(db, None, 80))
    return (ui.section("积分管理",
                       ui.hint("价目随时可改（单价填 0 ＝ 该服务免费）；调整只影响该账号余额，"
                               "都会记入流水。企业与素材提供者各有一个钱包。")
                       + ui.grid(rows, 2))
            + ui.section("手动发放 / 扣除", adjust)
            + ui.section("账户一览", names or ui.hint("还没有积分账户。"))
            + ui.details("全站流水（最近 80 条）", history or ui.hint("还没有积分记录。")))


# ------------------------------------------------------------------ 写入 -
def add(db, company, delta, service="", actor="", note=""):
    """加/减积分并记流水（余额可以为负：手动调整时不阻拦，消费走 charge）。"""
    delta = int(delta)
    if not delta:
        return balance(db, company)
    db.execute("""insert into point_accounts(company,balance,updated)
                  values(?,?,current_timestamp) on conflict(company) do update
                  set balance=balance+excluded.balance, updated=current_timestamp""",
               (company, delta))
    db.execute("insert into point_log(company,delta,service,note,actor) values(?,?,?,?,?)",
               (company, delta, service[:32], (note or "")[:200], (actor or "")[:48]))
    return balance(db, company)


def charge(db, company, code, actor="", note=""):
    """消费：返回 (ok, 原因)。余额不足时不写任何记录。"""
    if not company:
        return False, "请先用企业账号登录。"
    price = cost(db, code)
    if price <= 0:
        return True, ""
    have = balance(db, company)
    if have < price:
        raise PointError(403, f'积分不足：{service_name(db, code)} 需要 {price} 积分，'
                              f'当前只有 {have}；请联系平台管理员充值。')
    add(db, company, -price, code, actor, note)
    return True, ""


def spend(db, company, amount, service="", actor="", note=""):
    """按给定金额消费（用于「每个高级模板各自定价」这类非价目表场景）；余额不足抛 PointError。"""
    amount = int(amount)
    if amount <= 0:
        return True, ""
    if not company:
        raise PointError(403, "请先用企业账号登录。")
    have = balance(db, company)
    if have < amount:
        raise PointError(403, f'积分不足：需要 {amount} 积分，当前只有 {have}；请联系平台管理员充值。')
    add(db, company, -amount, service, actor, note)
    return True, ""


def start(db, company, actor="system"):
    """新账号赠送起始积分（幂等：已有账户记录就不再送）。"""
    if db.execute("select 1 from point_accounts where company=?", (company,)).fetchone():
        return balance(db, company)
    return add(db, company, START, "start", actor, "新开通赠送")


def reward(db, company, code, actor="", note=""):
    """获得：按服务（如「提供者收益」）的单价给账户加分。"""
    if not company:
        return 0
    price = cost(db, code)
    if price <= 0:
        return balance(db, company)
    return add(db, company, price, code, actor, note)


def save_service(db, code, name, price, enabled, actor=""):
    """平台：改价目（名称 / 单价 / 是否启用）。"""
    name = (name or "").strip()
    if not 1 <= len(name) <= 40:
        raise PointError(400, "服务名称请控制在 1–40 字。")
    if not 0 <= int(price) <= 100000:
        raise PointError(400, "单价需为 0–100000 之间的整数（0 表示免费）。")
    db.execute("""insert into point_services(code,name,cost,enabled,updated)
                  values(?,?,?,?,current_timestamp) on conflict(code) do update
                  set name=excluded.name, cost=excluded.cost, enabled=excluded.enabled,
                  updated=current_timestamp""", (code, name, int(price), int(bool(enabled))))


def adjust(db, user, company, delta, note=""):
    """平台：手动发放（delta>0）或扣除（delta<0）。"""
    if not user or user["role"] != "platform":
        raise PointError(403, "仅平台管理员可调整积分。")
    if not db.execute("select 1 from companies where id=?", (company,)).fetchone():
        raise PointError(404, "账号不存在。")
    delta = int(delta)
    if delta == 0 or abs(delta) > 1000000:
        raise PointError(400, "请填写 -1000000～1000000 之间的整数（正数发放、负数扣除）。")
    if delta < 0 and balance(db, company) < -delta:
        raise PointError(409, f'该账号当前只有 {balance(db, company)} 积分，扣不了 {-delta}。')
    return add(db, company, delta, "adjust", user["login"], note)
