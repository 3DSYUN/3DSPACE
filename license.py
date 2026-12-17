"""离线许可证：Ed25519 签名令牌的校验与状态。

- 令牌格式：base64url(payload_json) + "." + base64url(signature)，签名覆盖 payload 的原始字节。
- 公钥来自配置 `[license] public_key`（base64url 或 64 位十六进制）。
- **未安装许可证时一切照旧（不限制）**，保证既有部署与开发环境不受影响；
  安装后开始约束部署级维度：客户名、版本、到期日、企业数量上限。
- 私钥只在发证方（tools/issue-license.py），服务器上只有公钥。
"""
import base64
import datetime
import json

import ed25519


class LicenseError(Exception):
    pass


SCHEMA = "create table if not exists app_meta(key text primary key, value text not null);"


def migrate(db):
    db.executescript(SCHEMA)


def b64encode(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def b64decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def public_key_bytes(text):
    """Accept base64url or hex; return 32 bytes or None."""
    text = (text or "").strip()
    if not text:
        return None
    if len(text) == 64:
        try:
            raw = bytes.fromhex(text)
        except ValueError:
            raw = b""
        if len(raw) == 32:
            return raw
    try:
        raw = b64decode(text)
    except (ValueError, TypeError):
        return None
    return raw if len(raw) == 32 else None


def verify(token, key_text):
    """Return the payload dict, or raise LicenseError."""
    key = public_key_bytes(key_text)
    if key is None:
        raise LicenseError("未配置许可证公钥：请在 config 的 [license] public_key 填写发证方公钥。")
    try:
        payload_b64, signature_b64 = token.strip().split(".")
        payload = b64decode(payload_b64)
        signature = b64decode(signature_b64)
    except (ValueError, TypeError):
        raise LicenseError("许可证格式不正确。") from None
    if not ed25519.verify(key, payload, signature):
        raise LicenseError("许可证签名无效，或与当前公钥不匹配。")
    try:
        data = json.loads(payload)
    except ValueError:
        raise LicenseError("许可证内容不是有效的 JSON。") from None
    if data.get("v") != 1:
        raise LicenseError("不支持的许可证版本。")
    return data


def load_token(db, file_path=""):
    """DB value wins; then an optional file (for air-gapped installs)."""
    row = db.execute("select value from app_meta where key='license'").fetchone()
    if row and row[0].strip():
        return row[0].strip(), "数据库"
    if file_path:
        try:
            with open(file_path, encoding="utf-8") as handle:
                text = handle.read().strip()
        except OSError:
            text = ""
        if text:
            return text, file_path
    return "", ""


def store_token(db, token):
    if token.strip():
        db.execute("""insert into app_meta(key,value) values('license',?)
                      on conflict(key) do update set value=excluded.value""", (token.strip(),))
    else:
        db.execute("delete from app_meta where key='license'")


def days_left(expires, today=None):
    if not expires:
        return None
    try:
        end = datetime.date.fromisoformat(str(expires)[:10])
    except ValueError:
        return None
    return (end - (today or datetime.date.today())).days


def status(db, public_key="", file_path=""):
    """Deployment licence state. state: none | valid | expired | invalid."""
    token, source = load_token(db, file_path)
    if not token:
        return {"state": "none", "source": "", "customer": "", "plan": "", "expires": "",
                "days": None, "max_companies": None, "data": None,
                "message": "未安装许可证（当前不限制）。"}
    try:
        data = verify(token, public_key)
    except LicenseError as exc:
        return {"state": "invalid", "source": source, "customer": "", "plan": "", "expires": "",
                "days": None, "max_companies": None, "data": None, "message": str(exc)}
    left = days_left(data.get("expires"))
    expired = left is not None and left < 0
    return {"state": "expired" if expired else "valid", "source": source,
            "customer": data.get("customer", ""), "plan": data.get("plan", ""),
            "expires": data.get("expires", ""), "days": left,
            "max_companies": data.get("max_companies"), "data": data,
            "message": "许可证已过期，请续期。" if expired else "许可证有效。"}


def enforceable(state):
    """Expiry restricts new work but never hides data the tenant already has."""
    return state == "valid"
