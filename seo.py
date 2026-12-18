"""门户的搜索引擎优化：robots.txt、sitemap.xml 与结构化数据（JSON-LD）。

这里只做「拼装」：数据由调用方查好传进来，所以不依赖 portal / workbench，避免循环引用。
"""
import json
from xml.sax.saxutils import escape as xmlescape

MAX_URLS = 20000          # 单个 sitemap 上限；超出部分先不列（够用且不会让文件过大）

# 门户页面上不参与收录、或本来就只给登录用户用的路径
PRIVATE_PATHS = ("/library", "/quota", "/login", "/logout", "/workbench", "/domain", "/stats",
                 "/export/", "/preview/", "/portal-admin", "/scene/", "/assets/", "/media/",
                 "/app.css", "/app.js", "/lang.js", "/sw.js", "/portal.js", "/portal/tour.js",
                 "/portal/theme.js", "/portal/assets/", "/portal-")


def robots(host_kind, portal_base=""):
    """规范地址上的工作台整站不收录；门户/企业域名上放开内容、挡住后台与接口。"""
    if host_kind == "platform":
        return "User-agent: *\nDisallow: /\n"
    lines = ["User-agent: *", "Allow: /", ""]
    lines += [f"Disallow: {path}" for path in PRIVATE_PATHS]
    if portal_base:
        lines += ["", f"Sitemap: {portal_base}/sitemap.xml"]
    return "\n".join(lines) + "\n"


def urlset(entries):
    """entries: [(loc, priority, changefreq), ...] -> sitemap.xml 字节。"""
    out = ['<?xml version="1.0" encoding="UTF-8"?>',
           '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for loc, priority, changefreq in entries[:MAX_URLS]:
        out.append(f"<url><loc>{xmlescape(loc)}</loc><changefreq>{changefreq}</changefreq>"
                   f"<priority>{priority}</priority></url>")
    out.append("</urlset>")
    return ("\n".join(out) + "\n").encode()


# ------------------------------------------------------------ JSON-LD -

def website(name, url, description=""):
    data = {"@context": "https://schema.org", "@type": "WebSite", "name": name, "url": url}
    if description:
        data["description"] = description
    return data


def item_list(items):
    return {"@context": "https://schema.org", "@type": "ItemList",
            "numberOfItems": len(items),
            "itemListElement": [{"@type": "ListItem", "position": index + 1, "name": name, "url": url}
                                for index, (name, url) in enumerate(items)]}


def collection(name, url, items, description=""):
    """分类页：CollectionPage + ItemList。items: [(name, url), ...]"""
    page = {"@context": "https://schema.org", "@type": "CollectionPage", "name": name, "url": url}
    if description:
        page["description"] = description
    return [page, item_list(items)]


def organization(name, url, description="", phone="", site="", region=()):
    """企业主页：Organization。region 是三级地区名（省 / 市 / 区）。"""
    data = {"@context": "https://schema.org", "@type": "Organization", "name": name, "url": url}
    if description:
        data["description"] = description
    if phone:
        data["telephone"] = phone
    if site:
        data["sameAs"] = [site]
    if region:
        address = {"@type": "PostalAddress"}
        if region[0]:
            address["addressRegion"] = region[0]
        if len(region) > 1 and region[1]:
            address["addressLocality"] = region[1]
        if len(region) > 2 and region[2]:
            address["streetAddress"] = region[2]
        data["address"] = address
    return data


def jsonld_blocks(blocks):
    """把结构化数据渲染成 <script type="application/ld+json"> 片段（供 ui.document 使用）。"""
    out = []
    for block in blocks:
        body = json.dumps(block, ensure_ascii=False, separators=(",", ":"))
        out.append('<script type="application/ld+json">'
                   + body.replace("<", "\\u003c") + "</script>")
    return "".join(out)
