"""按 Host 判断请求归属，支持「一个部署多个域名」。

四种线上身份：
  platform —— 配置里的规范地址（工作台：平台管理与企业登录）
  portal   —— 裸域与 www（行业门户）
  market   —— market.<根域>（素材市场，独立站点）
  slug / domain —— 企业二级域名（acme.abc.com）或已验证的独立域名（showroom.acme.com）

多域名是可选的：`base_domain` 为空时只有规范地址可用，行为与旧版完全一致。

判定与数据库无关（`shape()` 只做字符串判断），企业归属在拿到数据库连接后再解析，
这样 /health、静态资源这类请求不用为此打开数据库。
"""
import ipaddress
import re
from urllib.parse import urlsplit

# 不能作为企业简称：路由前缀、常见服务名与容易混淆的词
RESERVED = {
    "www", "portal", "admin", "api", "app", "mail", "smtp", "imap", "pop", "ftp", "ns", "ns1",
    "ns2", "dns", "cdn", "static", "assets", "asset", "media", "img", "js", "css", "login",
    "logout", "health", "help", "support", "status", "blog", "shop", "store", "test", "dev",
    "staging", "demo", "docs", "library", "scene", "showroom", "account", "user", "m", "wap",
    "market", "supplier", "studio",
}

# 素材市场的固定标签：market.<根域> 由平台自己用，不能被企业注册成二级域名。
MARKET = "market"

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,30}[a-z0-9]")             # 2–32 位
DOMAIN = re.compile(r"(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


def hostname(value):
    """Host header / netloc -> lowercase hostname, port and IPv6 brackets handled."""
    value = (value or "").strip().lower()
    if value.startswith("["):
        end = value.find("]")
        return value[:end + 1] if end > 0 else value
    return value.split(":")[0].rstrip(".")


def base_domain(value):
    return hostname(value)


def valid_slug(value):
    value = (value or "").strip().lower()
    return bool(SLUG.fullmatch(value)) and value not in RESERVED


def valid_public_domain(value):
    """A syntactically valid public hostname we are willing to fetch for verification."""
    value = hostname(value)
    if not DOMAIN.fullmatch(value):
        return False
    if value in RESERVED:
        return False
    try:
        ipaddress.ip_address(value)
        return False                      # 不接受 IP 字面量
    except ValueError:
        pass
    return "." in value


def shape(host, external_origin="", base=""):
    """('platform'|'portal'|'reject', None) | ('slug'|'domain', value) | ('unknown', None)

    Ports are ignored here: behind a proxy the forwarded Host carries the real name and
    the scheme/port is already enforced by the proxy.
    """
    name = hostname(host)
    canonical = hostname(urlsplit(external_origin).netloc) if external_origin else ""
    if canonical and name == canonical:
        return ("platform", None)
    base = base_domain(base)
    if base:
        if name == MARKET + "." + base:
            return ("market", None)
        if name in (base, "www." + base):
            return ("portal", None)
        if name.endswith("." + base):
            label = name[: -(len(base) + 1)]
            if not label or "." in label:
                return ("unknown", None)   # 多级子域名与空标签都不当作企业
            if label in RESERVED:
                return ("unknown", None)
            return ("slug", label)
    if name and name != canonical:
        return ("domain", name)            # 可能是某个企业绑定的独立域名
    return ("reject", None)


def shape_local(host, port):
    """Local development: only the two loopback spellings are ours, port included."""
    raw = (host or "").strip().lower()
    if raw in (f"127.0.0.1:{port}", f"localhost:{port}"):
        return ("platform", None)
    return ("reject", None)


def same_origin(origin, host, external_origin=""):
    """A form post must come from the very host it is aimed at.

    Compared **as sent** (case-insensitive, port included) so a port-mismatched Origin is
    refused, exactly like the single-origin check did before multi-domain support.
    """
    try:
        parts = urlsplit((origin or "").strip())
    except ValueError:
        return False
    if not parts.netloc or parts.netloc.lower() != (host or "").strip().lower():
        return False
    if external_origin:
        return parts.scheme.lower() == urlsplit(external_origin).scheme.lower()
    return True
