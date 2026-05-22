"""Format quote/temp values for Qt cards."""

from __future__ import annotations

from typing import Literal

DeltaTone = Literal["up", "down", "flat", "none"]


def fmt_num(n: float | None, digits: int = 2) -> str:
    if n is None:
        return "—"
    try:
        if n != n:  # NaN
            return "—"
    except TypeError:
        return "—"
    return f"{n:.{digits}f}"


def fmt_inr_per_kg(n: float | None) -> str:
    if n is None or n != n:
        return "—"
    return f"₹{n:,.0f}"


def fmt_inr_per_10g(n: float | None) -> str:
    return fmt_inr_per_kg(n)


def _fmt_signed_delta(
    delta: float | None,
    *,
    flat_threshold: float,
    flat_label: str,
    format_abs,
) -> tuple[str, DeltaTone]:
    if delta is None or delta != delta:
        return "—", "none"
    if abs(delta) < flat_threshold:
        return flat_label, "flat"
    sign = "+" if delta > 0 else "−"
    tone: DeltaTone = "up" if delta > 0 else "down"
    return f"{sign}{format_abs(abs(delta))}", tone


def fmt_temp_delta(delta: float | None) -> tuple[str, DeltaTone]:
    return _fmt_signed_delta(
        delta,
        flat_threshold=0.05,
        flat_label="±0.0°",
        format_abs=lambda n: f"{n:.1f}°",
    )


def fmt_quote_delta(
    delta: float | None,
    *,
    digits: int = 0,
    prefix: str = "",
    flat_threshold: float | None = None,
) -> tuple[str, DeltaTone]:
    if flat_threshold is None:
        flat_threshold = 0.005 if digits > 0 else 1.0
    flat_label = (
        f"±0.{'0' * (digits - 1)}"
        if digits > 0
        else (f"±{prefix}0" if prefix else "±0")
    )
    return _fmt_signed_delta(
        delta,
        flat_threshold=flat_threshold,
        flat_label=flat_label,
        format_abs=lambda n: f"{prefix}{n:.{digits}f}",
    )


def fmt_index_value(value: float | None) -> str:
    if value is None or value != value:
        return "—"
    return f"{value:,.2f}"


def fmt_commodity_price(
    price: float | None,
    unit: str | None = None,
    currency: str = "USD",
) -> str:
    if price is None or price != price:
        return "—"
    if unit == "¢/bu":
        return fmt_num(price, 2)
    sym = "₹" if currency == "INR" else "$"
    digits = 4 if unit == "USD/lb" else 3 if unit == "USD/MMBtu" else 2
    return f"{sym}{price:,.{digits}f}"


DELTA_COLOR: dict[DeltaTone, str] = {
    "up": "#f7768e",
    "down": "#9ece6a",
    "flat": "#565f89",
    "none": "#565f89",
}
