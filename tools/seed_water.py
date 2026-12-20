"""把行业门户数据切换成「节水产业」一套（分类=展馆，其他站内）。

用法：
    python tools/seed_water.py --data-dir D:\\ShowroomDemo          # 或 /var/lib/showroom

做的事（幂等，可重复跑）：
  · 行业：合并为「节水产业」（其他行业停用）
  · 分类（= 展馆）：工业节水 / 农业节水 / 生活节水 / 非常规水利用 / 用水计量与监控
    → 默认走站内分类页；如需外链用 --expo <url>；「其他」始终站内
  · 场景 / 解决方案：替换成节水产业词表（保留企业已打的标签关系）
  · 地区：确保「江苏省 / 无锡市 / 宜兴市」存在，并把宜兴置顶到地区列表最前
"""
import argparse
import sqlite3
import sys
from pathlib import Path

# Windows 控制台默认编码可能是 cp1252 / cp936：先切成 UTF-8，避免打印中文时报错。
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

DEFAULT_EXPO = ""          # ???????????????????
INDUSTRY = "节水产业"
# 现有 slug -> (展馆名, 新 slug, 主题色)；顺序即后台排序
CATEGORIES = [
    ("cnc", "工业节水", "industrial", "#2b7fb8"),
    ("vision", "农业节水", "agriculture", "#0f8f6f"),
    ("window", "生活节水", "domestic", "#4d7dff"),
    ("prefab", "非常规水利用", "unconventional", "#6d5cff"),
    ("robot", "用水计量与监控", "metering", "#00a5b5"),
]
SCENARIOS = ["钢铁化工循环水", "电力与电子超纯水", "园区水系统", "新能源与水处理", "公共建筑节水",
             "灌区与高标准农田", "市政再生水与雨水利用", "矿井水与海水淡化"]
SOLUTIONS = ["工业水循环改造", "废水回用与零排放", "管网漏损控制", "智慧水务平台", "合同节水管理",
             "智能灌溉与农艺节水", "节水器具与公共节水改造", "计量远传与漏损监测"]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data-dir", required=True)
    parser.add_argument("--expo", default=DEFAULT_EXPO,
                        help="???? 5 ???????????????=?????")
    args = parser.parse_args()
    expo = args.expo.strip()
    db_path = Path(args.data_dir) / "workbench.sqlite3"
    con = sqlite3.connect(db_path)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    # 行业：只留一个
    first = cur.execute("select id from industries order by sort, id limit 1").fetchone()
    if first:
        cur.execute("update industries set name=?, sort=0, enabled=1 where id=?", (INDUSTRY, first["id"]))
        cur.execute("update industries set enabled=0 where id<>?", (first["id"],))
        industry = first["id"]
    else:
        industry = cur.execute("insert into industries(name,sort,enabled) values(?,0,1)",
                               (INDUSTRY,)).lastrowid

    # 分类：所有分类归到该行业，再把 5 个已知 slug 改成展馆
    cur.execute("update categories set industry=?", (industry,))
    for sort, (old_slug, name, slug, theme) in enumerate(CATEGORIES):
        row = cur.execute("select id from categories where slug=? or slug=?", (old_slug, slug)).fetchone()
        if row:
            cur.execute("""update categories set name=?, slug=?, theme=?, sort=?, enabled=1, link=?
                           where id=?""", (name, slug, theme, sort, expo, row["id"]))
        elif not cur.execute("select 1 from categories where slug=?", (slug,)).fetchone():
            cur.execute("""insert into categories(industry,name,slug,theme,sort,enabled,link)
                           values(?,?,?,?,?,1,?)""", (industry, name, slug, theme, sort, expo))
    # 其他：站内，不配外链
    other = cur.execute("select id from categories where slug='service'").fetchone()
    if other:
        cur.execute("update categories set name='其他', theme='#6a6a75', sort=9, enabled=1, link='' where id=?",
                    (other["id"],))
    else:
        cur.execute("""insert into categories(industry,name,slug,theme,sort,enabled,link)
                       values(?, '其他', 'service', '#6a6a75', 9, 1, '')""", (industry,))

    # 场景 / 解决方案：替换词表（id 保留，企业标签关系不动）
    for table, words in (("scenarios", SCENARIOS), ("solutions", SOLUTIONS)):
        rows = cur.execute(f"select id from {table} order by sort, id").fetchall()
        for i, row in enumerate(rows):
            if i < len(words):
                cur.execute(f"update {table} set name=?, sort=?, enabled=1 where id=?",
                            (words[i], i, row["id"]))
            else:
                cur.execute(f"update {table} set enabled=0 where id=?", (row["id"],))
        for i in range(len(rows), len(words)):
            cur.execute(f"insert into {table}(name,sort,enabled) values(?,?,1)", (words[i], i))

    # 地区：确保「江苏省 / 无锡市 / 宜兴市」存在，并把宜兴置顶（sort<0 即排在地区列表最前）。
    root = cur.execute("select id from regions where parent is null and name='江苏省'").fetchone()
    if root:
        def region(parent, name, level):
            row = cur.execute("select id from regions where parent is ? and name=?",
                              (parent, name)).fetchone()
            if row:
                return row["id"]
            return cur.execute("insert into regions(parent,name,level,sort) values(?,?,?,0)",
                               (parent, name, level)).lastrowid

        wuxi = region(root["id"], "无锡市", 2)
        yixing = region(wuxi, "宜兴市", 3)
        cur.execute("update regions set sort=-1 where id=?", (yixing,))

    con.commit()
    print("完成：", db_path)
    print("  行业：", [r["name"] for r in cur.execute("select name from industries where enabled=1")])
    print("  展馆：", [(r["name"], r["slug"], r["link"] or "（站内）")
                      for r in cur.execute("select name,slug,link from categories order by sort")])
    print("  地区置顶：", [portal_region_label(cur, rid) for rid in
                          [r["id"] for r in cur.execute("select id from regions where sort<0 order by sort")]])
    con.close()


def portal_region_label(cur, rid):
    names = []
    while rid:
        row = cur.execute("select parent,name from regions where id=?", (rid,)).fetchone()
        if not row:
            break
        names.append(row["name"])
        rid = row["parent"]
    return " / ".join(reversed(names))


if __name__ == "__main__":
    main()
