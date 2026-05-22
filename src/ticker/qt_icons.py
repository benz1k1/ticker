"""Quote card icons (inline SVG) and drawer control icons."""

from __future__ import annotations

from typing import Literal

from PyQt6.QtCore import QByteArray, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QApplication, QPushButton, QStyle, QWidget

try:
    from PyQt6.QtSvg import QSvgRenderer

    _HAS_QTSVG = True
except ImportError:  # Arch: install qt6-svg; pip bundles QtSvg in PyQt6-Qt6
    QSvgRenderer = None  # type: ignore[misc, assignment]
    _HAS_QTSVG = False

# --- Quote card SVG icons (gold/silver bullion, CPU/GPU) ---

QUOTE_ICON_COLORS: dict[str, str] = {
    "gold": "#9a6700",
    "silver": "#5b6b7d",
    "cpu": "#c2410c",
    "gpu": "#1e5a9e",
}

# SVG paths (24×24 viewBox, MUI-style bullion icons)
_GOLD_PATH = "M5 10h14l2.5 6H2.5L5 10zm2.2-3h9.6L17 9H7L7.2 7z"
_SILVER_PATHS = (
    ("M4 12h9l1.8 5H2.2L4 12zm1.2-2.5h6.6L12 9H5.2l.8-2.5z", "1"),
    (
        "M11 11h9l1.8 5h-12L11 11zm1.2-2.5h6.6l.2 2.5h-7l.8-2.5z",
        "0.88",
    ),
)

# DeveloperBoard-style CPU icon
_CPU_PATH = (
    "M22 9V7h-2V5c0-1.1-.9-2-2-2H4c-1.1 0-2 .9-2 2v14c0 1.1.9 2 2 2h14"
    "c1.1 0 2-.9 2-2v-2h2v-2h-2v-2h2v-2h-2V9zm-4 10H4V5h14zM6 13h5v4H6zm6-6h4v3h-4z"
    "M6 7h5v5H6zm6 4h4v6h-4z"
)

# @mui/icons-material/Monitor (display + stand)
_GPU_PATH = (
    "M20 3H4c-1.1 0-2 .9-2 2v11c0 1.1.9 2 2 2h3l-1 1v2h12v-2l-1-1h3c1.1 0 2-.9 2-2V5c0-1.1-.9-2-2-2"
    "m0 13H4V5h16z"
)

BullionMetal = Literal["gold", "silver"]
QuoteSvgIconKey = Literal["gold", "silver", "cpu", "gpu"]

QUOTE_ICON_PX = 28
_DRAWER_ICON_PX = 22
_QUOTE_ICON_SIZE = QSize(QUOTE_ICON_PX, QUOTE_ICON_PX)


def has_qt_svg() -> bool:
    return _HAS_QTSVG


def _quote_icon_svg(icon_key: str) -> str:
    color = QUOTE_ICON_COLORS[icon_key]
    if icon_key == "gold":
        paths = f'<path fill="{color}" d="{_GOLD_PATH}"/>'
    elif icon_key == "silver":
        parts = [
            f'<path fill="{color}" fill-opacity="{opacity}" d="{d}"/>'
            for d, opacity in _SILVER_PATHS
        ]
        paths = "".join(parts)
    elif icon_key == "cpu":
        paths = f'<path fill="{color}" d="{_CPU_PATH}"/>'
    elif icon_key == "gpu":
        paths = f'<path fill="{color}" d="{_GPU_PATH}"/>'
    else:
        msg = f"unknown quote svg icon: {icon_key}"
        raise KeyError(msg)
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f"{paths}</svg>"
    )


def _trap(
    path: QPainterPath, x1: float, y1: float, x2: float, y2: float, x3: float, y3: float, x4: float, y4: float
) -> None:
    path.moveTo(x1, y1)
    path.lineTo(x2, y2)
    path.lineTo(x3, y3)
    path.lineTo(x4, y4)
    path.closeSubpath()


def _paint_bullion_fallback(painter: QPainter, metal: str) -> None:
    color = QColor(QUOTE_ICON_COLORS[metal])
    painter.setPen(Qt.PenStyle.NoPen)
    if metal == "gold":
        bottom = QPainterPath()
        _trap(bottom, 5, 10, 19, 10, 21.5, 16, 2.5, 16)
        painter.fillPath(bottom, color)
        top = QPainterPath()
        _trap(top, 7.2, 7, 16.8, 7, 17, 9, 7, 9)
        painter.fillPath(top, color)
    else:
        b1 = QPainterPath()
        _trap(b1, 4, 12, 13, 12, 14.8, 17, 2.2, 17)
        c1 = QColor(color)
        painter.fillPath(b1, c1)
        t1 = QPainterPath()
        _trap(t1, 5.2, 9, 11.8, 9, 12, 11, 5.2, 11)
        painter.fillPath(t1, c1)
        b2 = QPainterPath()
        _trap(b2, 11, 11, 20, 11, 21.8, 16, 9, 16)
        c2 = QColor(color)
        c2.setAlphaF(0.88)
        painter.fillPath(b2, c2)
        t2 = QPainterPath()
        _trap(t2, 12.2, 8.5, 18.8, 8.5, 19, 11, 12.2, 11)
        painter.fillPath(t2, c2)


def _paint_cpu_fallback(painter: QPainter) -> None:
    color = QColor(QUOTE_ICON_COLORS["cpu"])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    painter.drawRoundedRect(QRectF(4, 5, 14, 14), 1, 1)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(color)
    painter.drawRect(QRectF(6, 7, 5, 5))
    painter.drawRect(QRectF(6, 13, 5, 4))
    painter.drawRect(QRectF(12, 7, 4, 3))
    painter.drawRect(QRectF(12, 11, 4, 6))


def _paint_gpu_fallback(painter: QPainter) -> None:
    color = QColor(QUOTE_ICON_COLORS["gpu"])
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(color)
    outer = QPainterPath()
    outer.addRoundedRect(QRectF(4, 3, 16, 13), 1, 1)
    inner = QPainterPath()
    inner.addRect(QRectF(4, 5, 16, 11))
    painter.fillPath(outer.subtracted(inner), color)
    stand = QPainterPath()
    stand.addRect(QRectF(9, 16, 6, 2))
    stand.addRect(QRectF(6, 18, 12, 2))
    painter.fillPath(stand, color)


def _paint_quote_icon_fallback(painter: QPainter, icon_key: str) -> None:
    painter.save()
    w, h = _QUOTE_ICON_SIZE.width(), _QUOTE_ICON_SIZE.height()
    painter.scale(w / 24.0, h / 24.0)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    if icon_key in ("gold", "silver"):
        _paint_bullion_fallback(painter, icon_key)
    elif icon_key == "cpu":
        _paint_cpu_fallback(painter)
    elif icon_key == "gpu":
        _paint_gpu_fallback(painter)
    painter.restore()


def _render_quote_svg(painter: QPainter, icon_key: str) -> None:
    if _HAS_QTSVG and QSvgRenderer is not None:
        data = QByteArray(_quote_icon_svg(icon_key).encode("utf-8"))
        renderer = QSvgRenderer(data)
        renderer.render(painter)
        return
    _paint_quote_icon_fallback(painter, icon_key)


def is_quote_svg_icon_key(icon_key: str) -> bool:
    return icon_key in QUOTE_ICON_COLORS


def is_bullion_icon_key(icon_key: str) -> bool:
    return icon_key in ("gold", "silver")


class SvgQuoteIconWidget(QWidget):
    """Inline SVG quote icon (QSvgRenderer or QPainter fallback)."""

    def __init__(self, icon_key: QuoteSvgIconKey, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._icon_key = icon_key
        self.setFixedSize(_QUOTE_ICON_SIZE)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

    def sizeHint(self) -> QSize:
        return _QUOTE_ICON_SIZE

    def paintEvent(self, _event: object) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _render_quote_svg(painter, self._icon_key)
        painter.end()


def quote_svg_icon_widget(
    icon_key: QuoteSvgIconKey, parent: QWidget | None = None
) -> SvgQuoteIconWidget:
    return SvgQuoteIconWidget(icon_key, parent=parent)


def bullion_icon_widget(
    metal: BullionMetal, parent: QWidget | None = None
) -> SvgQuoteIconWidget:
    return quote_svg_icon_widget(metal, parent=parent)


# Backwards-compatible alias
BullionIconWidget = SvgQuoteIconWidget

# --- Drawer control icons ---

DRAWER_ICON_PX = _DRAWER_ICON_PX
_DRAWER_ICON_SIZE = _DRAWER_ICON_PX
_DRAWER_FILL = "#c0caf5"

_SVG_VISIBILITY = f"""
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{_DRAWER_FILL}">
  <path d="M12 4.5C7 4.5 2.73 7.61 1 12c1.73 4.39 6 7.5 11 7.5s9.27-3.11 11-7.5c-1.73-4.39-6-7.5-11-7.5zM12 17c-2.76 0-5-2.24-5-5s2.24-5 5-5 5 2.24 5 5-2.24 5-5 5zm0-8c-1.66 0-3 1.34-3 3s1.34 3 3 3 3-1.34 3-3-1.34-3-3-3z"/>
</svg>
"""

_SVG_VISIBILITY_OFF = f"""
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{_DRAWER_FILL}">
  <path d="M12 7c2.76 0 5 2.24 5 5 0 .65-.13 1.26-.36 1.83l2.92 2.92c1.51-1.26 2.7-2.89 3.43-4.75-1.73-4.39-6-7.5-11-7.5-1.4 0-2.74.25-3.98.7l2.16 2.16C10.74 7.13 11.35 7 12 7zM2 4.27l2.28 2.28.46.46C3.08 8.3 1.78 10.02 1 12c1.73 4.39 6 7.5 11 7.5 1.55 0 3.03-.3 4.38-.84l.42.42L19.73 22 21 20.73 3.27 3 2 4.27zM7.53 9.8l1.55 1.55c-.05.21-.08.43-.08.65 0 1.66 1.34 3 3 3 .22 0 .44-.03.65-.08l1.55 1.55c-.67.33-1.41.53-2.2.53-2.76 0-5-2.24-5-5 0-.79.2-1.53.53-2.2zm4.31-.78l3.15 3.15.02-.16c0-1.66-1.34-3-3-3l-.17.01z"/>
</svg>
"""

_SVG_PUSH_PIN = f"""
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{_DRAWER_FILL}">
  <path d="M16 9V4h1c.55 0 1-.45 1-1s-.45-1-1-1H7c-.55 0-1 .45-1 1s.45 1 1 1h1v5c0 1.66-1.34 3-3 3v2h5.97v7l1 1 1-1v-7H19v-2c-1.66 0-3-1.34-3-3z"/>
</svg>
"""

_SVG_CLOSE = f"""
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="{_DRAWER_FILL}">
  <path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/>
</svg>
"""

_DRAWER_FALLBACK_GLYPH: dict[str, str] = {
    "close": "×",
    "visibility": "◉",
    "visibility_off": "◌",
    "push_pin": "📌",
}


def _icon_from_glyph(glyph: str, size: int = _DRAWER_ICON_SIZE) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setPen(QColor(_DRAWER_FILL))
    font = painter.font()
    font.setPixelSize(max(10, size - 4))
    font.setBold(True)
    painter.setFont(font)
    painter.drawText(pixmap.rect(), int(Qt.AlignmentFlag.AlignCenter), glyph)
    painter.end()
    return QIcon(pixmap)


def _icon_from_svg(svg: str, size: int = _DRAWER_ICON_SIZE) -> QIcon:
    if _HAS_QTSVG and QSvgRenderer is not None:
        renderer = QSvgRenderer(QByteArray(svg.strip().encode("utf-8")))
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        renderer.render(painter)
        painter.end()
        return QIcon(pixmap)
    return QIcon()


def _standard_icon(sp: QStyle.StandardPixmap) -> QIcon:
    app = QApplication.instance()
    if app is None:
        return QIcon()
    style = app.style()
    if style is None:
        return QIcon()
    return style.standardIcon(sp)


def close_icon() -> QIcon:
    for sp in (
        QStyle.StandardPixmap.SP_TitleBarCloseButton,
        QStyle.StandardPixmap.SP_DialogCloseButton,
        QStyle.StandardPixmap.SP_DockWidgetCloseButton,
    ):
        icon = _standard_icon(sp)
        if not icon.isNull():
            return icon
    icon = _icon_from_svg(_SVG_CLOSE)
    if not icon.isNull():
        return icon
    return _icon_from_glyph(_DRAWER_FALLBACK_GLYPH["close"])


def visibility_icon() -> QIcon:
    icon = _icon_from_svg(_SVG_VISIBILITY)
    if not icon.isNull():
        return icon
    return _icon_from_glyph(_DRAWER_FALLBACK_GLYPH["visibility"])


def visibility_off_icon() -> QIcon:
    icon = _icon_from_svg(_SVG_VISIBILITY_OFF)
    if not icon.isNull():
        return icon
    return _icon_from_glyph(_DRAWER_FALLBACK_GLYPH["visibility_off"])


def push_pin_icon() -> QIcon:
    icon = _icon_from_svg(_SVG_PUSH_PIN)
    if not icon.isNull():
        return icon
    return _icon_from_glyph(_DRAWER_FALLBACK_GLYPH["push_pin"])


def apply_drawer_icon(button: QPushButton, icon: QIcon) -> None:
    button.setText("")
    button.setIcon(icon)
    button.setIconSize(QSize(_DRAWER_ICON_SIZE, _DRAWER_ICON_SIZE))
