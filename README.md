# Ticker — GNOME desktop finance display

Desktop strip for **USD/INR**, **gold/silver**, **Nifty 50 / Shanghai Composite**, **commodities**, and **CPU/GPU** temperatures (**Qt6 + PyQt6** frameless window + embedded FastAPI). Not a GNOME Shell extension — run `python start.py` for a top strip with always-on-top controls.

## System dependencies (Linux / Qt6)

**Arch Linux:**

```bash
sudo pacman -S qt6-base qt6-svg python-pyqt6
```

| Package | Role |
|---------|------|
| `qt6-base` | Qt6 widgets and platform plugin |
| `qt6-svg` | `libQt6Svg` for quote/control SVG icons |
| `python-pyqt6` | PyQt6 bindings (optional if you use only the venv wheel) |

`uv sync` installs **PyQt6** (QtSvg via **PyQt6-Qt6**) into the project venv. On Arch you still want **`qt6-svg`** when linking against system Qt. Without it, icons use a **QPainter** fallback.

Verify after `uv sync`:

```bash
uv run python -c "from PyQt6.QtSvg import QSvgRenderer; print('QtSvg OK')"
uv run python -c "from PyQt6.QtWidgets import QApplication; print('OK')"
```

**Sensors:** CPU from `/sys/class/thermal` and psutil; GPU from amdgpu hwmon or optional `nvidia-utils` / `lm_sensors` fallbacks.

## Quick start

```bash
cd ticker
uv sync
python start.py
```

Equivalent (no launcher):

```bash
uv run python -m ticker.main
```

**Headless / CI:** GUI tests need a display (`DISPLAY` or Wayland). Compile-check only:

```bash
uv run python -m compileall src/ticker/qt_*.py src/ticker/main.py
uv run pytest tests/test_qt_compile.py -q
```

## Window behavior

- **Frameless** strip (~1411×36), fixed size, non-resizable
- **Top-center** when `window.x` / `window.y` are omitted in `config.yaml`
- **Always on top:** `window.on_top: true` (default) + **PushPin** toggle (`Qt.WindowStaysOnTopHint`). Re-applied on show/focus and every 2s while enabled (Wayland can drop the hint after `startSystemMove`).
- **GNOME on Wayland:** Mutter may ignore or clear always-on-top for normal client windows; behavior is more reliable under **X11/XWayland** (`QT_QPA_PLATFORM=xcb`) or with a compositor that honors `_NET_WM_STATE_ABOVE`. If the strip still sinks behind other windows, use the PushPin toggle or run under XWayland — this is a session/compositor limit, not a ticker config bug.
- **Move:** drag empty chrome or padding (`startSystemMove` — works on Wayland)
- **Hide:** collapses the card strip in-place (visibility icon toggle)
- **Controls:** always-visible icon row at the right — Hide/Show, On-top, Close
- **Glass look:** frameless window with `WA_TranslucentBackground` and semi-transparent `rgba(255,255,255,0.75)` root + frosted white gradient cards (Qt stylesheets). **No true backdrop blur** on Linux/Wayland/GNOME — Qt cannot blur the desktop behind the window; compositor blur is not exposed. `QGraphicsBlurEffect` only blurs child widgets, not the wallpaper.

## Data flow

- **FastAPI** runs in a background thread (`127.0.0.1:18765` by default) — same as before for external clients / `curl`
- **UI** polls services **in-process** via `fetch_quotes_cached` / `read_temps_cached` (no HTTP loop inside the Qt process)
- Quote deltas: daily baseline (USD/INR, gold/10g, silver/kg)
- Temp deltas: vs previous sample every `refresh.sensors` (default 10s)

## Packaged build (PyInstaller + Qt6)

```bash
sudo pacman -S qt6-base qt6-svg python-pyqt6
cd ticker
uv sync --group packaging
bash scripts/build_release.sh
./dist/ticker/ticker
```

`ticker.spec` collects **PyQt6** plugins/binaries only.

## Configuration

`config.yaml` at project root (template: `.env.example.yaml`).

```yaml
refresh:
  quotes: 60
  quotes_daily: 86400
  sensors: 10

api:
  host: 127.0.0.1
  port: 18765

window:
  width: 1411
  height: 36
  on_top: true
  # x: 120
  # y: 0
```

**`window.width` formula** (default from `default_ticker_window_width(8)` in `qt_widgets.py`):

`8 × CARD_MIN_WIDTH + 7 × strip_gap(3) + root_margins(8) + controls_bar(86) + buffer(20)`

`CARD_MIN_WIDTH` is `max(158, minimum_quote_card_width())` from Segoe UI metrics (₹ commas, units, deltas). Cards use stylesheet `min-width` / `max-width` of `CARD_MIN_WIDTH` / `220px`; widen `window.width` if you add commodity cards beyond the default eight (USD/INR, gold, silver, Nifty, Shanghai, CPU, GPU, plus any commodity slots).

| Key | Default | Description |
|-----|---------|-------------|
| `refresh.quotes` | `60` | Commodity and index cache TTL (seconds); Nifty `^NSEI`, Shanghai `000001.SS` via Yahoo |
| `refresh.quotes_daily` | `86400` | USD/INR, gold, silver daily delta baseline |
| `refresh.sensors` | `10` | CPU/GPU poll interval |
| `window.width` / `height` | `1411` / `36` | Fixed window size (`height` from `default_ticker_window_height()`: card row + margins + 2px scrollbar) |
| `window.on_top` | `true` | Initial always-on-top |
| `window.x` / `y` | *(omit)* | Top-center when both omitted |

Override always-on-top at startup: `TICKER_ON_TOP=0` or `TICKER_ON_TOP=1`.

## API (embedded)

`GET /api/health`, `/api/quotes`, `/api/temps`, `/api/config`, `/api/dashboard`

```bash
curl -sS http://127.0.0.1:18765/api/health
```

## UI (PyQt6)

Desktop strip widgets live in **`src/ticker/qt_widgets.py`** (`TickerWindow`, `QuoteCardWidget`, controls). Entry: **`src/ticker/main.py`** → `qt_app.run_qt_app()`. Formatting and icons: `qt_format.py`, `qt_icons.py`; in-process polling: `qt_data.py`.

## Layout

```
ticker/
├── config.yaml
├── start.py              # Launch PyQt6 app (uv / .venv)
├── ticker.spec           # PyInstaller (PyQt6)
├── pyproject.toml
├── src/ticker/
│   ├── main.py           # API thread + Qt app
│   ├── qt_app.py
│   ├── qt_widgets.py     # Desktop strip UI
│   ├── qt_data.py
│   ├── qt_format.py
│   ├── qt_icons.py
│   ├── api.py
│   └── services/
└── resources/
```

## Logging

Same as before: stderr WARNING + optional `/var/log/ticker/ticker.log` (`logging.path` in config). `TICKER_LOG_LEVEL=DEBUG` for verbose output.
