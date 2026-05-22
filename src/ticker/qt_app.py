"""QApplication entry and ticker window wiring."""

from __future__ import annotations

import os
import sys
from typing import Any

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

from ticker.config import TickerConfig, get_config
from ticker.qt_data import DataPoller
from ticker.qt_format import (
    fmt_commodity_price,
    fmt_index_value,
    fmt_inr_per_10g,
    fmt_inr_per_kg,
    fmt_num,
    fmt_quote_delta,
    fmt_temp_delta,
)
from ticker.qt_widgets import TickerWindow


def _window_on_top(cfg_on_top: bool) -> bool:
    raw = os.environ.get("TICKER_ON_TOP", "").strip().lower()
    if raw in ("1", "true", "yes"):
        return True
    if raw in ("0", "false", "no"):
        return False
    return cfg_on_top


def _apply_quotes(window: TickerWindow, payload: dict[str, Any]) -> None:
    usd_delta = fmt_quote_delta(payload.get("usd_inr_delta"), digits=2, flat_threshold=0.01)
    gold_delta = fmt_quote_delta(
        payload.get("gold_inr_per_10g_delta"), prefix="₹", flat_threshold=1
    )
    silver_delta = fmt_quote_delta(
        payload.get("silver_inr_per_kg_delta"), prefix="₹", flat_threshold=1
    )

    window.cards()["usd_inr"].set_content(
        fmt_num(payload.get("usd_inr")),
        delta_text=usd_delta[0],
        delta_tone=usd_delta[1],
        muted=payload.get("usd_inr") is None,
    )
    window.cards()["gold"].set_content(
        fmt_inr_per_10g(payload.get("gold_inr_per_10g")),
        unit="/ 10g",
        delta_text=gold_delta[0],
        delta_tone=gold_delta[1],
        muted=payload.get("gold_inr_per_10g") is None,
    )
    window.cards()["silver"].set_content(
        fmt_inr_per_kg(payload.get("silver_inr_per_kg")),
        unit="/ kg",
        delta_text=silver_delta[0],
        delta_tone=silver_delta[1],
        muted=payload.get("silver_inr_per_kg") is None,
    )

    nifty = payload.get("nifty_50") or {}
    nifty_delta = fmt_quote_delta(nifty.get("delta"), digits=2, flat_threshold=0.05)
    window.cards()["nifty_50"].set_content(
        fmt_index_value(nifty.get("value")),
        delta_text=nifty_delta[0],
        delta_tone=nifty_delta[1],
        muted=nifty.get("value") is None,
    )

    china = payload.get("china_index") or {}
    china_delta = fmt_quote_delta(china.get("delta"), digits=2, flat_threshold=0.05)
    window.cards()["china_index"].set_content(
        fmt_index_value(china.get("value")),
        delta_text=china_delta[0],
        delta_tone=china_delta[1],
        muted=china.get("value") is None,
    )

    commodities = payload.get("commodities") or []
    window.rebuild_commodity_cards(commodities)
    cards = window.cards()
    for i, c in enumerate(commodities):
        key = f"commodity_{i}"
        if key not in cards:
            continue
        unit_label = str(c.get("unit") or "").strip()
        cards[key].set_content(
            fmt_commodity_price(c.get("price"), unit_label or None, c.get("currency", "USD")),
            unit=unit_label,
            muted=c.get("price") is None,
        )


def _apply_temps(
    window: TickerWindow,
    payload: dict[str, Any],
    cpu_delta: float | None,
    gpu_delta: float | None,
) -> None:
    cpu = payload.get("cpu_c")
    gpu = payload.get("gpu_c")
    cpu_d = fmt_temp_delta(cpu_delta)
    gpu_d = fmt_temp_delta(gpu_delta)
    cpu_text = "—" if cpu is None else f"{fmt_num(cpu, 1)}°C"
    gpu_text = "—" if gpu is None else f"{fmt_num(gpu, 1)}°C"
    window.cards()["cpu"].set_content(
        cpu_text,
        delta_text=cpu_d[0],
        delta_tone=cpu_d[1],
        muted=cpu is None,
    )
    window.cards()["gpu"].set_content(
        gpu_text,
        delta_text=gpu_d[0],
        delta_tone=gpu_d[1],
        muted=gpu is None,
    )


def run_qt_app(cfg: TickerConfig | None = None) -> int:
    """Run the Qt event loop; returns process exit code."""
    if cfg is None:
        cfg = get_config()

    app = QApplication(sys.argv)
    app.setApplicationName("Ticker")
    app.setFont(QFont("Source Sans 3", 10))
    app.setStyle("Fusion")

    on_top = _window_on_top(cfg.window.on_top)
    window = TickerWindow(
        width=cfg.window.width,
        height=cfg.window.height,
        on_top=on_top,
        x=cfg.window.x,
        y=cfg.window.y,
    )

    poller = DataPoller()
    quote_err: str | None = None
    temp_err: str | None = None

    def refresh_alert() -> None:
        parts = [p for p in (quote_err, temp_err) if p]
        window.set_alert(" · ".join(parts))

    def on_quotes(payload: dict[str, Any]) -> None:
        nonlocal quote_err
        quote_err = None
        _apply_quotes(window, payload)
        refresh_alert()

    def on_quotes_error(msg: str) -> None:
        nonlocal quote_err
        quote_err = msg
        refresh_alert()

    def on_temps(
        payload: dict[str, Any],
        cpu_delta: object,
        gpu_delta: object,
    ) -> None:
        nonlocal temp_err
        errs = payload.get("errors") or []
        temp_err = "; ".join(str(e) for e in errs) if errs else None
        _apply_temps(
            window,
            payload,
            cpu_delta if isinstance(cpu_delta, (int, float)) else None,
            gpu_delta if isinstance(gpu_delta, (int, float)) else None,
        )
        refresh_alert()

    poller.quotes_ready.connect(on_quotes)
    poller.quotes_error.connect(on_quotes_error)
    poller.temps_ready.connect(on_temps)
    poller.start()

    controls = window.controls()

    def toggle_collapse() -> None:
        window.set_collapsed(not window.is_collapsed())

    controls.hide_toggled.connect(toggle_collapse)
    controls.on_top_toggled.connect(window.set_always_on_top)
    controls.close_clicked.connect(lambda: (poller.stop(), app.quit()))

    window.show()
    return app.exec()
