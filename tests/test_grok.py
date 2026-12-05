from funding_watcher.exchanges import ExchangeResult, FundingRow
from funding_watcher.grok import build_prompt, explain
from funding_watcher.http import HttpResult


def test_prompt_mentions_threshold_and_disclaimer():
    row = FundingRow(
        exchange="binance",
        symbol="FIGHTUSDT",
        coin="FIGHT",
        rate=0.0019,
        interval_hours=4,
        annualised_pct=400.0,
        flag="cash-and-carry",
    )
    result = ExchangeResult(name="binance", ok=True, rows=[row])
    prompt = build_prompt([row], [result], 15, "table")
    assert "15" in prompt
    assert "cash-and-carry" in prompt
    assert "PS-G03" in prompt
    assert "not financial advice" in prompt.lower()


def test_explain_success():
    def poster(url, payload, timeout=45.0, headers=None):
        assert headers["Authorization"] == "Bearer k"
        return HttpResult(
            ok=True,
            data={"choices": [{"message": {"content": "Funding is elevated on FIGHT.\nThis is not financial advice."}}]},
            status=200,
            url=url,
        )

    row = FundingRow("binance", "FIGHTUSDT", "FIGHT", 0.001, 4, 200.0, flag="cash-and-carry")
    result = explain([row], [ExchangeResult("binance", True, [row])], 15, "table", api_key="k", poster=poster)
    assert result.ok
    assert "FIGHT" in result.data
