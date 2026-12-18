"""门户分享图（og:image）：1200x630 的等距（isometric）封面，纯 Pillow 手绘。

只负责「画」：调用方传入标题、副标题与最多几张企业 Logo / 分类主题色，
数据查询、权限（只给已公开的企业出图）与缓存都在 portal.py。

外观延续门户 3D 入口的「白天博览会」方向：浅色天空、白底招牌、柔和投影；
换风格时改本文件的 PAL 与调色即可，调用方不用动。
"""
import functools
import io
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent
FONT_PATH = ROOT / "runtime" / "fonts" / "wqy-microhei.ttc"
W, H = 1200, 630
DEFAULT_THEME = "#6d5cff"

PAL = {
    "sky_top": (238, 243, 254), "sky_bottom": (214, 224, 249),
    "grid": (168, 186, 232, 96), "shadow": (92, 112, 180, 78),
    "caption": (38, 56, 95), "muted": (96, 116, 150),
    "chip_bg": (255, 255, 255, 240), "chip_line": (210, 222, 250),
    "label_fg": (38, 56, 95), "label_line": (206, 218, 248),
    "top_lighten": 0.62, "side_lighten": 0.26, "side_darken": 0.16, "edge_lighten": 0.88,
}


def _rgb(value, fallback=DEFAULT_THEME):
    raw = str(value or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) != 6:
        raw = fallback.lstrip("#")
    try:
        return tuple(int(raw[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return _rgb(fallback, "#6d5cff")


def _mix(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


@functools.lru_cache(maxsize=16)
def _font(size):
    try:
        return ImageFont.truetype(str(FONT_PATH), size, index=0)
    except OSError:
        return ImageFont.load_default()


class Iso:
    """2:1 等距投影：世界 (x, y, z) -> 屏幕。"""

    def __init__(self, scale, ox, oy):
        self.s, self.ox, self.oy = scale, ox, oy

    def p(self, x, y, z=0.0):
        return (self.ox + (x - y) * 0.866 * self.s,
                self.oy + (x + y) * 0.5 * self.s - z * self.s)


def _backdrop():
    strip = Image.new("RGB", (1, H))
    for y in range(H):
        strip.putpixel((0, y), _mix(PAL["sky_top"], PAL["sky_bottom"], y / max(1, H - 1)))
    canvas = strip.resize((W, H), Image.BILINEAR).convert("RGBA")
    # 轻微的斜向光带，让纯渐变不那么平
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    d.ellipse([620, -180, 1380, 420], fill=(255, 255, 255, 70))
    d.ellipse([-220, 280, 520, 820], fill=(168, 140, 255, 40))
    canvas.alpha_composite(glow.filter(ImageFilter.GaussianBlur(70)))
    return canvas


def _ground(canvas, iso, extent=13):
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    for i in range(-extent, extent + 1):
        d.line([iso.p(i, -extent), iso.p(i, extent)], fill=PAL["grid"], width=1)
        d.line([iso.p(-extent, i), iso.p(extent, i)], fill=PAL["grid"], width=1)
    canvas.alpha_composite(layer)


def _rounded_mask(size, radius):
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return mask


def _fallback_tile(name, theme, size=256):
    image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(image)
    d.rounded_rectangle([0, 0, size - 1, size - 1], radius=int(size * 0.16),
                        fill=_rgb(theme) + (255,))
    char = (name or "?").strip()[:1] or "?"
    f = _font(int(size * 0.5))
    box = d.textbbox((0, 0), char, font=f)
    d.text(((size - (box[2] - box[0])) / 2 - box[0], (size - (box[3] - box[1])) / 2 - box[1]),
           char, font=f, fill=(255, 255, 255))
    return image


def _tile(data, name, theme, size=256):
    """把上传的 Logo 归整成圆角方形；没有或读不出来时用首字方块。"""
    if data:
        try:
            image = Image.open(io.BytesIO(data)).convert("RGBA")
            if image.width == image.height and image.width > 0:
                tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
                tile.paste(image.resize((size, size), Image.LANCZOS), (0, 0),
                           _rounded_mask(size, int(size * 0.16)))
                return tile
            tile = Image.new("RGBA", (size, size), (0, 0, 0, 0))
            ImageDraw.Draw(tile).rounded_rectangle([0, 0, size - 1, size - 1],
                                                   radius=int(size * 0.16), fill=(255, 255, 255, 255))
            image.thumbnail((int(size * 0.76), int(size * 0.76)), Image.LANCZOS)
            tile.alpha_composite(image, ((size - image.width) // 2, (size - image.height) // 2))
            return tile
        except Exception:
            pass
    return _fallback_tile(name, theme, size)


def _affine(src, dst):
    (x0, y0), (x1, y1), (x2, y2) = src
    (u0, v0), (u1, v1), (u2, v2) = dst
    det = (x1 - x0) * (y2 - y0) - (x2 - x0) * (y1 - y0)
    a = ((u1 - u0) * (y2 - y0) - (u2 - u0) * (y1 - y0)) / det
    b = ((u2 - u0) * (x1 - x0) - (u1 - u0) * (x2 - x0)) / det
    c = ((v1 - v0) * (y2 - y0) - (v2 - v0) * (y1 - y0)) / det
    d = ((v2 - v0) * (x1 - x0) - (v1 - v0) * (x2 - x0)) / det
    return (a, b, u0 - a * x0 - b * y0, c, d, v0 - c * x0 - d * y0)


def _invert(m):
    a, b, c, d, e, f = m
    det = a * e - b * d
    return (e / det, -b / det, (b * f - e * c) / det,
            -d / det, a / det, (d * c - a * f) / det)


def _paste_plate(canvas, tile, quad):
    size = tile.width
    forward = _affine([(0, 0), (size, 0), (0, size)], [quad[0], quad[1], quad[3]])
    warped = tile.transform((W, H), Image.AFFINE, _invert(forward), resample=Image.BICUBIC)
    canvas.alpha_composite(warped)


def _draw_block(canvas, iso, x, y, w, d, h, theme, tile=None):
    base = _rgb(theme)
    top_c = _mix(base, (255, 255, 255), PAL["top_lighten"])
    left_c = _mix(base, (255, 255, 255), PAL["side_lighten"])
    right_c = _mix(base, (0, 0, 0), PAL["side_darken"])
    edge = _mix(base, (255, 255, 255), PAL["edge_lighten"])
    draw = ImageDraw.Draw(canvas)
    draw.polygon([iso.p(x, y + d, h), iso.p(x + w, y + d, h), iso.p(x + w, y + d, 0),
                  iso.p(x, y + d, 0)], fill=left_c + (255,))
    draw.polygon([iso.p(x + w, y, h), iso.p(x + w, y + d, h), iso.p(x + w, y + d, 0),
                  iso.p(x + w, y, 0)], fill=right_c + (255,))
    draw.polygon([iso.p(x, y, h), iso.p(x + w, y, h), iso.p(x + w, y + d, h), iso.p(x, y + d, h)],
                 fill=top_c + (255,))
    draw.line([iso.p(x, y + d, 0), iso.p(x + w, y + d, 0), iso.p(x + w, y, 0)],
              fill=edge + (255,), width=3)
    draw.line([iso.p(x, y + d, h), iso.p(x + w, y + d, h), iso.p(x + w, y, h)],
              fill=edge + (255,), width=3)
    draw.line([iso.p(x + w, y, 0), iso.p(x + w, y, h)], fill=edge + (255,), width=3)
    draw.line([iso.p(x, y + d, 0), iso.p(x, y + d, h)], fill=edge + (255,), width=3)
    draw.line([iso.p(x, y + d, h * 0.18), iso.p(x + w, y + d, h * 0.18)],
              fill=edge + (255,), width=4)
    if tile is not None:
        size = min(w * 0.62, d * 0.62, h * 0.72)
        zc = h * 0.55
        half = size / 2
        quad = [iso.p(x + w / 2 - half, y + d, zc + half),
                iso.p(x + w / 2 + half, y + d, zc + half),
                iso.p(x + w / 2 + half, y + d, zc - half),
                iso.p(x + w / 2 - half, y + d, zc - half)]
        _paste_plate(canvas, tile, quad)


def _scene(iso, blocks, extent=13):
    """blocks: [(x, y, w, d, h, theme, tile|None), ...]；先阴影再按远近叠体块。"""
    canvas = _backdrop()
    _ground(canvas, iso, extent)
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    for x, y, w, d, h, _, _ in blocks:
        foot = [iso.p(x, y), iso.p(x + w, y), iso.p(x + w, y + d), iso.p(x, y + d)]
        off = (h * iso.s * 0.62, h * iso.s * 0.30)
        sd.polygon([(px + off[0], py + off[1]) for px, py in foot], fill=PAL["shadow"])
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(14)))
    for block in sorted(blocks, key=lambda b: b[0] + b[1]):
        x, y, w, d, h, theme, tile = block
        _draw_block(canvas, iso, x, y, w, d, h, theme, tile)
    return canvas


def _wrap(draw, text, f, max_width, max_lines=3):
    lines, current = [], ""
    for ch in str(text or ""):
        if ch == "\n":
            lines.append(current)
            current = ""
            continue
        trial = current + ch
        if not current or draw.textlength(trial, font=f) <= max_width:
            current = trial
        else:
            lines.append(current)
            current = ch.lstrip() or ch
    if current:
        lines.append(current)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and draw.textlength(last + "…", font=f) > max_width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines


def _title_layout(draw, title, max_width):
    """标题优先单行：从 48px 逐档缩到 32px；仍放不下再折行，并尽量两行均衡（避免孤字）。"""
    title = str(title or "")
    if "\n" not in title:
        for size in (48, 44, 40, 36, 32):
            f = _font(size)
            if draw.textlength(title, font=f) <= max_width:
                return f, [title], size
    size = 40
    f = _font(size)
    lines = _wrap(draw, title, f, max_width, 3)
    if len(lines) == 2 and len(lines[1]) <= 2 and len(title) >= 4:
        chars = list(title)
        mid = (len(chars) + 1) // 2
        while mid > 1 and draw.textlength("".join(chars[:mid]), font=f) > max_width:
            mid -= 1
        first, second = "".join(chars[:mid]).rstrip(), "".join(chars[mid:]).lstrip()
        if first and second and draw.textlength(second, font=f) <= max_width:
            lines = [first, second]
    return f, lines, size


def _panel(canvas, kicker, title, lines, accent):
    """左侧信息区：主题色小标签 + 标题 + 短分隔条 + 副标题（整体垂直居中）。"""
    draw = ImageDraw.Draw(canvas)
    x, max_width = 64, 500
    f_kick, f_sub = _font(20), _font(22)
    f_title, title_lines, title_size = _title_layout(draw, title, max_width)
    title_line_h = int(title_size * 1.25)
    sub_lines = []
    for text in lines:
        if text:
            sub_lines.extend(_wrap(draw, text, f_sub, max_width, 2))
    height = 36 + 24 + len(title_lines) * title_line_h + 14 + 7 + 24 + len(sub_lines) * 32
    y = max(48, (H - height) // 2 - 6)

    # 小标签
    kw = draw.textlength(kicker, font=f_kick)
    draw.rounded_rectangle([x, y, x + kw + 48, y + 36], radius=18,
                           fill=PAL["chip_bg"], outline=PAL["chip_line"], width=1)
    draw.rounded_rectangle([x + 12, y + 14, x + 24, y + 22], radius=4, fill=_rgb(accent) + (255,))
    draw.text((x + 32, y + 7), kicker, font=f_kick, fill=_rgb(accent))
    y += 36 + 24

    # 标题
    for line in title_lines:
        draw.text((x, y), line, font=f_title, fill=PAL["caption"])
        y += title_line_h
    y += 14
    draw.rounded_rectangle([x, y, x + 72, y + 7], radius=3, fill=_rgb(accent) + (255,))
    y += 7 + 24

    # 副标题
    for line in sub_lines:
        draw.text((x, y), line, font=f_sub, fill=PAL["muted"])
        y += 32
    return canvas


def _float_label(canvas, iso, x, y, z, text, accent):
    draw = ImageDraw.Draw(canvas)
    cx, cy = iso.p(x, y, z)
    text = str(text or "")
    if len(text) > 8:
        text = text[:7] + "…"
    f = _font(18)
    tw = draw.textlength(text, font=f)
    width = tw + 30
    left = max(8, min(cx - width / 2, W - 8 - width))
    right = left + width
    top, bottom = cy - 16, cy + 16
    draw.rounded_rectangle([left, top, right, bottom], radius=12,
                           fill=(255, 255, 255, 240), outline=PAL["label_line"], width=1)
    draw.rounded_rectangle([left, top, left + 5, bottom], radius=2, fill=_rgb(accent) + (255,))
    draw.text((left + 15, cy - 11), text, font=f, fill=PAL["label_fg"])


def _jpeg(canvas):
    out = io.BytesIO()
    canvas.convert("RGB").save(out, "JPEG", quality=88, optimize=True, progressive=True)
    return out.getvalue()


# ------------------------------------------------------------ 三种封面 -

_PORTAL_SLOTS = ((0, 0, 4.0), (5.0, 0, 4.0), (10.0, 0, 4.0),
                 (0, 5.0, 4.0), (5.0, 5.0, 4.0), (10.0, 5.0, 4.0))
_PORTAL_HEIGHTS = (2.8, 2.0, 2.5, 1.9, 2.6, 2.1)


def cover_portal(title, kicker, lines, items, accent=DEFAULT_THEME):
    """门户首页：一行行业格网 / 展馆街区，每个分类一块带首字标记与名称招牌。"""
    iso = Iso(scale=31, ox=800, oy=176)
    blocks, labels = [], []
    for index, (x, y, size) in enumerate(_PORTAL_SLOTS):
        h = _PORTAL_HEIGHTS[index]
        if index < len(items):
            item = items[index]
            theme = item.get("theme") or accent
            tile = _tile(item.get("logo"), item.get("name"), theme)
            blocks.append((x, y, size, size, h, theme, tile))
            labels.append((x + size / 2, y + size / 2, index, item.get("name"), theme, h))
        else:
            theme = _mix(_rgb(accent), (255, 255, 255), 0.35)
            blocks.append((x, y, size, size, h * 0.82, "#%02x%02x%02x" % theme, None))
    canvas = _scene(iso, blocks, 13)
    for cx, cy, index, name, theme, h in sorted(labels, key=lambda item: item[2]):
        x, y, size = _PORTAL_SLOTS[index]
        _float_label(canvas, iso, x + size / 2, y + size / 2, h + 0.42, name, theme)
    canvas = _panel(canvas, kicker, title, lines, accent)
    return _jpeg(canvas)


_COLLECTION_BLOCKS = ((0, 0, 4.8, 4.8, 3.2),
                      (5.5, 0, 3.2, 3.6, 1.9),
                      (0, 5.7, 3.6, 3.0, 1.7),
                      (5.5, 5.2, 3.0, 3.0, 1.25))


def _collection_scene(items, accent):
    iso = Iso(scale=38, ox=866, oy=182)
    blocks = []
    for index, (x, y, w, d, h) in enumerate(_COLLECTION_BLOCKS):
        if index < len(items):
            item = items[index]
            theme = item.get("theme") or accent
            tile = _tile(item.get("logo"), item.get("name"), theme)
            blocks.append((x, y, w, d, h, theme, tile))
        else:
            theme = _mix(_rgb(accent), (255, 255, 255), 0.42)
            blocks.append((x, y, w, d, h * 0.86, "#%02x%02x%02x" % theme, None))
    return _scene(iso, blocks, 13)


def cover_collection(title, kicker, lines, items, accent=DEFAULT_THEME):
    """分类页 / 解决方案页 / Logo 墙：企业 Logo 贴在等距展台上。"""
    canvas = _collection_scene(items, accent)
    canvas = _panel(canvas, kicker, title, lines, accent)
    return _jpeg(canvas)


def cover_company(name, kicker, lines, logo, accent=DEFAULT_THEME):
    """企业主页：主展台贴企业 Logo，左侧企业名与分类/地区/展厅数。"""
    canvas = _collection_scene([{"name": name, "logo": logo, "theme": accent}], accent)
    canvas = _panel(canvas, kicker, name, lines, accent)
    return _jpeg(canvas)
