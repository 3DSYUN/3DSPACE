#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""给演示数据补英文资料（英文名 / 英文简介 / 片头英文口号 / 市场示例条目英文）。

为什么单独一个脚本：产品本身**不会**替企业翻译名字（企业名与简介属于企业自产内容，
按设计留给企业在「英文资料」页自己填）。这里只给**演示数据**预填一版，
让英文模式一眼就是全英文；企业随后可在后台随时改。

幂等：只填空，不覆盖已经填过的值（企业自己改过的不会被冲掉）。

用法
----
    python tools/seed_demo_english.py                          # 用默认数据目录
    python tools/seed_demo_english.py --data-dir /var/lib/showroom
    python tools/seed_demo_english.py --data-dir D:\\ShowroomDemo --force   # 覆盖已有英文
"""
import argparse
import os
import pathlib
import sqlite3
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# 中文企业名 -> (英文名, 英文简介, 片头英文口号；口号留空则片头用英文简介首行)
COMPANY_EN = {
    "泓源工业水循环科技有限公司": (
        "Hongyuan Industrial Water Recycling Technology Co., Ltd.",
        "Focused on circulating-water systems for metallurgy and chemicals; delivers industrial water "
        "recycling retrofits and zero-discharge wastewater reuse.",
        "A showroom that never closes, for smart manufacturing."),
    "润泽工业废水回用装备有限公司": (
        "Runze Industrial Wastewater Reuse Equipment Co., Ltd.",
        "Serves industrial parks and the electronics industry with reclaimed-water reuse, "
        "zero-discharge equipment and smart water platforms.", ""),
    "沃野智能灌溉科技有限公司": (
        "Woye Smart Irrigation Technology Co., Ltd.",
        "Smart irrigation control systems and agronomic water-saving solutions for irrigation "
        "districts and high-standard farmland.", ""),
    "谷雨节水灌溉设备有限公司": (
        "Guyu Water-Saving Irrigation Equipment Co., Ltd.",
        "Produces drip and sprinkler irrigation, filtration and fertigation equipment, with network "
        "leakage control and field-level water-saving retrofits.", ""),
    "洁泉公共节水科技有限公司": (
        "Jiequan Public Water-Saving Technology Co., Ltd.",
        "Water-saving fixture retrofits and contract-based water-saving management for public "
        "buildings and campuses.", ""),
    "乐水节水器具制造有限公司": (
        "Leshui Water-Saving Fixtures Manufacturing Co., Ltd.",
        "Makes water-saving taps, sensor sanitary ware and smart water meters, with public "
        "water-saving and metering retrofits.", ""),
    "云泽再生水利用有限公司": (
        "Yunze Reclaimed Water Utilisation Co., Ltd.",
        "Municipal reclaimed water, rainwater reuse and park water-system integration for "
        "unconventional water sources.", ""),
    "甘泉雨水收集系统有限公司": (
        "Ganquan Rainwater Harvesting Systems Co., Ltd.",
        "Rainwater harvesting and reuse systems, with network leakage control and a smart water platform.", ""),
    "衡流智能计量科技有限公司": (
        "Hengliu Smart Metering Technology Co., Ltd.",
        "Remote-reading water meters, flow metering and leakage monitoring systems for industrial "
        "parks and circulating water.", ""),
    "智水远传监控技术有限公司": (
        "Zhishui Remote Monitoring Technology Co., Ltd.",
        "Remote water metering, leakage monitoring and water-data platforms for the electronics "
        "industry and public buildings.", ""),
}

# 市场里的示例条目（平台官方发布的那几条）
MARKET_EN = {
    "数字人 · 女士（示例）": (
        "Digital human · Female (sample)",
        "Photorealistic digital human for showroom guidance and narration, with animation rigging.",
        "digital human avatar guide sample"),
    "数字人 · 男士（示例）": (
        "Digital human · Male (sample)",
        "Photorealistic digital human for explanatory guidance, paired with the female model.",
        "digital human avatar assistant sample"),
}


def default_data_dir():
    env = os.environ.get("SHOWROOM_DATA_DIR")
    if env:
        return pathlib.Path(env)
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return pathlib.Path(local) / "ShowroomV2"
    return pathlib.Path.home() / ".showroom"


def seed(db, force=False):
    filled = []
    for row in db.execute("select id,name,coalesce(name_en,'') as name_en from companies where id>0"):
        entry = COMPANY_EN.get(row["name"])
        if not entry:
            continue
        name_en, summary_en, motto_en = entry
        if name_en and (force or not row["name_en"].strip()):
            db.execute("update companies set name_en=? where id=?", (name_en, row["id"]))
            filled.append(f'企业 {row["name"]} -> {name_en}')
        prof = db.execute("select coalesce(summary_en,'') as s from company_profiles where company=?",
                          (row["id"],)).fetchone()
        if summary_en and (force or not (prof and prof["s"].strip())):
            db.execute("""insert into company_profiles(company,summary_en) values(?,?)
                          on conflict(company) do update set summary_en=excluded.summary_en""",
                       (row["id"], summary_en))
            filled.append(f'  简介 {row["name"]}')
        if motto_en:
            intro = db.execute("select coalesce(motto_en,'') as m from company_intro where company=?",
                               (row["id"],)).fetchone()
            if force or not (intro and intro["m"].strip()):
                db.execute("""insert into company_intro(company,motto_en,updated)
                              values(?,?,current_timestamp)
                              on conflict(company) do update set motto_en=excluded.motto_en,
                              updated=current_timestamp""", (row["id"], motto_en))
                filled.append(f'  口号 {row["name"]}')
    for row in db.execute("select id,title,coalesce(title_en,'') as title_en from market_items"):
        entry = MARKET_EN.get(row["title"])
        if not entry:
            continue
        title_en, summary_en, tags_en = entry
        if force or not row["title_en"].strip():
            db.execute("update market_items set title_en=?, summary_en=?, tags_en=? where id=?",
                       (title_en, summary_en, tags_en, row["id"]))
            filled.append(f'市场条目 {row["title"]} -> {title_en}')
    db.commit()
    return filled


def main():
    ap = argparse.ArgumentParser(description="给演示数据补英文资料")
    ap.add_argument("--data-dir", type=pathlib.Path, default=default_data_dir())
    ap.add_argument("--database", type=pathlib.Path)
    ap.add_argument("--force", action="store_true", help="覆盖已填过的英文")
    args = ap.parse_args()
    db_path = args.database or (args.data_dir / "workbench.sqlite3")
    if not db_path.exists():
        print("找不到数据库：", db_path)
        return 1
    db = sqlite3.connect(str(db_path))
    db.row_factory = sqlite3.Row
    filled = seed(db, force=args.force)
    print(f"演示英文资料：共补 {len(filled)} 项（数据库 {db_path}）")
    for line in filled:
        print("  ", line)
    db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
