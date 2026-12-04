#!/usr/bin/env python3
"""
Capture pixel-accurate README screenshots directly from live Football Floater
Tkinter windows (no live ESPN connection required, isolated from user config).

Run on Windows:
  python scripts/capture_screenshots.py
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import os
import sys
import tempfile
import time
from datetime import datetime, timedelta
from pathlib import Path

# Isolate config BEFORE importing football_floater so user settings are untouched.
_TMP_DIR = tempfile.TemporaryDirectory(prefix="ff_shots_")
_FAKE_APPDATA = Path(_TMP_DIR.name) / "AppData" / "Roaming"
_FAKE_APPDATA.mkdir(parents=True, exist_ok=True)
os.environ["APPDATA"] = str(_FAKE_APPDATA)
os.environ["XDG_CONFIG_HOME"] = _TMP_DIR.name

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import tkinter as tk  # noqa: E402
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageTk  # noqa: E402

from football_floater import monitors as mon_mod  # noqa: E402
from football_floater.app import SmartTicker  # noqa: E402
from football_floater.config import ICON_SIZE, LEAGUES, PILL_ICON, TOAST_BAND  # noqa: E402
from football_floater.theme import CHROMA, PANEL_BG, _hex_rgb, apply_theme  # noqa: E402
from football_floater.widgets.settings_dialog import StartupSettingsDialog  # noqa: E402

OUT = ROOT / "docs" / "screenshots"
W, H = 1280, 720


# ---------------------------------------------------------------------------
# Cinematic stadium pitch backdrop + drop shadow compositing
# ---------------------------------------------------------------------------
def _font(size: int, bold: bool = False):
    names = (
        ("segoeuib.ttf", "DejaVuSans-Bold.ttf", "arialbd.ttf")
        if bold
        else ("segoeui.ttf", "DejaVuSans.ttf", "arial.ttf")
    )
    for name in names:
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def pitch_backdrop(w: int = W, h: int = H) -> Image.Image:
    """Rich dark-grass broadcast pitch with subtle mowed stripes, lines, and vignette."""
    img = Image.new("RGB", (w, h), (15, 58, 34))
    d = ImageDraw.Draw(img)

    # Alternating vertical mowed pitch bands
    stripe_w = 88
    for i, x in enumerate(range(0, w, stripe_w)):
        col = (18, 68, 40) if i % 2 == 0 else (14, 56, 33)
        d.rectangle((x, 0, min(w, x + stripe_w), h), fill=col)

    # Subtle pitch markings (halfway line, center circle, penalty arcs)
    line_col = (34, 102, 62)
    d.line((w // 2, 36, w // 2, h - 36), fill=line_col, width=2)
    d.rectangle((36, 36, w - 36, h - 36), outline=line_col, width=2)
    cr = 104
    d.ellipse((w // 2 - cr, h // 2 - cr, w // 2 + cr, h // 2 + cr), outline=line_col, width=2)
    d.ellipse((w // 2 - 5, h // 2 - 5, w // 2 + 5, h // 2 + 5), fill=line_col)
    # Penalty boxes
    d.rectangle((36, h // 2 - 150, 170, h // 2 + 150), outline=line_col, width=2)
    d.rectangle((w - 170, h // 2 - 150, w - 36, h // 2 + 150), outline=line_col, width=2)

    # Soft cinematic vignette so glass overlays stand out cleanly on light & dark GitHub
    vig = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    vd = ImageDraw.Draw(vig)
    cx, cy = w / 2, h / 2
    max_d = (cx ** 2 + cy ** 2) ** 0.5
    steps = 28
    for s in range(steps):
        frac = s / steps
        r_x = cx * (1.18 - frac * 0.48)
        r_y = cy * (1.18 - frac * 0.48)
        alpha = int(125 * ((1.0 - frac) ** 1.8))
        vd.rectangle((0, 0, w, h), fill=(6, 14, 10, max(0, alpha // 9)))
        vd.ellipse((cx - r_x, cy - r_y, cx + r_x, cy + r_y), fill=(0, 0, 0, 0))
    vig = vig.filter(ImageFilter.GaussianBlur(28))
    return Image.alpha_composite(img.convert("RGBA"), vig)


def composite_window(base: Image.Image, win_img: Image.Image, xy: tuple[int, int], shadow: bool = True):
    """Alpha-composite a captured RGBA window onto `base` with a soft glass elevation shadow."""
    x, y = int(xy[0]), int(xy[1])
    if shadow:
        alpha = win_img.getchannel("A")
        pad = 24
        sh = Image.new("RGBA", (win_img.width + pad * 2, win_img.height + pad * 2), (0, 0, 0, 0))
        sh_a = Image.new("L", sh.size, 0)
        sh_a.paste(alpha, (pad, pad + 6))
        sh_a = sh_a.filter(ImageFilter.GaussianBlur(14))
        sh_a = sh_a.point(lambda a: int(a * 0.52))
        sh.putalpha(sh_a)
        base.alpha_composite(sh, (x - pad, y - pad))
    base.alpha_composite(win_img, (x, y))


# ---------------------------------------------------------------------------
# Win32 real Tkinter window capture (strips CHROMA key to clean RGBA alpha)
# ---------------------------------------------------------------------------
def capture_tk_window(win: tk.Misc) -> Image.Image:
    # Temporarily disable -transparentcolor and set alpha=1.0 so punched-out areas
    # render as exact CHROMA (#FF00FF) with zero DWM alpha/fringe artifacts.
    had_chroma = False
    prev_alpha = None
    try:
        prev = win.wm_attributes("-transparentcolor")
        if prev:
            had_chroma = True
            win.wm_attributes("-transparentcolor", "")
    except tk.TclError:
        pass
    try:
        prev_alpha = win.wm_attributes("-alpha")
        win.wm_attributes("-alpha", 1.0)
    except tk.TclError:
        pass

    win.deiconify()
    win.lift()
    win.update_idletasks()
    win.update()
    time.sleep(0.05)
    win.update()

    hwnd = ctypes.windll.user32.GetParent(int(win.winfo_id())) or int(win.winfo_id())
    w, h = max(1, win.winfo_width()), max(1, win.winfo_height())

    hdc = ctypes.windll.user32.GetWindowDC(hwnd)
    mfc = ctypes.windll.gdi32.CreateCompatibleDC(hdc)
    bmp = ctypes.windll.gdi32.CreateCompatibleBitmap(hdc, w, h)
    ctypes.windll.gdi32.SelectObject(mfc, bmp)
    ctypes.windll.user32.PrintWindow(hwnd, mfc, 2)

    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wt.DWORD),
            ("biWidth", wt.LONG),
            ("biHeight", wt.LONG),
            ("biPlanes", wt.WORD),
            ("biBitCount", wt.WORD),
            ("biCompression", wt.DWORD),
            ("biSizeImage", wt.DWORD),
            ("biXPelsPerMeter", wt.LONG),
            ("biYPelsPerMeter", wt.LONG),
            ("biClrUsed", wt.DWORD),
            ("biClrImportant", wt.DWORD),
        ]

    bmi = BITMAPINFOHEADER()
    bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    bmi.biWidth = w
    bmi.biHeight = -h
    bmi.biPlanes = 1
    bmi.biBitCount = 32
    bmi.biCompression = 0

    buf = ctypes.create_string_buffer(w * h * 4)
    ctypes.windll.gdi32.GetDIBits(mfc, bmp, 0, h, buf, ctypes.byref(bmi), 0)
    im = Image.frombuffer("RGBA", (w, h), buf, "raw", "BGRA", 0, 1).copy()

    ctypes.windll.gdi32.DeleteObject(bmp)
    ctypes.windll.gdi32.DeleteDC(mfc)
    ctypes.windll.user32.ReleaseDC(hwnd, hdc)

    if prev_alpha is not None:
        try:
            win.wm_attributes("-alpha", prev_alpha)
        except tk.TclError:
            pass
    if had_chroma:
        try:
            win.wm_attributes("-transparentcolor", CHROMA)
        except tk.TclError:
            pass

    from collections import deque

    px = im.load()

    def is_bg_pixel(r: int, g: int, b: int) -> bool:
        if r == 0 and g == 0 and b == 0:
            return True
        # Pure CHROMA (#FF00FF) or DWM-scaled magenta fringe (high R & B, low G)
        return (r - g) >= 28 and (b - g) >= 28

    visited = bytearray(w * h)
    q = deque()
    for xx in range(w):
        for yy in (0, h - 1):
            r, g, b, _ = px[xx, yy]
            if is_bg_pixel(r, g, b):
                idx = yy * w + xx
                if not visited[idx]:
                    visited[idx] = 1
                    q.append((xx, yy))
    for yy in range(h):
        for xx in (0, w - 1):
            r, g, b, _ = px[xx, yy]
            if is_bg_pixel(r, g, b):
                idx = yy * w + xx
                if not visited[idx]:
                    visited[idx] = 1
                    q.append((xx, yy))

    while q:
        cx, cy = q.popleft()
        px[cx, cy] = (0, 0, 0, 0)
        for nx, ny in ((cx - 1, cy), (cx + 1, cy), (cx, cy - 1), (cx, cy + 1)):
            if 0 <= nx < w and 0 <= ny < h:
                idx = ny * w + nx
                if not visited[idx]:
                    r, g, b, _ = px[nx, ny]
                    if is_bg_pixel(r, g, b):
                        visited[idx] = 1
                        q.append((nx, ny))

    # Neutralize any 1px DWM magenta tint on the outer rim adjacent to transparent pixels
    for yy in range(h):
        for xx in range(w):
            r, g, b, a = px[xx, yy]
            if a == 0:
                continue
            if (r - g) >= 16 and (b - g) >= 16:
                touches_bg = False
                for nx, ny in ((xx - 1, yy), (xx + 1, yy), (xx, yy - 1), (xx, yy + 1)):
                    if 0 <= nx < w and 0 <= ny < h and px[nx, ny][3] == 0:
                        touches_bg = True
                        break
                if touches_bg:
                    px[xx, yy] = (0, 0, 0, 0)
                    continue
            px[xx, yy] = (r, g, b, 255)
    return im


# ---------------------------------------------------------------------------
# Bespoke offline club & league crests (2x SSAA, vibrant authentic colors)
# ---------------------------------------------------------------------------
CLUB_STYLES = {
    "ARS": ("#EF0107", "#FFFFFF", "#DBAF4E"),
    "CHE": ("#034694", "#FFFFFF", "#DBA111"),
    "MCI": ("#6CABDD", "#1C2C5B", "#FFFFFF"),
    "LIV": ("#C8102E", "#F6EB61", "#00B2A9"),
    "RMA": ("#F4F4F6", "#1A2B5F", "#FEBE10"),
    "BAR": ("#A50044", "#EDBB00", "#004D98"),
    "BAY": ("#DC052D", "#FFFFFF", "#0066B2"),
    "DOR": ("#FDE100", "#111111", "#111111"),
    "INT": ("#010E80", "#FFFFFF", "#000000"),
    "MIL": ("#FB090B", "#FFFFFF", "#111111"),
    "PSG": ("#004170", "#FFFFFF", "#DA291C"),
    "OM": ("#F2F6FA", "#2FAEE0", "#2FAEE0"),
}

LEAGUE_STYLES = {
    "eng.1": ("#3D195B", "#00FF85", "PL"),
    "esp.1": ("#FF4B44", "#FFFFFF", "LL"),
    "ger.1": ("#D20515", "#FFFFFF", "BL"),
    "ita.1": ("#024494", "#00D4FF", "SA"),
    "fra.1": ("#091C3E", "#CEFB05", "L1"),
    "uefa.champions": ("#0B1B54", "#E5ECFF", "UCL"),
    "uefa.europa": ("#1B1B1E", "#FF6900", "UEL"),
}


def make_club_badge_rgba(tla: str, size: int = 56) -> Image.Image:
    bg_hex, fg_hex, accent_hex = CLUB_STYLES.get(tla, ("#3A3640", "#F5F5F7", "#8E8E93"))
    s = 2
    W2 = size * s
    im = Image.new("RGBA", (W2, W2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((s, s, W2 - 1 - s, W2 - 1 - s), fill=_hex_rgb(bg_hex) + (255,), outline=_hex_rgb(accent_hex) + (255,), width=2 * s)
    # Subtle inner diagonal stripe
    d.arc((4 * s, 4 * s, W2 - 4 * s, W2 - 4 * s), start=210, end=350, fill=_hex_rgb(accent_hex) + (110,), width=2 * s)
    out = im.resize((size, size), Image.Resampling.LANCZOS)
    od = ImageDraw.Draw(out)
    f = _font(max(8, int(size * 0.34)), bold=True)
    box = od.textbbox((0, 0), tla, font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    od.text(((size - tw) / 2 - box[0], (size - th) / 2 - box[1]), tla, fill=_hex_rgb(fg_hex) + (255,), font=f)
    return out


def make_league_badge_rgba(lid: str, size: int = 48) -> Image.Image:
    bg_hex, fg_hex, short = LEAGUE_STYLES.get(lid, ("#2E2A33", "#F5F5F7", "?"))
    s = 2
    W2 = size * s
    im = Image.new("RGBA", (W2, W2), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((0, 0, W2 - 1, W2 - 1), fill=_hex_rgb(bg_hex) + (255,), outline=_hex_rgb(fg_hex) + (220,), width=2 * s)
    out = im.resize((size, size), Image.Resampling.LANCZOS)
    od = ImageDraw.Draw(out)
    f = _font(max(9, int(size * (0.31 if len(short) >= 3 else 0.37))), bold=True)
    box = od.textbbox((0, 0), short, font=f)
    tw, th = box[2] - box[0], box[3] - box[1]
    od.text(((size - tw) / 2 - box[0], (size - th) / 2 - box[1]), short, fill=_hex_rgb(fg_hex) + (255,), font=f)
    return out


def preload_app_badges(app: SmartTicker):
    """Seed app caches with crisp offline team & league crests."""
    app._league_logo_pil = {}
    for lid, meta in LEAGUES.items():
        if meta.get("logo"):
            app._league_logo_pil[meta["logo"]] = make_league_badge_rgba(lid, 48)

    bg = _hex_rgb(PANEL_BG)
    for tla in CLUB_STYLES:
        for sz in (ICON_SIZE, PILL_ICON):
            rgba = make_club_badge_rgba(tla, sz)
            plate = Image.new("RGBA", (sz, sz), bg + (255,))
            merged = Image.alpha_composite(plate, rgba).convert("RGB")
            app.image_cache[f"{tla}:{sz}"] = ImageTk.PhotoImage(merged)


def sample_matches():
    ko = datetime.now().astimezone() + timedelta(minutes=42, seconds=18)
    return [
        {
            "id": "m_ars_che",
            "league": "eng.1",
            "league_short": "PL",
            "league_name": "Premier League",
            "home": {"tla": "ARS", "score": "2", "logo": "offline://ARS"},
            "away": {"tla": "CHE", "score": "1", "logo": "offline://CHE"},
            "time": "64'",
            "state": "in",
            "kickoff": None,
        },
        {
            "id": "m_rma_bar",
            "league": "esp.1",
            "league_short": "LL",
            "league_name": "La Liga",
            "home": {"tla": "RMA", "score": "1", "logo": "offline://RMA"},
            "away": {"tla": "BAR", "score": "1", "logo": "offline://BAR"},
            "time": "38'",
            "state": "in",
            "kickoff": None,
        },
        {
            "id": "m_bay_dor",
            "league": "ger.1",
            "league_short": "BL",
            "league_name": "Bundesliga",
            "home": {"tla": "BAY", "score": "3", "logo": "offline://BAY"},
            "away": {"tla": "DOR", "score": "1", "logo": "offline://DOR"},
            "time": "FT",
            "state": "post",
            "kickoff": None,
        },
        {
            "id": "m_psg_om",
            "league": "fra.1",
            "league_short": "L1",
            "league_name": "Ligue 1",
            "home": {"tla": "PSG", "score": "0", "logo": "offline://PSG"},
            "away": {"tla": "OM", "score": "0", "logo": "offline://OM"},
            "time": "KO",
            "state": "pre",
            "kickoff": ko,
        },
    ]


def sample_timeline_events():
    return [
        {"type": "goal", "time": "22'", "player": "K. Havertz", "assist": "M. Odegaard", "side": "home"},
        {"type": "yellow", "time": "41'", "player": "D. Rice", "assist": None, "side": "home"},
        {"type": "penalty", "time": "55'", "player": "C. Palmer", "assist": None, "side": "away"},
        {"type": "sub", "time": "61'", "player": "L. Trossard", "off": "G. Martinelli", "side": "home"},
        {"type": "sub", "time": "61'", "player": "P. Neto", "off": "N. Madueke", "side": "away"},
        {"type": "goal", "time": "64'", "player": "B. Saka", "assist": "B. White", "side": "home"},
    ]


def build_offline_app(root: tk.Tk) -> SmartTicker:
    """Create a real SmartTicker instance with network loops disabled."""
    # Provide clean synthetic dual-monitor setup for realistic Display screenshots
    fake_monitors = [
        {"name": "Display 1", "x": 0, "y": 0, "w": 2560, "h": 1440, "wx": 0, "wy": 0, "ww": 2560, "wh": 1400, "primary": True, "label": "1. Display 1  2560×1440 · primary"},
        {"name": "Display 2", "x": 2560, "y": 0, "w": 1920, "h": 1080, "wx": 2560, "wy": 0, "ww": 1920, "wh": 1040, "primary": False, "label": "2. Display 2  1920×1080"},
    ]
    mon_mod.list_monitors = lambda _root=None: fake_monitors
    from football_floater.widgets import settings_dialog as sd_mod
    sd_mod.list_monitors = lambda _root=None: fake_monitors

    orig_loop = SmartTicker.update_data_loop
    orig_once = SmartTicker.run_once
    SmartTicker.update_data_loop = lambda self: None
    SmartTicker.run_once = lambda self: None

    # Pre-seed settings so startup dialog doesn't auto-open during init
    app = SmartTicker.__new__(SmartTicker)
    SmartTicker.__init__(app, root)
    # Close auto-opened startup dialog if present
    for child in list(root.winfo_children()):
        if isinstance(child, StartupSettingsDialog):
            child.destroy()

    app.running = False  # Stop ticker scroll loop so frames are crisp & deterministic
    app.settings.update(
        {
            "filters_set": True,
            "skip_startup_dialog": False,
            "leagues": ["eng.1", "esp.1", "ger.1", "ita.1", "fra.1", "uefa.champions"],
            "show_past": True,
            "show_live": True,
            "show_future": True,
            "theme": "default",
            "free_float": False,
            "monitor_index": 0,
            "seen_coach_toast": True,
            "seen_coach_pill": True,
        }
    )
    apply_theme("default")
    preload_app_badges(app)
    app.current_matches = sample_matches()
    app.match_details_cache["m_ars_che"] = sample_timeline_events()

    # Keep originals safe
    SmartTicker.update_data_loop = orig_loop
    SmartTicker.run_once = orig_once
    return app


def save_rgb(im: Image.Image, name: str):
    im.convert("RGB").save(OUT / name, optimize=True)
    print(f"  saved {name} ({im.width}x{im.height})")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    root = tk.Tk()
    app = build_offline_app(root)
    matches = app.current_matches

    # ------------------------------------------------------------------
    # 1. Running-text ticker + Live dock (01-ticker.png)
    # ------------------------------------------------------------------
    ticker_matches = matches[:3]
    app.apply_free_float(False)
    app.dock.minimized = False
    app.dock._build()
    app.render_matches(ticker_matches)
    app.root.update_idletasks()
    clip_w = app.clip_frame.winfo_width() or 680
    req_w = app.ticker_frame.winfo_reqwidth()
    offset_x = max(0, (clip_w - req_w) // 2)
    app.scroll_x = offset_x
    app.ticker_frame.place(x=offset_x, y=0)
    app.root.update_idletasks()
    app.root.update()
    ticker_im = capture_tk_window(app.root)
    bbox = ticker_im.getbbox()
    ticker_crop = ticker_im.crop(bbox) if bbox else ticker_im
    dock_im = capture_tk_window(app.dock)

    bg = pitch_backdrop()
    tx = (W - ticker_crop.width) // 2
    ty = H // 2 - 58
    composite_window(bg, ticker_crop, (tx, ty))
    composite_window(bg, dock_im, ((W - dock_im.width) // 2, ty + ticker_crop.height + 16))
    save_rgb(bg, "01-ticker.png")

    # ------------------------------------------------------------------
    # 2. Control dock — Expanded & Minimized states (02-dock.png)
    # ------------------------------------------------------------------
    app.dock.minimized = True
    app.dock._build()
    dock_mini_im = capture_tk_window(app.dock)
    app.dock.minimized = False
    app.dock._build()

    bg = pitch_backdrop()
    d = ImageDraw.Draw(bg)
    y_exp = H // 2 - 78
    y_min = H // 2 + 42
    composite_window(bg, dock_im, ((W - dock_im.width) // 2, y_exp))
    composite_window(bg, dock_mini_im, ((W - dock_mini_im.width) // 2, y_min))
    lbl_f = _font(13, bold=True)
    for label, yy in (("EXPANDED DOCK", y_exp - 26), ("MINIMIZED STRIP", y_min - 26)):
        box = d.textbbox((0, 0), label, font=lbl_f)
        tw = box[2] - box[0]
        d.text(((W - tw) / 2, yy), label, fill=(215, 232, 222, 230), font=lbl_f)
    save_rgb(bg, "02-dock.png")

    # ------------------------------------------------------------------
    # 3. Startup Quick-Setup + Full Settings (all 4 tabs)
    # ------------------------------------------------------------------
    dlg_start = StartupSettingsDialog(app, startup=True)
    dlg_start.geometry(f"+120+80")
    start_im = capture_tk_window(dlg_start)
    dlg_start.destroy()
    bg = pitch_backdrop()
    composite_window(bg, start_im, ((W - start_im.width) // 2, (H - start_im.height) // 2))
    save_rgb(bg, "03-startup.png")

    dlg = StartupSettingsDialog(app, startup=False)
    dlg.geometry(f"+100+60")
    for tab, fname in (
        ("leagues", "03-settings.png"),
        ("display", "03b-settings-display.png"),
        ("appearance", "03c-settings-appearance.png"),
        ("tools", "03d-settings-tools.png"),
    ):
        dlg.select_tab(tab)
        tab_im = capture_tk_window(dlg)
        bg = pitch_backdrop()
        composite_window(bg, tab_im, ((W - tab_im.width) // 2, (H - tab_im.height) // 2))
        save_rgb(bg, fname)
    dlg.destroy()

    # ------------------------------------------------------------------
    # 4. Ticker goal toast (06-ticker-toast.png)
    # ------------------------------------------------------------------
    app.active_alerts["m_ars_che"] = {
        "tag": "GOAL",
        "text": "B. Saka 64'",
        "detail": "Assist: B. White",
        "side": "home",
        "expires": time.time() + 120,
    }
    app.render_matches(ticker_matches)
    app.root.update_idletasks()
    clip_w = app.clip_frame.winfo_width() or 680
    req_w = app.ticker_frame.winfo_reqwidth()
    offset_x = max(0, (clip_w - req_w) // 2)
    app.scroll_x = offset_x
    app.ticker_frame.place(x=offset_x, y=0)
    app.root.update_idletasks()
    app.root.update()
    app.sync_bubbles()
    ticker_toast_im = capture_tk_window(app.root)
    tbbox = ticker_toast_im.getbbox()
    ticker_toast_crop = ticker_toast_im.crop(tbbox) if tbbox else ticker_toast_im
    bg = pitch_backdrop()
    composite_window(bg, ticker_toast_crop, ((W - ticker_toast_crop.width) // 2, (H - ticker_toast_crop.height) // 2))
    save_rgb(bg, "06-ticker-toast.png")
    app.active_alerts.clear()

    # ------------------------------------------------------------------
    # 5. Free-float pills + float dock (04-float-pills.png)
    # ------------------------------------------------------------------
    app.apply_free_float(True)
    app.sync_free_pills(matches)
    dock_float_im = capture_tk_window(app.dock)

    pill_imgs = []
    for m in matches:
        p = app.match_pills.get(str(m["id"]))
        if p is not None:
            p.move_to(120, 120)
            pill_imgs.append((m, capture_tk_window(p)))

    bg = pitch_backdrop()
    composite_window(bg, dock_float_im, (44, 40))
    px = W - 168 - 54
    py = H - 70 - len(pill_imgs) * 68
    for _, pim in pill_imgs:
        composite_window(bg, pim, (px, py))
        py += 68
    save_rgb(bg, "04-float-pills.png")

    # ------------------------------------------------------------------
    # 6. Float in-pill GOAL & SUB pulse alerts (05-float-toast.png)
    # ------------------------------------------------------------------
    p_goal = app.match_pills["m_ars_che"]
    p_goal.move_to(260, 140)
    p_goal._grow_dir = "left"
    p_goal._anchor_right = 260 + 168
    p_goal.sync_alerts(
        [
            {
                "key": "g1",
                "tag": "GOAL",
                "text": "B. Saka 64'",
                "detail": "Assist: B. White",
                "side": "home",
                "expires": time.time() + 120,
            }
        ]
    )
    # Snap directly to steady hold state for crisp screenshot
    p_goal._stop_loop()
    p_goal.update_idletasks()
    p_goal._set_pill_width(p_goal._width_to, rim=p_goal._alert_rim, remake=True)
    p_goal.update_idletasks()
    p_goal._place_goal_host(x_off=0, scale=1.0)
    goal_pill_im = capture_tk_window(p_goal)

    p_sub = app.match_pills["m_rma_bar"]
    p_sub.move_to(260, 220)
    p_sub._grow_dir = "left"
    p_sub._anchor_right = 260 + 168
    p_sub.sync_alerts(
        [
            {
                "key": "s1",
                "tag": "SUB",
                "text": "61'",
                "lines": [{"on": "E. Camavinga", "off": "L. Modric", "side": "home"}],
                "expires": time.time() + 120,
            }
        ]
    )
    p_sub._stop_loop()
    p_sub.update_idletasks()
    p_sub._set_pill_width(p_sub._width_to, rim=p_sub._alert_rim, remake=True)
    p_sub.update_idletasks()
    p_sub._place_sub_host(x_off=0, scale=1.0)
    sub_pill_im = capture_tk_window(p_sub)

    idle_pill_im = pill_imgs[2][1]  # BAY 3 - 1 DOR FT

    bg = pitch_backdrop()
    right_edge = W // 2 + 80
    composite_window(bg, goal_pill_im, (right_edge - goal_pill_im.width, H // 2 - 104))
    composite_window(bg, sub_pill_im, (right_edge - sub_pill_im.width, H // 2 - 26))
    composite_window(bg, idle_pill_im, (right_edge - idle_pill_im.width, H // 2 + 52))

    d = ImageDraw.Draw(bg)
    lf = _font(12, bold=True)
    d.text((right_edge + 26, H // 2 - 82), "GOAL IN-PILL PULSE", fill=(120, 255, 190, 240), font=lf)
    d.text((right_edge + 26, H // 2 - 4), "SUBSTITUTION SLIDE", fill=(215, 232, 222, 235), font=lf)
    d.text((right_edge + 26, H // 2 + 74), "IDLE MATCH PILL", fill=(174, 186, 180, 215), font=lf)
    save_rgb(bg, "05-float-toast.png")

    # Restore idle state for timeline capture
    p_goal.sync_alerts([])
    p_sub.sync_alerts([])

    # ------------------------------------------------------------------
    # 7. Per-match timeline (07-timeline.png)
    # ------------------------------------------------------------------
    p_ars = app.match_pills["m_ars_che"]
    p_ars.move_to(640, 260)
    ars_pill_im = capture_tk_window(p_ars)
    app.timeline.open(matches[0], p_ars, prefer_above_ticker=False)
    app.timeline._cancel()
    tl_im = capture_tk_window(app.timeline)

    bg = pitch_backdrop()
    gap = 18
    total_w = tl_im.width + gap + ars_pill_im.width
    lx = (W - total_w) // 2
    ly = (H - tl_im.height) // 2
    composite_window(bg, tl_im, (lx, ly))
    composite_window(bg, ars_pill_im, (lx + tl_im.width + gap, ly + (tl_im.height - ars_pill_im.height) // 2))
    save_rgb(bg, "07-timeline.png")

    app.timeline.close()
    app.destroy_all_pills()
    app.dock.destroy()
    root.destroy()
    _TMP_DIR.cleanup()
    print(f"Wrote all screenshots to {OUT}")


if __name__ == "__main__":
    main()
