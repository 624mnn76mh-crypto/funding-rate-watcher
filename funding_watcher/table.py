"""Plain-text table formatting (no extra dependencies)."""

from __future__ import annotations

from funding_watcher.exchanges import ExchangeResult, FundingRow


def format_table(rows: list[FundingRow], threshold_pct: float, limit: int | None = None) -> str:
    shown = rows if limit is None else rows[:limit]
    headers = ["Exchange", "Symbol", "Rate / period", "Interval", "Annualised", "Flag"]
    body: list[list[str]] = []
    for row in shown:
        sign = "+" if row.annualised_pct >= 0 else ""
        body.append(
            [
                row.exchange,
                row.symbol,
                f"{row.rate * 100:.4f}%",
                f"{row.interval_hours:g}h",
                f"{sign}{row.annualised_pct:.2f}%",
                row.flag or "·",
            ]
        )
    if not body:
        return "No funding rows to display."
    table = _align([headers, *body])
    flagged = sum(1 for r in rows if r.flag)
    footer = (
        f"Showing {len(shown)} of {len(rows)} contracts. "
        f"{flagged} flagged at a {threshold_pct:g}% annualised threshold.\n"
        "Positive funding: longs pay shorts (classic cash-and-carry: spot long + short perp).\n"
        "Negative funding: shorts pay longs (reverse cash-and-carry).\n"
        "Annualised figures are simple (rate × periods/year), not compounded, and funding can flip quickly."
    )
    return f"{table}\n\n{footer}"


def format_status(results: list[ExchangeResult]) -> str:
    lines = []
    for result in results:
        if result.ok:
            lines.append(f"✓ {result.name}: {len(result.rows)} contracts from {result.source_url}")
        else:
            lines.append(f"✗ {result.name}: {result.error}")
    return "\n".join(lines)


def _align(grid: list[list[str]]) -> str:
    widths = [0] * len(grid[0])
    for row in grid:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines: list[str] = []
    for r, row in enumerate(grid):
        lines.append("  ".join(cell.ljust(widths[i]) for i, cell in enumerate(row)).rstrip())
        if r == 0:
            lines.append("  ".join("-" * w for w in widths))
    return "\n".join(lines)
