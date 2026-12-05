"""Optional webhook alerts for threshold breaches."""

from __future__ import annotations

import os
from typing import Any, Callable

from funding_watcher.exchanges import FundingRow
from funding_watcher.http import HttpResult, post_json


def resolve_webhook(explicit: str | None = None) -> str | None:
    url = explicit or os.environ.get("FUNDING_WEBHOOK_URL") or os.environ.get("WEBHOOK_URL")
    if url:
        url = url.strip()
    return url or None


def format_alert(rows: list[FundingRow], threshold_pct: float) -> str:
    flagged = [r for r in rows if r.flag]
    if not flagged:
        return (
            f"funding-rate-watcher: no contracts at or above {threshold_pct:g}% "
            f"annualised (or at or below -{threshold_pct:g}%)."
        )
    lines = [
        f"funding-rate-watcher: {len(flagged)} contract(s) beyond {threshold_pct:g}% annualised funding."
    ]
    # Keep webhook payloads short — Discord's content cap is 2000 characters.
    for row in flagged[:25]:
        sign = "+" if row.annualised_pct >= 0 else ""
        lines.append(
            f"• {row.exchange} {row.symbol}: {sign}{row.annualised_pct:.1f}%/yr "
            f"({row.rate * 100:.4f}% per {row.interval_hours:g}h) — {row.flag}"
        )
    if len(flagged) > 25:
        lines.append(f"…and {len(flagged) - 25} more")
    return "\n".join(lines)


def webhook_payload(url: str, text: str) -> dict[str, Any]:
    lowered = url.lower()
    if "discord.com/api/webhooks" in lowered or "discordapp.com/api/webhooks" in lowered:
        return {"content": text[:1900]}
    if "hooks.slack.com" in lowered:
        return {"text": text}
    if "api.telegram.org" in lowered and "sendmessage" in lowered:
        # Caller must include chat_id in the URL query string, or set TELEGRAM_CHAT_ID.
        payload: dict[str, Any] = {"text": text}
        chat_id = os.environ.get("TELEGRAM_CHAT_ID")
        if chat_id:
            payload["chat_id"] = chat_id
        return payload
    return {"text": text, "content": text, "message": text}


def send_alert(
    url: str,
    rows: list[FundingRow],
    threshold_pct: float,
    timeout: float = 15.0,
    poster: Callable[..., HttpResult] | None = None,
    only_if_flagged: bool = True,
) -> HttpResult:
    flagged = [r for r in rows if r.flag]
    if only_if_flagged and not flagged:
        return HttpResult(ok=True, data="skipped (no flagged rows)", url=url)
    text = format_alert(rows, threshold_pct)
    payload = webhook_payload(url, text)
    send = poster or post_json
    return send(url, payload, timeout=timeout)
