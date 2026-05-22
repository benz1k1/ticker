"""Load ticker config.yaml from project root."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import yaml

from ticker.paths import config_yaml_path
from ticker.qt_widgets import (
    DEFAULT_TICKER_WINDOW_HEIGHT,
    DEFAULT_TICKER_WINDOW_WIDTH,
)

CONFIG_PATH = config_yaml_path()

MIN_REFRESH_SECONDS = 5


@dataclass(frozen=True)
class RefreshConfig:
    quotes: int
    quotes_daily: int
    sensors: int


@dataclass(frozen=True)
class ApiConfig:
    host: str
    port: int


@dataclass(frozen=True)
class WindowConfig:
    width: int
    height: int
    on_top: bool = True
    # Monitor-relative pixels (Qt). Omit both for top-center on primary work area.
    # Negative y can overlap the top panel on X11 or some compositors; Wayland often clamps.
    x: int | None = None
    y: int | None = None


@dataclass(frozen=True)
class LoggingConfig:
    path: str | None = None


@dataclass(frozen=True)
class TickerConfig:
    refresh: RefreshConfig
    api: ApiConfig
    window: WindowConfig
    logging: LoggingConfig
    config_path: str | None = None


_DEFAULTS: dict[str, Any] = {
    "refresh": {"quotes": 60, "quotes_daily": 86400, "sensors": 10},
    "api": {"host": "127.0.0.1", "port": 18765},
    "window": {
        "width": DEFAULT_TICKER_WINDOW_WIDTH,
        "height": DEFAULT_TICKER_WINDOW_HEIGHT,
        "on_top": True,
    },
    "logging": {},
}

_cached: TickerConfig | None = None


def _deep_merge(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = dict(base)
    for key, value in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(value, dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _clamp_refresh(seconds: int, default: int) -> int:
    try:
        value = int(seconds)
    except (TypeError, ValueError):
        return default
    return max(MIN_REFRESH_SECONDS, value)


def _from_raw(raw: dict[str, Any], *, config_path: str | None) -> TickerConfig:
    merged = _deep_merge(_DEFAULTS, raw)
    refresh = merged.get("refresh", {})
    api = merged.get("api", {})
    window = merged.get("window", {})
    logging_cfg = merged.get("logging", {})
    log_path = logging_cfg.get("path")
    return TickerConfig(
        refresh=RefreshConfig(
            quotes=_clamp_refresh(refresh.get("quotes", 60), 60),
            quotes_daily=_clamp_refresh(refresh.get("quotes_daily", 86400), 86400),
            sensors=_clamp_refresh(refresh.get("sensors", 10), 10),
        ),
        api=ApiConfig(
            host=str(api.get("host", "127.0.0.1")),
            port=int(api.get("port", 18765)),
        ),
        window=WindowConfig(
            width=int(window.get("width", DEFAULT_TICKER_WINDOW_WIDTH)),
            height=int(window.get("height", DEFAULT_TICKER_WINDOW_HEIGHT)),
            on_top=bool(window.get("on_top", True)),
            x=_optional_int(window.get("x")),
            y=_optional_int(window.get("y")),
        ),
        logging=LoggingConfig(
            path=str(log_path) if log_path else None,
        ),
        config_path=config_path,
    )


def get_config(*, reload: bool = False) -> TickerConfig:
    global _cached
    if _cached is not None and not reload:
        return _cached

    if CONFIG_PATH.is_file():
        raw = yaml.safe_load(CONFIG_PATH.read_text()) or {}
        if not isinstance(raw, dict):
            raw = {}
        _cached = _from_raw(raw, config_path=str(CONFIG_PATH))
    else:
        _cached = _from_raw({}, config_path=None)

    return _cached


def config_for_api() -> dict[str, Any]:
    cfg = get_config()
    return {
        "refresh": {
            "quotes": cfg.refresh.quotes,
            "quotes_daily": cfg.refresh.quotes_daily,
            "sensors": cfg.refresh.sensors,
        },
        "window": {
            "width": cfg.window.width,
            "height": cfg.window.height,
            "on_top": cfg.window.on_top,
            "x": cfg.window.x,
            "y": cfg.window.y,
        },
        "api": {"host": cfg.api.host, "port": cfg.api.port},
        "config_path": cfg.config_path,
        "updated_at": datetime.now(UTC).isoformat(),
    }
