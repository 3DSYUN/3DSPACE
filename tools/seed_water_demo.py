"""把本地 Demo 的 10 家演示企业重新归类到「节水产业」五座展馆。

用法：
    python tools/seed_water_demo.py --data-dir D:\\ShowroomDemo

做的事（幂等，可重复跑）：
  · 企业改名成节水产业演示名（登录账号 demo1…demo10 不变）；
  · 主分类落到 5 座展馆（工业/农业/生活/非常规/计量），保留「发布到门户」；
  · 简介按节水场景/方案重写，场景与解决方案标签一并换成节水词表。

只动 companies / company_profiles / company_scenarios / company_solutions，
不碰展厅、素材、账号、域名与许可证。
"""

import argparse
import hashlib
import sqlite3
import sys
from pathlib import Path

# Windows 控制台默认编码可能是 cp1252 / cp936：先切成 UTF-8，避免打印中文时报错。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import portal  # noqa: E402  （复用首字 Logo 的生成）

INDUSTRY = "节水产业"

# company id -> (新名称, 展馆 slug, 简介, 场景, 解决方案)
DEMO = {
    1: ("泓源工业水循环科技有限公司", "industrial",
        "专注冶金、化工循环水系统，提供工业水循环改造与废水回用零排放整体方案。",
        ["钢铁化工循环水", "电力与电子超纯水"],
        ["工业水循环改造", "废水回用与零排放"]),
    2: ("润泽工业废水回用装备有限公司", "industrial",
        "面向园区与电子行业，提供中水回用、零排放装备与智慧水务平台。",
        ["园区水系统", "电力与电子超纯水"],
        ["废水回用与零排放", "智慧水务平台"]),
    3: ("沃野智能灌溉科技有限公司", "agriculture",
        "面向灌区与高标准农田，提供智能灌溉控制系统与农艺节水方案。",
        ["灌区与高标准农田", "园区水系统"],
        ["智能灌溉与农艺节水", "智慧水务平台"]),
    4: ("谷雨节水灌溉设备有限公司", "agriculture",
        "生产滴灌、喷灌与过滤施肥设备，配套管网漏损控制与田间节水改造。",
        ["灌区与高标准农田", "新能源与水处理"],
        ["智能灌溉与农艺节水", "管网漏损控制"]),
    5: ("洁泉公共节水科技有限公司", "domestic",
        "面向公共建筑与校园，提供节水器具改造与合同节水管理服务。",
        ["公共建筑节水", "市政再生水与雨水利用"],
        ["节水器具与公共节水改造", "合同节水管理"]),
    6: ("乐水节水器具制造有限公司", "domestic",
        "生产节水龙头、感应洁具与智能水表，提供公共节水与计量改造。",
        ["公共建筑节水", "园区水系统"],
        ["节水器具与公共节水改造", "计量远传与漏损监测"]),
    7: ("云泽再生水利用有限公司", "unconventional",
        "提供市政再生水、雨水回用与园区水系统集成，助力非常规水源利用。",
        ["市政再生水与雨水利用", "园区水系统"],
        ["废水回用与零排放", "智慧水务平台"]),
    8: ("甘泉雨水收集系统有限公司", "unconventional",
        "专注雨水收集与回用系统，配套管网漏损控制与智慧水务平台。",
        ["市政再生水与雨水利用", "新能源与水处理"],
        ["管网漏损控制", "智慧水务平台"]),
    9: ("衡流智能计量科技有限公司", "metering",
        "提供远传水表、流量计量与漏损监测系统，服务园区与工业循环水。",
        ["园区水系统", "钢铁化工循环水"],
        ["计量远传与漏损监测", "管网漏损控制"]),
    10: ("智水远传监控技术有限公司", "metering",
        "面向电子与公共建筑，提供用水计量远传、漏损监测与水务数据平台。",
        ["电力与电子超纯水", "公共建筑节水"],
        ["计量远传与漏损监测", "智慧水务平台"]),
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    args = parser.parse_args()
    db_path = Path(args.data_dir) / "workbench.sqlite3"
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    ind = cur.execute("select id from industries where name=?", (INDUSTRY,)).fetchone()
    assert ind, "请先运行 tools/seed_water.py 建立「节水产业」行业"
    industry = ind["id"]
    cats = {r["slug"]: r["id"] for r in cur.execute("select id,slug from categories")}
    scens = {r["name"]: r["id"] for r in cur.execute("select id,name from scenarios where enabled=1")}
    sols = {r["name"]: r["id"] for r in cur.execute("select id,name from solutions where enabled=1")}

    for cid, (name, slug, summary, scen, sol) in DEMO.items():
        if not cur.execute("select 1 from companies where id=?", (cid,)).fetchone():
            print("跳过（企业不存在）", cid)
            continue
        assert slug in cats, f"分类缺失：{slug}"
        for word in list(scen) + list(sol):
            assert word in scens or word in sols, f"标签缺失：{word}"
        cur.execute("update companies set name=? where id=?", (name, cid))
        cur.execute("""update company_profiles set industry=?, category=?, summary=?, portal=1
                       where company=?""", (industry, cats[slug], summary, cid))
        cur.execute("delete from company_scenarios where company=?", (cid,))
        cur.execute("delete from company_solutions where company=?", (cid,))
        for word in scen:
            cur.execute("insert into company_scenarios(company,scenario) values(?,?)", (cid, scens[word]))
        for word in sol:
            cur.execute("insert into company_solutions(company,solution) values(?,?)", (cid, sols[word]))

    # 企业改名后，把原来上传的占位 Logo 重画成本公司新名称的首字方块，
    # 免得墙上还挂着旧名字的方块（媒体记录保留，只换内容）。
    refreshed = 0
    rows = list(cur.execute("""select m.id as mid, c.name as name, cat.theme as theme
                               from placements p
                               join media m on m.id=p.asset
                               join halls h on h.id=p.hall
                               join companies c on c.id=h.company
                               left join company_profiles pr on pr.company=c.id
                               left join categories cat on cat.id=pr.category
                               where p.slot='logo'""" ))
    for row in rows:
        color = row["theme"] if row["theme"] and portal.THEME.fullmatch(row["theme"]) else \
            portal.MONOGRAM_COLORS[sum(row["name"].encode("utf-8")) % len(portal.MONOGRAM_COLORS)]
        blob = portal.monogram_bytes(row["name"], color)
        cur.execute("update media set name=?, mime='image/png', sha=?, size=?, data=? where id=?",
                    (row["name"] + " 首字 Logo", hashlib.sha256(blob).hexdigest(), len(blob), blob, row["mid"]))
        refreshed += 1

    con.commit()
    print("完成：", db_path, f"（刷新 Logo {refreshed} 张）")
    for r in cur.execute("""select p.company, c.name, cat.name as cat, i.name as ind, p.portal,
                                   (select group_concat(s.name, ' / ') from company_scenarios cs
                                      join scenarios s on s.id=cs.scenario where cs.company=p.company) as scen,
                                   (select group_concat(s.name, ' / ') from company_solutions cs
                                      join solutions s on s.id=cs.solution where cs.company=p.company) as sol
                            from company_profiles p
                            join companies c on c.id=p.company
                            left join categories cat on cat.id=p.category
                            left join industries i on i.id=p.industry
                            order by p.company"""):
        print(f"  {r['company']:>2} {r['cat'] or '-':<8} {r['name']}  [{r['scen']}] [{r['sol']}]")
    con.close()


if __name__ == "__main__":
    main()
