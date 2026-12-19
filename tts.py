"""可选在线语音合成：edge-tts（微软 Edge 的免费神经语音，无需 API Key）。

默认关闭，且整条链路都可回退：
  * 平台在配置里打开 [tts] enabled=1（或 SHOWROOM_TTS_ENABLED=1）；
  * 服务器能联网、且装了 edge-tts（pip install edge-tts）时，/tts 才返回音频；
  * 否则前端 speak() 自动退回浏览器内置语音，离线包与断网环境也照常可用。

音色是 edge-tts 的中文神经音色（含男声：云希 / 云健 / 云扬 / 云夏）。
"""
import asyncio
import hashlib
import json
import re
import threading
import time
from pathlib import Path

# 静态音色目录（label=中文名，gender=male/female，style=听感说明）
VOICES = (
    ("zh-CN-XiaoxiaoNeural", "晓晓", "female", "温柔自然 · 通用"),
    ("zh-CN-XiaoyiNeural", "晓伊", "female", "活泼轻快"),
    ("zh-CN-YunxiNeural", "云希", "male", "年轻清朗"),
    ("zh-CN-YunjianNeural", "云健", "male", "沉稳解说"),
    ("zh-CN-YunyangNeural", "云扬", "male", "新闻播报"),
    ("zh-CN-YunxiaNeural", "云夏", "male", "少年感"),
    ("zh-CN-liaoning-XiaobeiNeural", "晓北", "female", "东北方言"),
    ("zh-CN-shaanxi-XiaoniNeural", "晓妮", "female", "陕西方言"),
)
VOICE_IDS = {v[0] for v in VOICES}
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
MAX_CHARS = 400          # 单次合成上限（导览每站讲解词远小于此）
GAUGE = 50               # 语速 / 音调 / 音量的最大增幅（% 或 Hz）
RATE_LIMIT = 90          # 每 IP 每分钟最多合成次数（匿名防滥用）

_BUCKET = {}             # ip -> [window_start, count]
_GATE = threading.Lock()
_LAST = [0.0]
MIN_GAP = 1.8            # 两次外呼之间至少留这么久
_BREAK = [0.0, 0]        # [冷却到何时, 连续失败次数]
COOLDOWN = 90            # 连续失败 3 次就熔断这么久，之后自动试恢复


def _pause():
    """edge-tts 短时间内连发会被服务判为「空音频」，所以两次外呼之间强制留间隔。
    （文案合成一次就进缓存，线上很难触发；触发时前端也会自动回退本机语音。）"""
    with _GATE:
        wait = _LAST[0] + MIN_GAP - time.time()
        if wait > 0:
            time.sleep(wait)
        _LAST[0] = time.time()


def catalog(enabled=True):
    """给前端的可用性 + 音色清单（不暴露任何密钥）。"""
    ok, why = available()
    return {
        "available": ok,
        "enabled": bool(enabled),
        "engine": "edge-tts",
        "reason": why,
        "default": DEFAULT_VOICE,
        "voices": [{"name": n, "label": label, "gender": g, "style": s}
                   for n, label, g, s in VOICES],
    }


def available():
    try:
        import edge_tts  # noqa: F401
    except Exception:
        return False, "服务器未安装 edge-tts（在服务器执行：pip install edge-tts）"
    return True, ""


def clean_text(text):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(text or "")).strip()
    return text[:MAX_CHARS]


def _bounded(value, limit=GAUGE):
    try:
        number = int(value)
    except (TypeError, ValueError):
        number = 0
    return max(-limit, min(limit, number))


def _signed(value, unit):
    return ("+" if value >= 0 else "-") + str(abs(int(value))) + unit


def _key(text, voice, rate, pitch, volume):
    raw = "\x1f".join((voice, str(rate), str(pitch), str(volume), text))
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()


def throttled(ip):
    """True = 这个来源这一分钟已经用超了。匿名接口，防滥用。"""
    now = time.time()
    slot = _BUCKET.get(ip)
    if not slot or now - slot[0] >= 60:
        _BUCKET[ip] = [now, 1]
        return False
    slot[1] += 1
    return slot[1] > RATE_LIMIT


def breaker_open():
    """熔断中 = 在线语音暂时不可用（连不上被限流），请求直接回退本机语音。"""
    return time.time() < _BREAK[0]


def note_success():
    _BREAK[1] = 0


def note_failure():
    _BREAK[1] += 1
    if _BREAK[1] >= 3:
        _BREAK[0] = time.time() + COOLDOWN
        _BREAK[1] = 0


def synthesize(text, voice=DEFAULT_VOICE, rate=0, pitch=0, volume=0, cache_dir=None, cache_bytes=200 << 20):
    """返回 (mp3 字节, "audio/mpeg")。未启用 / 不可用时抛 RuntimeError。"""
    ok, why = available()
    if not ok:
        raise RuntimeError(why)
    if breaker_open():
        raise RuntimeError("在线语音暂时不可用（自动冷却中），已回退本机语音。")
    text = clean_text(text)
    if not text:
        raise ValueError("要合成的文本为空。")
    if voice not in VOICE_IDS:
        voice = DEFAULT_VOICE
    rate, pitch, volume = _bounded(rate), _bounded(pitch), _bounded(volume)

    digest = _key(text, voice, rate, pitch, volume)
    folder = Path(cache_dir) if cache_dir else None
    target = folder / (digest + ".mp3") if folder else None
    if folder:
        folder.mkdir(parents=True, exist_ok=True)
        if target.is_file():
            try:
                if target.stat().st_size > 0:
                    note_success()
                    return target.read_bytes(), "audio/mpeg"
            except OSError:
                pass

    import edge_tts

    async def collect(speech):
        # 用 stream() 直接收音频块：比 save() 稳（save 偶发「服务返回空音频」）。
        buf = bytearray()
        async for chunk in speech.stream():
            if chunk["type"] == "audio":
                buf += chunk["data"]
        return bytes(buf)

    last = None
    for attempt in range(3):
        _pause()
        speech = edge_tts.Communicate(text=text, voice=voice, rate=_signed(rate, "%"),
                                      volume=_signed(volume, "%"), pitch=_signed(pitch, "Hz"))
        try:
            data = asyncio.run(collect(speech))
            if data:
                if target:
                    try:
                        target.write_bytes(data)
                    except OSError:
                        pass
                note_success()
                break
            last = RuntimeError("服务返回了空音频")
        except Exception as exc:
            last = exc
    else:
        note_failure()
        raise RuntimeError(f"在线语音合成失败：{last}") from None
    if folder and cache_bytes:
        prune(folder, cache_bytes)
    return data, "audio/mpeg"


def prune(folder, limit):
    """缓存超过上限时，按最久未修改先删。"""
    try:
        files = sorted(folder.glob("*.mp3"), key=lambda p: p.stat().st_mtime)
    except OSError:
        return
    total = sum(p.stat().st_size for p in files)
    while total > limit and files:
        oldest = files.pop(0)
        try:
            total -= oldest.stat().st_size
            oldest.unlink()
        except OSError:
            break


def handle(h, post, cache_dir=None, cache_bytes=200 << 20, enabled=True):
    """/tts（POST 合成）与 /tts/voices（GET 清单）。匿名可用，带轻量限流。"""
    import scene
    path = h.path.split("?", 1)[0]
    if not post and path == "/tts/voices":
        return scene.send(h, json.dumps(catalog(enabled), ensure_ascii=False).encode(),
                          "application/json; charset=utf-8", cache="no-cache")
    if not enabled:
        raise scene.SceneError(503, "在线语音未启用：请在配置里打开 [tts] enabled=1。")
    ip = h.client_address[0] if getattr(h, "client_address", None) else "?"
    if throttled(ip):
        raise scene.SceneError(429, "在线语音请求过于频繁，请稍后再试（本机语音不受影响）。")
    try:
        size = int(h.headers.get("Content-Length") or 0)
    except ValueError:
        size = 0
    if size <= 0 or size > 4096:
        raise scene.SceneError(400, "在线语音请求格式不正确。")
    try:
        payload = json.loads(h.read_body(size).decode("utf-8"))
    except Exception:
        raise scene.SceneError(400, "在线语音请求不是合法的 JSON。")
    if not isinstance(payload, dict):
        raise scene.SceneError(400, "在线语音请求格式不正确。")
    try:
        data, mime = synthesize(payload.get("text", ""), payload.get("voice", DEFAULT_VOICE),
                                payload.get("rate", 0), payload.get("pitch", 0),
                                payload.get("volume", 0), cache_dir=cache_dir, cache_bytes=cache_bytes)
    except ValueError as exc:
        raise scene.SceneError(400, str(exc)) from None
    except RuntimeError as exc:
        raise scene.SceneError(503, str(exc)) from None
    return scene.send(h, data, mime, cache="private, max-age=604800")
