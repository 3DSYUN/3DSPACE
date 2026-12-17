"""一键造演示数据：行业 / 分类 / 场景 / 解决方案 / 地区 / 一批企业 + 已公开展厅 + 企业 Logo。

用途：给客户演示、自己看效果。**只在指定的数据目录里造数据**，不会动到生产库。

用法：
  python demo_seed.py --data-dir D:\\ShowroomDemo
  python workbench.py --data-dir D:\\ShowroomDemo --port 8094

安全：如果目标库里已经有企业，脚本会拒绝执行（除非加 --force）。
"""
import argparse
import io
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import workbench as w  # noqa: E402

ROOT = Path(__file__).resolve().parent

# 企业名, 分类 slug, 地区（省/市/区）, 场景, 解决方案, 是否有 Logo
COMPANIES = (
    ("精瑞数控机床有限公司", "cnc", ("广东省", "深圳市", "南山区"),
     ("汽车产线",), ("整线交付", "备件服务"), True),
    ("联信工业机器人有限公司", "robot", ("广东省", "东莞市", None),
     ("汽车产线", "3C 电子"), ("整线交付", "改造升级"), True),
    ("视界智能检测科技有限公司", "vision", ("江苏省", "苏州市", "工业园区"),
     ("3C 电子", "新能源"), ("视觉方案",), True),
    ("中科精密机械集团", "cnc", ("浙江省", "宁波市", "鄞州区"),
     ("汽车产线", "新能源"), ("整线交付",), True),
    ("恒力传动设备有限公司", "robot", ("广东省", "深圳市", "宝安区"),
     ("仓储物流",), ("备件服务",), False),
    ("绿筑装配式建材科技有限公司", "prefab", ("广东省", "广州市", "番禺区"),
     ("公共建筑", "新能源"), ("工程交付",), True),
    ("华宇节能门窗股份有限公司", "window", ("江苏省", "南京市", "江宁区"),
     ("公共建筑",), ("改造升级", "工程交付"), False),
    ("汇通智能仓储系统有限公司", "robot", ("上海市", "上海市", "浦东新区"),
     ("仓储物流", "3C 电子"), ("整线交付", "改造升级"), True),
    ("星火新能源装备有限公司", "vision", ("广东省", "深圳市", "龙岗区"),
     ("新能源",), ("整线交付", "备件服务"), False),
    ("拓野自动化科技有限公司", "prefab", ("浙江省", "杭州市", "余杭区"),
     ("汽车产线", "公共建筑"), ("改造升级",), False),
)

INDUSTRIES = (("智能装备", (("数控机床", "cnc"), ("工业机器人", "robot"), ("视觉检测", "vision"))),
              ("绿色建材", (("装配式构件", "prefab"), ("节能门窗", "window"))))
SCENARIOS = ("汽车产线", "3C 电子", "仓储物流", "新能源", "公共建筑")
SOLUTIONS = ("整线交付", "备件服务", "改造升级", "视觉方案", "工程交付")
LOGO_COLORS = ("#155679", "#0f6e5c", "#8a5a12", "#7a2f4f", "#2f5aa8", "#1f6b8a")
DEMO_PASSWORD = "demo-password-1234"


def logo_png(text, color, size=256):
    """造一个像样的企业 Logo：圆角方块 + 前两个字。"""
    from PIL import Image, ImageDraw, ImageFont
    raw = color.lstrip("#")
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.16), fill=tuple(
        int(raw[i:i + 2], 16) for i in (0, 2, 4)) + (255,))
    font_path = ROOT / "runtime" / "fonts" / "wqy-microhei.ttc"
    shown = text[:2]
    if font_path.is_file():
        font = ImageFont.truetype(str(font_path), int(size * 0.42))
    else:
        font = None
    if font is not None:
        box = draw.textbbox((0, 0), shown, font=font)
        draw.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
                  shown, font=font, fill=(255, 255, 255))
    else:
        draw.rectangle([size * 0.3, size * 0.3, size * 0.7, size * 0.7], fill=(255, 255, 255))
    buffer = io.BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def find_region(db, path_names):
    parent = None
    for name in path_names:
        if not name:
            continue
        row = db.execute("select id from regions where parent is ? and name=?", (parent, name)).fetchone()
        parent = row[0] if row else w.portal.add_region(db, name, parent)
    return parent


def seed(db):
    cfg = json.dumps(json.loads((ROOT / "standard.json").read_text("utf-8")), ensure_ascii=False)
    tid = db.execute("insert into templates(name,description,config) values(?,?,?)",
                     ("标准展厅", "演示用标准配置", cfg)).lastrowid
    w.studio.register(db, tid, "标准展厅", cfg)
    # 演示库要能直接登录，所以平台管理员也一并建好
    if not db.execute("select 1 from users where role='platform'").fetchone():
        w.add_user(db, "admin", DEMO_PASSWORD, "platform")

    cat_ids = {}
    for index, (name, cats) in enumerate(INDUSTRIES):
        iid = w.portal.save_industry(db, name, index)
        for order, (cname, slug) in enumerate(cats):
            cat_ids[slug] = w.portal.save_category(db, iid, cname, slug,
                                                   LOGO_COLORS[len(cat_ids) % len(LOGO_COLORS)], order)
    scenario_ids = {name: w.portal.save_scenario(db, name, i)
                    for i, name in enumerate(SCENARIOS)}
    solution_ids = {name: w.portal.save_solution(db, name, i)
                    for i, name in enumerate(SOLUTIONS)}

    created = []
    for index, (name, slug, region, scenarios, solutions, with_logo) in enumerate(COMPANIES):
        cid = db.execute("insert into companies(name,enabled) values(?,1)", (name,)).lastrowid
        login = f"demo{index + 1}"
        w.add_user(db, login, DEMO_PASSWORD, "admin", cid)
        region_id = find_region(db, region)
        w.portal.save_profile(db, cid, None, cat_ids[slug], region_id,
                              f"{name}，专注{'、'.join(scenarios)}场景，提供{'、'.join(solutions)}。",
                              f"https://demo{index + 1}.example.com", f"0755-8888-{index + 1:04d}", True)
        w.portal.set_scenarios(db, cid, [scenario_ids[s] for s in scenarios])
        w.portal.set_solutions(db, cid, [solution_ids[s] for s in solutions])

        hall = db.execute("insert into halls(company,template,name,draft) values(?,?,?,?)",
                          (cid, tid, f"{name[:4]}展厅", cfg)).lastrowid
        db.execute("insert into hall_state(hall,revision,live_revision,live_config) values(?,1,1,?)",
                   (hall, cfg))
        w.portal.set_hall_portal(db, hall, True)
        if with_logo:
            aid = w.library.store(db, cid, "Logo.png", "image", "image/png",
                                  logo_png(name, LOGO_COLORS[index % len(LOGO_COLORS)]))
            w.library.place(db, hall, "live", "logo", aid)
            w.library.place(db, hall, "draft", "logo", aid)
        created.append((name, hall))
    w.releases.audit(db, None, "本机运维", "载入演示数据", f"{len(created)} 家企业")
    return created


def main():
    parser = argparse.ArgumentParser(description="造演示数据（不会动到别的数据目录）")
    parser.add_argument("--data-dir", type=Path, required=True,
                        help="演示数据目录，例如 D:\\ShowroomDemo")
    parser.add_argument("--force", action="store_true", help="目标库里已有企业时也继续")
    args = parser.parse_args()

    w.DB = args.data_dir.resolve() / "workbench.sqlite3"
    w.initialize()
    with w.database() as db:
        existing = db.execute("select count(*) from companies where id>0").fetchone()[0]
        if existing and not args.force:
            sys.exit(f"目标库里已经有 {existing} 家企业了：{w.DB}\n"
                     f"换一个空的 --data-dir，或加 --force 继续。")
        created = seed(db)
    print(f"演示数据已写入：{w.DB}")
    print(f"  行业 {len(INDUSTRIES)} 个 · 分类 {sum(len(c) for _, c in INDUSTRIES)} 个 · "
          f"场景 {len(SCENARIOS)} 个 · 解决方案 {len(SOLUTIONS)} 个 · 企业 {len(created)} 家")
    print(f"  平台管理员：admin　密码：{DEMO_PASSWORD}")
    print(f"  企业管理员：demo1 … demo{len(created)}　密码：{DEMO_PASSWORD}")
    print()
    print("启动演示实例：")
    print(f"  python workbench.py --data-dir {args.data_dir} --port 8094")


if __name__ == "__main__":
    main()
