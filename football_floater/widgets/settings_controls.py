"""Pillow-backed professional glass controls for Settings & Startup dialogs.

All surfaces render on opaque PANEL_BG (chroma-key safe, zero magenta bleed).
Vector shapes use 2x supersampling for smooth edges; text renders at 1x for sharpness.
"""
from __future__ import annotations

from functools import lru_cache
import math
import tkinter as tk
from PIL import Image, ImageDraw, ImageFont, ImageTk

from ..theme import (
    BTN_BG,
    BTN_RIM,
    CARD_YELLOW,
    CLOCK_LIVE,
    DANGER,
    DIVIDER,
    MUTED,
    PANEL_BG,
    PANEL_RIM,
    PL_GREEN,
    PL_PINK,
    PL_PURPLE,
    TEXT_COLOR,
    THEMES,
    _hex_rgb,
    _mix,
)


def _mix_rgb(c1, c2, t):
    return tuple(int(round(a * (1.0 - t) + b * t)) for a, b in zip(c1, c2))


@lru_cache(maxsize=64)
def ui_font(size: int, weight: str = "regular"):
    if weight == "bold":
        names = (
            "segoeuib.ttf",
            "Segoe UI Bold.ttf",
            "SF-Pro-Text-Bold.otf",
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
            "arial.ttf",
        )
    elif weight == "semibold":
        names = (
            "seguisb.ttf",
            "segoeuib.ttf",
            "SF-Pro-Text-Semibold.otf",
            "DejaVuSans-Bold.ttf",
            "arialbd.ttf",
            "arial.ttf",
        )
    else:
        names = (
            "segoeui.ttf",
            "Segoe UI.ttf",
            "SF-Pro-Text-Regular.otf",
            "DejaVuSans.ttf",
            "arial.ttf",
        )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except Exception:
            continue
    return ImageFont.load_default()


def _text_size(text: str, font) -> tuple[int, int, int, int]:
    d = ImageDraw.Draw(Image.new("RGB", (1, 1)))
    box = d.textbbox((0, 0), text or "", font=font)
    return box[2] - box[0], box[3] - box[1], box[0], box[1]


def _draw_text_centered(d: ImageDraw.ImageDraw, cx: float, cy: float, text: str, font, fill):
    tw, th, bx, by = _text_size(text, font)
    d.text((cx - tw / 2 - bx, cy - th / 2 - by), text, fill=fill, font=font)


def _draw_text_left(d: ImageDraw.ImageDraw, x: float, cy: float, text: str, font, fill):
    _, th, bx, by = _text_size(text, font)
    d.text((x - bx, cy - th / 2 - by), text, fill=fill, font=font)


def _card_palette(selected: bool, hover: bool):
    panel = _hex_rgb(PANEL_BG)
    btn = _hex_rgb(BTN_BG)
    rim = _hex_rgb(BTN_RIM)
    div = _hex_rgb(DIVIDER)
    green = _hex_rgb(PL_GREEN)

    if selected:
        base_fill = _mix_rgb(panel, green, 0.13)
        fill = _mix_rgb(base_fill, (255, 255, 255), 0.05) if hover else base_fill
        border = _mix_rgb(green, (255, 255, 255), 0.15) if hover else _mix_rgb(green, rim, 0.22)
    else:
        base_fill = _mix_rgb(panel, btn, 0.72)
        fill = _mix_rgb(btn, (255, 255, 255), 0.07) if hover else base_fill
        border = _mix_rgb(rim, (255, 255, 255), 0.14) if hover else _mix_rgb(div, rim, 0.45)
    return fill, border


def _make_ssaa_canvas(width: int, height: int, bg_hex: str = None):
    bg = _hex_rgb(bg_hex or PANEL_BG)
    s = 2
    im = Image.new("RGB", (width * s, height * s), bg)
    return im, ImageDraw.Draw(im), s


def _finish_ssaa(im: Image.Image, width: int, height: int) -> Image.Image:
    return im.resize((width, height), Image.Resampling.LANCZOS)


def _draw_checkbox_2x(d: ImageDraw.ImageDraw, cx: int, cy: int, size: int, checked: bool, s: int):
    r = (size * s) // 2
    x0, y0, x1, y1 = cx * s - r, cy * s - r, cx * s + r, cy * s + r
    rad = 5 * s
    green = _hex_rgb(PL_GREEN)
    panel = _hex_rgb(PANEL_BG)
    if checked:
        d.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=rad,
            fill=_mix_rgb(panel, green, 0.28),
            outline=green,
            width=max(2, int(1.3 * s)),
        )
        # Crisp vector checkmark
        p1 = (cx * s - int(4.2 * s), cy * s + int(0.3 * s))
        p2 = (cx * s - int(1.2 * s), cy * s + int(3.4 * s))
        p3 = (cx * s + int(4.5 * s), cy * s - int(3.2 * s))
        d.line([p1, p2, p3], fill=green, width=max(3, int(1.8 * s)), joint="curve")
    else:
        d.rounded_rectangle(
            (x0, y0, x1, y1),
            radius=rad,
            fill=_hex_rgb(PANEL_BG),
            outline=_hex_rgb(BTN_RIM),
            width=max(2, int(1.1 * s)),
        )


def _draw_radio_2x(d: ImageDraw.ImageDraw, cx: int, cy: int, size: int, selected: bool, s: int):
    r = (size * s) // 2
    x0, y0, x1, y1 = cx * s - r, cy * s - r, cx * s + r, cy * s + r
    green = _hex_rgb(PL_GREEN)
    panel = _hex_rgb(PANEL_BG)
    if selected:
        d.ellipse((x0, y0, x1, y1), fill=_mix_rgb(panel, green, 0.22), outline=green, width=max(2, int(1.4 * s)))
        ir = int(4.0 * s)
        d.ellipse((cx * s - ir, cy * s - ir, cx * s + ir, cy * s + ir), fill=green)
    else:
        d.ellipse((x0, y0, x1, y1), fill=panel, outline=_hex_rgb(BTN_RIM), width=max(2, int(1.2 * s)))


def _draw_toggle_2x(d: ImageDraw.ImageDraw, x0: int, cy: int, w: int, h: int, on: bool, hover: bool, s: int):
    y0 = cy - h // 2
    tx0, ty0, tx1, ty1 = x0 * s, y0 * s, (x0 + w) * s, (y0 + h) * s
    green = _hex_rgb(PL_GREEN)
    panel = _hex_rgb(PANEL_BG)
    btn = _hex_rgb(BTN_BG)
    rim = _hex_rgb(BTN_RIM)
    if on:
        track = _mix_rgb(panel, green, 0.34 if not hover else 0.42)
        outline = green
        knob_fill = (245, 255, 250)
        kx = tx1 - (h * s) // 2
    else:
        track = _mix_rgb(btn, (255, 255, 255), 0.08) if hover else btn
        outline = _mix_rgb(rim, (255, 255, 255), 0.14) if hover else rim
        knob_fill = _hex_rgb(MUTED)
        kx = tx0 + (h * s) // 2
    d.rounded_rectangle((tx0, ty0, tx1, ty1), radius=(h * s) // 2, fill=track, outline=outline, width=s)
    kr = int((h / 2 - 3.0) * s)
    d.ellipse((kx - kr, cy * s - kr, kx + kr, cy * s + kr), fill=knob_fill)


def _draw_nav_glyph_2x(d: ImageDraw.ImageDraw, kind: str, cx: int, cy: int, color, s: int):
    w = max(2, int(1.4 * s))
    X, Y = cx * s, cy * s
    if kind == "leagues":
        # Shield / crest outline + center star dot
        pts = [
            (X - 6 * s, Y - 6 * s),
            (X + 6 * s, Y - 6 * s),
            (X + 6 * s, Y + 1 * s),
            (X, Y + 7 * s),
            (X - 6 * s, Y + 1 * s),
        ]
        d.polygon(pts, outline=color)
        # thicker stroke
        for i in range(len(pts)):
            d.line([pts[i], pts[(i + 1) % len(pts)]], fill=color, width=w)
        d.ellipse((X - 2 * s, Y - 2 * s, X + 2 * s, Y + 2 * s), fill=color)
    elif kind == "display":
        # Monitor frame + stand
        d.rounded_rectangle((X - 7 * s, Y - 6 * s, X + 7 * s, Y + 3 * s), radius=2 * s, outline=color, width=w)
        d.line((X, Y + 3 * s, X, Y + 6 * s), fill=color, width=w)
        d.line((X - 4 * s, Y + 6 * s, X + 4 * s, Y + 6 * s), fill=color, width=w)
    elif kind == "appearance":
        # Overlapping palette circles
        d.ellipse((X - 7 * s, Y - 4 * s, X + 1 * s, Y + 4 * s), outline=color, width=w)
        d.ellipse((X - 1 * s, Y - 4 * s, X + 7 * s, Y + 4 * s), outline=color, width=w)
        d.ellipse((X - 4 * s, Y - 7 * s, X + 4 * s, Y + 1 * s), outline=color, width=w)
    elif kind == "tools":
        # Three horizontal sliders
        for dy, kx in (-4, -2), (0, 3), (4, -1):
            yy = Y + dy * s
            d.line((X - 7 * s, yy, X + 7 * s, yy), fill=color, width=w)
            d.ellipse((X + (kx - 2) * s, yy - 2 * s, X + (kx + 2) * s, yy + 2 * s), fill=color)


def render_app_mark(size: int = 26) -> Image.Image:
    im, d, s = _make_ssaa_canvas(size, size)
    pad = 1 * s
    green = _hex_rgb(PL_GREEN)
    panel = _hex_rgb(PANEL_BG)
    cx, cy = (size * s) // 2, (size * s) // 2
    outer_r = (size * s) // 2 - pad
    d.ellipse(
        (cx - outer_r, cy - outer_r, cx + outer_r, cy + outer_r),
        fill=_mix_rgb(panel, green, 0.16),
        outline=green,
        width=max(2, int(1.3 * s)),
    )
    # Clean football pentagon + radial seams to rim
    r = int(4.4 * s)
    pts = []
    for i in range(5):
        ang = math.radians(-90 + i * 72)
        pts.append((cx + r * math.cos(ang), cy + r * math.sin(ang)))
    for i, (px, py) in enumerate(pts):
        ang = math.radians(-90 + i * 72)
        rx = cx + (outer_r - 1.5 * s) * math.cos(ang)
        ry = cy + (outer_r - 1.5 * s) * math.sin(ang)
        d.line((px, py, rx, ry), fill=_mix_rgb(green, panel, 0.25), width=max(2, int(1.1 * s)))
    d.polygon(pts, fill=green)
    return _finish_ssaa(im, size, size)


def render_close_button(size: int = 26, hover: bool = False) -> Image.Image:
    im, d, s = _make_ssaa_canvas(size, size)
    panel = _hex_rgb(PANEL_BG)
    btn = _hex_rgb(BTN_BG)
    danger = _hex_rgb(DANGER)
    if hover:
        fill = _mix_rgb(panel, danger, 0.28)
        rim = _mix_rgb(danger, (255, 255, 255), 0.15)
        fg = (255, 230, 230)
    else:
        fill = _mix_rgb(panel, btn, 0.85)
        rim = _hex_rgb(DIVIDER)
        fg = _hex_rgb(MUTED)
    d.ellipse((s, s, (size - 1) * s, (size - 1) * s), fill=fill, outline=rim, width=s)
    cx, cy = (size * s) // 2, (size * s) // 2
    arm = int(4.0 * s)
    w = max(2, int(1.5 * s))
    d.line((cx - arm, cy - arm, cx + arm, cy + arm), fill=fg, width=w)
    d.line((cx - arm, cy + arm, cx + arm, cy - arm), fill=fg, width=w)
    return _finish_ssaa(im, size, size)


def render_nav_item(
    width: int, height: int, label: str, icon: str, active: bool = False, hover: bool = False, badge: str | None = None
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    panel = _hex_rgb(PANEL_BG)
    btn = _hex_rgb(BTN_BG)
    rim = _hex_rgb(BTN_RIM)
    green = _hex_rgb(PL_GREEN)
    text_c = _hex_rgb(TEXT_COLOR)
    muted_c = _hex_rgb(MUTED)

    if active:
        fill = _mix_rgb(panel, green, 0.14)
        border = _mix_rgb(green, rim, 0.35)
        d.rounded_rectangle((s, s, (width - 1) * s, (height - 1) * s), radius=9 * s, fill=fill, outline=border, width=s)
        # Left emerald accent pill
        d.rounded_rectangle((4 * s, 9 * s, 7 * s, (height - 9) * s), radius=2 * s, fill=green)
        icon_c = green
        lbl_c = text_c
    elif hover:
        fill = _mix_rgb(panel, btn, 0.90)
        d.rounded_rectangle((s, s, (width - 1) * s, (height - 1) * s), radius=9 * s, fill=fill)
        icon_c = text_c
        lbl_c = text_c
    else:
        icon_c = muted_c
        lbl_c = _mix_rgb(muted_c, text_c, 0.35)

    _draw_nav_glyph_2x(d, icon, 22, height // 2, icon_c, s)

    badge_box = None
    if badge:
        bw, bh = 22, 18
        bx0 = width - bw - 8
        by0 = (height - bh) // 2
        b_fill = _mix_rgb(panel, green, 0.25) if active else btn
        b_rim = _mix_rgb(green, rim, 0.3) if active else _hex_rgb(DIVIDER)
        d.rounded_rectangle(
            (bx0 * s, by0 * s, (bx0 + bw) * s, (by0 + bh) * s),
            radius=(bh // 2) * s,
            fill=b_fill,
            outline=b_rim,
            width=s,
        )
        badge_box = (bx0 + bw / 2, height / 2, green if active else muted_c)

    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    _draw_text_left(od, 38, height / 2, label, ui_font(12, "semibold" if active else "regular"), lbl_c)
    if badge and badge_box:
        _draw_text_centered(od, badge_box[0], badge_box[1], badge, ui_font(10, "bold"), badge_box[2])
    return out


def render_chip_button(label: str, active: bool = False, hover: bool = False, height: int = 24) -> Image.Image:
    font = ui_font(10, "semibold")
    tw, _, _, _ = _text_size(label, font)
    width = max(46, tw + 20)
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(active, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=(height // 2) * s,
        fill=fill,
        outline=border,
        width=s,
    )
    out = _finish_ssaa(im, width, height)
    fg = _hex_rgb(PL_GREEN) if active else (_hex_rgb(TEXT_COLOR) if hover else _hex_rgb(MUTED))
    _draw_text_centered(ImageDraw.Draw(out), width / 2, height / 2, label, font, fg)
    return out


def render_league_card(
    width: int,
    height: int,
    name: str,
    subtitle: str,
    short: str,
    selected: bool = False,
    hover: bool = False,
    logo_im: Image.Image | None = None,
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(selected, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=10 * s,
        fill=fill,
        outline=border,
        width=s,
    )

    # Circular crest slot on the left
    csz = 28
    cx, cy = 10 + csz // 2, height // 2
    cr = (csz * s) // 2
    badge_bg = _mix_rgb(_hex_rgb(PANEL_BG), (255, 255, 255), 0.08) if logo_im is None else _hex_rgb(PANEL_BG)
    badge_rim = _mix_rgb(_hex_rgb(PL_GREEN), _hex_rgb(BTN_RIM), 0.35) if selected else _hex_rgb(BTN_RIM)
    d.ellipse((cx * s - cr, cy * s - cr, cx * s + cr, cy * s + cr), fill=badge_bg, outline=badge_rim, width=s)

    # Checkbox indicator on the right
    _draw_checkbox_2x(d, width - 19, height // 2, 16, selected, s)

    out = _finish_ssaa(im, width, height)

    # Composite circular league crest (or monogram text)
    if logo_im is not None:
        inner = csz - 4
        crest = logo_im.convert("RGBA").resize((inner, inner), Image.Resampling.LANCZOS)
        mask = Image.new("L", (inner, inner), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, inner - 1, inner - 1), fill=255)
        # Alpha composite crest over the card's dark circular badge backing
        bx, by = cx - inner // 2, cy - inner // 2
        patch = out.crop((bx, by, bx + inner, by + inner)).convert("RGBA")
        clipped = Image.new("RGBA", (inner, inner), (0, 0, 0, 0))
        clipped.paste(crest, (0, 0), mask)
        merged = Image.alpha_composite(patch, clipped).convert("RGB")
        out.paste(merged, (bx, by))
    else:
        _draw_text_centered(
            ImageDraw.Draw(out),
            cx,
            cy,
            (short or "?")[:3],
            ui_font(9, "bold"),
            _hex_rgb(PL_GREEN) if selected else _hex_rgb(TEXT_COLOR),
        )

    od = ImageDraw.Draw(out)
    text_x = 10 + csz + 10
    fg = _hex_rgb(TEXT_COLOR) if selected or hover else _mix_rgb(_hex_rgb(TEXT_COLOR), _hex_rgb(MUTED), 0.28)
    _draw_text_left(od, text_x, height / 2 - 7.5, name, ui_font(12, "semibold" if selected else "regular"), fg)
    _draw_text_left(od, text_x, height / 2 + 8.5, subtitle, ui_font(10, "regular"), _hex_rgb(MUTED))
    return out


def render_filter_card(
    width: int,
    height: int,
    title: str,
    subtitle: str,
    dot_hex: str,
    selected: bool = False,
    hover: bool = False,
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(selected, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=10 * s,
        fill=fill,
        outline=border,
        width=s,
    )
    dot_rgb = _hex_rgb(dot_hex) if selected else _hex_rgb(BTN_RIM)
    dr = 4 * s
    dx, dy = 15 * s, (height // 2 - 7) * s
    d.ellipse((dx - dr, dy - dr, dx + dr, dy + dr), fill=dot_rgb)
    _draw_checkbox_2x(d, width - 17, height // 2, 15, selected, s)
    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    fg = _hex_rgb(TEXT_COLOR) if selected or hover else _hex_rgb(MUTED)
    _draw_text_left(od, 25, height / 2 - 7.5, title, ui_font(11, "semibold"), fg)
    _draw_text_left(od, 11, height / 2 + 8.5, subtitle, ui_font(10, "regular"), _hex_rgb(MUTED))
    return out


def render_monitor_card(
    width: int,
    height: int,
    title: str,
    resolution: str,
    primary: bool = False,
    selected: bool = False,
    hover: bool = False,
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(selected, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=10 * s,
        fill=fill,
        outline=border,
        width=s,
    )
    # Monitor icon badge
    icon_c = _hex_rgb(PL_GREEN) if selected else _hex_rgb(MUTED)
    _draw_nav_glyph_2x(d, "display", 22, height // 2, icon_c, s)
    _draw_radio_2x(d, width - 19, height // 2, 16, selected, s)

    # Primary pill geometry (drawn at 2x)
    title_font = ui_font(12, "semibold")
    tw, _, _, _ = _text_size(title, title_font)
    pill_pos = None
    if primary:
        px = 42 + tw + 7
        pw, ph = 48, 16
        py = int(height / 2 - 8 - ph / 2)
        p_fill = _mix_rgb(_hex_rgb(PANEL_BG), _hex_rgb(PL_GREEN), 0.22)
        p_rim = _mix_rgb(_hex_rgb(PL_GREEN), _hex_rgb(BTN_RIM), 0.4)
        d.rounded_rectangle(
            (px * s, py * s, (px + pw) * s, (py + ph) * s),
            radius=(ph // 2) * s,
            fill=p_fill,
            outline=p_rim,
            width=s,
        )
        pill_pos = (px + pw / 2, py + ph / 2)

    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    _draw_text_left(od, 42, height / 2 - 8, title, title_font, _hex_rgb(TEXT_COLOR))
    _draw_text_left(od, 42, height / 2 + 8.5, resolution, ui_font(10, "regular"), _hex_rgb(MUTED))
    if pill_pos:
        _draw_text_centered(od, pill_pos[0], pill_pos[1], "Primary", ui_font(9, "bold"), _hex_rgb(PL_GREEN))
    return out


def render_mode_card(
    width: int,
    height: int,
    title: str,
    subtitle: str,
    mode: str,
    selected: bool = False,
    hover: bool = False,
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(selected, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=10 * s,
        fill=fill,
        outline=border,
        width=s,
    )
    # Mini schematic diagram at top-left
    panel = _hex_rgb(PANEL_BG)
    rim = _hex_rgb(PL_GREEN) if selected else _hex_rgb(BTN_RIM)
    bar_fill = _mix_rgb(panel, _hex_rgb(BTN_BG), 0.6)
    if mode == "ticker":
        # Long glass pill bar with 3 mini dividers
        d.rounded_rectangle((12 * s, 12 * s, 72 * s, 26 * s), radius=7 * s, fill=bar_fill, outline=rim, width=s)
        d.line((32 * s, 15 * s, 32 * s, 23 * s), fill=_hex_rgb(DIVIDER), width=s)
        d.line((52 * s, 15 * s, 52 * s, 23 * s), fill=_hex_rgb(DIVIDER), width=s)
        d.ellipse((19 * s, 17 * s, 23 * s, 21 * s), fill=_hex_rgb(CLOCK_LIVE))
        d.ellipse((39 * s, 17 * s, 43 * s, 21 * s), fill=_hex_rgb(PL_GREEN))
        d.ellipse((59 * s, 17 * s, 63 * s, 21 * s), fill=_hex_rgb(MUTED))
    else:
        # Three detached small pills stacked/arranged
        for bx, by in ((12, 11), (42, 11), (26, 20)):
            d.rounded_rectangle(
                (bx * s, by * s, (bx + 26) * s, (by + 9) * s),
                radius=4 * s,
                fill=bar_fill,
                outline=rim,
                width=s,
            )
    _draw_radio_2x(d, width - 18, 19, 15, selected, s)
    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    _draw_text_left(od, 12, height - 29, title, ui_font(12, "semibold"), _hex_rgb(TEXT_COLOR))
    _draw_text_left(od, 12, height - 13, subtitle, ui_font(10, "regular"), _hex_rgb(MUTED))
    return out


def render_toggle_card(
    width: int, height: int, title: str, subtitle: str, on: bool = False, hover: bool = False
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(False, hover)
    if on:
        border = _mix_rgb(_hex_rgb(PL_GREEN), _hex_rgb(BTN_RIM), 0.55)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=10 * s,
        fill=fill,
        outline=border,
        width=s,
    )
    _draw_toggle_2x(d, width - 50, height // 2, 36, 20, on, hover, s)
    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    if subtitle:
        _draw_text_left(od, 14, height / 2 - 7.5, title, ui_font(12, "semibold"), _hex_rgb(TEXT_COLOR))
        _draw_text_left(od, 14, height / 2 + 8.5, subtitle, ui_font(10, "regular"), _hex_rgb(MUTED))
    else:
        _draw_text_left(od, 14, height / 2, title, ui_font(11, "regular"), _hex_rgb(MUTED))
    return out


def render_inline_toggle(label: str, on: bool = False, hover: bool = False, height: int = 26) -> Image.Image:
    font = ui_font(11, "regular")
    tw, _, _, _ = _text_size(label, font)
    width = 36 + 10 + tw + 6
    im, d, s = _make_ssaa_canvas(width, height)
    _draw_toggle_2x(d, 1, height // 2, 34, 18, on, hover, s)
    out = _finish_ssaa(im, width, height)
    fg = _hex_rgb(TEXT_COLOR) if on or hover else _hex_rgb(MUTED)
    _draw_text_left(ImageDraw.Draw(out), 44, height / 2, label, font, fg)
    return out


def render_theme_card(
    width: int,
    height: int,
    theme_key: str,
    title: str,
    subtitle: str,
    selected: bool = False,
    hover: bool = False,
) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    fill, border = _card_palette(selected, hover)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=12 * s,
        fill=fill,
        outline=border,
        width=s,
    )
    _draw_radio_2x(d, 22, height // 2, 16, selected, s)

    pal = THEMES[theme_key]["colors"]
    t_bg = _hex_rgb(pal["PANEL_BG"])
    t_rim = _hex_rgb(pal["PANEL_RIM"])
    t_txt = _hex_rgb(pal["TEXT_COLOR"])
    t_clk = _hex_rgb(pal["CLOCK_LIVE"])
    t_grn = _hex_rgb(pal["PL_GREEN"])
    t_dng = _hex_rgb(pal["DANGER"])

    # Palette swatches under subtitle
    sw_y = height - 18
    for i, col in enumerate((t_bg, t_rim, t_grn, t_clk, t_dng)):
        sx = 44 + i * 16
        d.ellipse(
            ((sx - 5) * s, (sw_y - 5) * s, (sx + 5) * s, (sw_y + 5) * s),
            fill=col,
            outline=_hex_rgb(BTN_RIM),
            width=s,
        )

    # Live mini scorebug preview on the right
    pw, ph = 148, 46
    px = width - pw - 14
    py = (height - ph) // 2
    d.rounded_rectangle(
        (px * s, py * s, (px + pw) * s, (py + ph) * s),
        radius=(ph // 2) * s,
        fill=t_bg,
        outline=t_rim,
        width=s,
    )
    # Subtle sheen on top arc of mini scorebug
    d.line(
        ((px + 20) * s, (py + 2) * s, (px + pw - 20) * s, (py + 2) * s),
        fill=_mix_rgb(t_bg, (255, 255, 255), 0.25),
        width=s,
    )

    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    _draw_text_left(od, 40, 22, title, ui_font(12, "semibold"), _hex_rgb(TEXT_COLOR))
    _draw_text_left(od, 40, 39, subtitle, ui_font(10, "regular"), _hex_rgb(MUTED))

    # Mini scorebug text at sharp 1x
    _draw_text_centered(od, px + 26, py + ph / 2, "ARS", ui_font(10, "bold"), t_txt)
    _draw_text_centered(od, px + pw / 2, py + ph / 2 - 7, "2 - 1", ui_font(12, "bold"), t_txt)
    _draw_text_centered(od, px + pw / 2, py + ph / 2 + 8, "64'", ui_font(9, "bold"), t_clk)
    _draw_text_centered(od, px + pw - 26, py + ph / 2, "CHE", ui_font(10, "bold"), t_txt)
    return out


def render_info_banner(width: int, height: int, badge: str, text: str, accent_hex: str | None = None) -> Image.Image:
    im, d, s = _make_ssaa_canvas(width, height)
    panel = _hex_rgb(PANEL_BG)
    btn = _hex_rgb(BTN_BG)
    accent = _hex_rgb(accent_hex or PL_GREEN)
    d.rounded_rectangle(
        (s, s, (width - 1) * s, (height - 1) * s),
        radius=9 * s,
        fill=_mix_rgb(panel, btn, 0.45),
        outline=_hex_rgb(DIVIDER),
        width=s,
    )
    bf = ui_font(9, "bold")
    bw_t, _, _, _ = _text_size(badge, bf)
    bw = bw_t + 14
    bh = 18
    bx, by = 10, (height - bh) // 2
    d.rounded_rectangle(
        (bx * s, by * s, (bx + bw) * s, (by + bh) * s),
        radius=(bh // 2) * s,
        fill=_mix_rgb(panel, accent, 0.22),
        outline=_mix_rgb(accent, _hex_rgb(BTN_RIM), 0.4),
        width=s,
    )
    out = _finish_ssaa(im, width, height)
    od = ImageDraw.Draw(out)
    _draw_text_centered(od, bx + bw / 2, height / 2, badge, bf, accent)
    _draw_text_left(od, bx + bw + 10, height / 2, text, ui_font(10, "regular"), _hex_rgb(MUTED))
    return out


class InteractiveCard(tk.Label):
    """Stateful Pillow-rendered clickable control (hover + release click, no drag leak)."""

    def __init__(self, parent, renderer, command=None, cursor="hand2"):
        super().__init__(parent, bg=PANEL_BG, bd=0, cursor=cursor)
        self._renderer = renderer
        self._command = command
        self._hover = False
        self._ph_normal = None
        self._ph_hover = None
        self.redraw()
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<ButtonRelease-1>", self._on_click)

    def _on_enter(self, _e=None):
        self._hover = True
        if self._ph_hover is not None:
            self.configure(image=self._ph_hover)

    def _on_leave(self, _e=None):
        self._hover = False
        if self._ph_normal is not None:
            self.configure(image=self._ph_normal)

    def _on_click(self, _e=None):
        if self._command:
            self._command()
        return "break"

    def redraw(self):
        self.configure(bg=PANEL_BG)
        self._ph_normal = ImageTk.PhotoImage(self._renderer(False))
        self._ph_hover = ImageTk.PhotoImage(self._renderer(True))
        self.configure(image=self._ph_hover if self._hover else self._ph_normal)
