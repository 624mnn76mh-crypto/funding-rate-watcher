from funding_watcher.cli import main
from funding_watcher.http import HttpResult
from tests.conftest import load_fixture
from tests.test_exchanges import binance_getter


def test_cli_table_offline(monkeypatch, capsys):
    import funding_watcher.exchanges as ex

    monkeypatch.setattr(ex, "get_json", binance_getter(block_primary=True))
    monkeypatch.setattr(
        ex,
        "post_json",
        lambda url, payload, timeout=20.0, headers=None: HttpResult(
            ok=True, data=load_fixture("hyperliquid.json"), status=200, url=url
        ),
    )

    def okx_aware(url, timeout=20.0, headers=None):
        if "okx.com" in url and "tickers" in url:
            return HttpResult(ok=True, data=load_fixture("okx_tickers.json"), status=200, url=url)
        if "okx.com" in url and "instId=BTC-USDT-SWAP" in url:
            return HttpResult(ok=True, data=load_fixture("okx_btc.json"), status=200, url=url)
        if "okx.com" in url:
            return HttpResult(ok=True, data=load_fixture("okx_empty.json"), status=200, url=url)
        return binance_getter(block_primary=True)(url, timeout=timeout, headers=headers)

    monkeypatch.setattr(ex, "get_json", okx_aware)
    code = main(["--exchanges", "binance,okx,hyperliquid", "--threshold", "15", "--okx-top", "2"])
    assert code == 0
    out = capsys.readouterr().out
    assert "FIGHTUSDT" in out
    assert "cash-and-carry" in out
    assert "reverse cash-and-carry" in out
    assert "binance" in out


def test_cli_json_and_explain_skips_without_key(monkeypatch, capsys):
    import funding_watcher.exchanges as ex

    monkeypatch.setattr(ex, "get_json", binance_getter(block_primary=False))
    monkeypatch.delenv("XAI_API_KEY", raising=False)
    code = main(["--exchanges", "binance", "--json", "--explain", "--flagged-only"])
    assert code == 0
    captured = capsys.readouterr()
    assert "Skipping --explain" in captured.err
    payload = __import__("json").loads(captured.out)
    assert payload["threshold_pct"] == 15.0
    assert any(row["flag"] for row in payload["rows"])


def test_cli_all_venues_down(monkeypatch, capsys):
    import funding_watcher.exchanges as ex

    monkeypatch.setattr(
        ex,
        "get_json",
        lambda url, timeout=20.0, headers=None: HttpResult(ok=False, error=f"HTTP 403 from {url}", status=403, url=url),
    )
    monkeypatch.setattr(
        ex,
        "post_json",
        lambda url, payload, timeout=20.0, headers=None: HttpResult(ok=False, error="network error", url=url),
    )
    code = main(["--exchanges", "binance,hyperliquid"])
    assert code == 1
    out = capsys.readouterr().out
    assert "failed" in out.lower() or "403" in out or "network error" in out


def test_cli_symbols_filter(monkeypatch, capsys):
    import funding_watcher.exchanges as ex

    monkeypatch.setattr(ex, "get_json", binance_getter(block_primary=False))
    code = main(["--exchanges", "binance", "--symbols", "BTC", "--json"])
    assert code == 0
    payload = __import__("json").loads(capsys.readouterr().out)
    assert payload["rows"]
    assert all(row["coin"] == "BTC" for row in payload["rows"])
