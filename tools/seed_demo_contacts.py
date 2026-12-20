#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给还没有「联系人」的企业填占位值：用它的管理员登录名（如 demo1）。

为什么是占位：联系人属于企业自产信息，产品本身不替企业编造姓名；
这里只是把空字段先填上（一眼能看出对应哪个账号），平台可在
「行业门户配置 → 更多 → 企业资料（逐个补全）」里改成真实姓名。

幂等：只填空，不覆盖已有联系人。

用法
----
    python tools/seed_demo_contacts.py                       # 默认数据目录
    python tools/seed_demo_contacts.py --data-dir /var/lib/showroom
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


def seed(db):
    """逐企业：联系人空着就用它的管理员登录名填上（没有管理员则跳过）。"""
    filled = []
    rows = db.execute("""select c.id,c.name,coalesce(p.contact,'') as contact
                         from companies c left join company_profiles p on p.company=c.id
                         where c.id>0 order by c.id""").fetchall()
    for row in rows:
        if (row["contact"] or "").strip():
            continue
        admin = db.execute("""select login from users where company=? and role='admin'
                              order by id limit 1""", (row["id"],)).fetchone()
        if not admin:
            continue
        db.execute("""insert into company_profiles(company,contact) values(?,?)
                      on conflict(company) do update set contact=excluded.contact""",
                   (row["id"], admin["login"]))
        filled.append(f'{row["name"]} -> {admin["login"]}')
    db.commit()
    return filled


def main():
    ap = argparse.ArgumentParser(description="给企业补占位联系人（管理员登录名）")
    ap.add_argument("--data-dir", type=pathlib.Path, default=default_data_dir())
    ap.add_argument("--database", type=pathlib.Path)
    args = ap.parse_args()
    path = args.database or (args.data_dir / "workbench.sqlite3")
    if not path.exists():
        print("找不到数据库：", path)
        return 1
    db = sqlite3.connect(str(path))
    db.row_factory = sqlite3.Row
    filled = seed(db)
    print(f"联系人占位：填了 {len(filled)} 家（数据库 {path}）")
    for line in filled:
        print("  ", line)
    print("  现在的联系人：", [(r["name"], r["contact"]) for r in db.execute(
        """select c.name, coalesce(p.contact,'') as contact from companies c
           left join company_profiles p on p.company=c.id where c.id>0 order by c.id""")])
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
