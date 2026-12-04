# Football Floater (ofcourse all of this are a.i)

Desktop **live-score overlay** for football broadcasts. Frosted-glass running ticker, movable Live control dock, optional free-float match pills, and live match timelines.

Scores and events come from ESPN across Europe's **Top 5** leagues plus major UEFA nights:
**Premier League** · **La Liga** · **Bundesliga** · **Serie A** · **Ligue 1** · **UEFA Champions League** · **UEFA Europa League**

Built for watching a match stream on **Windows**: always-on-top, chroma-key friendly, out of the way until you need it. Linux is a best-effort compat build (solid glass panels when transparency is unavailable).

---

## Download & Build (Windows first)

1. On a Windows machine with Python 3.10+:

```powershell
git clone git@github.com:NawfalHadi/football_floater.git
cd football_floater
.\scripts\build_windows.ps1
```

2. Zip `dist\FootballFloater\` and ship `FootballFloater.exe` (keeping the sibling `_internal\` folder beside it) via GitHub Releases.

Optional: Nuitka notes are in [`scripts/build_windows.ps1`](scripts/build_windows.ps1).

Settings live in `%APPDATA%\FootballFloater\` (not beside the `.exe`).

### Linux (compat)

```bash
./scripts/run_linux.sh
# self-contained AppImage (bundles Python + Tk) → output/
./scripts/build_appimage.sh
./output/FootballFloater-x86_64.AppImage
```

Build needs `python3-tkinter` (+ `binutils`) on the build machine only; the AppImage bundles Python + Tk + deps (~28MB). Run needs FUSE (`fuse3` / `fusermount3`) on the host — or extract: `./FootballFloater-x86_64.AppImage --appimage-extract`. Solid glass panels on Linux. Prefer X11 if Wayland looks wrong. Config: `~/.config/football-floater/`.

---

## Screenshots

### 1. Running-text ticker & Live dock

![Running-text ticker — glass capsule with live scores](docs/screenshots/01-ticker.png)

Glass score capsule with team crests, live scores, and color-coded clocks (live minute, `FT`, or kickoff countdown). Scrolls automatically when the matchday slate is long.

### 2. Control dock (Expanded & Minimized)

![Live control dock — expanded and minimized strip](docs/screenshots/02-dock.png)

Small independently movable **Live** dock: Refresh, Settings, Hide, Mini, Quit. Drag anywhere (position is saved) or collapse into an icon-only strip. Extra float-only actions appear automatically when Free-Float Pills mode is active.

### 3. Quick Setup (First Launch)

![First-launch Quick Setup panel — competitions and display](docs/screenshots/03-startup.png)

First launch opens a concise glass setup panel to choose competitions (with `Top 5`, `+ Europe`, and `All` quick presets) and your target monitor. Toggle **Don't ask on startup** anytime to jump straight to the overlay.

### 4. Professional Settings Panel

Split-pane glass settings with sidebar navigation, live theme scorebug previews, and instant **Apply** preview:

| **Leagues & Matchday Filters** | **Display & Overlay Layout** |
|---|---|
| ![Settings — Leagues and matchday filters](docs/screenshots/03-settings.png) | ![Settings — Display and overlay layout](docs/screenshots/03b-settings-display.png) |
| **Appearance & Glass Themes** | **Tools & Alert Simulation** |
| ![Settings — Appearance and glass material themes](docs/screenshots/03c-settings-appearance.png) | ![Settings — Alert simulation and config storage](docs/screenshots/03d-settings-tools.png) |

### 5. Free-float match pills

![Match pills floating on the broadcast](docs/screenshots/04-float-pills.png)

Switch to **Free-Float Pills** in **Settings → Display**. Drag each match anywhere on screen, right-click a pill to hide it, or use **Reset layout** / **Show hidden** on the dock.

### 6. Float in-pill goal & substitution alerts

![In-pill goal pulse and substitution slide animations](docs/screenshots/05-float-toast.png)

In free-float mode, goals, penalties, and substitutions animate right inside an expanded accent-rimmed pill with team crest, scorer/assist (or player on/off), and minute—keeping the pitch clear.

### 7. Running-text goal toast

![Goal toast above a match chip in the ticker](docs/screenshots/06-ticker-toast.png)

In ticker mode, goal and substitution toasts ride cleanly above the glass capsule alongside their match chip.

### 8. Match timeline

![Per-match timeline with goals, cards, and substitutions](docs/screenshots/07-timeline.png)

Click any ticker chip or match pill to inspect the match timeline: header score, live clock, and home-left / away-right events with goal, penalty, card, and substitution icons.

---

## Features

- **Top 5 + European coverage** — Premier League, La Liga, Bundesliga, Serie A, Ligue 1, Champions League, Europa League
- **Running-text ticker** — default view; scrolling frosted-glass capsule
- **Free-float pills** — optional per-match draggable pills with in-pill goal/sub wipe animations
- **Split-pane Settings** — organized sidebar tabs for Leagues, Display, Appearance (live scorebug theme previews), and Tools
- **Match timeline** — goals, penalties, assists, yellow/red cards, and grouped substitutions
- **Matchday window** — local 06:00 → next 06:00 (late kickoffs stay visible)
- **Glass themes** — Default Glass, PL × Bundesliga, and macOS Glass with live Apply preview
- **Multi-monitor aware** — choose target display; positions remember with off-screen recovery
- **One-time tips** — short coach hints the first time you see a toast or pill

Visual tokens: [`DESIGN.md`](DESIGN.md).

---

## Run from source

```bash
pip install -r requirements.txt
python main.py
# or
python -m football_floater
```

| Platform | Notes |
|---|---|
| Windows | Tk `transparentcolor` chroma key (`#FF00FF`) — primary |
| Linux / macOS | Solid glass panels (no magenta). `FOOTBALL_FLOATER_FORCE_SOLID=1` also forces solid on Windows if needed |

Needs network access to ESPN scoreboards.

---

## Usage

1. On launch, pick competitions + target display (or toggle **Don't ask on startup**).
2. Scores appear in the ticker; click any match to inspect its timeline.
3. Open **Settings** for competition filters, display/layout switching, live theme previews, or alert simulation tools.
4. **Hide** tucks score surfaces away while keeping the dock accessible so you can **Show** them again.
5. Dock, ticker, and pill positions save under the user config directory (`%APPDATA%\FootballFloater\`).

Regenerate README screenshots (Windows): `python scripts/capture_screenshots.py`
