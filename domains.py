"""企业域名：二级域名（companies.slug）与付费客户绑定的独立域名（company_domains）。

独立域名必须**验证归属**后才生效：在域名根放一个验证文件 `/.well-known/showroom-verify.txt`。
验证要主动请求客户域名，所以做了 SSRF 防护：只接受合法公网域名、解析结果必须是全局地址、
禁止跟随跳转、忽略环境代理。
"""
import ipaddress
import secrets
import socket
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, ProxyHandler, build_opener

import hosts

VERIFY_PATH = "/.well-known/showroom-verify.txt"

SCHEMA = """
create table if not exists company_domains(
 domain text primary key, company integer not null references companies on delete cascade,
 verified integer not null default 0, token text not null,
 created text not null default current_timestamp);
create unique index if not exists company_domains_company on company_domains(company, domain);
create table if not exists domain_checks(
 company integer not null references companies on delete cascade,
 host text not null, ok integer not null default 0, detail text not null default '',
 at text not null default current_timestamp, primary key(company, host));
"""


class DomainError(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def migrate(db):
    db.executescript(SCHEMA)
    db.execute("begin immediate")
    if "slug" not in {r[1] for r in db.execute("pragma table_info(companies)")}:
        db.execute("alter table companies add column slug text")
    db.execute("create unique index if not exists companies_slug on companies(slug) where slug is not null")


# ------------------------------------------------------------- 二级域名 -

def slug_of(db, company):
    row = db.execute("select slug from companies where id=?", (company,)).fetchone()
    return (row[0] or "") if row else ""


def set_slug(db, company, slug, base=""):
    """Set or clear the tenant's subdomain label. Returns the stored label."""
    slug = (slug or "").strip().lower()
    if not slug:
        db.execute("update companies set slug=null where id=?", (company,))
        return ""
    if not hosts.valid_slug(slug):
        raise DomainError(400, "简称需为 2–32 位小写字母、数字或横线，且不能是保留名。")
    base = hosts.base_domain(base)
    if base and slug == base:
        raise DomainError(400, "简称不能与根域相同。")
    if db.execute("select 1 from companies where slug=? and id<>?", (slug, company)).fetchone():
        raise DomainError(409, f"简称「{slug}」已被占用，请换一个。")
    db.execute("update companies set slug=? where id=?", (slug, company))
    return slug


def company_by_slug(db, slug):
    row = db.execute("select id from companies where slug=? and id>0 and enabled=1",
                     ((slug or "").strip().lower(),)).fetchone()
    return row[0] if row else None


# ------------------------------------------------------------- 独立域名 -

def domains_of(db, company):
    return db.execute("select * from company_domains where company=? order by domain",
                      (company,)).fetchall()


# 已验证域名 -> 企业，缓存起来：Host 判定发生在每个请求的最前面，不能每次都查库。
# 单进程单写入，所以只要在修改处调用 invalidate() 就不会读到旧值。
_VERIFIED = None


def invalidate():
    global _VERIFIED
    _VERIFIED = None


def _verified_map(db):
    global _VERIFIED
    if _VERIFIED is None:
        _VERIFIED = {r[0]: r[1] for r in
                     db.execute("select domain,company from company_domains where verified=1")}
    return _VERIFIED


def company_by_domain(db, domain):
    return _verified_map(db).get(hosts.hostname(domain))


def add_domain(db, company, domain, base=""):
    """Register a pending custom domain and return its verification token."""
    domain = hosts.hostname(domain)
    if not hosts.valid_public_domain(domain):
        raise DomainError(400, "请填写有效的公网域名，例如 showroom.example.com。")
    base = hosts.base_domain(base)
    if base and (domain == base or domain.endswith("." + base)):
        raise DomainError(400, f"根域 {base} 下的地址由平台统一分配（用企业简称即可），不能作为独立域名绑定。")
    if db.execute("select 1 from company_domains where domain=?", (domain,)).fetchone():
        raise DomainError(409, "该域名已被添加。")
    token = secrets.token_hex(16)
    db.execute("insert into company_domains(domain,company,verified,token) values(?,?,0,?)",
               (domain, company, token))
    invalidate()
    return token


def remove_domain(db, company, domain):
    db.execute("delete from company_domains where domain=? and company=?",
               (hosts.hostname(domain), company))
    invalidate()


def token_of(db, company, domain):
    row = db.execute("select token from company_domains where domain=? and company=?",
                     (hosts.hostname(domain), company)).fetchone()
    return row[0] if row else ""


def record_check(db, company, host, ok, detail):
    db.execute("""insert into domain_checks(company,host,ok,detail,at)
                  values(?,?,?,?,current_timestamp)
                  on conflict(company,host) do update set ok=excluded.ok, detail=excluded.detail,
                  at=current_timestamp""", (company, host, int(bool(ok)), (detail or "")[:200]))


def check_of(db, company, host):
    return db.execute("select ok,detail,at from domain_checks where company=? and host=?",
                      (company, host)).fetchone()


def slug_host(db, company, base):
    slug = slug_of(db, company)
    base = hosts.base_domain(base)
    return f"{slug}.{base}" if slug and base else ""


def check_slug(db, company, base, resolve=None, probe=None):
    """检测二级域名：DNS 是否解析到公网地址、服务是否可访问。Returns (ok, host, detail)。"""
    host = slug_host(db, company, base)
    if not host:
        return False, "", "尚未设置二级域名"
    if not (resolve or _resolvable_public)(host):
        ok, detail = False, "未解析到公网地址（请在 DNS 里添加 A 记录）"
    elif (probe or _probe)(host):
        ok, detail = True, "解析正常，服务可访问"
    else:
        ok, detail = False, "已解析，但暂时访问不到（检查 nginx、证书与端口）"
    record_check(db, company, host, ok, detail)
    return ok, host, detail


def check_domain(db, company, domain, fetch=None, resolve=None):
    """验证独立域名归属并记录检测结果。Returns (ok, host, detail)。"""
    host = hosts.hostname(domain)
    try:
        verify(db, company, host, fetch=fetch or _fetch, resolve=resolve or _resolvable_public)
    except DomainError as exc:
        record_check(db, company, host, False, str(exc))
        return False, host, str(exc)
    record_check(db, company, host, True, "令牌匹配，已验证")
    return True, host, "令牌匹配，已验证"


class _NoRedirect(HTTPRedirectHandler):
    """A redirect could bounce us onto an internal address; refuse to follow."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _opener():
    return build_opener(ProxyHandler({}), _NoRedirect())


def _fetch(domain):
    """Read the verification file over https, then http (a fresh domain may lack TLS)."""
    for scheme in ("https", "http"):
        try:
            with _opener().open(f"{scheme}://{domain}{VERIFY_PATH}", timeout=8) as response:
                if response.status == 200:
                    return response.read(4096).decode("utf-8", "replace").strip()
        except HTTPError:
            continue
        except Exception:
            continue
    return ""


def _resolvable_public(domain):
    try:
        infos = socket.getaddrinfo(domain, None)
    except OSError:
        return False
    if not infos:
        return False
    for info in infos:
        try:
            address = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if not address.is_global:
            return False
    return True


def _probe(domain):
    """域名已解析后，再看服务是否真的可访问（https 优先，失败再 http）。"""
    for scheme in ("https", "http"):
        try:
            with _opener().open(f"{scheme}://{domain}/health", timeout=5) as response:
                if response.status == 200:
                    return True
        except Exception:
            continue
    return False


def verify(db, company, domain, fetch=_fetch, resolve=_resolvable_public):
    """Confirm the tenant controls the domain, then make it resolve to them.

    ``fetch`` / ``resolve`` are injectable so the flow can be tested without DNS or network.
    """
    domain = hosts.hostname(domain)
    row = db.execute("select token,verified from company_domains where domain=? and company=?",
                     (domain, company)).fetchone()
    if not row:
        raise DomainError(404, "该域名不在你的名下。")
    if row[1]:
        return True
    if not resolve(domain):
        raise DomainError(400, "域名还没有解析到公网地址（或解析到了内网地址）。")
    served = fetch(domain)
    if served != row[0]:
        raise DomainError(409, f"还没读到验证文件。请在 https://{domain}{VERIFY_PATH} 放一行该令牌，然后重试。")
    db.execute("update company_domains set verified=1 where domain=? and company=?", (domain, company))
    invalidate()
    return True
