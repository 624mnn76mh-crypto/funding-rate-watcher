"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from typing import Sequence

from funding_watcher import __version__
from funding_watcher.alerts import resolve_webhook, send_alert
from funding_watcher.exchanges import ExchangeResult, FundingRow, fetch_all, flag_rows
from funding_watcher.grok import explain, resolve_api_key, resolve_model
from funding_watcher.table import format_status, format_table


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="funding-watch",
        description=(
            "Fetch perpetual futures funding rates from public Binance, OKX, and "
            "Hyperliquid endpoints, annualise them, and flag cash-and-carry candidates."
        ),
    )
    parser.add_argument(
        "--threshold",
        type=float,
        default=15.0,
        help="Annualised funding threshold in percent (default: 15).",
    )
    parser.add_argument(
        "--exchanges",
        default="binance,okx,hyperliquid",
        help="Comma-separated list: binance, okx, hyperliquid (default: all three).",
    )
    parser.add_argument(
        "--okx-top",
        type=int,
        default=40,
        help="How many OKX USDT swaps to query, ranked by 24h volume (default: 40).",
    )
    parser.add_argument(
        "--symbols",
        default=None,
        help="Comma-separated coins (e.g. BTC,ETH,SOL). Limits every exchange to these coins.",
    )
    parser.add_argument(
        "--min-abs",
        type=float,
        default=None,
        help="Only print rows whose absolute annualised rate is at least this percent.",
    )
    parser.add_argument(
        "--flagged-only",
        action="store_true",
        help="Only print rows that clear the threshold.",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=40,
        help="Max rows to print (default: 40). JSON output is untruncated unless this is set with --json.",
    )
    parser.add_argument(
        "--sort",
        choices=("abs", "annualised"),
        default="abs",
        help="Sort by absolute annualised rate (default) or from high to low.",
    )
    parser.add_argument("--json", action="store_true", help="Print machine-readable JSON.")
    parser.add_argument(
        "--explain",
        action="store_true",
        help="Ask the xAI Grok API for a plain-English summary (requires XAI_API_KEY).",
    )
    parser.add_argument("--model", default=None, help="Grok model name (default: env XAI_MODEL, or grok-4).")
    parser.add_argument(
        "--webhook",
        default=None,
        help="Discord/Telegram/generic webhook URL. Defaults to FUNDING_WEBHOOK_URL if set.",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=20.0,
        help="HTTP timeout in seconds per request (default: 20).",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.threshold < 0:
        print("error: --threshold must be >= 0", file=sys.stderr)
        return 2

    exchanges = [part.strip() for part in args.exchanges.split(",") if part.strip()]
    coins = [part.strip().upper() for part in args.symbols.split(",")] if args.symbols else None
    okx_symbols = [f"{c}-USDT-SWAP" for c in coins] if coins else None

    results = fetch_all(
        exchanges=exchanges,
        timeout=args.timeout,
        okx_top=None if okx_symbols else args.okx_top,
        okx_symbols=okx_symbols,
    )

    rows: list[FundingRow] = []
    for result in results:
        rows.extend(result.rows)
    if coins:
        wanted = set(coins)
        rows = [r for r in rows if r.coin.upper() in wanted]

    flag_rows(rows, args.threshold)
    rows = _sort_rows(rows, args.sort)

    display = rows
    if args.flagged_only:
        display = [r for r in display if r.flag]
    if args.min_abs is not None:
        display = [r for r in display if abs(r.annualised_pct) >= args.min_abs]

    table = format_table(display, args.threshold, limit=None if args.json else args.limit)
    warnings = [f"{r.name} failed: {r.error}" for r in results if not r.ok]

    webhook = resolve_webhook(args.webhook)
    webhook_status = None
    if webhook:
        alert = send_alert(webhook, rows, args.threshold)
        if alert.ok:
            webhook_status = "sent" if alert.data != "skipped (no flagged rows)" else "skipped (no flagged rows)"
        else:
            webhook_status = f"failed: {alert.error}"
            warnings.append(f"webhook {webhook_status}")

    if args.json:
        payload = {
            "threshold_pct": args.threshold,
            "exchanges": [_exchange_dict(r) for r in results],
            "rows": [_row_dict(r) for r in (display if args.limit is None else display[: args.limit])],
            "warnings": warnings,
            "webhook": webhook_status,
        }
        if args.explain:
            payload["explanation"] = _run_explain(rows, results, args.threshold, table, args.model, warnings)
        print(json.dumps(payload, indent=2))
        return 0 if any(r.ok for r in results) else 1

    print("Perpetual funding-rate watcher")
    print(format_status(results))
    print()
    print(table)
    if webhook:
        print(f"\nWebhook: {webhook_status}")
    for warning in warnings:
        print(f"\nwarning: {warning}")

    if args.explain:
        explanation = _run_explain(rows, results, args.threshold, table, args.model, warnings)
        if explanation:
            print("\n--- Grok summary ---\n")
            print(explanation)

    return 0 if any(r.ok for r in results) else 1


def _sort_rows(rows: list[FundingRow], how: str) -> list[FundingRow]:
    if how == "annualised":
        return sorted(rows, key=lambda r: r.annualised_pct, reverse=True)
    return sorted(rows, key=lambda r: abs(r.annualised_pct), reverse=True)


def _run_explain(
    rows: list[FundingRow],
    results: list[ExchangeResult],
    threshold: float,
    table: str,
    model: str | None,
    warnings: list[str],
) -> str | None:
    key = resolve_api_key()
    if not key:
        msg = "Skipping --explain (set XAI_API_KEY to enable)."
        warnings.append(msg)
        print(f"\n{msg}", file=sys.stderr)
        return None
    result = explain(rows, results, threshold, table, api_key=key, model=resolve_model(model))
    if not result.ok:
        msg = f"Grok explain failed: {result.error}"
        warnings.append(msg)
        print(f"\nwarning: {msg}", file=sys.stderr)
        return None
    return str(result.data)


def _row_dict(row: FundingRow) -> dict:
    return {
        "exchange": row.exchange,
        "symbol": row.symbol,
        "coin": row.coin,
        "rate": row.rate,
        "interval_hours": row.interval_hours,
        "annualised_pct": row.annualised_pct,
        "mark_price": row.mark_price,
        "next_funding_time_ms": row.next_funding_time_ms,
        "flag": row.flag or None,
    }


def _exchange_dict(result: ExchangeResult) -> dict:
    return {
        "name": result.name,
        "ok": result.ok,
        "error": result.error or None,
        "n_rows": len(result.rows),
        "source_url": result.source_url,
    }


if __name__ == "__main__":
    raise SystemExit(main())
