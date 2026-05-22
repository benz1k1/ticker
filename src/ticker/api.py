"""FastAPI local API for ticker UI."""

from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import UTC, datetime

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from loguru import logger

from ticker.config import config_for_api, get_config
from ticker.logging_config import configure_logging_from_env
from ticker.services.quotes import (
    fetch_quotes_cached,
    quote_snapshot_to_dict,
    set_daily_quotes_ttl,
    set_quotes_ttl,
)
from ticker.services.sensors import read_temps_cached, set_sensors_ttl, temps_to_dict


def _apply_refresh_ttl() -> None:
    cfg = get_config()
    set_quotes_ttl(cfg.refresh.quotes)
    set_daily_quotes_ttl(cfg.refresh.quotes_daily)
    set_sensors_ttl(cfg.refresh.sensors)


@asynccontextmanager
async def lifespan(app: FastAPI):
    _apply_refresh_ttl()
    yield


_log_file = configure_logging_from_env()

app = FastAPI(title="Ticker API", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET"],
    allow_headers=["*"],
)


@app.get("/api/config")
async def get_config_endpoint() -> dict:
    return config_for_api()


@app.get("/api/health")
async def health() -> dict:
    return {"status": "ok", "updated_at": datetime.now(UTC).isoformat()}


@app.get("/api/quotes")
async def get_quotes() -> dict:
    cfg = get_config()
    try:
        snapshot = await fetch_quotes_cached()
        return quote_snapshot_to_dict(
            snapshot,
            refresh_seconds=cfg.refresh.quotes,
            daily_refresh_seconds=cfg.refresh.quotes_daily,
        )
    except Exception as exc:
        logger.exception("GET /api/quotes failed: {}", exc)
        return {
            "usd_inr": None,
            "silver_usd": None,
            "silver_inr_per_kg": None,
            "silver_usd_per_oz": None,
            "gold_usd": None,
            "gold_inr_per_kg": None,
            "gold_inr_per_10g": None,
            "gold_usd_per_oz": None,
            "commodities": [],
            "nifty_50": {
                "name": "Nifty 50",
                "value": None,
                "symbol": "^NSEI",
                "source": "none",
                "delta": None,
            },
            "china_index": {
                "name": "Shanghai",
                "value": None,
                "symbol": "000001.SS",
                "source": "none",
                "delta": None,
            },
            "errors": [str(exc)],
            "updated_at": datetime.now(UTC).isoformat(),
            "refresh_seconds": cfg.refresh.quotes,
        }


@app.get("/api/temps")
async def get_temps() -> dict:
    cfg = get_config()
    try:
        data = read_temps_cached()
        return temps_to_dict(data, refresh_seconds=cfg.refresh.sensors)
    except Exception as exc:
        logger.exception("GET /api/temps failed: {}", exc)
        return {
            "cpu_c": None,
            "gpu_c": None,
            "gpu_vendor": None,
            "errors": [str(exc)],
            "updated_at": datetime.now(UTC).isoformat(),
            "refresh_seconds": cfg.refresh.sensors,
        }


@app.get("/api/status")
async def get_status() -> dict:
    """Combined payload with per-category timestamps and refresh hints."""
    cfg = get_config()
    quotes_updated: str | None = None
    temps_updated: str | None = None
    quotes: dict
    temps: dict

    try:
        snapshot = await fetch_quotes_cached()
        quotes = quote_snapshot_to_dict(
            snapshot,
            refresh_seconds=cfg.refresh.quotes,
            daily_refresh_seconds=cfg.refresh.quotes_daily,
        )
        quotes_updated = quotes["updated_at"]
    except Exception as exc:
        logger.exception("status quotes failed: {}", exc)
        quotes = {
            "usd_inr": None,
            "silver_usd": None,
            "silver_inr_per_kg": None,
            "silver_usd_per_oz": None,
            "gold_usd": None,
            "gold_inr_per_kg": None,
            "gold_inr_per_10g": None,
            "gold_usd_per_oz": None,
            "commodities": [],
            "nifty_50": {"name": "Nifty 50", "value": None, "symbol": "^NSEI", "source": "none", "delta": None},
            "china_index": {
                "name": "Shanghai",
                "value": None,
                "symbol": "000001.SS",
                "source": "none",
                "delta": None,
            },
            "errors": [str(exc)],
            "refresh_seconds": cfg.refresh.quotes,
        }

    try:
        data = read_temps_cached()
        temps = temps_to_dict(data, refresh_seconds=cfg.refresh.sensors)
        temps_updated = temps["updated_at"]
    except Exception as exc:
        logger.exception("status temps failed: {}", exc)
        temps = {
            "cpu_c": None,
            "gpu_c": None,
            "gpu_vendor": None,
            "errors": [str(exc)],
            "refresh_seconds": cfg.refresh.sensors,
        }

    return {
        "usd_inr": quotes.get("usd_inr"),
        "usd_inr_delta": quotes.get("usd_inr_delta"),
        "silver_usd": quotes.get("silver_usd"),
        "silver_inr_per_kg": quotes.get("silver_inr_per_kg"),
        "silver_inr_per_kg_delta": quotes.get("silver_inr_per_kg_delta"),
        "silver_usd_per_oz": quotes.get("silver_usd_per_oz"),
        "gold_usd": quotes.get("gold_usd"),
        "gold_inr_per_kg": quotes.get("gold_inr_per_kg"),
        "gold_inr_per_10g": quotes.get("gold_inr_per_10g"),
        "gold_inr_per_10g_delta": quotes.get("gold_inr_per_10g_delta"),
        "gold_usd_per_oz": quotes.get("gold_usd_per_oz"),
        "commodities": quotes.get("commodities", []),
        "nifty_50": quotes.get("nifty_50"),
        "china_index": quotes.get("china_index"),
        "usd_inr_source": quotes.get("usd_inr_source"),
        "silver_source": quotes.get("silver_source"),
        "gold_source": quotes.get("gold_source"),
        "cpu_c": temps.get("cpu_c"),
        "gpu_c": temps.get("gpu_c"),
        "gpu_vendor": temps.get("gpu_vendor"),
        "errors": quotes.get("errors", []) + (temps.get("errors") or []),
        "quotes_updated_at": quotes_updated,
        "temps_updated_at": temps_updated,
        "refresh": {
            "quotes": cfg.refresh.quotes,
            "quotes_daily": cfg.refresh.quotes_daily,
            "sensors": cfg.refresh.sensors,
        },
        "updated_at": datetime.now(UTC).isoformat(),
    }


@app.get("/api/dashboard")
async def get_dashboard() -> dict:
    """Legacy combined endpoint; prefer /api/status or split polls."""
    return await get_status()
