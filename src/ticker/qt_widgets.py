"""Native Qt6 widgets for the ticker strip."""

from __future__ import annotations

from typing import Any

from PyQt6.QtCore import QEvent, QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFocusEvent, QFont, QFontMetrics, QMouseEvent, QShowEvent
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ticker.qt_format import DELTA_COLOR, DeltaTone
from ticker.qt_icons import (
    QUOTE_ICON_PX,
    apply_drawer_icon,
    close_icon,
    is_quote_svg_icon_key,
    push_pin_icon,
    quote_svg_icon_widget,
    visibility_icon,
    visibility_off_icon,
)

# Icon glyphs + colors (gold/silver/cpu/gpu use inline SVG in qt_icons)
ICON_GLYPH: dict[str, tuple[str, str]] = {
    "usd_inr": ("₹", "#146356"),
    "wti": ("⛽", "#292018"),
    "nat_gas": ("🔥", "#c05621"),
    "commodity": ("📈", "#4c4580"),
    "nifty": ("🇮🇳", "#ff9933"),
    "china_index": ("📈", "#de2910"),
}

# Hover tooltips for quote cards (icon_key → friendly name).
CARD_TOOLTIPS: dict[str, str] = {
    "usd_inr": "US Dollar / Indian Rupee",
    "gold": "Gold",
    "silver": "Silver",
    "nifty": "India Nifty 50",
    "china_index": "China Shanghai Composite",
    "cpu": "CPU Temperature",
    "gpu": "GPU Temperature",
    "wti": "WTI Crude Oil",
    "nat_gas": "Natural Gas",
}

# White frosted glass cards (Qt has no CSS backdrop-filter; see README).
_GLASS_CARD_END = "rgba(255, 255, 255, 0.72)"

# GNOME Wayland can drop WindowStaysOnTopHint after focus/show (GTK keep_above workaround).
_ON_TOP_REAPPLY_MS = 2000

VARIANT_STYLE: dict[str, str] = {
    "fx": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(158,206,106,0.14), stop:0.55 {_GLASS_CARD_END});"
    ),
    "gold": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(224,175,104,0.2), stop:0.55 {_GLASS_CARD_END});"
    ),
    "silver": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(169,177,214,0.18), stop:0.55 {_GLASS_CARD_END});"
    ),
    "oil": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(65,72,104,0.14), stop:0.58 {_GLASS_CARD_END});"
    ),
    "temp": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(122,162,247,0.16), stop:0.55 {_GLASS_CARD_END});"
    ),
    "commodity": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(187,154,247,0.12), stop:0.55 {_GLASS_CARD_END});"
    ),
    "index": (
        "background: qlineargradient(x1:0,y1:0,x2:1,y2:1,"
        f"stop:0 rgba(122,162,247,0.12), stop:0.55 {_GLASS_CARD_END});"
    ),
}

# Layout chrome: root L/R margins (4+4), always-visible control bar (3 icon buttons).
_STRIP_CARD_GAP = 3
_ROOT_H_MARGIN = 8
_CARD_LAYOUT_V_MARGIN = 4  # QuoteCardWidget layout top+bottom (2+2)
_ROOT_LAYOUT_V_MARGIN = 4  # tickerRoot layout top+bottom (2+2)
_SCROLLBAR_RESERVE = 2  # thin horizontal scrollbar in stylesheet
_CARD_CONTENT_FALLBACK = 30  # icon / 15px value row when no QGuiApplication
_CONTROLS_BTN_WIDTH = 30  # matches DRAWER_ICON_PX + _WINDOW_BTN padding
_CONTROLS_GAP = 4
_CONTROLS_BAR_WIDTH = 3 * _CONTROLS_BTN_WIDTH + 2 * _CONTROLS_GAP
_WINDOW_WIDTH_BUFFER = 20
_DEFAULT_CARD_COUNT = 8


def _configure_quote_label(label: QLabel) -> QLabel:
    label.setWordWrap(False)
    label.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Preferred)
    return label


_CARD_METRICS_FLOOR = 158


def minimum_quote_card_width() -> int:
    """Icon + margins + longest typical value / unit / delta (15px / 11px / 10px)."""
    from PyQt6.QtGui import QGuiApplication
    from PyQt6.QtWidgets import QApplication

    if QGuiApplication.instance() is None and QApplication.instance() is None:
        return _CARD_METRICS_FLOOR
    value_font = QFont("Segoe UI", 15)
    value_font.setWeight(QFont.Weight.DemiBold)
    unit_font = QFont("Segoe UI", 11)
    delta_font = QFont("Segoe UI", 10)
    fm_val = QFontMetrics(value_font)
    fm_unit = QFontMetrics(unit_font)
    fm_delta = QFontMetrics(delta_font)
    text_w = max(
        max(fm_val.horizontalAdvance(s) for s in ("₹12,34,567", "$12,345.67", "85.5", "—")),
        max(fm_unit.horizontalAdvance(s) for s in ("/kg", "°C", "¢/bu", "USD/MMBtu")),
        max(fm_delta.horizontalAdvance(s) for s in ("+₹1,234", "+$12.34", "±0.0°", "−12.3°")),
    )
    # icon QUOTE_ICON_PX, layout margins 6+8, icon–body gap 6, row gaps 4+4, small pad
    return max(_CARD_METRICS_FLOOR, QUOTE_ICON_PX + 14 + 6 + text_w + 12)


CARD_MIN_WIDTH = _CARD_METRICS_FLOOR
CARD_MAX_WIDTH = 220


def default_ticker_window_width(card_count: int = _DEFAULT_CARD_COUNT) -> int:
    """Fixed strip width for N quote cards without horizontal clipping."""
    gaps = max(0, card_count - 1) * _STRIP_CARD_GAP
    chrome = _ROOT_H_MARGIN + _CONTROLS_BAR_WIDTH + _WINDOW_WIDTH_BUFFER
    return card_count * CARD_MIN_WIDTH + gaps + chrome


DEFAULT_TICKER_WINDOW_WIDTH = default_ticker_window_width(_DEFAULT_CARD_COUNT)


def default_ticker_window_height() -> int:
    """Fixed strip height: card row + root vertical margins + thin scrollbar."""
    from PyQt6.QtGui import QFont, QFontMetrics, QGuiApplication
    from PyQt6.QtWidgets import QApplication

    if QGuiApplication.instance() is None and QApplication.instance() is None:
        content_h = _CARD_CONTENT_FALLBACK
    else:
        value_font = QFont("Segoe UI", 15)
        value_font.setWeight(QFont.Weight.DemiBold)
        content_h = max(QUOTE_ICON_PX, QFontMetrics(value_font).height())
    return (
        _ROOT_LAYOUT_V_MARGIN
        + _CARD_LAYOUT_V_MARGIN
        + content_h
        + _SCROLLBAR_RESERVE
    )


DEFAULT_TICKER_WINDOW_HEIGHT = default_ticker_window_height()

_CARD_BASE = f"""
    QuoteCardWidget {{
        border: 1px solid rgba(255, 255, 255, 0.55);
        border-radius: 8px;
        min-width: {CARD_MIN_WIDTH}px;
        max-width: {CARD_MAX_WIDTH}px;
    }}
"""

_DRAWER_TAB = """
    QPushButton {
        color: #565f89;
        background: rgba(255, 255, 255, 0.7);
        border: 1px solid rgba(255, 255, 255, 0.5);
        border-radius: 6px;
        min-width: 1.1rem;
        max-width: 1.25rem;
        padding: 1px 2px;
        font-size: 12px;
    }
    QPushButton:hover {
        color: #2a3140;
        background: rgba(255, 255, 255, 0.88);
        border-color: rgba(122, 162, 247, 0.45);
    }
"""

_WINDOW_BTN = f"""
    QPushButton {{
        color: #565f89;
        background: rgba(255, 255, 255, 0.78);
        border: 1px solid rgba(255, 255, 255, 0.55);
        border-radius: 6px;
        min-width: {_CONTROLS_BTN_WIDTH}px;
        min-height: {_CONTROLS_BTN_WIDTH}px;
        max-width: {_CONTROLS_BTN_WIDTH + 2}px;
        max-height: {_CONTROLS_BTN_WIDTH + 2}px;
        padding: 2px;
        font-size: 12px;
    }}
    QPushButton:hover {{
        color: #2a3140;
        background: rgba(255, 255, 255, 0.92);
        border-color: rgba(122, 162, 247, 0.45);
    }}
    QPushButton:checked {{
        color: #2a3140;
        background: rgba(122, 162, 247, 0.22);
        border-color: rgba(122, 162, 247, 0.55);
    }}
"""

def icon_key_from_label(label: str) -> str:
    u = label.strip().upper()
    if "USD" in u and "INR" in u:
        return "usd_inr"
    if "GOLD" in u or "XAU" in u:
        return "gold"
    if "SILVER" in u or "XAG" in u:
        return "silver"
    if u == "CPU" or " CPU " in f" {u} ":
        return "cpu"
    if u == "GPU" or " GPU " in f" {u} ":
        return "gpu"
    if any(k in u for k in ("WTI", "BRENT", "CRUDE", "CL=F", "BZ=F")) and not any(
        k in u for k in ("GAS", "NG")
    ):
        return "wti"
    if any(k in u for k in ("NG", "NATURAL", "GAS", "HENRY", "NATGAS", "PROPANE")):
        return "nat_gas"
    if "NIFTY" in u or "NSEI" in u:
        return "nifty"
    if any(k in u for k in ("SHANGHAI", "SSEC", "CHINA", "CSI")):
        return "china_index"
    return "commodity"


def commodity_icon_key(c: dict[str, Any]) -> str:
    key = f"{c.get('symbol', '')} {c.get('label', '')} {c.get('id', '')}".upper()
    if any(k in key for k in ("WTI", "BRENT", "CRUDE", "OIL", "CL=F", "BZ=F")):
        return "wti"
    return icon_key_from_label(str(c.get("label", "")))


def commodity_variant(c: dict[str, Any]) -> str:
    key = f"{c.get('symbol', '')} {c.get('label', '')} {c.get('id', '')}".upper()
    if any(k in key for k in ("WTI", "BRENT", "CRUDE", "OIL", "CL=F", "BZ=F")):
        return "oil"
    return "commodity"


def quote_card_tooltip(icon_key: str, label: str = "") -> str:
    """Friendly hover text for a quote card."""
    if icon_key in CARD_TOOLTIPS:
        return CARD_TOOLTIPS[icon_key]
    if label.strip():
        return label.strip()
    return "Commodity"


class QuoteCardWidget(QWidget):
    """Single metric card: icon, value, optional unit and delta subline."""

    def __init__(
        self,
        label: str,
        *,
        icon_key: str | None = None,
        variant: str = "commodity",
        tooltip: str | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._label = label
        key = icon_key or icon_key_from_label(label)
        self.setToolTip(tooltip if tooltip is not None else quote_card_tooltip(key, label))
        glyph, color = ICON_GLYPH.get(key, ICON_GLYPH["commodity"])
        self.setObjectName("QuoteCardWidget")
        self.setStyleSheet(
            _CARD_BASE
            + f"QuoteCardWidget {{ {VARIANT_STYLE.get(variant, VARIANT_STYLE['commodity'])} }}"
        )
        self.setMinimumWidth(minimum_quote_card_width())
        self.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(5, 2, 6, 2)
        layout.setSpacing(5)

        if is_quote_svg_icon_key(key):
            icon = quote_svg_icon_widget(key)  # type: ignore[arg-type]
        else:
            icon = QLabel(glyph)
            icon.setFont(QFont("Segoe UI Symbol", 14))
            icon.setStyleSheet(
                f"color: {color}; background: transparent; border: none;"
            )
            icon.setFixedSize(QUOTE_ICON_PX, QUOTE_ICON_PX)
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)

        body = QVBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(4)

        self._value = _configure_quote_label(QLabel("—"))
        self._value.setStyleSheet(
            "color: #2a3140; font-size: 15px; font-weight: 600; background: transparent;"
        )
        row.addWidget(self._value)

        self._unit = _configure_quote_label(QLabel(""))
        self._unit.setStyleSheet(
            "color: #565f89; font-size: 11px; background: transparent;"
        )
        row.addWidget(self._unit)

        self._delta = _configure_quote_label(QLabel(""))
        self._delta.setStyleSheet(
            "color: #565f89; font-size: 10px; background: transparent;"
        )
        row.addWidget(self._delta)
        row.addStretch(1)
        body.addLayout(row)
        layout.addLayout(body, stretch=1)

    def set_content(
        self,
        value: str,
        *,
        unit: str = "",
        delta_text: str = "",
        delta_tone: DeltaTone = "none",
        muted: bool = False,
        loading: bool = False,
    ) -> None:
        if loading:
            self._value.setText("…")
            self._unit.setText("")
            self._delta.setText("")
            return
        color = "#565f89" if muted else "#2a3140"
        self._value.setStyleSheet(
            f"color: {color}; font-size: 15px; font-weight: 600; background: transparent;"
        )
        self._value.setText(value)
        self._unit.setText(unit)
        self._unit.setVisible(bool(unit))
        self._delta.setText(delta_text)
        self._delta.setVisible(bool(delta_text))
        if delta_text:
            self._delta.setStyleSheet(
                f"color: {DELTA_COLOR.get(delta_tone, '#565f89')}; "
                "font-size: 10px; background: transparent;"
            )


class ControlBar(QWidget):
    """Always-visible window controls: hide/show, on-top, close."""

    hide_toggled = pyqtSignal()
    on_top_toggled = pyqtSignal(bool)
    close_clicked = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._on_top = True

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(_CONTROLS_GAP)

        self._btn_hide = QPushButton()
        self._btn_hide.setStyleSheet(_WINDOW_BTN)
        apply_drawer_icon(self._btn_hide, visibility_off_icon())
        self._btn_hide.setToolTip("Hide ticker")
        self._btn_hide.clicked.connect(self.hide_toggled.emit)
        layout.addWidget(self._btn_hide)

        self._btn_pin = QPushButton()
        self._btn_pin.setCheckable(True)
        self._btn_pin.setChecked(True)
        self._btn_pin.setStyleSheet(_WINDOW_BTN)
        apply_drawer_icon(self._btn_pin, push_pin_icon())
        self._btn_pin.setToolTip("Always on top")
        self._btn_pin.toggled.connect(self._pin_toggled)
        layout.addWidget(self._btn_pin)

        self._btn_close = QPushButton()
        self._btn_close.setStyleSheet(_WINDOW_BTN)
        apply_drawer_icon(self._btn_close, close_icon())
        self._btn_close.setToolTip("Close ticker")
        self._btn_close.clicked.connect(self.close_clicked.emit)
        layout.addWidget(self._btn_close)

    def set_collapsed_ui(self, collapsed: bool) -> None:
        apply_drawer_icon(
            self._btn_hide,
            visibility_icon() if collapsed else visibility_off_icon(),
        )
        self._btn_hide.setToolTip("Show ticker" if collapsed else "Hide ticker")

    def set_on_top(self, enabled: bool) -> None:
        self._on_top = enabled
        self._btn_pin.blockSignals(True)
        self._btn_pin.setChecked(enabled)
        self._btn_pin.blockSignals(False)

    def _pin_toggled(self, checked: bool) -> None:
        self._on_top = checked
        self.on_top_toggled.emit(checked)


class TickerWindow(QWidget):
    """Frameless top-level ticker strip."""

    def __init__(
        self,
        *,
        width: int,
        height: int,
        on_top: bool,
        x: int | None,
        y: int | None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._width = width
        self._height = height
        self._on_top = on_top
        self._collapsed = False
        self._drag_active = False

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint | Qt.WindowType.Window
        )
        if on_top:
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self._on_top_timer = QTimer(self)
        self._on_top_timer.setInterval(_ON_TOP_REAPPLY_MS)
        self._on_top_timer.timeout.connect(self._reapply_on_top_hint)
        if on_top:
            self._on_top_timer.start()
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(width, height)

        self.setStyleSheet(
            """
            TickerWindow {
                background: transparent;
            }
            #tickerRoot {
                background: rgba(255, 255, 255, 0.75);
                border: 1px solid rgba(255, 255, 255, 0.45);
                border-radius: 8px;
            }
            QScrollArea {
                background: transparent;
                border: none;
            }
            QScrollBar:horizontal {
                height: 2px;
                background: transparent;
            }
            QScrollBar::handle:horizontal {
                background: rgba(122, 162, 247, 0.35);
                border-radius: 2px;
                min-width: 24px;
            }
            """
        )

        root = QWidget(self)
        root.setObjectName("tickerRoot")
        self._ticker_root = root
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(4, 2, 4, 2)
        root_layout.setSpacing(4)

        self._drag_handle = QWidget()
        self._drag_handle.setVisible(False)
        self._drag_handle.setMaximumWidth(0)
        self._drag_handle.setStyleSheet("background: transparent;")
        self._drag_handle.setFixedHeight(max(20, height - 4))
        root_layout.addWidget(self._drag_handle)

        content_row = QHBoxLayout()
        content_row.setContentsMargins(0, 0, 0, 0)
        content_row.setSpacing(4)

        self._scroll = QScrollArea()
        self._scroll.setWidgetResizable(True)
        self._scroll.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
        )
        self._scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._scroll.setFrameShape(QScrollArea.Shape.NoFrame)

        strip = QWidget()
        strip_layout = QHBoxLayout(strip)
        strip_layout.setContentsMargins(0, 0, 0, 0)
        strip_layout.setSpacing(3)

        self._card_usd = QuoteCardWidget("USD/INR", icon_key="usd_inr", variant="fx")
        self._card_gold = QuoteCardWidget("Gold", icon_key="gold", variant="gold")
        self._card_silver = QuoteCardWidget("Silver", icon_key="silver", variant="silver")
        self._card_cpu = QuoteCardWidget("CPU", icon_key="cpu", variant="temp")
        self._card_gpu = QuoteCardWidget("GPU", icon_key="gpu", variant="temp")
        self._card_nifty = QuoteCardWidget("Nifty 50", icon_key="nifty", variant="index")
        self._card_china = QuoteCardWidget(
            "Shanghai", icon_key="china_index", variant="index"
        )
        self._commodity_cards: list[QuoteCardWidget] = []

        for card in (
            self._card_usd,
            self._card_gold,
            self._card_silver,
            self._card_nifty,
            self._card_china,
            self._card_cpu,
            self._card_gpu,
        ):
            strip_layout.addWidget(card)

        self._strip_inner = strip
        self._scroll.setWidget(strip)
        content_row.addWidget(self._scroll, stretch=1)

        self._alert = QLabel("")
        self._alert.setStyleSheet(
            "color: #f7768e; font-size: 10px; background: transparent;"
        )
        self._alert.setVisible(False)
        content_row.addWidget(self._alert)

        root_layout.addLayout(content_row, stretch=1)

        self._controls = ControlBar()
        self._controls.set_on_top(on_top)
        root_layout.addWidget(self._controls)

        main_layout = QVBoxLayout(self)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.addWidget(root)

        self._place_window(x, y)
        self._install_move_handlers()

    def _place_window(self, x: int | None, y: int | None) -> None:
        from PyQt6.QtGui import QGuiApplication

        screen = QGuiApplication.primaryScreen()
        if screen is None:
            if x is not None and y is not None:
                self.move(x, y)
            return
        geo = screen.availableGeometry()
        pos_x = x if x is not None else geo.x() + max(0, (geo.width() - self._width) // 2)
        pos_y = y if y is not None else geo.y() + 8
        self.move(pos_x, pos_y)

    def _install_move_handlers(self) -> None:
        self._drag_handle.mousePressEvent = self._drag_handle_press  # type: ignore[method-assign]
        self._ticker_root.mousePressEvent = self._chrome_mouse_press  # type: ignore[method-assign]
        self._ticker_root.installEventFilter(self)
        self._alert.installEventFilter(self)

    def _drag_handle_press(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_system_move()

    def _chrome_mouse_press(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._begin_system_move()
            return
        QWidget.mousePressEvent(self._ticker_root, event)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if (
            event.type() == QEvent.Type.MouseButtonPress
            and isinstance(event, QMouseEvent)
            and event.button() == Qt.MouseButton.LeftButton
            and isinstance(watched, QWidget)
            and self._is_draggable_chrome(watched)
        ):
            self._begin_system_move()
            return True
        return super().eventFilter(watched, event)

    def _begin_system_move(self) -> None:
        wh = self.windowHandle()
        if wh is not None and hasattr(wh, "startSystemMove"):
            wh.startSystemMove()

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            super().mousePressEvent(event)
            return
        child = self.childAt(event.position().toPoint())
        if child is None or self._is_draggable_chrome(child):
            self._begin_system_move()
            return
        super().mousePressEvent(event)

    def _is_draggable_chrome(self, widget: QWidget) -> bool:
        w: QWidget | None = widget
        while w is not None and w is not self:
            if w is self._scroll or w is self._strip_inner:
                return False
            if w in (
                self._card_usd,
                self._card_gold,
                self._card_silver,
                self._card_nifty,
                self._card_china,
                self._card_cpu,
                self._card_gpu,
            ):
                return False
            if w in self._commodity_cards:
                return False
            if w is self._controls or w.parent() is self._controls:
                return False
            w = w.parentWidget()  # type: ignore[assignment]
        return True

    def _apply_on_top_hint(self) -> None:
        """Set stays-on-top via setWindowFlag; show() applies changes on Linux."""
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self._on_top)
        if self.isVisible():
            self.show()

    def _reapply_on_top_hint(self) -> None:
        if not self._on_top:
            return
        if not (self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint):
            self._apply_on_top_hint()

    def set_always_on_top(self, enabled: bool) -> None:
        self._on_top = enabled
        self._apply_on_top_hint()
        self._controls.set_on_top(enabled)
        if enabled:
            self._on_top_timer.start()
        else:
            self._on_top_timer.stop()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if self._on_top:
            self._apply_on_top_hint()

    def focusInEvent(self, event: QFocusEvent) -> None:
        super().focusInEvent(event)
        if self._on_top:
            self._apply_on_top_hint()

    def set_collapsed(self, collapsed: bool) -> None:
        self._collapsed = collapsed
        self._scroll.setVisible(not collapsed)
        self._alert.setVisible(not collapsed and self._alert.text() != "")
        if collapsed:
            self._drag_handle.setVisible(True)
            self._drag_handle.setMaximumWidth(16777215)
        else:
            self._drag_handle.setVisible(False)
            self._drag_handle.setMaximumWidth(0)
        h = max(26, self._height - 8) if collapsed else self._height
        self.setFixedSize(self._width, h)
        self._controls.set_collapsed_ui(collapsed)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def controls(self) -> ControlBar:
        return self._controls

    def set_alert(self, text: str) -> None:
        self._alert.setText(text)
        self._alert.setVisible(bool(text) and not self._collapsed)

    def rebuild_commodity_cards(self, commodities: list[dict[str, Any]]) -> None:
        layout = self._strip_inner.layout()
        if layout is None:
            return
        for card in self._commodity_cards:
            layout.removeWidget(card)
            card.deleteLater()
        self._commodity_cards.clear()
        for c in commodities:
            variant = commodity_variant(c)
            key = commodity_icon_key(c)
            card = QuoteCardWidget(
                str(c.get("label", "Commodity")),
                icon_key=key,
                variant=variant,
            )
            self._commodity_cards.append(card)
            layout.addWidget(card)

    def cards(self) -> dict[str, QuoteCardWidget]:
        out: dict[str, QuoteCardWidget] = {
            "usd_inr": self._card_usd,
            "gold": self._card_gold,
            "silver": self._card_silver,
            "nifty_50": self._card_nifty,
            "china_index": self._card_china,
            "cpu": self._card_cpu,
            "gpu": self._card_gpu,
        }
        for i, card in enumerate(self._commodity_cards):
            out[f"commodity_{i}"] = card
        return out
