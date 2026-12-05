from funding_watcher.annualize import annualised_percent
from funding_watcher.exchanges import (
    BINANCE_FALLBACK,
    BINANCE_FUNDING_INFO_FALLBACK,
    BINANCE_FUNDING_INFO_PRIMARY,
    BINANCE_PRIMARY,
    fetch_all,
    fetch_binance,
    fetch_hyperliquid,
    fetch_okx,
    flag_rows,
)
from funding_watcher.http import HttpResult
from tests.conftest import load_fixture


def binance_getter(block_primary: bool = True):
    def getter(url, timeout=20.0, headers=None):
        if url in (BINANCE_PRIMARY, BINANCE_FUNDING_INFO_PRIMARY) and block_primary:
            return HttpResult(ok=False, error=f"HTTP 403 from {url}", status=403, url=url)
        if url in (BINANCE_PRIMARY, BINANCE_FALLBACK) or url.endswith("premiumIndex"):
            return HttpResult(ok=True, data=load_fixture("binance_premium_index.json"), status=200, url=url)
        if url in (BINANCE_FUNDING_INFO_PRIMARY, BINANCE_FUNDING_INFO_FALLBACK) or url.endswith("fundingInfo"):
            return HttpResult(ok=True, data=load_fixture("binance_funding_info.json"), status=200, url=url)
        return HttpResult(ok=False, error=f"unexpected url {url}", url=url)

    return getter


def test_binance_falls_back_and_uses_interval_hours():
    result = fetch_binance(getter=binance_getter(block_primary=True))
    assert result.ok
    assert result.source_url == BINANCE_FALLBACK
    symbols = {r.symbol: r for r in result.rows}
    assert "BTCUSDT_250328" not in symbols
    assert "BTCUSDC" not in symbols
    btc = symbols["BTCUSDT"]
    assert btc.interval_hours == 8
    assert btc.annualised_pct == annualised_percent(0.00007637, 8)
    fight = symbols["FIGHTUSDT"]
    assert fight.interval_hours == 4
    assert fight.annualised_pct == annualised_percent(0.00194479, 4)
    assert fight.annualised_pct > 15


def test_binance_total_failure_is_graceful():
    def getter(url, timeout=20.0, headers=None):
        return HttpResult(ok=False, error=f"HTTP 403 from {url}", status=403, url=url)

    result = fetch_binance(getter=getter)
    assert not result.ok
    assert "403" in result.error
    assert result.rows == []


def test_okx_parses_interval_and_skips_missing_instruments():
    def getter(url, timeout=20.0, headers=None):
        if "tickers" in url:
            return HttpResult(ok=True, data=load_fixture("okx_tickers.json"), status=200, url=url)
        if "instId=BTC-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_btc.json"), status=200, url=url)
        if "instId=FIGHT-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_fight.json"), status=200, url=url)
        if "instId=ETH-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_empty.json"), status=200, url=url)
        return HttpResult(ok=False, error=f"HTTP 400 from {url}", status=400, url=url)

    result = fetch_okx(getter=getter, symbols=["BTC-USDT-SWAP", "ETH-USDT-SWAP", "FIGHT-USDT-SWAP"])
    assert result.ok
    coins = {r.coin: r for r in result.rows}
    assert "BTC" in coins
    assert coins["BTC"].interval_hours == 8
    assert "FIGHT" in coins
    assert "ETH" not in coins


def test_okx_top_uses_usdt_volume_not_inverse():
    seen: list[str] = []

    def getter(url, timeout=20.0, headers=None):
        seen.append(url)
        if "tickers" in url:
            return HttpResult(ok=True, data=load_fixture("okx_tickers.json"), status=200, url=url)
        if "instId=FIGHT-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_fight.json"), status=200, url=url)
        if "instId=BTC-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_btc.json"), status=200, url=url)
        return HttpResult(ok=True, data=load_fixture("okx_empty.json"), status=200, url=url)

    result = fetch_okx(getter=getter, top=2, symbols=None)
    assert result.ok
    inst_queries = [u for u in seen if "funding-rate?instId=" in u]
    assert any("FIGHT-USDT-SWAP" in u for u in inst_queries)
    assert any("BTC-USDT-SWAP" in u for u in inst_queries)
    assert not any("BTC-USD-SWAP" in u for u in inst_queries)


def test_hyperliquid_hourly_and_skips_delisted():
    def poster(url, payload, timeout=20.0, headers=None):
        assert payload == {"type": "metaAndAssetCtxs"}
        return HttpResult(ok=True, data=load_fixture("hyperliquid.json"), status=200, url=url)

    result = fetch_hyperliquid(poster=poster)
    assert result.ok
    coins = {r.coin: r for r in result.rows}
    assert "OLD" not in coins
    assert coins["BTC"].interval_hours == 1
    assert coins["BTC"].annualised_pct == annualised_percent(0.0000125, 1)
    assert coins["MEME"].annualised_pct == annualised_percent(0.0002, 1)


def test_flag_rows_both_directions():
    result = fetch_binance(getter=binance_getter(block_primary=False))
    flag_rows(result.rows, 15)
    flags = {r.symbol: r.flag for r in result.rows}
    assert flags["FIGHTUSDT"] == "cash-and-carry"
    assert flags["MSTUUSDT"] == "reverse cash-and-carry"
    assert flags["BTCUSDT"] == ""


def test_fetch_all_continues_when_one_venue_fails():
    def getter(url, timeout=20.0, headers=None):
        if "binance" in url:
            return HttpResult(ok=False, error=f"HTTP 403 from {url}", status=403, url=url)
        if "okx.com" in url and "tickers" in url:
            return HttpResult(ok=True, data=load_fixture("okx_tickers.json"), status=200, url=url)
        if "okx.com" in url and "instId=BTC-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_btc.json"), status=200, url=url)
        if "okx.com" in url:
            return HttpResult(ok=True, data=load_fixture("okx_empty.json"), status=200, url=url)
        return HttpResult(ok=False, error=f"unexpected {url}", url=url)

    def poster(url, payload, timeout=20.0, headers=None):
        return HttpResult(ok=True, data=load_fixture("hyperliquid.json"), status=200, url=url)

    results = fetch_all(
        exchanges=["binance", "okx", "hyperliquid"],
        getter=getter,
        poster=poster,
        okx_symbols=["BTC-USDT-SWAP"],
    )
    by_name = {r.name: r for r in results}
    assert not by_name["binance"].ok
    assert by_name["okx"].ok
    assert by_name["hyperliquid"].ok
