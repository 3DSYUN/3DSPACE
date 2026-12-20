# -*- coding: utf-8 -*-
"""内置中英词表（平台自带的行业/展馆分类/场景/解决方案/地区/门户栏目）。

用途：升级时把**已有**的中文数据自动补上一份英文（`*_en` 列），
之后平台管理员可以在「行业门户配置」里改成自己想要的英文；留空则回退中文显示。

只填空值：任何被后台改过的英文都不会被覆盖。企业名与企业简介不在这里（由企业自己填）。
"""

# 行业
INDUSTRIES = {
    "节水产业": "Water-saving industry",
    "绿色建材": "Green building materials",
    "智能装备": "Intelligent equipment",
}

# 展馆分类
CATEGORIES = {
    "工业节水": "Industrial water saving",
    "农业节水": "Agricultural water saving",
    "生活节水": "Domestic water saving",
    "非常规水利用": "Unconventional water sources",
    "用水计量与监控": "Water metering & monitoring",
    "其他": "Other",
    "数控机床": "CNC machine tools",
    "工业机器人": "Industrial robots",
    "视觉检测": "Machine vision inspection",
    "装配式构件": "Prefabricated components",
    "节能门窗": "Energy-efficient windows & doors",
}

# 应用场景
SCENARIOS = {
    "钢铁化工循环水": "Steel & chemical circulating water",
    "电力与电子超纯水": "Power & electronics ultrapure water",
    "园区水系统": "Park water systems",
    "新能源与水处理": "New energy & water treatment",
    "公共建筑节水": "Public-building water saving",
    "灌区与高标准农田": "Irrigation districts & high-standard farmland",
    "市政再生水与雨水利用": "Municipal reclaimed water & rainwater reuse",
    "矿井水与海水淡化": "Mine water & seawater desalination",
}

# 解决方案
SOLUTIONS = {
    "工业水循环改造": "Industrial water recycling retrofit",
    "废水回用与零排放": "Wastewater reuse & zero liquid discharge",
    "管网漏损控制": "Network leakage control",
    "智慧水务平台": "Smart water platform",
    "合同节水管理": "Contract-based water-saving management",
    "智能灌溉与农艺节水": "Smart irrigation & agronomic water saving",
    "节水器具与公共节水改造": "Water-saving fixtures & public retrofit",
    "计量远传与漏损监测": "Remote metering & leakage monitoring",
    "整线交付": "Turnkey line delivery",
    "备件服务": "Spare parts service",
    "改造升级": "Retrofit & upgrade",
    "视觉方案": "Vision solutions",
    "工程交付": "Project delivery",
}

# 行政区：省市用拼音（国际惯例），特别行政区保留 SAR 写法
REGIONS = {
    "北京市": "Beijing", "天津市": "Tianjin", "上海市": "Shanghai", "重庆市": "Chongqing",
    "河北省": "Hebei", "山西省": "Shanxi", "辽宁省": "Liaoning", "吉林省": "Jilin",
    "黑龙江省": "Heilongjiang", "江苏省": "Jiangsu", "浙江省": "Zhejiang", "安徽省": "Anhui",
    "福建省": "Fujian", "江西省": "Jiangxi", "山东省": "Shandong", "河南省": "Henan",
    "湖北省": "Hubei", "湖南省": "Hunan", "广东省": "Guangdong", "海南省": "Hainan",
    "四川省": "Sichuan", "贵州省": "Guizhou", "云南省": "Yunnan", "陕西省": "Shaanxi",
    "甘肃省": "Gansu", "青海省": "Qinghai", "台湾省": "Taiwan",
    "内蒙古自治区": "Inner Mongolia", "广西壮族自治区": "Guangxi", "西藏自治区": "Tibet",
    "宁夏回族自治区": "Ningxia", "新疆维吾尔自治区": "Xinjiang",
    "香港特别行政区": "Hong Kong SAR", "澳门特别行政区": "Macao SAR",
    "南京市": "Nanjing", "无锡市": "Wuxi", "苏州市": "Suzhou", "宁波市": "Ningbo",
    "杭州市": "Hangzhou", "东莞市": "Dongguan", "广州市": "Guangzhou", "深圳市": "Shenzhen",
    "南山区": "Nanshan", "宝安区": "Bao'an", "龙岗区": "Longgang", "工业园区": "Industrial Park",
    "鄞州区": "Yinzhou", "番禺区": "Panyu", "江宁区": "Jiangning", "浦东新区": "Pudong",
    "余杭区": "Yuhang", "宜兴市": "Yixing",
}

# 门户首页栏目标题
SECTIONS = {
    "3D 展馆园区": "3D pavilion park",
    "展区总览": "Overview",
    "分类导航": "Categories",
    "按解决方案浏览": "Solutions",
    "企业 Logo 墙": "Logo wall",
    "每一家企业，都值得被看见": "Every company deserves to be seen",
    "拖动旋转 · 滚轮缩放 · 右键/Shift 拖动平移 · 点击建筑查看展区":
        "Drag to rotate · Scroll to zoom · Right/Shift-drag to pan · Click a hall for details",
    "园区控制按钮": "Park controls",
}

# 表格 -> （中文列, 英文列, 词表）
TABLES = (
    ("industries", "name", "name_en", INDUSTRIES),
    ("categories", "name", "name_en", CATEGORIES),
    ("scenarios", "name", "name_en", SCENARIOS),
    ("solutions", "name", "name_en", SOLUTIONS),
    ("regions", "name", "name_en", REGIONS),
    ("portal_sections", "title", "title_en", SECTIONS),
)


def lookup(name):
    """按中文查英文（没有就返回空串）。"""
    name = (name or "").strip()
    for _, _, _, table in TABLES:
        if name in table:
            return table[name]
    return ""


def seed(db):
    """把内置英文补进空白的 *_en 列（只填空，不覆盖后台改过的值）。返回补了多少条。"""
    filled = 0
    for table_name, zh_col, en_col, mapping in TABLES:
        columns = {r[1] for r in db.execute(f"pragma table_info({table_name})")}
        if en_col not in columns:
            continue
        rows = db.execute(f"select rowid as rid,{zh_col} as zh,coalesce({en_col},'') as en "
                          f"from {table_name}").fetchall()
        for row in rows:
            if row["en"].strip():
                continue
            en = mapping.get((row["zh"] or "").strip())
            if not en:
                continue
            db.execute(f"update {table_name} set {en_col}=? where rowid=?", (en, row["rid"]))
            filled += 1
    return filled
