"""Professional macOS/visionOS-inspired glass Settings & Startup setup dialogs."""
from __future__ import annotations

import threading
import tkinter as tk
from io import BytesIO

import requests
from PIL import Image, ImageTk

from ..config import FONT_SMALL, FONT_TINY, FONT_UI, FONT_UI_BOLD, LEAGUES, user_config_dir
from ..matchday import matchday_window
from ..monitors import list_monitors, resolve_monitor_index
from ..overlay import setup_overlay, window_fill
from ..theme import (
    DIVIDER,
    MUTED,
    PANEL_BG,
    PL_GREEN,
    CLOCK_LIVE,
    TEXT_COLOR,
    THEMES,
    make_glass,
)
from .glass_button import GlassButton
from .settings_controls import (
    InteractiveCard,
    render_app_mark,
    render_chip_button,
    render_close_button,
    render_filter_card,
    render_info_banner,
    render_inline_toggle,
    render_league_card,
    render_mode_card,
    render_monitor_card,
    render_nav_item,
    render_theme_card,
    render_toggle_card,
)

_THEME_COPY = {
    "default": ("Default Glass", "Charcoal frosted glass · Emerald accents"),
    "experimental": ("PL × Bundesliga", "High-contrast broadcast scorebug palette"),
    "glass": ("macOS Glass", "Cool frosted charcoal · System cyan clock"),
}

_NAV_TABS = (
    ("leagues", "Leagues", "leagues"),
    ("display", "Display", "display"),
    ("appearance", "Appearance", "appearance"),
    ("tools", "Tools", "tools"),
)


def _display_config_path() -> str:
    p = str(user_config_dir())
    low = p.lower()
    marker = "\\appdata\\roaming\\"
    if marker in low:
        idx = low.index(marker) + len(marker)
        return "%APPDATA%\\" + p[idx:]
    if len(p) <= 44:
        return p
    return "…" + p[-43:]


class StartupSettingsDialog(tk.Toplevel):
    """
    Startup (startup=True): concise quick-setup glass panel (leagues + display).
    Settings (startup=False): full split-pane glass preferences window with sidebar nav.
    """

    def __init__(self, app, startup: bool = False, initial_tab: str = "leagues"):
        super().__init__(app.root)
        setup_overlay(self, 0.96)
        self.app = app
        self.startup = startup
        self.active_tab = initial_tab if initial_tab in dict((t[0], True) for t in _NAV_TABS) else "leagues"

        self._ph = None
        self._img_refs = []
        self._move_off = (0, 0)
        self._dragging = False
        self._size = (648, 512)

        # Shared PIL logo cache on app so reopening / tab switching is instantaneous.
        if not hasattr(self.app, "_league_logo_pil"):
            self.app._league_logo_pil = {}

        # Persistent Tkinter variables (survive tab switches and live theme rebuilds).
        enabled = set(app.settings.get("leagues") or list(LEAGUES.keys()))
        self.league_vars = {lid: tk.BooleanVar(value=lid in enabled) for lid in LEAGUES}

        self.monitors = list_monitors(app.root)
        saved_mon = resolve_monitor_index(app.settings.get("monitor_index"), app.root)
        self.var_monitor = tk.IntVar(value=saved_mon)

        self.var_past = tk.BooleanVar(value=bool(app.settings.get("show_past", True)))
        self.var_live = tk.BooleanVar(value=bool(app.settings.get("show_live", True)))
        self.var_future = tk.BooleanVar(value=bool(app.settings.get("show_future", True)))

        saved_theme = app.settings.get("theme") or "default"
        if saved_theme not in THEMES:
            saved_theme = "default"
        self.var_theme = tk.StringVar(value=saved_theme)
        self.var_float = tk.BooleanVar(value=bool(app.free_float))
        self.var_skip = tk.BooleanVar(value=bool(app.settings.get("skip_startup_dialog", False)))

        # Widget registries for crisp targeted redraws
        self._league_cards: dict[str, InteractiveCard] = {}
        self._quick_chips: list[InteractiveCard] = []
        self._nav_cards: dict[str, InteractiveCard] = {}
        self._filter_cards: list[InteractiveCard] = []
        self._monitor_cards: list[InteractiveCard] = []
        self._mode_cards: list[InteractiveCard] = []
        self._theme_cards: list[InteractiveCard] = []
        self._float_tools_frame = None
        self._summary_lbl = None
        self._content_host = None

        fill = window_fill()
        self.bg = tk.Label(self, bg=fill, bd=0)
        self.bg.place(x=0, y=0)
        self.body = tk.Frame(self, bg=PANEL_BG)

        self._build_ui()
        self._resize_glass()
        self._place_center()

        close_cb = self._cancel_startup if startup else self.destroy
        self.protocol("WM_DELETE_WINDOW", close_cb)
        self.bind("<Escape>", lambda _e: close_cb())

        self.deiconify()
        self.lift()
        self.focus_force()
        # No grab_set — dock / pills stay draggable & clickable while this is open.
        self.after(10, self._fetch_logos_async)

    # ------------------------------------------------------------------
    # Building & live theme rebuild
    # ------------------------------------------------------------------
    def _keep(self, ph):
        self._img_refs.append(ph)
        return ph

    def _clear_body(self):
        for w in self.body.winfo_children():
            w.destroy()
        self._img_refs.clear()
        self._league_cards.clear()
        self._quick_chips.clear()
        self._nav_cards.clear()
        self._filter_cards.clear()
        self._monitor_cards.clear()
        self._mode_cards.clear()
        self._theme_cards.clear()
        self._float_tools_frame = None
        self._summary_lbl = None
        self._content_host = None

    def _build_ui(self):
        self._clear_body()
        self.body.configure(bg=PANEL_BG)
        self.bg.configure(bg=window_fill())
        if self.startup:
            self._build_startup_body()
        else:
            self._build_settings_body()

    def _rebuild_ui(self, preserve_pos: bool = True):
        """Repaint entire dialog in-place (e.g. after Apply switches theme)."""
        x = y = None
        if preserve_pos:
            try:
                x, y = self.winfo_x(), self.winfo_y()
            except tk.TclError:
                pass
        self._build_ui()
        self._resize_glass()
        if x is not None and y is not None:
            w, h = self._size
            self.geometry(f"{w}x{h}+{x}+{y}")

    def _bind_drag(self, *widgets):
        for w in widgets:
            w.bind("<ButtonPress-1>", self._start_move)
            w.bind("<B1-Motion>", self._do_move)
            w.bind("<ButtonRelease-1>", self._end_move)

    def _build_header(self, title_text: str, subtitle_text: str):
        bar = tk.Frame(self.body, bg=PANEL_BG, cursor="fleur")
        bar.pack(fill=tk.X)

        mark_ph = self._keep(ImageTk.PhotoImage(render_app_mark(26)))
        mark_lbl = tk.Label(bar, image=mark_ph, bg=PANEL_BG, bd=0, cursor="fleur")
        mark_lbl.pack(side=tk.LEFT, padx=(0, 10))

        titles = tk.Frame(bar, bg=PANEL_BG, cursor="fleur")
        titles.pack(side=tk.LEFT, fill=tk.X, expand=True)
        lbl_title = tk.Label(
            titles, text=title_text, bg=PANEL_BG, fg=TEXT_COLOR, font=("Segoe UI", 11, "bold"), anchor="w", cursor="fleur"
        )
        lbl_title.pack(anchor="w")
        lbl_sub = tk.Label(
            titles, text=subtitle_text, bg=PANEL_BG, fg=MUTED, font=FONT_SMALL, anchor="w", cursor="fleur"
        )
        lbl_sub.pack(anchor="w")

        close_cb = self._cancel_startup if self.startup else self.destroy
        btn_close = InteractiveCard(bar, lambda hov: render_close_button(26, hover=hov), command=close_cb)
        btn_close.pack(side=tk.RIGHT, padx=(8, 0))

        self._bind_drag(bar, mark_lbl, titles, lbl_title, lbl_sub, self.bg)
        tk.Frame(self.body, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(10, 0))

    # ------------------------------------------------------------------
    # Startup Quick-Setup layout (startup=True)
    # ------------------------------------------------------------------
    def _build_startup_body(self):
        self._build_header("Football Floater", "Pick competitions and display to start watching")

        inner = tk.Frame(self.body, bg=PANEL_BG, width=446)
        inner.pack(fill=tk.BOTH, expand=True, pady=(12, 0))

        self._build_leagues_header(inner, compact=True)
        self._build_league_grid(inner, card_w=218, card_h=46)

        tk.Frame(inner, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(12, 10))
        tk.Label(inner, text="DISPLAY", bg=PANEL_BG, fg=MUTED, font=FONT_TINY).pack(anchor="w", pady=(0, 6))
        self._build_monitor_list(inner, full_w=446, card_h=48)

        tk.Frame(self.body, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(14, 12))
        footer = tk.Frame(self.body, bg=PANEL_BG)
        footer.pack(fill=tk.X)

        skip_toggle = InteractiveCard(
            footer,
            lambda hov: render_inline_toggle("Don't ask on startup", on=self.var_skip.get(), hover=hov),
            command=self._toggle_skip_widget,
        )
        skip_toggle.pack(side=tk.LEFT)
        self._skip_card = skip_toggle

        GlassButton(footer, "Start", self._save, "on", min_w=98).pack(side=tk.RIGHT)
        GlassButton(footer, "Cancel", self._cancel_startup, "muted", min_w=82).pack(side=tk.RIGHT, padx=(0, 8))

    # ------------------------------------------------------------------
    # Full Settings split-pane layout (startup=False)
    # ------------------------------------------------------------------
    def _build_settings_body(self):
        self._build_header("Settings", "Configure competitions, display, overlay appearance, and live tools")

        main = tk.Frame(self.body, bg=PANEL_BG)
        main.pack(fill=tk.BOTH, expand=True, pady=(10, 0))

        # Left sidebar
        sidebar = tk.Frame(main, bg=PANEL_BG, width=154, height=392)
        sidebar.pack(side=tk.LEFT, fill=tk.Y)
        sidebar.pack_propagate(False)

        for tab_id, label, icon in _NAV_TABS:
            card = InteractiveCard(
                sidebar,
                lambda hov, tid=tab_id, lbl=label, ic=icon: render_nav_item(
                    146,
                    36,
                    lbl,
                    ic,
                    active=(self.active_tab == tid),
                    hover=hov,
                    badge=str(self._selected_league_count()) if tid == "leagues" else None,
                ),
                command=lambda tid=tab_id: self.select_tab(tid),
            )
            card.pack(anchor="w", pady=(0, 5))
            self._nav_cards[tab_id] = card

        # Quiet live status footer pinned at bottom of sidebar
        sb_foot = tk.Frame(sidebar, bg=PANEL_BG)
        sb_foot.pack(side=tk.BOTTOM, fill=tk.X, pady=(0, 2))
        tk.Frame(sb_foot, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(0, 8))
        status_row = tk.Frame(sb_foot, bg=PANEL_BG)
        status_row.pack(anchor="w", padx=6)
        tk.Label(status_row, text="●", bg=PANEL_BG, fg=PL_GREEN, font=FONT_TINY).pack(side=tk.LEFT, padx=(0, 5))
        tk.Label(status_row, text="ESPN Live Feed", bg=PANEL_BG, fg=MUTED, font=FONT_SMALL).pack(side=tk.LEFT)

        # Vertical divider
        tk.Frame(main, bg=DIVIDER, width=1).pack(side=tk.LEFT, fill=tk.Y, padx=(6, 16))

        # Fixed-size right content host (no window resizing when switching tabs)
        self._content_host = tk.Frame(main, bg=PANEL_BG, width=446, height=392)
        self._content_host.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._content_host.pack_propagate(False)
        self._render_active_tab()

        # Sticky footer
        tk.Frame(self.body, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(12, 12))
        footer = tk.Frame(self.body, bg=PANEL_BG)
        footer.pack(fill=tk.X)

        self._summary_lbl = tk.Label(
            footer, text=self._summary_text(), bg=PANEL_BG, fg=MUTED, font=FONT_SMALL, anchor="w"
        )
        self._summary_lbl.pack(side=tk.LEFT, fill=tk.X, expand=True)

        GlassButton(footer, "Save", self._save, "on", min_w=92).pack(side=tk.RIGHT)
        GlassButton(footer, "Apply", self._apply, "default", min_w=82).pack(side=tk.RIGHT, padx=(0, 8))
        GlassButton(footer, "Cancel", self.destroy, "muted", min_w=82).pack(side=tk.RIGHT, padx=(0, 8))

    def select_tab(self, tab_id: str):
        if tab_id == self.active_tab:
            return
        self.active_tab = tab_id
        for card in self._nav_cards.values():
            card.redraw()
        self._render_active_tab()

    def _render_active_tab(self):
        if self._content_host is None:
            return
        for w in self._content_host.winfo_children():
            w.destroy()
        self._league_cards.clear()
        self._quick_chips.clear()
        self._filter_cards.clear()
        self._monitor_cards.clear()
        self._mode_cards.clear()
        self._theme_cards.clear()
        self._float_tools_frame = None

        if self.active_tab == "leagues":
            self._build_tab_leagues(self._content_host)
        elif self.active_tab == "display":
            self._build_tab_display(self._content_host)
        elif self.active_tab == "appearance":
            self._build_tab_appearance(self._content_host)
        else:
            self._build_tab_tools(self._content_host)

    # ------------------------------------------------------------------
    # Tab 1: Leagues & Matchday filters
    # ------------------------------------------------------------------
    def _build_leagues_header(self, parent, compact: bool = False):
        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill=tk.X, pady=(0, 8))
        tk.Label(
            row,
            text="COMPETITIONS" if compact else "Competitions",
            bg=PANEL_BG,
            fg=MUTED if compact else TEXT_COLOR,
            font=FONT_TINY if compact else FONT_UI_BOLD,
        ).pack(side=tk.LEFT)

        chips = tk.Frame(row, bg=PANEL_BG)
        chips.pack(side=tk.RIGHT)
        top5_ids = [lid for lid, m in LEAGUES.items() if m.get("group") == "top5"]
        eu_ids = [lid for lid, m in LEAGUES.items() if m.get("group") == "europe"]

        for label, is_active_fn, action in (
            ("Top 5", lambda: self._selected_set() == set(top5_ids), lambda: self._set_leagues(top5_ids)),
            ("+ Europe", lambda: set(eu_ids).issubset(self._selected_set()), lambda: self._toggle_group(eu_ids)),
            ("All", lambda: len(self._selected_set()) == len(LEAGUES), lambda: self._set_leagues(list(LEAGUES.keys()))),
        ):
            chip = InteractiveCard(
                chips,
                lambda hov, lbl=label, act=is_active_fn: render_chip_button(lbl, active=act(), hover=hov, height=22),
                command=action,
            )
            chip.pack(side=tk.LEFT, padx=(6, 0))
            self._quick_chips.append(chip)

    def _build_league_grid(self, parent, card_w: int = 218, card_h: int = 46):
        grid = tk.Frame(parent, bg=PANEL_BG)
        grid.pack(fill=tk.X)
        for idx, (lid, meta) in enumerate(LEAGUES.items()):
            r, c = divmod(idx, 2)
            name = meta.get("card_name") or meta["name"]
            region = meta.get("region") or ""
            subtitle = f"{region} · {meta['short']}" if region else meta["short"]
            url = meta.get("logo")
            card = InteractiveCard(
                grid,
                lambda hov, k=lid, nm=name, sub=subtitle, sh=meta["short"], u=url: render_league_card(
                    card_w,
                    card_h,
                    nm,
                    sub,
                    sh,
                    selected=self.league_vars[k].get(),
                    hover=hov,
                    logo_im=self.app._league_logo_pil.get(u) if u else None,
                ),
                command=lambda k=lid: self._toggle_league(k),
            )
            pad_r = (0, 10) if c == 0 else (0, 0)
            pad_b = (0, 7) if idx < len(LEAGUES) - 1 else (0, 0)
            card.grid(row=r, column=c, sticky="w", padx=pad_r, pady=pad_b)
            self._league_cards[lid] = card

    def _build_tab_leagues(self, parent):
        self._build_leagues_header(parent, compact=False)
        self._build_league_grid(parent, card_w=218, card_h=46)

        tk.Frame(parent, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(12, 10))
        tk.Label(parent, text="Matchday visibility", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(
            anchor="w", pady=(0, 6)
        )

        start, end = matchday_window()
        win_txt = f"{start.strftime('%a %H:%M')} → {end.strftime('%a %H:%M')} local  (late kicks stay in)"
        banner_ph = self._keep(ImageTk.PhotoImage(render_info_banner(446, 30, "MATCHDAY", win_txt)))
        tk.Label(parent, image=banner_ph, bg=PANEL_BG, bd=0).pack(anchor="w", pady=(0, 8))

        row = tk.Frame(parent, bg=PANEL_BG)
        row.pack(fill=tk.X)
        specs = (
            ("Live", "In play", CLOCK_LIVE, self.var_live),
            ("Upcoming", "Scheduled", PL_GREEN, self.var_future),
            ("Full-Time", "Finished", MUTED, self.var_past),
        )
        for i, (title, sub, dot, var) in enumerate(specs):
            card = InteractiveCard(
                row,
                lambda hov, t=title, s=sub, d=dot, v=var: render_filter_card(
                    142, 48, t, s, d, selected=v.get(), hover=hov
                ),
                command=lambda v=var: self._toggle_filter(v),
            )
            card.pack(side=tk.LEFT, padx=(0, 10 if i < 2 else 0))
            self._filter_cards.append(card)

    # ------------------------------------------------------------------
    # Tab 2: Display & Layout
    # ------------------------------------------------------------------
    def _build_monitor_list(self, parent, full_w: int = 446, card_h: int = 50):
        use_grid = len(self.monitors) >= 2
        host = tk.Frame(parent, bg=PANEL_BG)
        host.pack(fill=tk.X)
        w = (full_w - 10) // 2 if use_grid else full_w
        for i, mon in enumerate(self.monitors):
            title = f"Display {i + 1}"
            res = f"{mon['w']} × {mon['h']}"
            primary = bool(mon.get("primary"))
            card = InteractiveCard(
                host,
                lambda hov, idx=i, t=title, r=res, p=primary: render_monitor_card(
                    w, card_h, t, r, primary=p, selected=(self.var_monitor.get() == idx), hover=hov
                ),
                command=lambda idx=i: self._select_monitor(idx),
            )
            if use_grid:
                r_i, c_i = divmod(i, 2)
                card.grid(row=r_i, column=c_i, sticky="w", padx=(0, 10 if c_i == 0 else 0), pady=(0, 8))
            else:
                card.pack(anchor="w", pady=(0, 7))
            self._monitor_cards.append(card)

    def _build_tab_display(self, parent):
        tk.Label(parent, text="Target display", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(
            parent,
            text="Choose which screen hosts the ticker, dock, and free-float pills.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(1, 8))
        self._build_monitor_list(parent, full_w=446, card_h=50)

        tk.Frame(parent, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(6, 10))
        tk.Label(parent, text="Overlay layout", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(
            parent,
            text="Keep scores in one scrolling capsule or detach each match as a pill.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(1, 8))

        modes = tk.Frame(parent, bg=PANEL_BG)
        modes.pack(fill=tk.X)
        for i, (is_float, title, sub, kind) in enumerate(
            (
                (False, "Running Ticker", "Scrolling glass score capsule", "ticker"),
                (True, "Free-Float Pills", "Draggable per-match pills", "pills"),
            )
        ):
            card = InteractiveCard(
                modes,
                lambda hov, fl=is_float, t=title, s=sub, k=kind: render_mode_card(
                    218, 76, t, s, k, selected=(self.var_float.get() == fl), hover=hov
                ),
                command=lambda fl=is_float: self._select_float_mode(fl),
            )
            card.pack(side=tk.LEFT, padx=(0, 10 if i == 0 else 0))
            self._mode_cards.append(card)

        self._float_tools_frame = tk.Frame(parent, bg=PANEL_BG)
        self._refresh_float_tools()

        tk.Frame(parent, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(12, 10))
        self._skip_card = InteractiveCard(
            parent,
            lambda hov: render_toggle_card(
                446,
                50,
                "Skip quick setup on startup",
                "Launch straight into the overlay using saved preferences",
                on=self.var_skip.get(),
                hover=hov,
            ),
            command=self._toggle_skip_widget,
        )
        self._skip_card.pack(anchor="w")

    def _refresh_float_tools(self):
        if self._float_tools_frame is None:
            return
        for w in self._float_tools_frame.winfo_children():
            w.destroy()
        if self.var_float.get():
            self._float_tools_frame.pack(fill=tk.X, pady=(8, 0))
            tk.Label(
                self._float_tools_frame,
                text="Right-click any pill to hide it.",
                bg=PANEL_BG,
                fg=MUTED,
                font=FONT_SMALL,
            ).pack(side=tk.LEFT)
            if self.app.free_float:
                GlassButton(
                    self._float_tools_frame,
                    "Reset pill layout",
                    self._reset_layout,
                    "default",
                    min_w=132,
                    height=26,
                    icon="rearrange",
                ).pack(side=tk.RIGHT)
        else:
            self._float_tools_frame.pack_forget()

    # ------------------------------------------------------------------
    # Tab 3: Appearance & Themes
    # ------------------------------------------------------------------
    def _build_tab_appearance(self, parent):
        tk.Label(parent, text="Glass material", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(
            parent,
            text="Preview color palettes and live scorebug styling for every overlay surface.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(1, 10))

        for key in THEMES:
            title, sub = _THEME_COPY.get(key, (THEMES[key]["label"], ""))
            card = InteractiveCard(
                parent,
                lambda hov, k=key, t=title, s=sub: render_theme_card(
                    446, 82, k, t, s, selected=(self.var_theme.get() == k), hover=hov
                ),
                command=lambda k=key: self._select_theme(k),
            )
            card.pack(anchor="w", pady=(0, 9))
            self._theme_cards.append(card)

        tip_ph = self._keep(
            ImageTk.PhotoImage(
                render_info_banner(446, 30, "TIP", "Click Apply to preview the selected theme live across the overlay.")
            )
        )
        tk.Label(parent, image=tip_ph, bg=PANEL_BG, bd=0).pack(anchor="w", pady=(4, 0))

    # ------------------------------------------------------------------
    # Tab 4: Tools & Diagnostics
    # ------------------------------------------------------------------
    def _build_tab_tools(self, parent):
        tk.Label(parent, text="Alert simulation", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(
            parent,
            text="Trigger test notifications on visible matches without waiting for a live event.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(1, 10))

        btn_row = tk.Frame(parent, bg=PANEL_BG)
        btn_row.pack(fill=tk.X, pady=(0, 6))
        GlassButton(
            btn_row, "Test GOAL", lambda: self._test_toast("GOAL"), "on", min_w=112, height=30, icon="ball"
        ).pack(side=tk.LEFT)
        GlassButton(btn_row, "Test PEN", lambda: self._test_toast("PEN"), "test", min_w=104, height=30).pack(
            side=tk.LEFT, padx=(8, 0)
        )
        GlassButton(btn_row, "Test SUB", lambda: self._test_toast("SUB"), "refresh", min_w=104, height=30).pack(
            side=tk.LEFT, padx=(8, 0)
        )

        tk.Label(
            parent,
            text="Ticker mode shows a floating toast; float mode plays an in-pill pulse wipe.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(2, 14))

        tk.Frame(parent, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(0, 12))

        tk.Label(parent, text="Sandbox match", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w")
        tk.Label(
            parent,
            text="Insert a sample live match to test dragging, pills, timelines, and goal alerts.",
            bg=PANEL_BG,
            fg=MUTED,
            font=FONT_SMALL,
        ).pack(anchor="w", pady=(1, 10))

        GlassButton(parent, "Spawn dummy match", self._spawn_dummy, "default", min_w=160, height=30).pack(anchor="w")

        tk.Frame(parent, bg=DIVIDER, height=1).pack(fill=tk.X, pady=(18, 12))

        tk.Label(parent, text="Storage", bg=PANEL_BG, fg=TEXT_COLOR, font=FONT_UI_BOLD).pack(anchor="w", pady=(0, 6))
        cfg_ph = self._keep(ImageTk.PhotoImage(render_info_banner(446, 32, "CONFIG", _display_config_path())))
        tk.Label(parent, image=cfg_ph, bg=PANEL_BG, bd=0).pack(anchor="w")

    # ------------------------------------------------------------------
    # State mutators & live UI updates
    # ------------------------------------------------------------------
    def _selected_set(self) -> set[str]:
        return {lid for lid, var in self.league_vars.items() if var.get()}

    def _selected_league_count(self) -> int:
        return sum(1 for var in self.league_vars.values() if var.get())

    def _sync_league_indicators(self):
        for card in self._league_cards.values():
            card.redraw()
        for chip in self._quick_chips:
            chip.redraw()
        if "leagues" in self._nav_cards:
            self._nav_cards["leagues"].redraw()
        self._update_summary()

    def _toggle_league(self, lid: str):
        var = self.league_vars[lid]
        # Keep at least one league selected so the slate is never unexpectedly empty.
        if var.get() and self._selected_league_count() <= 1:
            return
        var.set(not var.get())
        self._sync_league_indicators()

    def _set_leagues(self, ids: list[str]):
        wanted = set(ids)
        for lid, var in self.league_vars.items():
            var.set(lid in wanted)
        self._sync_league_indicators()

    def _toggle_group(self, ids: list[str]):
        sel = self._selected_set()
        grp = set(ids)
        if grp.issubset(sel):
            remaining = sel - grp
            if not remaining:
                return
            for lid in grp:
                self.league_vars[lid].set(False)
        else:
            for lid in grp:
                self.league_vars[lid].set(True)
        self._sync_league_indicators()

    def _toggle_filter(self, var: tk.BooleanVar):
        # Always keep at least one match-type filter enabled.
        on_count = sum(1 for v in (self.var_live, self.var_future, self.var_past) if v.get())
        if var.get() and on_count <= 1:
            return
        var.set(not var.get())
        for card in self._filter_cards:
            card.redraw()
        self._update_summary()

    def _select_monitor(self, idx: int):
        self.var_monitor.set(idx)
        for card in self._monitor_cards:
            card.redraw()
        self._place_center()

    def _select_float_mode(self, enabled: bool):
        self.var_float.set(enabled)
        for card in self._mode_cards:
            card.redraw()
        self._refresh_float_tools()
        self._update_summary()

    def _select_theme(self, key: str):
        self.var_theme.set(key)
        for card in self._theme_cards:
            card.redraw()
        self._update_summary()

    def _toggle_skip_widget(self):
        self.var_skip.set(not self.var_skip.get())
        if getattr(self, "_skip_card", None) is not None:
            self._skip_card.redraw()

    def _summary_text(self) -> str:
        n = self._selected_league_count()
        l_word = "league" if n == 1 else "leagues"
        mode = "Free-Float" if self.var_float.get() else "Ticker"
        t_name = _THEME_COPY.get(self.var_theme.get(), (self.var_theme.get(), ""))[0]
        return f"{n} {l_word}  ·  {mode}  ·  {t_name}"

    def _update_summary(self):
        if self._summary_lbl is not None:
            try:
                self._summary_lbl.configure(text=self._summary_text())
            except tk.TclError:
                pass

    # ------------------------------------------------------------------
    # Window sizing, placement, dragging, async logos
    # ------------------------------------------------------------------
    def _resize_glass(self):
        self.body.update_idletasks()
        pad_x, pad_y = 36, 32
        min_w = 482 if self.startup else 656
        w = max(min_w, self.body.winfo_reqwidth() + pad_x)
        h = self.body.winfo_reqheight() + pad_y
        self._size = (w, h)
        self._ph = ImageTk.PhotoImage(make_glass(w, h, radius=16))
        self.bg.configure(image=self._ph, bg=window_fill())
        self.geometry(f"{w}x{h}")
        self.body.place(x=18, y=16)

    def _place_center(self):
        self.update_idletasks()
        dw, dh = self._size
        idx = int(self.var_monitor.get())
        if idx < 0 or idx >= len(self.monitors):
            idx = 0
        mon = self.monitors[idx]
        x = int(mon["x"] + (mon["w"] - dw) / 2)
        y = int(mon["y"] + (mon["h"] - dh) / 2)
        self.geometry(f"{dw}x{dh}+{x}+{y}")

    def _start_move(self, event):
        self._dragging = True
        self._move_off = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _do_move(self, event):
        if not self._dragging:
            return
        ox, oy = self._move_off
        self.geometry(f"+{event.x_root - ox}+{event.y_root - oy}")

    def _end_move(self, _event=None):
        self._dragging = False

    def destroy(self):
        self._dragging = False
        if getattr(self.app, "_settings_dialog", None) is self:
            self.app._settings_dialog = None
        try:
            self.app.end_move()
            self.app.dock._end_move()
        except Exception:
            pass
        super().destroy()

    def _fetch_logos_async(self):
        missing = []
        for lid, meta in LEAGUES.items():
            url = meta.get("logo")
            if url and url not in self.app._league_logo_pil:
                missing.append((lid, url))
        if not missing:
            return

        def work():
            payloads = []
            for lid, url in missing:
                try:
                    r = requests.get(url, timeout=4)
                    if r.status_code == 200 and r.content:
                        payloads.append((lid, url, r.content))
                except Exception:
                    continue
            if payloads:
                try:
                    self.after(0, lambda: self._apply_logo_bytes(payloads))
                except tk.TclError:
                    pass

        threading.Thread(target=work, daemon=True).start()

    def _apply_logo_bytes(self, payloads):
        if not self.winfo_exists():
            return
        for lid, url, raw in payloads:
            try:
                im = Image.open(BytesIO(raw)).convert("RGBA")
                self.app._league_logo_pil[url] = im
                card = self._league_cards.get(lid)
                if card is not None and card.winfo_exists():
                    card.redraw()
            except Exception:
                pass

    # ------------------------------------------------------------------
    # Actions & Commit
    # ------------------------------------------------------------------
    def _reset_layout(self):
        self.app.rearrange_float_pills()

    def _test_toast(self, kind: str = "GOAL"):
        self.app.run_test_notification(kind)

    def _spawn_dummy(self):
        self.app.spawn_dummy_match()

    def _apply(self):
        self._commit(close=False)

    def _save(self):
        self._commit(close=True)

    def _cancel_startup(self):
        """Dismiss the startup panel — dock / pills stay up."""
        try:
            self.destroy()
        except tk.TclError:
            pass
        if self.app.settings.get("filters_set"):
            self.app._ensure_data_loop()
            if not self.app.current_matches:
                threading.Thread(target=self.app.run_once, daemon=True).start()

    def _refocus(self):
        try:
            if self.winfo_exists():
                self.lift()
                self.focus_force()
        except tk.TclError:
            pass

    def _commit(self, close: bool = True):
        leagues = [lid for lid, var in self.league_vars.items() if var.get()]
        if not leagues:
            leagues = ["eng.1"]
            self.league_vars["eng.1"].set(True)

        prev_mon = resolve_monitor_index(self.app.settings.get("monitor_index"), self.app.root)
        prev_theme = self.app.settings.get("theme") or "default"
        self.app.settings["leagues"] = leagues
        self.app.settings["monitor_index"] = int(self.var_monitor.get())
        self.app.settings["skip_startup_dialog"] = self.var_skip.get()
        self.app.settings["filters_set"] = True

        if self.startup:
            self.app.settings.setdefault("show_past", True)
            self.app.settings.setdefault("show_live", True)
            self.app.settings.setdefault("show_future", True)
            self.app.settings.setdefault("theme", "default")
            want_float = False
        else:
            if not (self.var_past.get() or self.var_live.get() or self.var_future.get()):
                self.var_live.set(True)
            self.app.settings["show_past"] = self.var_past.get()
            self.app.settings["show_live"] = self.var_live.get()
            self.app.settings["show_future"] = self.var_future.get()
            self.app.settings["theme"] = self.var_theme.get() if self.var_theme.get() in THEMES else "default"
            want_float = bool(self.var_float.get())

        self.app.settings["free_float"] = want_float
        self.app.save_settings()
        force_mon = prev_mon != int(self.var_monitor.get())
        theme_changed = (self.app.settings.get("theme") or "default") != prev_theme
        app = self.app
        keep = None if close else self
        if close:
            self.destroy()

        def _after():
            app.end_move()
            try:
                app.dock._end_move()
            except Exception:
                pass
            app.restyle()
            app.apply_display_layout(force=force_mon)
            app.apply_free_float(want_float)
            app._ensure_data_loop()
            threading.Thread(target=app.run_once, daemon=True).start()
            if keep is not None:
                try:
                    if theme_changed:
                        keep._rebuild_ui(preserve_pos=True)
                    else:
                        keep._refresh_float_tools()
                        keep._resize_glass()
                    keep._refocus()
                except tk.TclError:
                    pass

        app.root.after_idle(_after)
