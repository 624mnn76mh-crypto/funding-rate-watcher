from funding_watcher.alerts import format_alert, send_alert, webhook_payload
from funding_watcher.exchanges import FundingRow
from funding_watcher.http import HttpResult


def _row(**kwargs):
    defaults = dict(
        exchange="binance",
        symbol="FIGHTUSDT",
        coin="FIGHT",
        rate=0.00194479,
        interval_hours=4,
        annualised_pct=425.9,
        flag="cash-and-carry",
    )
    defaults.update(kwargs)
    return FundingRow(**defaults)


def test_webhook_payload_shapes():
    text = "hello"
    assert webhook_payload("https://discord.com/api/webhooks/1/abc", text) == {"content": text}
    assert webhook_payload("https://hooks.slack.com/services/T/B/X", text) == {"text": text}
    generic = webhook_payload("https://example.com/hook", text)
    assert generic["text"] == text
    assert generic["content"] == text


def test_telegram_includes_chat_id(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "1234")
    payload = webhook_payload("https://api.telegram.org/botXXX/sendMessage", "hi")
    assert payload["text"] == "hi"
    assert payload["chat_id"] == "1234"


def test_send_alert_skips_when_nothing_flagged():
    called = {"n": 0}

    def poster(url, payload, timeout=15.0, headers=None):
        called["n"] += 1
        return HttpResult(ok=True, data="ok", url=url)

    row = _row(flag="", annualised_pct=3.0)
    result = send_alert("https://example.com/hook", [row], 15, poster=poster)
    assert result.ok
    assert called["n"] == 0
    assert "skipped" in result.data


def test_send_alert_posts_discord_content():
    captured = {}

    def poster(url, payload, timeout=15.0, headers=None):
        captured["url"] = url
        captured["payload"] = payload
        return HttpResult(ok=True, data={"id": "1"}, status=204, url=url)

    result = send_alert(
        "https://discord.com/api/webhooks/1/abc",
        [_row()],
        15,
        poster=poster,
    )
    assert result.ok
    assert "cash-and-carry" in captured["payload"]["content"]
    assert "FIGHTUSDT" in captured["payload"]["content"]


def test_format_alert_empty():
    text = format_alert([_row(flag="", annualised_pct=1.0)], 15)
    assert "no contracts" in text.lower()
