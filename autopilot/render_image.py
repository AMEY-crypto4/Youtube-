"""Branded image rendering: feed posts (4:5), carousel slides, and 9:16 video frames.

One layout engine serves all formats, so every asset shares the same header, chip,
typography and footer. Only the topic colour world changes.
"""
from __future__ import annotations

import hashlib
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config
from .config import hex_rgb
from .content import Item

MARGIN = 80


@lru_cache(maxsize=64)
def _font(weight: str, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(config.font_path(weight), size)


def _wrap(text: str, font: ImageFont.FreeTypeFont, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        trial = f"{cur} {word}".strip()
        if font.getlength(trial) <= max_w:
            cur = trial
        else:
            if cur:
                lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _fit(text: str, weight: str, max_w: int, max_h: int, size_max: int, size_min: int, gap: float = 1.28):
    """Largest font size at which `text` wraps inside the box."""
    for size in range(size_max, size_min - 1, -2):
        font = _font(weight, size)
        lines = _wrap(text, font, max_w)
        if len(lines) * size * gap <= max_h and all(font.getlength(l) <= max_w for l in lines):
            return font, lines, size
    font = _font(weight, size_min)
    return font, _wrap(text, font, max_w), size_min


def _background(w: int, h: int, topic: str, seed: str) -> Image.Image:
    c1, c2 = (hex_rgb(c) for c in config.topic_cfg(topic)["gradient"])
    mask = Image.linear_gradient("L").resize((w, h))
    img = Image.composite(Image.new("RGB", (w, h), c2), Image.new("RGB", (w, h), c1), mask).convert("RGBA")
    # Faint seeded circles: a different composition per item, same visual language.
    rng = random.Random(int(hashlib.md5(seed.encode()).hexdigest()[:8], 16))
    accent = hex_rgb(config.topic_cfg(topic)["accent"])
    overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    for _ in range(3):
        r = rng.randint(w // 5, w // 2)
        x, y = rng.randint(-r // 2, w), rng.randint(h // 3, h)
        d.ellipse((x - r, y - r, x + r, y + r), fill=(*accent, 22))
    return Image.alpha_composite(img, overlay)


def _watermark(img: Image.Image, top: int = MARGIN) -> Image.Image:
    """Subtle handle mark (brand.yaml `watermark`) in the top-right, level with the logo row."""
    wm = config.brand().get("watermark")
    if not wm:
        return img
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(layer).text(
        (img.width - wm["margin"], top + 36), config.brand()["brand"]["handle"],
        font=_font("semibold", wm["size"]), fill=(*hex_rgb(config.brand()["colors"]["text"]), int(255 * wm["opacity"])), anchor="rm",
    )
    return Image.alpha_composite(img, layer)


def _logo(d: ImageDraw.ImageDraw, img: Image.Image, x: int, y: int, size: int = 72) -> None:
    logo_file = config.ROOT / "brand" / "logo.png"
    if logo_file.exists():
        logo = Image.open(logo_file).convert("RGBA").resize((size, size))
        img.alpha_composite(logo, (x, y))
        return
    b = config.brand()
    d.ellipse((x, y, x + size, y + size), fill=hex_rgb(b["colors"]["accent"]))
    f = _font("bold", int(size * 0.6))
    ch = b["brand"]["short_name"]
    d.text((x + size / 2, y + size / 2), ch, font=f, fill=hex_rgb(b["colors"]["ink"]), anchor="mm")


def _chrome(img: Image.Image, d: ImageDraw.ImageDraw, topic: str, subtopic: str, top: int, chip_y: int) -> None:
    b = config.brand()
    _logo(d, img, MARGIN, top)
    d.text((MARGIN + 94, top + 36), b["brand"]["name"], font=_font("semibold", 34), fill=hex_rgb(b["colors"]["text"]), anchor="lm")
    accent = hex_rgb(config.topic_cfg(topic)["accent"])
    f = _font("bold", 32)
    label = subtopic.upper()
    width = int(f.getlength(label)) + 56
    d.rounded_rectangle((MARGIN, chip_y, MARGIN + width, chip_y + 66), 33, fill=accent)
    d.text((MARGIN + width / 2, chip_y + 33), label, font=f, fill=hex_rgb(b["colors"]["ink"]), anchor="mm")


def _footer(d: ImageDraw.ImageDraw, w: int, y: int, right: str = "Follow  •  Save  •  Share") -> None:
    b = config.brand()
    accent = hex_rgb(b["colors"]["accent"])
    d.line((MARGIN, y, w - MARGIN, y), fill=accent, width=4)
    d.text((MARGIN, y + 56), b["brand"]["handle"], font=_font("bold", 40), fill=accent, anchor="lm")
    d.text((w - MARGIN, y + 56), right, font=_font("regular", 30), fill=hex_rgb(b["colors"]["text"]), anchor="rm")


def _text_block(d, lines, font, x, y, fill, gap: float = 1.28) -> int:
    for line in lines:
        d.text((x, y), line, font=font, fill=fill)
        y += int(font.size * gap)
    return y


def _disclaimer(item: Item) -> str:
    return config.topic_cfg(item.topic).get("disclaimer", "")


def _note_lines(item: Item, max_w: int, source: bool = True, disclaimer: bool = True, max_lines: int = 3):
    """Source and disclaimer text, wrapped so it never runs off the edge."""
    parts = []
    if source and item.sources:
        parts.append(f"Source: {item.sources[0]}")
    if disclaimer and _disclaimer(item):
        parts.append(_disclaimer(item))
    font = _font("regular", 26)
    lines = _wrap(" · ".join(parts), font, max_w) if parts else []
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip(" ,;·") + "…"
    return font, lines


def _draw_note(d, lines, font, x, bottom, fill) -> None:
    """Draw note lines so the last line ends at `bottom`."""
    step = 34
    y = bottom - step * len(lines)
    for line in lines:
        d.text((x, y), line, font=font, fill=fill)
        y += step


# ---------------------------------------------------------------- feed post (4:5)
def render_post(item: Item, out: Path) -> Path:
    b = config.brand()
    w, h = b["post"]["width"], b["post"]["height"]
    img = _background(w, h, item.topic, item.id)
    d = ImageDraw.Draw(img)
    text_c, muted = hex_rgb(b["colors"]["text"]), hex_rgb(b["colors"]["text_muted"])
    accent = hex_rgb(config.topic_cfg(item.topic)["accent"])
    _chrome(img, d, item.topic, item.subtopic, MARGIN, 250)

    foot_y = h - 150
    inner_w = w - 2 * MARGIN
    note_font, note_lines = _note_lines(item, inner_w)
    note_h = 34 * len(note_lines) + (14 if note_lines else 0)

    title_font, title_lines, _ = _fit(item.hook, "bold", inner_w, 380, 82, 52, 1.22)
    y = _text_block(d, title_lines, title_font, MARGIN, 370, text_c, 1.22) + 36

    avail = foot_y - note_h - 30 - y
    for size in range(42, 27, -2):
        f = _font("regular", size)
        wrapped = [_wrap(p, f, inner_w - 64) for p in item.points]
        total = sum(len(l) for l in wrapped) * size * 1.35 + (len(wrapped) - 1) * 26
        if total <= avail:
            break
    for lines in wrapped:
        d.rounded_rectangle((MARGIN, y + 10, MARGIN + 14, y + 10 + size), 7, fill=accent)
        y = _text_block(d, lines, f, MARGIN + 44, y, muted, 1.35) + 26
    _draw_note(d, note_lines, note_font, MARGIN, foot_y - 14, muted)
    _footer(d, w, foot_y)
    out.parent.mkdir(parents=True, exist_ok=True)
    _watermark(img).convert("RGB").save(out)
    return out


# ---------------------------------------------------------------- carousel (4:5 slides)
def render_carousel(item: Item, out_dir: Path) -> list[Path]:
    b = config.brand()
    w, h = b["post"]["width"], b["post"]["height"]
    text_c = hex_rgb(b["colors"]["text"])
    accent = hex_rgb(config.topic_cfg(item.topic)["accent"])
    muted = hex_rgb(b["colors"]["text_muted"])
    inner_w = w - 2 * MARGIN
    out_dir.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    total = len(item.points) + 2

    def base(idx: int):
        img = _background(w, h, item.topic, f"{item.id}-{idx}")
        d = ImageDraw.Draw(img)
        _chrome(img, d, item.topic, item.subtopic, MARGIN, 250)
        d.text((w - MARGIN, MARGIN + 36), f"{idx + 1}/{total}", font=_font("semibold", 34), fill=muted, anchor="rm")
        _footer(d, w, h - 150, "Swipe  →" if idx < total - 1 else "Save  •  Share")
        return img, d

    # cover
    img, d = base(0)
    f, lines, _ = _fit(item.hook, "bold", inner_w, 620, 96, 56, 1.2)
    _text_block(d, lines, f, MARGIN, 400, text_c, 1.2)
    p = out_dir / "slide-1.png"; _watermark(img).convert("RGB").save(p); paths.append(p)
    # points
    for n, point in enumerate(item.points, start=1):
        img, d = base(n)
        d.text((MARGIN, 380), f"{n:02d}", font=_font("bold", 150), fill=accent)
        f, lines, _ = _fit(point, "semibold", inner_w, 560, 62, 38, 1.3)
        _text_block(d, lines, f, MARGIN, 600, text_c, 1.3)
        if n == len(item.points):
            nf, nl = _note_lines(item, inner_w)
            _draw_note(d, nl, nf, MARGIN, h - 170, muted)
        p = out_dir / f"slide-{n + 1}.png"; _watermark(img).convert("RGB").save(p); paths.append(p)
    # closing CTA
    img, d = base(total - 1)
    f, lines, _ = _fit(_cta_line(item), "bold", inner_w, 520, 78, 50, 1.25)
    y = _text_block(d, lines, f, MARGIN, 420, text_c, 1.25) + 30
    d.text((MARGIN, y), b["brand"]["handle"], font=_font("bold", 64), fill=hex_rgb(b["colors"]["accent"]))
    p = out_dir / f"slide-{total}.png"; _watermark(img).convert("RGB").save(p); paths.append(p)
    return paths


def _cta_line(item: Item) -> str:
    lines = config.brand()["cta_lines"]
    return lines[int(hashlib.md5(item.id.encode()).hexdigest(), 16) % len(lines)]


# ---------------------------------------------------------------- video frames (9:16)
def render_video_frame(item: Item, kind: str, text: str, index: int, total: int, out: Path) -> Path:
    """kind: 'hook' | 'point' | 'outro'. index/total drive the progress bar."""
    b = config.brand()
    w, h = b["video"]["width"], b["video"]["height"]
    img = _background(w, h, item.topic, f"{item.id}-v{index}")
    d = ImageDraw.Draw(img)
    text_c, muted = hex_rgb(b["colors"]["text"]), hex_rgb(b["colors"]["text_muted"])
    accent = hex_rgb(config.topic_cfg(item.topic)["accent"])
    inner_w = w - 2 * MARGIN
    _chrome(img, d, item.topic, item.subtopic, 230, 400)

    area_top, area_bottom = 540, 1290
    if kind == "hook":
        f, lines, _ = _fit(text, "bold", inner_w, area_bottom - area_top, 100, 60, 1.2)
        color = text_c
    elif kind == "point":
        f, lines, _ = _fit(text, "semibold", inner_w, area_bottom - area_top, 70, 44, 1.3)
        color = text_c
    else:
        f, lines, _ = _fit(text, "bold", inner_w, 420, 72, 48, 1.25)
        color = text_c
    block_h = len(lines) * int(f.size * 1.25)
    y = area_top + max(0, (area_bottom - area_top - block_h) // 2)
    y = _text_block(d, lines, f, MARGIN, y, color, 1.25)
    if kind == "outro":
        d.text((MARGIN, y + 30), b["brand"]["handle"], font=_font("bold", 72), fill=hex_rgb(b["colors"]["accent"]))
    show_source = kind == "point" and index == total - 2
    nf, nl = _note_lines(item, inner_w, source=show_source, disclaimer=kind != "hook", max_lines=3)
    _draw_note(d, nl, nf, MARGIN, 1400, muted)

    # progress bar
    bar_y, gap = 1420, 12
    seg_w = (inner_w - gap * (total - 1)) / total
    for i in range(total):
        x0 = MARGIN + i * (seg_w + gap)
        d.rounded_rectangle((x0, bar_y, x0 + seg_w, bar_y + 10), 5, fill=accent if i <= index else (120, 120, 150))
    _footer(d, w, 1480)
    out.parent.mkdir(parents=True, exist_ok=True)
    _watermark(img, 230).convert("RGB").save(out)
    return out


# ---------------------------------------------------------------- brand sheet
def render_brand_sheet(items: list[Item], out: Path) -> Path:
    """One image that shows the whole brand: colours, topics, fonts and sample posts."""
    b = config.brand()
    W, H = 2300, 1500
    img = Image.new("RGB", (W, H), hex_rgb(b["colors"]["ink"]))
    d = ImageDraw.Draw(img)
    d.text((80, 70), f"{b['brand']['name']}  ·  Brand kit", font=_font("bold", 60), fill=hex_rgb(b["colors"]["text"]))
    d.text((80, 150), f"{b['brand']['handle']}   {b['brand']['tagline']}", font=_font("regular", 34), fill=hex_rgb(b["colors"]["text_muted"]))
    x = 80
    swatches = [("accent", b["colors"]["accent"]), ("ink", b["colors"]["ink"]), ("text", b["colors"]["text"])]
    swatches += [(t, c["accent"]) for t, c in b["topics"].items()]
    for name, col in swatches:
        d.rounded_rectangle((x, 230, x + 190, 330), 14, fill=hex_rgb(col), outline=(255, 255, 255), width=2)
        d.text((x + 95, 355), f"{name}\n{col}", font=_font("regular", 24), fill=hex_rgb(b["colors"]["text_muted"]), anchor="ma", align="center")
        x += 220
    d.text((80, 470), "Fredoka Bold / SemiBold + Nunito Regular", font=_font("bold", 40), fill=hex_rgb(b["colors"]["accent"]))
    # one sample post per topic
    by_topic: dict[str, Item] = {}
    for it in items:
        by_topic.setdefault(it.topic, it)
    tw, th = 340, 425
    x = 80
    tmp = config.CACHE_DIR / "brand-sheet"
    for topic in b["topics"]:
        it = by_topic.get(topic)
        if it is None:
            continue
        p = render_post(it, tmp / f"{it.id}.png")
        img.paste(Image.open(p).resize((tw, th)), (x, 560))
        x += tw + 20
    # sample video frame
    if items:
        it = next(iter(by_topic.values()))
        vf = render_video_frame(it, "hook", it.hook, 0, 4, tmp / "frame.png")
        fw = int(th * 1080 / 1920)
        img.paste(Image.open(vf).resize((fw, th)), (x, 560))
    # topic list
    y = 1040
    for topic, cfg in b["topics"].items():
        d.rounded_rectangle((80, y, 400, y + 56), 28, fill=hex_rgb(cfg["accent"]))
        d.text((240, y + 28), cfg["label"].upper(), font=_font("bold", 28), fill=hex_rgb(b["colors"]["ink"]), anchor="mm")
        d.text((430, y + 28), "#" + "  #".join(cfg["hashtags"]) + (f"   ·   {cfg['disclaimer']}" if cfg["disclaimer"] else ""), font=_font("regular", 26), fill=hex_rgb(b["colors"]["text_muted"]), anchor="lm")
        y += 74
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out)
    return out


# ---------------------------------------------------------------- video format frames (styles.py)
def _pill(d, cx: int, y: int, label: str, fill, ink, size: int = 52, left: bool = False) -> None:
    f = _font("bold", size)
    w = int(f.getlength(label)) + 90
    if left:
        cx = MARGIN + w // 2
    d.rounded_rectangle((cx - w // 2, y, cx + w // 2, y + size + 50), (size + 50) // 2, fill=fill)
    d.text((cx, y + (size + 50) / 2), label, font=f, fill=ink, anchor="mm")


def _centered(d, lines, font, cx: int, y: int, fill, gap: float = 1.22) -> int:
    for line in lines:
        d.text((cx, y), line, font=font, fill=fill, anchor="ma")
        y += int(font.size * gap)
    return y


def render_style_frame(item: Item, seg, index: int, total: int, out: Path) -> Path:
    """Frames for the non-standard formats. Same brand chrome, different composition."""
    b = config.brand()
    w, h = b["video"]["width"], b["video"]["height"]
    colors = b["colors"]
    ink, text_c, muted = hex_rgb(colors["ink"]), hex_rgb(colors["text"]), hex_rgb(colors["text_muted"])
    coral, mint, yellow = hex_rgb(colors["coral"]), hex_rgb(colors["mint"]), hex_rgb(colors["accent"])
    topic_accent = hex_rgb(config.topic_cfg(item.topic)["accent"])
    inner_w, cx = w - 2 * MARGIN, w // 2
    kind = seg.kind
    flat = kind.startswith("quote")
    if flat:
        img = Image.new("RGBA", (w, h), (*ink, 255))
        ov = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        ImageDraw.Draw(ov).ellipse((w - 520, h - 760, w + 380, h + 140), fill=(*yellow, 26))
        img = Image.alpha_composite(img, ov)
    elif kind == "reveal":
        img = _background(w, h, "money", f"{item.id}-reveal")   # green world = "correct"
    else:
        img = _background(w, h, item.topic, f"{item.id}-v{index}")
    d = ImageDraw.Draw(img)
    _chrome(img, d, item.topic, item.subtopic, 230, 400)
    top, bottom = 540, 1290

    if kind == "tf_q":
        _pill(d, cx, 560, "TRUE OR FALSE?", coral, text_c, 56)
        f, lines, _ = _fit(seg.text, "bold", inner_w, 560, 96, 56, 1.2)
        _centered(d, lines, f, cx, 760 + (560 - len(lines) * int(f.size * 1.2)) // 2, text_c, 1.2)
    elif kind == "count":
        d.ellipse((cx - 330, 620, cx + 330, 1280), outline=yellow, width=18)
        d.text((cx, 950), seg.text, font=_font("bold", 520), fill=yellow, anchor="mm")
        d.text((cx, 1360), "Think about it…", font=_font("semibold", 54), fill=muted, anchor="mm")
    elif kind == "reveal":
        d.ellipse((cx - 190, 560, cx + 190, 940), fill=mint)
        d.line([(cx - 95, 750), (cx - 25, 830), (cx + 100, 670)], fill=ink, width=40, joint="curve")
        d.text((cx, 1090), "TRUE", font=_font("bold", 190), fill=mint, anchor="mm")
        f, lines, _ = _fit(item.hook, "semibold", inner_w, 300, 56, 40, 1.25)
        _centered(d, lines, f, cx, 1230, text_c, 1.25)
    elif kind == "number":
        num = seg.extra
        nf = _font("bold", 460)
        while nf.getlength(num) > inner_w and nf.size > 110:
            nf = _font("bold", nf.size - 10)
        d.text((cx, 720), num, font=nf, fill=yellow, anchor="mm")
        d.line((cx - 140, 960, cx + 140, 960), fill=coral, width=12)
        f, lines, _ = _fit(seg.text, "bold", inner_w, 380, 70, 44, 1.2)
        _centered(d, lines, f, cx, 1010, text_c, 1.2)
    elif kind == "list_hook":
        _pill(d, 0, 560, f"{len(item.points)} QUICK SNACKS", yellow, ink, 44, left=True)
        f, lines, _ = _fit(seg.text, "bold", inner_w, 560, 96, 56, 1.2)
        _text_block(d, lines, f, MARGIN, 740, text_c, 1.2)
    elif kind == "list_point":
        d.text((MARGIN - 6, 560), f"0{seg.extra}", font=_font("bold", 300), fill=coral)
        f, lines, _ = _fit(seg.text, "semibold", inner_w, 520, 70, 44, 1.3)
        _text_block(d, lines, f, MARGIN, 900, text_c, 1.3)
    elif kind == "quote_hook":
        d.text((MARGIN - 10, 480), "\u201c", font=_font("bold", 420), fill=yellow)
        f, lines, _ = _fit(seg.text, "bold", inner_w, 600, 88, 52, 1.25)
        _text_block(d, lines, f, MARGIN, 800, text_c, 1.25)
    elif kind == "quote_point":
        d.rounded_rectangle((MARGIN, 600, MARGIN + 14, 1180), 7, fill=coral)
        f, lines, _ = _fit(seg.text, "semibold", inner_w - 60, 600, 68, 44, 1.35)
        _text_block(d, lines, f, MARGIN + 54, 600, text_c, 1.35)

    nf, nl = _note_lines(item, inner_w, source=index >= total - 3, disclaimer=kind not in ("tf_q", "count"), max_lines=3)
    _draw_note(d, nl, nf, MARGIN, 1400, muted)
    bar_y, gap = 1420, 12
    seg_w = (inner_w - gap * (total - 1)) / total
    for i in range(total):
        x0 = MARGIN + i * (seg_w + gap)
        d.rounded_rectangle((x0, bar_y, x0 + seg_w, bar_y + 10), 5, fill=(mint if kind == "reveal" else topic_accent) if i <= index else (120, 120, 150))
    _footer(d, w, 1480)
    out.parent.mkdir(parents=True, exist_ok=True)
    _watermark(img, 230).convert("RGB").save(out)
    return out
