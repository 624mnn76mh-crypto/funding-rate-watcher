"""Optional plain-English summary via the xAI Grok API."""

from __future__ import annotations

import os
from typing import Any, Callable

from funding_watcher.exchanges import ExchangeResult, FundingRow
from funding_watcher.http import HttpResult, post_json

DEFAULT_BASE_URL = "https://api.x.ai/v1"
DEFAULT_MODEL = "grok-4"


def resolve_api_key(explicit: str | None = None) -> str | None:
    key = explicit if explicit is not None else os.environ.get("XAI_API_KEY")
    if key:
        key = key.strip()
    return key or None


def resolve_model(explicit: str | None = None) -> str:
    return (explicit or os.environ.get("XAI_MODEL") or DEFAULT_MODEL).strip()


def build_prompt(
    rows: list[FundingRow],
    results: list[ExchangeResult],
    threshold_pct: float,
    table: str,
) -> str:
    flagged = [
        {
            "exchange": r.exchange,
            "symbol": r.symbol,
            "annualised_pct": round(r.annualised_pct, 2),
            "rate": r.rate,
            "interval_hours": r.interval_hours,
            "flag": r.flag,
        }
        for r in rows
        if r.flag
    ]
    status = [
        {"exchange": r.name, "ok": r.ok, "n": len(r.rows), "error": r.error}
        for r in results
    ]
    return (
        "You are explaining perpetual futures funding rates to a crypto-literate reader in Singapore.\n"
        "Write a short plain-English briefing (about 150-250 words).\n"
        "Cover: which contracts currently clear the threshold, what cash-and-carry vs reverse means, "
        "and that funding is variable and can go negative.\n"
        "If some exchanges failed or were geo-blocked, mention that briefly.\n"
        "One sentence on context: a short-perp leg is not available on MAS-licensed Singapore DPT exchanges "
        "under PS-G03, so this is a research tool, not a local-exchange product.\n"
        "Do not give financial advice or tell the reader to open a position. Do not invent rates.\n"
        "End with one line: This is not financial advice.\n\n"
        f"Threshold: {threshold_pct:g}% annualised\n"
        f"Exchange status: {status}\n"
        f"Flagged contracts: {flagged}\n\n"
        f"Table:\n{table}"
    )


def explain(
    rows: list[FundingRow],
    results: list[ExchangeResult],
    threshold_pct: float,
    table: str,
    api_key: str,
    model: str | None = None,
    timeout: float = 45.0,
    poster: Callable[..., HttpResult] | None = None,
    base_url: str | None = None,
) -> HttpResult:
    base = (base_url or os.environ.get("XAI_API_BASE") or DEFAULT_BASE_URL).rstrip("/")
    url = f"{base}/chat/completions"
    payload: dict[str, Any] = {
        "model": resolve_model(model),
        "messages": [
            {
                "role": "system",
                "content": "You write concise, careful explainers. You are not a financial adviser.",
            },
            {"role": "user", "content": build_prompt(rows, results, threshold_pct, table)},
        ],
        "temperature": 0.3,
    }
    send = poster or post_json
    result = send(url, payload, timeout=timeout, headers={"Authorization": f"Bearer {api_key}"})
    if not result.ok:
        return result
    text = _extract_text(result.data)
    if not text:
        return HttpResult(ok=False, error="Grok API returned no text", url=url, data=result.data)
    return HttpResult(ok=True, data=text, status=result.status, url=url)


def _extract_text(data: Any) -> str:
    if not isinstance(data, dict):
        return ""
    choices = data.get("choices") or []
    if not choices or not isinstance(choices[0], dict):
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("text"):
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts).strip()
    return str(content).strip()
