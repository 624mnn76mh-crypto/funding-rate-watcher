"""Convert a periodic funding rate into an annualised percentage."""

from __future__ import annotations

HOURS_PER_YEAR = 365 * 24


def annualised_percent(rate: float, interval_hours: float) -> float:
    """Return APY-style percent from a per-period decimal rate.

    A rate of 0.0001 (0.01%) every 8 hours annualises to 0.0001 * (365*24/8) * 100
    = 10.95%. This ignores compounding, which is the usual quote for funding.
    """
    if interval_hours <= 0:
        raise ValueError("interval_hours must be positive")
    periods = HOURS_PER_YEAR / interval_hours
    return rate * periods * 100.0


def interval_hours_from_ms(period_ms: float, default: float = 8.0) -> float:
    """Infer a funding interval from a millisecond span (e.g. next - current)."""
    if period_ms is None or period_ms <= 0:
        return default
    hours = period_ms / 3_600_000.0
    # Snap common intervals so 7.99h still reads as 8h.
    for candidate in (1.0, 2.0, 4.0, 8.0):
        if abs(hours - candidate) < 0.25:
            return candidate
    return hours
