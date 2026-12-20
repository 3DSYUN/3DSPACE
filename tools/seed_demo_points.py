#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给演示账号预填积分（企业与素材提供者各一份），让积分功能开箱可用。

幂等：已经有积分记录的账号不再赠送；平台管理员可在「积分管理」里随时调整。

用法
----
    python tools/seed_demo_points.py --data-dir D:\\ShowroomDemo
    python tools/seed_demo_points.py --data-dir /var/lib/showroom --amount 500
"""
import argparse
import os
import pathlib
import sqlite3
import sys


def default_data_dir():
    env = os.environ.get("SHOWROOM_DATA_DIR")
    if env:
        return pathlib.Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return pathlib.Path(local) / "ShowroomV2"
    return pathlib.Path.home() / ".showroom"


def seed(db, amount):
    filled = []
    for row in db.execute("select id, name, kind from companies order by id"):
        if int(row["id"]) == 0:
            continue
        if db.execute("select 1 from point_accounts where company=?", (row["id"],)).fetchone():
            continue
        db.execute("""insert into point_accounts(company,balance,updated)
                      values(?,?,current_timestamp)""", (row["id"], int(amount)))
        db.execute("insert into point_log(company,delta,service,note,actor) values(?,?,?,?,?)",
                   (row["id"], int(amount), "start", "演示预填", "seed"))
        filled.append(f'{row["name"]}{"（提供者）" if row["kind"] == "provider" else ""} -> {amount}')
    db.commit()
    return filled


def main():
    ap = argparse.ArgumentParser(description="给演示账号预填积分")
    ap.add_argument("--data-dir", type=pathlib.Path, default=default_data_dir())
    ap.add_argument("--database", type=pathlib.Path)
    ap.add_argument("--amount", type=int, default=200)
    args = ap.parse_args()
    path = args.database or (args.data_dir / "workbench.sqlite3")
    if not path.exists():
        print("找不到数据库：", path)
        return 1
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    filled = seed(db, args.amount)
    print(f"预填积分：{len(filled)} 个账号，每个 {args.amount} 分（数据库 {path}）")
    for line in filled:
        print("  ", line)
    print("  现在的余额：", [(r["company"], r["balance"]) for r in
                           db.execute("select company,balance from point_accounts order by company")])
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
