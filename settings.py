"""单一部署配置中心：配置文件 + 环境变量覆盖。

优先级（高 → 低）：
  1. 命令行参数（workbench.py 解析 --origin / --host / --port / --data-dir / --no-browser）
  2. 环境变量 SHOWROOM_*（服务器上的 systemd 环境文件走这里）
  3. 配置文件 config/showroom.ini（可用 SHOWROOM_CONFIG 指定别的路径）
  4. 内置默认值

配置文件是可选的：文件不存在时，行为与旧版完全一致（沿用 SHOWROOM_* 与默认值）。
这样同一个程序可以按客户 / 按环境换一套域名、端口与品牌，而不用改代码。
"""
import configparser
import os
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = ROOT / "config" / "showroom.ini"

DEFAULTS = {
    "server": {
        "origin": "",          # 对外访问地址；留空 = 只在本机打开
        "base_domain": "",     # 企业二级域名的根域（如 abc.com）；留空 = 关闭多域名
        "host": "127.0.0.1",   # 后端监听地址，反向代理时不要改
        "port": "8092",
        "data_dir": "",        # 留空 = 本机默认目录或 SHOWROOM_DATA_DIR
        "no_browser": "0",
    },
    "brand": {
        "product_name": "企业展厅",
        "workbench_name": "企业工作台",
        "platform_name": "平台管理",
        "hall_name": "企业展厅",
        "theme_color": "#6d5cff",
        "logo_url": "",
        "footer": "",
        "powered_by": "",
    },
    "license": {
        "public_key": "",   # 发证方公钥（base64url 或 64 位十六进制）
        "file": "",         # 可选：许可证文件路径（脱机部署用）
    },
    "tts": {
        "enabled": "0",     # 1 = 前端可选「在线（更逼真）」；需服务器能联网并 pip install edge-tts
        "default_voice": "zh-CN-XiaoxiaoNeural",
        "cache_mib": "200",  # 合成音频磁盘缓存上限；0 = 不缓存
    },
}

# 环境变量覆盖项（服务器环境文件与 CI 都走这里）
ENV = {
    ("server", "origin"): "SHOWROOM_ORIGIN",
    ("server", "base_domain"): "SHOWROOM_BASE_DOMAIN",
    ("server", "host"): "SHOWROOM_HOST",
    ("server", "port"): "SHOWROOM_PORT",
    ("server", "data_dir"): "SHOWROOM_DATA_DIR",
    ("server", "no_browser"): "SHOWROOM_NO_BROWSER",
    ("brand", "product_name"): "SHOWROOM_PRODUCT_NAME",
    ("brand", "workbench_name"): "SHOWROOM_WORKBENCH_NAME",
    ("brand", "theme_color"): "SHOWROOM_THEME_COLOR",
    ("brand", "logo_url"): "SHOWROOM_LOGO_URL",
    ("brand", "footer"): "SHOWROOM_FOOTER",
    ("brand", "powered_by"): "SHOWROOM_POWERED_BY",
    ("license", "public_key"): "SHOWROOM_LICENSE_PUBLIC_KEY",
    ("license", "file"): "SHOWROOM_LICENSE_FILE",
    ("tts", "enabled"): "SHOWROOM_TTS_ENABLED",
    ("tts", "default_voice"): "SHOWROOM_TTS_VOICE",
    ("tts", "cache_mib"): "SHOWROOM_TTS_CACHE_MIB",
}

_COLOR = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_LOGO = re.compile(r"^(?:https?://[^\s\"'<>]+|/[^\s\"'<>]*)$")


def config_path():
    raw = os.environ.get("SHOWROOM_CONFIG", "").strip()
    return Path(raw).expanduser() if raw else DEFAULT_CONFIG


def load(path=None):
    """Return {"server": {...}, "brand": {...}} after file and environment overrides."""
    file = Path(path).expanduser() if path else config_path()
    values = {section: dict(pairs) for section, pairs in DEFAULTS.items()}
    if file.is_file():
        parser = configparser.ConfigParser(interpolation=None)
        try:
            parser.read(file, encoding="utf-8")
        except (configparser.Error, OSError):
            raise SystemExit(f"配置文件无法解析：{file}")
        for section, keys in values.items():
            if not parser.has_section(section):
                continue
            for key in keys:
                if parser.has_option(section, key):
                    values[section][key] = parser.get(section, key).strip()
    for (section, key), name in ENV.items():
        raw = os.environ.get(name)
        if raw is not None and raw.strip() != "":
            values[section][key] = raw.strip()
    return values


def as_bool(value, default=False):
    text = str(value).strip().lower()
    if text == "":
        return default
    return text not in ("0", "no", "false", "off")


def port(value):
    raw = str(value).strip()
    if not re.fullmatch(r"[1-9]\d{0,4}", raw) or int(raw) > 65535:
        raise SystemExit("SHOWROOM_PORT 必须是 1–65535 的端口号。")
    return int(raw)


def data_dir(value):
    """A path, or '' to fall back to the platform default."""
    override = str(value or "").strip()
    if override:
        return Path(override).expanduser()
    base = os.environ.get("LOCALAPPDATA", "").strip()
    if not base:
        try:
            base = str(Path.home())
        except RuntimeError:
            raise SystemExit("无法确定数据目录，请设置 SHOWROOM_DATA_DIR 环境变量。") from None
    return Path(base) / "ShowroomV2"


def brand(values):
    """Validated brand settings. Bad colours/URLs fall back to safe defaults."""
    b = dict(values.get("brand", DEFAULTS["brand"]))
    text = lambda k, limit=60: b.get(k, "").strip()[:limit]
    color = b.get("theme_color", "").strip()
    if not _COLOR.fullmatch(color):
        color = DEFAULTS["brand"]["theme_color"]
    logo = b.get("logo_url", "").strip()
    if logo and not _LOGO.fullmatch(logo):
        logo = ""
    return {
        "product_name": text("product_name") or DEFAULTS["brand"]["product_name"],
        "workbench_name": text("workbench_name") or DEFAULTS["brand"]["workbench_name"],
        "platform_name": text("platform_name") or DEFAULTS["brand"]["platform_name"],
        "hall_name": text("hall_name") or DEFAULTS["brand"]["hall_name"],
        "theme_color": color.lower(),
        "logo_url": logo,
        "footer": text("footer", 200),
        "powered_by": text("powered_by", 120),
    }
