"""Fetch precious metals, commodities, and USD/INR exchange rate."""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from time import monotonic
from typing import Any

import httpx
from loguru import logger

from ticker.paths import install_root

FRANKFURTER_URL = "https://api.frankfurter.dev/v1/latest?from=USD&to=INR"
YFINANCE_CHART_BASE = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
METALS_API_URL = "https://api.metals.live/v1/spot/silver"
TIMEOUT = 12.0
YFINANCE_HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; ticker/0.1)"}

# Fallback when all network sources fail (offline / blocked)
MOCK_USD_INR = 83.5
MOCK_SILVER_USD = 31.0
MOCK_GOLD_USD = 2650.0

# SI=F / GC=F and metals.live spot quotes are USD per troy ounce
TROY_OZ_PER_KG = 32.1507466
GRAMS_PER_TROY_OZ = 31.1034768
GOLD_GRAMS_DISPLAY = 10.0
SILVER_UNIT_TROY_OZ = "troy_oz"
SILVER_UNIT_KG = "kg"

# Yahoo futures symbols → display metadata (v1 hardcoded list)
COMMODITY_SPECS: tuple[dict[str, str], ...] = (
    {
        "id": "wti",
        "label": "WTI Crude",
        "symbol": "CL=F",
        "unit": "USD/bbl",
        "currency": "USD",
    },
)

GOLD_YFINANCE_SYMBOL = "GC=F"
SILVER_YFINANCE_SYMBOL = "SI=F"

# Equity indices (60s commodity cache). China: Shanghai Composite via 000001.SS
# (^SSEC returns 404 on Yahoo chart API). CSI 300 (000300.SS) is an alternative A-share benchmark.
NIFTY_YFINANCE_SYMBOL = "^NSEI"
CHINA_INDEX_YFINANCE_SYMBOL = "000001.SS"

INDEX_SPECS: tuple[dict[str, str], ...] = (
    {
        "id": "nifty_50",
        "name": "Nifty 50",
        "symbol": NIFTY_YFINANCE_SYMBOL,
    },
    {
        "id": "china_index",
        "name": "Shanghai",
        "symbol": CHINA_INDEX_YFINANCE_SYMBOL,
    },
)

_cache: QuoteSnapshot | None = None
_cache_at: float = 0.0
_ttl_seconds: float = 60.0

_daily_cache: QuoteSnapshot | None = None
_daily_cache_at: float = 0.0
_daily_cache_date: date | None = None
_daily_ttl_seconds: float = 86400.0

_daily_baseline_path = install_root() / "resources" / "quote_daily_baseline.json"


def set_quotes_ttl(seconds: int) -> None:
    global _ttl_seconds
    _ttl_seconds = float(max(1, seconds))
    logger.debug("quotes commodity TTL set to {}s", _ttl_seconds)


def set_daily_quotes_ttl(seconds: int) -> None:
    global _daily_ttl_seconds
    _daily_ttl_seconds = float(max(60, seconds))
    logger.debug("quotes daily TTL set to {}s", _daily_ttl_seconds)


@dataclass
class CommodityQuote:
    id: str
    label: str
    price: float | None
    unit: str
    currency: str
    symbol: str
    source: str = "none"


@dataclass
class IndexQuote:
    name: str
    value: float | None
    symbol: str
    source: str = "none"
    delta: float | None = None


@dataclass
class QuoteSnapshot:
    usd_inr: float | None
    silver_usd: float | None
    silver_inr_per_kg: float | None
    silver_usd_per_oz: float | None
    gold_usd: float | None
    gold_inr_per_kg: float | None
    gold_inr_per_10g: float | None
    gold_usd_per_oz: float | None
    usd_inr_source: str
    silver_source: str
    gold_source: str
    silver_unit: str
    usd_inr_delta: float | None = None
    gold_inr_per_10g_delta: float | None = None
    silver_inr_per_kg_delta: float | None = None
    commodities: list[CommodityQuote] = field(default_factory=list)
    nifty_50: IndexQuote | None = None
    china_index: IndexQuote | None = None
    errors: list[str] = field(default_factory=list)


def _display_values(snapshot: QuoteSnapshot) -> dict[str, float | None]:
    return {
        "usd_inr": snapshot.usd_inr,
        "gold_inr_per_10g": snapshot.gold_inr_per_10g,
        "silver_inr_per_kg": snapshot.silver_inr_per_kg,
    }


def _compute_deltas(
    current: dict[str, float | None],
    previous: dict[str, float | None],
) -> dict[str, float | None]:
    deltas: dict[str, float | None] = {}
    for key, cur in current.items():
        prev = previous.get(key)
        if cur is None or prev is None:
            deltas[key] = None
            continue
        deltas[key] = round(cur - prev, 4)
    return deltas


def _load_daily_baseline() -> dict[str, float | None]:
    if not _daily_baseline_path.is_file():
        return {}
    try:
        raw = json.loads(_daily_baseline_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return {}
        return {
            "usd_inr": float(raw["usd_inr"]) if raw.get("usd_inr") is not None else None,
            "gold_inr_per_10g": (
                float(raw["gold_inr_per_10g"])
                if raw.get("gold_inr_per_10g") is not None
                else None
            ),
            "silver_inr_per_kg": (
                float(raw["silver_inr_per_kg"])
                if raw.get("silver_inr_per_kg") is not None
                else None
            ),
        }
    except (OSError, TypeError, ValueError) as exc:
        logger.warning("daily quote baseline read failed: {}", exc)
        return {}


def _save_daily_baseline(values: dict[str, float | None]) -> None:
    payload: dict[str, Any] = {
        **values,
        "saved_at": datetime.now(UTC).isoformat(),
    }
    try:
        _daily_baseline_path.parent.mkdir(parents=True, exist_ok=True)
        _daily_baseline_path.write_text(
            json.dumps(payload, indent=2) + "\n",
            encoding="utf-8",
        )
    except OSError as exc:
        logger.warning("daily quote baseline write failed: {}", exc)


def _daily_refresh_due(now: float) -> bool:
    if _daily_cache is None:
        return True
    if _daily_cache_date is not None and _daily_cache_date != date.today():
        return True
    return (now - _daily_cache_at) >= _daily_ttl_seconds


def compute_metal_inr_per_kg(
    usd_spot: float | None,
    usd_inr: float | None,
    *,
    metal_unit: str = SILVER_UNIT_TROY_OZ,
) -> tuple[float | None, float | None]:
    """Return (inr_per_kg, usd_per_oz reference) for troy-oz or kg spot."""
    if usd_spot is None or usd_inr is None:
        return None, None
    try:
        if metal_unit == SILVER_UNIT_KG:
            inr_per_kg = usd_spot * usd_inr
            usd_per_oz = usd_spot / TROY_OZ_PER_KG
        else:
            usd_per_oz = usd_spot
            inr_per_kg = usd_spot * TROY_OZ_PER_KG * usd_inr
        return inr_per_kg, usd_per_oz
    except Exception as exc:
        logger.error("metal INR/kg conversion failed: {}", exc)
        return None, None


compute_silver_inr_per_kg = compute_metal_inr_per_kg


def compute_gold_inr_per_10g(
    gold_usd_per_oz: float | None,
    usd_inr: float | None,
    *,
    gold_inr_per_kg: float | None = None,
) -> float | None:
    """INR for 10 g gold from spot $/troy oz and FX, or from INR/kg."""
    if gold_inr_per_kg is not None:
        return gold_inr_per_kg * (GOLD_GRAMS_DISPLAY / 1000.0)
    if gold_usd_per_oz is None or usd_inr is None:
        return None
    try:
        troy_oz_10g = GOLD_GRAMS_DISPLAY / GRAMS_PER_TROY_OZ
        return gold_usd_per_oz * usd_inr * troy_oz_10g
    except Exception as exc:
        logger.error("gold INR/10g conversion failed: {}", exc)
        return None


async def fetch_usd_inr(client: httpx.AsyncClient) -> tuple[float | None, str, str | None]:
    try:
        resp = await client.get(FRANKFURTER_URL)
        resp.raise_for_status()
        data = resp.json()
        rate = data.get("rates", {}).get("INR")
        if rate is not None:
            return float(rate), "frankfurter", None
        return None, "none", "Frankfurter response missing INR rate"
    except Exception as exc:
        logger.warning("USD/INR fetch failed: {}", exc)
        return None, "none", str(exc)


async def fetch_yfinance_price(
    client: httpx.AsyncClient,
    symbol: str,
) -> tuple[float | None, str, str | None]:
    url = YFINANCE_CHART_BASE.format(symbol=symbol)
    try:
        resp = await client.get(url, headers=YFINANCE_HEADERS)
        resp.raise_for_status()
        result = resp.json().get("chart", {}).get("result", [])
        if not result:
            return None, "none", f"Yahoo chart empty for {symbol}"
        meta = result[0].get("meta", {})
        price = meta.get("regularMarketPrice") or meta.get("previousClose")
        if price is not None:
            return float(price), f"yfinance:{symbol}", None
        return None, "none", f"Yahoo chart missing price for {symbol}"
    except Exception as exc:
        logger.warning("Yahoo ({}) fetch failed: {}", symbol, exc)
        return None, "none", str(exc)


async def fetch_yfinance_batch(
    client: httpx.AsyncClient,
    symbols: list[str],
) -> dict[str, tuple[float | None, str, str | None]]:
    """Fetch multiple Yahoo symbols in parallel."""
    if not symbols:
        return {}

    tasks = [fetch_yfinance_price(client, sym) for sym in symbols]
    results = await asyncio.gather(*tasks)
    return dict(zip(symbols, results, strict=True))


async def fetch_yfinance_index(
    client: httpx.AsyncClient,
    symbol: str,
) -> tuple[float | None, float | None, str, str | None]:
    """Index price and intraday delta vs Yahoo previousClose."""
    url = YFINANCE_CHART_BASE.format(symbol=symbol)
    try:
        resp = await client.get(url, headers=YFINANCE_HEADERS)
        resp.raise_for_status()
        result = resp.json().get("chart", {}).get("result", [])
        if not result:
            return None, None, "none", f"Yahoo chart empty for {symbol}"
        meta = result[0].get("meta", {})
        price = meta.get("regularMarketPrice") or meta.get("previousClose")
        if price is None:
            return None, None, "none", f"Yahoo chart missing price for {symbol}"
        value = float(price)
        delta: float | None = None
        prev = meta.get("previousClose")
        if prev is not None:
            try:
                delta = round(value - float(prev), 2)
            except (TypeError, ValueError):
                delta = None
        return value, delta, f"yfinance:{symbol}", None
    except Exception as exc:
        logger.warning("Yahoo index ({}) fetch failed: {}", symbol, exc)
        return None, None, "none", str(exc)


async def fetch_silver_metals_live(client: httpx.AsyncClient) -> tuple[float | None, str, str | None]:
    try:
        resp = await client.get(METALS_API_URL)
        resp.raise_for_status()
        data = resp.json()
        if isinstance(data, list) and data:
            spot = data[0].get("price") if isinstance(data[0], dict) else None
            if spot is not None:
                return float(spot), "metals.live", None
        if isinstance(data, dict) and "price" in data:
            return float(data["price"]), "metals.live", None
        return None, "none", "metals.live unexpected shape"
    except Exception as exc:
        logger.warning("Silver (metals.live) fetch failed: {}", exc)
        return None, "none", str(exc)


def _commodity_from_batch(
    spec: dict[str, str],
    batch: dict[str, tuple[float | None, str, str | None]],
    errors: list[str],
) -> CommodityQuote:
    symbol = spec["symbol"]
    price, source, err = batch.get(symbol, (None, "none", f"missing batch entry for {symbol}"))
    if err:
        errors.append(f"{spec['id']}_yfinance: {err}")
    return CommodityQuote(
        id=spec["id"],
        label=spec["label"],
        price=price,
        unit=spec["unit"],
        currency=spec["currency"],
        symbol=symbol,
        source=source,
    )


def _snapshot_from_daily_raw(
    *,
    usd_inr: float | None,
    silver_usd: float | None,
    gold_usd: float | None,
    usd_inr_source: str,
    silver_source: str,
    gold_source: str,
    errors: list[str],
    deltas: dict[str, float | None] | None = None,
) -> QuoteSnapshot:
    silver_inr_per_kg, silver_usd_per_oz = compute_metal_inr_per_kg(
        silver_usd,
        usd_inr,
        metal_unit=SILVER_UNIT_TROY_OZ,
    )
    gold_inr_per_kg, gold_usd_per_oz = compute_metal_inr_per_kg(
        gold_usd,
        usd_inr,
        metal_unit=SILVER_UNIT_TROY_OZ,
    )
    gold_inr_per_10g = compute_gold_inr_per_10g(
        gold_usd_per_oz,
        usd_inr,
        gold_inr_per_kg=gold_inr_per_kg,
    )
    delta_map = deltas or {}
    return QuoteSnapshot(
        usd_inr=usd_inr,
        silver_usd=silver_usd,
        silver_inr_per_kg=silver_inr_per_kg,
        silver_usd_per_oz=silver_usd_per_oz,
        gold_usd=gold_usd,
        gold_inr_per_kg=gold_inr_per_kg,
        gold_inr_per_10g=gold_inr_per_10g,
        gold_usd_per_oz=gold_usd_per_oz,
        usd_inr_source=usd_inr_source,
        silver_source=silver_source,
        gold_source=gold_source,
        silver_unit=SILVER_UNIT_TROY_OZ,
        usd_inr_delta=delta_map.get("usd_inr"),
        gold_inr_per_10g_delta=delta_map.get("gold_inr_per_10g"),
        silver_inr_per_kg_delta=delta_map.get("silver_inr_per_kg"),
        errors=errors,
    )


async def fetch_daily_quotes(*, use_mock_on_failure: bool = True) -> QuoteSnapshot:
    """Fetch USD/INR, gold, and silver (daily cadence)."""
    errors: list[str] = []
    usd_inr: float | None = None
    silver_usd: float | None = None
    gold_usd: float | None = None
    usd_inr_source = "none"
    silver_source = "none"
    gold_source = "none"

    yahoo_symbols = [GOLD_YFINANCE_SYMBOL, SILVER_YFINANCE_SYMBOL]

    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        rate, usd_inr_source, err = await fetch_usd_inr(client)
        if err:
            errors.append(f"usd_inr: {err}")
        usd_inr = rate

        batch = await fetch_yfinance_batch(client, yahoo_symbols)

        gold_price, gold_source, gold_err = batch.get(
            GOLD_YFINANCE_SYMBOL, (None, "none", None)
        )
        if gold_err:
            errors.append(f"gold_yfinance: {gold_err}")
        gold_usd = gold_price

        silver_price, silver_source, silver_err = batch.get(
            SILVER_YFINANCE_SYMBOL, (None, "none", None)
        )
        if silver_err:
            errors.append(f"silver_yfinance: {silver_err}")
        if silver_price is None:
            price, silver_source, err2 = await fetch_silver_metals_live(client)
            if err2:
                errors.append(f"silver_metals: {err2}")
            silver_usd = price
        else:
            silver_usd = silver_price

    if use_mock_on_failure:
        if usd_inr is None:
            usd_inr = MOCK_USD_INR
            usd_inr_source = "mock"
            errors.append("usd_inr: using mock fallback")
        if silver_usd is None:
            silver_usd = MOCK_SILVER_USD
            silver_source = "mock"
            errors.append("silver: using mock fallback")
        if gold_usd is None:
            gold_usd = MOCK_GOLD_USD
            gold_source = "mock"
            errors.append("gold: using mock fallback")

    snapshot = _snapshot_from_daily_raw(
        usd_inr=usd_inr,
        silver_usd=silver_usd,
        gold_usd=gold_usd,
        usd_inr_source=usd_inr_source,
        silver_source=silver_source,
        gold_source=gold_source,
        errors=errors,
    )
    previous = _load_daily_baseline()
    if previous:
        deltas = _compute_deltas(_display_values(snapshot), previous)
        snapshot = _snapshot_from_daily_raw(
            usd_inr=usd_inr,
            silver_usd=silver_usd,
            gold_usd=gold_usd,
            usd_inr_source=usd_inr_source,
            silver_source=silver_source,
            gold_source=gold_source,
            errors=errors,
            deltas=deltas,
        )
    _save_daily_baseline(_display_values(snapshot))
    return snapshot


async def fetch_commodity_quotes() -> tuple[list[CommodityQuote], list[str]]:
    errors: list[str] = []
    yahoo_symbols = [spec["symbol"] for spec in COMMODITY_SPECS]
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        batch = await fetch_yfinance_batch(client, yahoo_symbols)
    commodities = [
        _commodity_from_batch(spec, batch, errors) for spec in COMMODITY_SPECS
    ]
    return commodities, errors


def _index_from_fetch(
    spec: dict[str, str],
    value: float | None,
    delta: float | None,
    source: str,
    err: str | None,
    errors: list[str],
) -> IndexQuote:
    if err:
        errors.append(f"{spec['id']}_yfinance: {err}")
    return IndexQuote(
        name=spec["name"],
        value=value,
        symbol=spec["symbol"],
        source=source,
        delta=delta,
    )


async def fetch_index_quotes() -> tuple[dict[str, IndexQuote], list[str]]:
    errors: list[str] = []
    out: dict[str, IndexQuote] = {}
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        tasks = [
            fetch_yfinance_index(client, spec["symbol"]) for spec in INDEX_SPECS
        ]
        results = await asyncio.gather(*tasks)
    for spec, (value, delta, source, err) in zip(INDEX_SPECS, results, strict=True):
        out[spec["id"]] = _index_from_fetch(spec, value, delta, source, err, errors)
    return out, errors


def _snapshot_indices(indices: dict[str, IndexQuote]) -> tuple[IndexQuote | None, IndexQuote | None]:
    return indices.get("nifty_50"), indices.get("china_index")


async def fetch_quotes(*, use_mock_on_failure: bool = True) -> QuoteSnapshot:
    """Full snapshot: daily symbols + commodities + indices (uncached)."""
    daily = await fetch_daily_quotes(use_mock_on_failure=use_mock_on_failure)
    commodities, commodity_errors = await fetch_commodity_quotes()
    indices, index_errors = await fetch_index_quotes()
    nifty, china = _snapshot_indices(indices)
    return QuoteSnapshot(
        usd_inr=daily.usd_inr,
        silver_usd=daily.silver_usd,
        silver_inr_per_kg=daily.silver_inr_per_kg,
        silver_usd_per_oz=daily.silver_usd_per_oz,
        gold_usd=daily.gold_usd,
        gold_inr_per_kg=daily.gold_inr_per_kg,
        gold_inr_per_10g=daily.gold_inr_per_10g,
        gold_usd_per_oz=daily.gold_usd_per_oz,
        usd_inr_source=daily.usd_inr_source,
        silver_source=daily.silver_source,
        gold_source=daily.gold_source,
        silver_unit=daily.silver_unit,
        usd_inr_delta=daily.usd_inr_delta,
        gold_inr_per_10g_delta=daily.gold_inr_per_10g_delta,
        silver_inr_per_kg_delta=daily.silver_inr_per_kg_delta,
        commodities=commodities,
        nifty_50=nifty,
        china_index=china,
        errors=daily.errors + commodity_errors + index_errors,
    )


_commodity_cache: list[CommodityQuote] = []
_commodity_errors: list[str] = []
_commodity_cache_at: float = 0.0

_index_cache: dict[str, IndexQuote] = {}
_index_errors: list[str] = []
_index_cache_at: float = 0.0


async def _get_daily_cached(*, use_mock_on_failure: bool = True) -> QuoteSnapshot:
    global _daily_cache, _daily_cache_at, _daily_cache_date

    now = monotonic()
    if not _daily_refresh_due(now):
        logger.debug(
            "daily quotes cache hit (age {:.1f}s / ttl {}s)",
            now - _daily_cache_at,
            _daily_ttl_seconds,
        )
        return _daily_cache  # type: ignore[return-value]

    snapshot = await fetch_daily_quotes(use_mock_on_failure=use_mock_on_failure)
    _daily_cache = snapshot
    _daily_cache_at = now
    _daily_cache_date = date.today()
    return snapshot


async def _get_commodities_cached() -> tuple[list[CommodityQuote], list[str]]:
    global _commodity_cache, _commodity_errors, _commodity_cache_at

    now = monotonic()
    if _commodity_cache and (now - _commodity_cache_at) < _ttl_seconds:
        logger.debug(
            "commodity quotes cache hit (age {:.1f}s / ttl {}s)",
            now - _commodity_cache_at,
            _ttl_seconds,
        )
        return _commodity_cache, _commodity_errors

    commodities, errors = await fetch_commodity_quotes()
    _commodity_cache = commodities
    _commodity_errors = errors
    _commodity_cache_at = now
    return commodities, errors


async def _get_indices_cached() -> tuple[dict[str, IndexQuote], list[str]]:
    global _index_cache, _index_errors, _index_cache_at

    now = monotonic()
    if _index_cache and (now - _index_cache_at) < _ttl_seconds:
        logger.debug(
            "index quotes cache hit (age {:.1f}s / ttl {}s)",
            now - _index_cache_at,
            _ttl_seconds,
        )
        return _index_cache, _index_errors

    indices, errors = await fetch_index_quotes()
    if any(q.value is not None for q in indices.values()):
        _index_cache = indices
        _index_errors = errors
        _index_cache_at = now
    elif _index_cache and errors:
        logger.warning("index quotes fetch failed; serving stale cache")
        return _index_cache, errors
    else:
        _index_cache = indices
        _index_errors = errors
        _index_cache_at = now
    return indices, errors


def _merge_snapshots(
    daily: QuoteSnapshot,
    commodities: list[CommodityQuote],
    indices: dict[str, IndexQuote],
    errors: list[str],
) -> QuoteSnapshot:
    nifty, china = _snapshot_indices(indices)
    return QuoteSnapshot(
        usd_inr=daily.usd_inr,
        silver_usd=daily.silver_usd,
        silver_inr_per_kg=daily.silver_inr_per_kg,
        silver_usd_per_oz=daily.silver_usd_per_oz,
        gold_usd=daily.gold_usd,
        gold_inr_per_kg=daily.gold_inr_per_kg,
        gold_inr_per_10g=daily.gold_inr_per_10g,
        gold_usd_per_oz=daily.gold_usd_per_oz,
        usd_inr_source=daily.usd_inr_source,
        silver_source=daily.silver_source,
        gold_source=daily.gold_source,
        silver_unit=daily.silver_unit,
        usd_inr_delta=daily.usd_inr_delta,
        gold_inr_per_10g_delta=daily.gold_inr_per_10g_delta,
        silver_inr_per_kg_delta=daily.silver_inr_per_kg_delta,
        commodities=commodities,
        nifty_50=nifty,
        china_index=china,
        errors=daily.errors + errors,
    )


async def fetch_quotes_cached(*, use_mock_on_failure: bool = True) -> QuoteSnapshot:
    """Daily symbols refresh at quotes_daily TTL; commodities/indices at quotes TTL."""
    global _cache, _cache_at

    daily = await _get_daily_cached(use_mock_on_failure=use_mock_on_failure)
    commodities, commodity_errors = await _get_commodities_cached()
    indices, index_errors = await _get_indices_cached()
    snapshot = _merge_snapshots(
        daily, commodities, indices, commodity_errors + index_errors
    )
    _cache = snapshot
    _cache_at = monotonic()
    return snapshot


def _commodity_to_dict(c: CommodityQuote) -> dict:
    return {
        "id": c.id,
        "label": c.label,
        "price": c.price,
        "unit": c.unit,
        "currency": c.currency,
        "symbol": c.symbol,
        "source": c.source,
    }


def _index_to_dict(q: IndexQuote | None, *, fallback_name: str, fallback_symbol: str) -> dict:
    if q is None:
        return {
            "name": fallback_name,
            "value": None,
            "symbol": fallback_symbol,
            "source": "none",
            "delta": None,
        }
    return {
        "name": q.name,
        "value": q.value,
        "symbol": q.symbol,
        "source": q.source,
        "delta": q.delta,
    }


def quote_snapshot_to_dict(
    snapshot: QuoteSnapshot,
    *,
    refresh_seconds: int | None = None,
    daily_refresh_seconds: int | None = None,
) -> dict:
    payload = {
        "usd_inr": snapshot.usd_inr,
        "usd_inr_delta": snapshot.usd_inr_delta,
        "silver_usd": snapshot.silver_usd,
        "silver_inr_per_kg": snapshot.silver_inr_per_kg,
        "silver_inr_per_kg_delta": snapshot.silver_inr_per_kg_delta,
        "silver_usd_per_oz": snapshot.silver_usd_per_oz,
        "gold_usd": snapshot.gold_usd,
        "gold_inr_per_kg": snapshot.gold_inr_per_kg,
        "gold_inr_per_10g": snapshot.gold_inr_per_10g,
        "gold_inr_per_10g_delta": snapshot.gold_inr_per_10g_delta,
        "gold_usd_per_oz": snapshot.gold_usd_per_oz,
        "usd_inr_source": snapshot.usd_inr_source,
        "silver_source": snapshot.silver_source,
        "gold_source": snapshot.gold_source,
        "silver_unit": snapshot.silver_unit,
        "commodities": [_commodity_to_dict(c) for c in snapshot.commodities],
        "nifty_50": _index_to_dict(
            snapshot.nifty_50,
            fallback_name="Nifty 50",
            fallback_symbol=NIFTY_YFINANCE_SYMBOL,
        ),
        "china_index": _index_to_dict(
            snapshot.china_index,
            fallback_name="Shanghai",
            fallback_symbol=CHINA_INDEX_YFINANCE_SYMBOL,
        ),
        "errors": snapshot.errors,
        "updated_at": datetime.now(UTC).isoformat(),
    }
    if refresh_seconds is not None:
        payload["refresh_seconds"] = refresh_seconds
    if daily_refresh_seconds is not None:
        payload["daily_refresh_seconds"] = daily_refresh_seconds
    return payload
