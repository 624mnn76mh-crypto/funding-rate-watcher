"""Public funding-rate adapters for Binance, OKX, and Hyperliquid."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from typing import Any, Callable

from funding_watcher.annualize import annualised_percent, interval_hours_from_ms
from funding_watcher.http import HttpResult, get_json, post_json

BINANCE_PRIMARY = "https://fapi.binance.com/fapi/v1/premiumIndex"
BINANCE_FALLBACK = "https://www.binance.com/fapi/v1/premiumIndex"
BINANCE_FUNDING_INFO_PRIMARY = "https://fapi.binance.com/fapi/v1/fundingInfo"
BINANCE_FUNDING_INFO_FALLBACK = "https://www.binance.com/fapi/v1/fundingInfo"

OKX_FUNDING_URL = "https://www.okx.com/api/v5/public/funding-rate"
OKX_TICKERS = "https://www.okx.com/api/v5/market/tickers?instType=SWAP"

HYPERLIQUID_INFO_URL = "https://api.hyperliquid.xyz/info"

DEFAULT_OKX_SYMBOLS = [
    "BTC-USDT-SWAP",
    "ETH-USDT-SWAP",
    "SOL-USDT-SWAP",
    "XRP-USDT-SWAP",
    "DOGE-USDT-SWAP",
    "BNB-USDT-SWAP",
    "ADA-USDT-SWAP",
    "AVAX-USDT-SWAP",
    "LINK-USDT-SWAP",
    "SUI-USDT-SWAP",
    "APT-USDT-SWAP",
    "LTC-USDT-SWAP",
    "BCH-USDT-SWAP",
    "ARB-USDT-SWAP",
    "OP-USDT-SWAP",
    "NEAR-USDT-SWAP",
    "TRX-USDT-SWAP",
    "PEPE-USDT-SWAP",
    "WIF-USDT-SWAP",
    "TON-USDT-SWAP",
]


@dataclass
class FundingRow:
    exchange: str
    symbol: str
    coin: str
    rate: float  # per-period decimal, e.g. 0.0001
    interval_hours: float
    annualised_pct: float
    mark_price: float | None = None
    next_funding_time_ms: int | None = None
    flag: str = ""  # "cash-and-carry", "reverse cash-and-carry", or ""
    source_url: str = ""


@dataclass
class ExchangeResult:
    name: str
    ok: bool
    rows: list[FundingRow] = field(default_factory=list)
    error: str = ""
    source_url: str = ""


# --- Binance -----------------------------------------------------------------

def fetch_binance(
    timeout: float = 20.0,
    quote: str = "USDT",
    getter: Callable[..., HttpResult] | None = None,
) -> ExchangeResult:
    """Fetch USDT-M premium index. fapi.binance.com is often geo-blocked; fall back."""
    fetch = getter or get_json
    index = _first_ok(
        fetch,
        [BINANCE_PRIMARY, BINANCE_FALLBACK],
        timeout,
    )
    if not index.ok:
        return ExchangeResult(
            name="binance",
            ok=False,
            error=index.error or "Binance premiumIndex unavailable",
            source_url=index.url or BINANCE_PRIMARY,
        )
    if not isinstance(index.data, list):
        return ExchangeResult(name="binance", ok=False, error="unexpected Binance premiumIndex shape", source_url=index.url)

    info = _first_ok(fetch, [BINANCE_FUNDING_INFO_PRIMARY, BINANCE_FUNDING_INFO_FALLBACK], timeout)
    intervals: dict[str, float] = {}
    if info.ok and isinstance(info.data, list):
        for item in info.data:
            try:
                intervals[str(item["symbol"])] = float(item["fundingIntervalHours"])
            except (KeyError, TypeError, ValueError):
                continue

    rows: list[FundingRow] = []
    suffix = quote.upper()
    for item in index.data:
        symbol = str(item.get("symbol") or "")
        if not symbol.endswith(suffix):
            continue
        # Skip dated delivery-style symbols like BTCUSDT_250328.
        if "_" in symbol:
            continue
        try:
            rate = float(item.get("lastFundingRate") or 0.0)
        except (TypeError, ValueError):
            continue
        hours = intervals.get(symbol, 8.0)
        mark = _maybe_float(item.get("markPrice"))
        next_ts = _maybe_int(item.get("nextFundingTime"))
        rows.append(
            FundingRow(
                exchange="binance",
                symbol=symbol,
                coin=_coin_from_symbol(symbol, suffix),
                rate=rate,
                interval_hours=hours,
                annualised_pct=annualised_percent(rate, hours),
                mark_price=mark,
                next_funding_time_ms=next_ts,
                source_url=index.url,
            )
        )
    return ExchangeResult(name="binance", ok=True, rows=rows, source_url=index.url)


def _first_ok(getter: Callable[..., HttpResult], urls: list[str], timeout: float) -> HttpResult:
    last = HttpResult(ok=False, error="no URLs given")
    for url in urls:
        last = getter(url, timeout=timeout)
        if last.ok:
            return last
    return last


# --- OKX ---------------------------------------------------------------------

def fetch_okx(
    timeout: float = 20.0,
    symbols: list[str] | None = None,
    top: int | None = None,
    getter: Callable[..., HttpResult] | None = None,
    workers: int = 8,
) -> ExchangeResult:
    """OKX only returns a funding rate per instId, so we request a shortlist."""
    fetch = getter or get_json
    inst_ids = list(symbols) if symbols else list(DEFAULT_OKX_SYMBOLS)
    if top:
        tickers = fetch(OKX_TICKERS, timeout=timeout)
        if tickers.ok:
            ranked = _okx_top_usdt(tickers.data, top)
            if ranked:
                inst_ids = ranked
        # If tickers fail, fall through to the default/shortlist rather than aborting.

    rows: list[FundingRow] = []
    errors: list[str] = []

    def one(inst_id: str) -> HttpResult:
        return fetch(f"{OKX_FUNDING_URL}?instId={inst_id}", timeout=timeout)

    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        futures = {pool.submit(one, inst_id): inst_id for inst_id in inst_ids}
        for fut in as_completed(futures):
            inst_id = futures[fut]
            try:
                result = fut.result()
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{inst_id}: {exc}")
                continue
            parsed = _parse_okx_funding(result, inst_id)
            if isinstance(parsed, FundingRow):
                rows.append(parsed)
            elif parsed:
                errors.append(str(parsed))

    if not rows:
        detail = "; ".join(errors[:5]) if errors else "no funding rows returned"
        return ExchangeResult(name="okx", ok=False, error=f"OKX funding unavailable: {detail}", source_url=OKX_FUNDING_URL)
    # Partial success still counts as ok, with errors left for the caller if needed.
    extra = f" ({len(errors)} symbol errors)" if errors else ""
    return ExchangeResult(name="okx", ok=True, rows=rows, error=extra.strip(), source_url=OKX_FUNDING_URL)


def _okx_top_usdt(payload: Any, top: int) -> list[str]:
    data = payload.get("data") if isinstance(payload, dict) else payload
    if not isinstance(data, list):
        return []
    scored: list[tuple[float, str]] = []
    for item in data:
        inst = str(item.get("instId") or "")
        if not inst.endswith("-USDT-SWAP"):
            continue
        vol = _maybe_float(item.get("volCcy24h")) or 0.0
        scored.append((vol, inst))
    scored.sort(reverse=True)
    return [inst for _, inst in scored[:top]]


def _parse_okx_funding(result: HttpResult, inst_id: str) -> FundingRow | str:
    if not result.ok:
        return f"{inst_id}: {result.error}"
    payload = result.data
    data = payload.get("data") if isinstance(payload, dict) else None
    if not data:
        msg = ""
        if isinstance(payload, dict):
            msg = payload.get("msg") or payload.get("code") or ""
        return f"{inst_id}: empty funding data{(' (' + str(msg) + ')') if msg else ''}"
    item = data[0]
    try:
        rate = float(item.get("fundingRate") or 0.0)
    except (TypeError, ValueError):
        return f"{inst_id}: bad fundingRate"
    hours = interval_hours_from_ms(
        _maybe_float(item.get("nextFundingTime")) - _maybe_float(item.get("fundingTime"))
        if item.get("nextFundingTime") and item.get("fundingTime")
        else 8 * 3_600_000,
        default=8.0,
    )
    coin = inst_id.replace("-USDT-SWAP", "").replace("-USD-SWAP", "")
    return FundingRow(
        exchange="okx",
        symbol=inst_id,
        coin=coin,
        rate=rate,
        interval_hours=hours,
        annualised_pct=annualised_percent(rate, hours),
        next_funding_time_ms=_maybe_int(item.get("nextFundingTime") or item.get("fundingTime")),
        source_url=result.url,
    )


# --- Hyperliquid -------------------------------------------------------------

def fetch_hyperliquid(
    timeout: float = 20.0,
    poster: Callable[..., HttpResult] | None = None,
) -> ExchangeResult:
    """Funding on Hyperliquid is hourly; `funding` on asset ctxs is that hourly rate."""
    send = poster or post_json
    result = send(HYPERLIQUID_INFO_URL, {"type": "metaAndAssetCtxs"}, timeout=timeout)
    if not result.ok:
        return ExchangeResult(
            name="hyperliquid",
            ok=False,
            error=result.error or "Hyperliquid info endpoint unavailable",
            source_url=HYPERLIQUID_INFO_URL,
        )
    data = result.data
    if not (isinstance(data, list) and len(data) >= 2 and isinstance(data[0], dict)):
        return ExchangeResult(name="hyperliquid", ok=False, error="unexpected Hyperliquid metaAndAssetCtxs shape", source_url=HYPERLIQUID_INFO_URL)
    universe = data[0].get("universe") or []
    ctxs = data[1]
    if not isinstance(universe, list) or not isinstance(ctxs, list):
        return ExchangeResult(name="hyperliquid", ok=False, error="Hyperliquid universe/ctxs missing", source_url=HYPERLIQUID_INFO_URL)

    rows: list[FundingRow] = []
    for asset, ctx in zip(universe, ctxs):
        if not isinstance(asset, dict) or not isinstance(ctx, dict):
            continue
        if asset.get("isDelisted"):
            continue
        name = str(asset.get("name") or "")
        if not name:
            continue
        try:
            rate = float(ctx.get("funding") or 0.0)
        except (TypeError, ValueError):
            continue
        hours = 1.0
        rows.append(
            FundingRow(
                exchange="hyperliquid",
                symbol=f"{name}-USD",
                coin=name,
                rate=rate,
                interval_hours=hours,
                annualised_pct=annualised_percent(rate, hours),
                mark_price=_maybe_float(ctx.get("markPx")),
                source_url=HYPERLIQUID_INFO_URL,
            )
        )
    return ExchangeResult(name="hyperliquid", ok=True, rows=rows, source_url=HYPERLIQUID_INFO_URL)


def fetch_all(
    exchanges: list[str] | None = None,
    timeout: float = 20.0,
    okx_top: int | None = 40,
    okx_symbols: list[str] | None = None,
    getter: Callable[..., HttpResult] | None = None,
    poster: Callable[..., HttpResult] | None = None,
) -> list[ExchangeResult]:
    wanted = [e.strip().lower() for e in (exchanges or ["binance", "okx", "hyperliquid"])]
    results: list[ExchangeResult] = []
    for name in wanted:
        if name == "binance":
            results.append(fetch_binance(timeout=timeout, getter=getter))
        elif name == "okx":
            results.append(
                fetch_okx(
                    timeout=timeout,
                    symbols=okx_symbols,
                    top=None if okx_symbols else okx_top,
                    getter=getter,
                )
            )
        elif name in {"hyperliquid", "hl"}:
            results.append(fetch_hyperliquid(timeout=timeout, poster=poster))
        else:
            results.append(ExchangeResult(name=name, ok=False, error=f"unknown exchange: {name}"))
    return results


def flag_rows(rows: list[FundingRow], threshold_pct: float) -> list[FundingRow]:
    for row in rows:
        if row.annualised_pct >= threshold_pct:
            row.flag = "cash-and-carry"
        elif row.annualised_pct <= -threshold_pct:
            row.flag = "reverse cash-and-carry"
        else:
            row.flag = ""
    return rows


def _maybe_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _maybe_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _coin_from_symbol(symbol: str, quote: str) -> str:
    if symbol.endswith(quote):
        return symbol[: -len(quote)]
    return symbol
