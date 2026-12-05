# funding-rate-watcher

A small Python CLI that pulls **perpetual futures funding rates** from public exchange endpoints, **annualises** them using each contract’s actual funding interval, and flags contracts above a threshold (default **15% per year**) as cash-and-carry or reverse cash-and-carry candidates.

It talks to Binance, OKX, and Hyperliquid. No API keys are required. If a venue is down or geo-blocks the request, the others still print.

**This is not financial advice.** Funding can flip in a single interval. An annualised print of hundreds or thousands of percent on a thin alt is usually a short-lived dislocation, not a free yield. Cash-and-carry also needs a liquid spot market, borrow, and the ability to trade the short-perp leg.

## Why this exists

Classic cash-and-carry is: hold the spot asset and short the perpetual, and collect funding when **longs pay shorts** (a positive funding rate). The reverse trade applies when funding is deeply negative. I wanted a command that:

- fetches live rates from several public venues in one shot
- annualises with the real interval (Binance today mixes 8h, 4h, and 1h contracts; Hyperliquid is hourly; OKX is inferred from the next funding time)
- highlights rows at or beyond a threshold, and can POST an alert to a Discord, Telegram, or generic webhook
- optionally asks the [xAI Grok API](https://docs.x.ai/) for a plain-English briefing

## Singapore context

Under MAS notice **PS-G03** (from 19 June 2025), licensed Singapore digital payment token exchanges cannot offer retail futures or leverage. The short-perp leg of a cash-and-carry is therefore **not a product you can take on a licensed local venue**. This CLI is a research tool for public market data, not a trading bot and not an invitation to use any particular offshore exchange.

## Quickstart

Python 3.10+. The default run uses only public, unauthenticated HTTP APIs.

```bash
git clone https://github.com/624mnn76mh-crypto/funding-rate-watcher.git
cd funding-rate-watcher
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

python -m funding_watcher
```

Useful flags:

| Flag | What it does |
| --- | --- |
| `--threshold 15` | Annualised percent that counts as a flag (default 15) |
| `--exchanges binance,okx,hyperliquid` | Subset of venues |
| `--symbols BTC,ETH,SOL` | Limit every venue to these coins |
| `--okx-top 40` | How many OKX USDT swaps to query, by 24h volume |
| `--flagged-only` | Hide rows inside the threshold |
| `--min-abs 5` | Hide quiet rows |
| `--limit 40` | Max rows in the text table |
| `--json` | Machine-readable output |
| `--webhook URL` | POST an alert (or set `FUNDING_WEBHOOK_URL`) |
| `--explain` | Plain-English summary via Grok (needs `XAI_API_KEY`) |

Exit status is `0` if at least one venue responded, `1` if every venue failed, and `2` for bad arguments. A single geo-blocked API does not fail the run.

## How annualisation works

```
annualised % = period_rate × (365 × 24 / interval_hours) × 100
```

That is a simple (not compounded) convention, which is how funding is usually quoted. A 0.01% rate every 8 hours is 10.95% annualised; the same 0.01% every 4 hours is 21.90%. The watcher reads Binance `fundingInfo` for the interval, uses 1 hour for Hyperliquid, and snaps OKX’s `nextFundingTime - fundingTime` to 1/2/4/8 hours.

**Positive funding** → longs pay shorts → classic cash-and-carry (spot long + short perp).
**Negative funding** → shorts pay longs → reverse cash-and-carry.

## Example output

Two snapshots from 5 Dec 2026 (Asia/Singapore).

### Majors stay quiet

`python -m funding_watcher --symbols BTC,ETH,SOL,XRP,DOGE --threshold 15`

```
Perpetual funding-rate watcher
✓ binance: 913 contracts from https://fapi.binance.com/fapi/v1/premiumIndex
✓ okx: 5 contracts from https://www.okx.com/api/v5/public/funding-rate
✓ hyperliquid: 179 contracts from https://api.hyperliquid.xyz/info

Exchange     Symbol          Rate / period  Interval  Annualised  Flag
-----------  --------------  -------------  --------  ----------  ----------------------
hyperliquid  DOGE-USD        -0.0029%       1h        -25.09%     reverse cash-and-carry
hyperliquid  BTC-USD         0.0013%        1h        +10.95%     ·
hyperliquid  ETH-USD         0.0013%        1h        +10.95%     ·
hyperliquid  SOL-USD         0.0013%        1h        +10.95%     ·
okx          XRP-USDT-SWAP   0.0092%        8h        +10.12%     ·
binance      SOLUSDT         0.0082%        8h        +8.93%      ·
binance      XRPUSDT         0.0079%        8h        +8.60%      ·
binance      BTCUSDT         0.0076%        8h        +8.33%      ·
binance      ETHUSDT         0.0057%        8h        +6.23%      ·
binance      DOGEUSDT        -0.0052%       8h        -5.67%      ·
hyperliquid  XRP-USD         -0.0006%       1h        -5.58%      ·
okx          SOL-USDT-SWAP   0.0041%        8h        +4.52%      ·
okx          BTC-USDT-SWAP   0.0019%        8h        +2.07%      ·
okx          DOGE-USDT-SWAP  -0.0009%       8h        -0.94%      ·
okx          ETH-USDT-SWAP   -0.0000%       8h        -0.00%      ·

Showing 15 of 15 contracts. 1 flagged at a 15% annualised threshold.
Positive funding: longs pay shorts (classic cash-and-carry: spot long + short perp).
Negative funding: shorts pay longs (reverse cash-and-carry).
Annualised figures are simple (rate × periods/year), not compounded, and funding can flip quickly.
```

On this run, major-coin funding was mostly mid single digits to ~11% annualised. Only Hyperliquid DOGE cleared the 15% threshold, and on the reverse side.

### The full book is noisier

A default run (`python -m funding_watcher --threshold 15 --limit 25`) ranked 1,132 contracts and flagged 262. The top of that list was dominated by mid-cap and meme names with 1h or 4h intervals and four-digit annualised prints (for example Binance `EULUSDT` around −4,600% and `FIGHTUSDT` around +420%). Treat those as “something is happening,” not as a promised APY. Liquidity, mark-price dislocations, interval changes, and the next funding tick can erase the number.

Binance is requested at `https://fapi.binance.com/fapi/v1/premiumIndex` first, then `https://www.binance.com/fapi/v1/premiumIndex` if the first host is blocked. On this run the primary host responded; the fallback is still used automatically when it does not.

## Webhook alerts

```bash
export FUNDING_WEBHOOK_URL="https://discord.com/api/webhooks/..."
python -m funding_watcher --threshold 15 --flagged-only
```

- Discord webhook URLs get `{"content": "..."}`
- Slack incoming webhooks get `{"text": "..."}`
- Telegram `sendMessage` URLs get `{"text": "..."}`, plus `chat_id` from `TELEGRAM_CHAT_ID` if set
- anything else gets a generic JSON body with `text`, `content`, and `message`

No alert is sent if nothing is flagged.

## Optional Grok summary

```bash
export XAI_API_KEY="xai-..."
python -m funding_watcher --explain
```

If the key is missing, the table still prints and `--explain` is skipped. The model defaults to `grok-4` and can be overridden with `--model` or `XAI_MODEL`. `XAI_API_BASE` defaults to `https://api.x.ai/v1`.

## Tests and CI

```bash
pip install -r requirements.txt
pytest -q
```

Tests are offline and fixture-based: Binance geo-blocks, OKX missing instruments, Hyperliquid delistings, interval math, webhook payload shapes, and a skipped `--explain` are all covered without hitting the network. GitHub Actions runs `pytest -q` on every push and pull request.

## Built with Grok

Designed and implemented with [Grok](https://grok.com), including the venue adapters, interval-aware annualisation, graceful degradation when an endpoint is blocked, the tests, and this README. The optional `--explain` flag calls the xAI API so a later Grok pass can narrate a fresh snapshot.

## Disclaimer

This repository is for education and personal research. It is **not financial, legal, or tax advice**, not a trading bot, and not an offer of any product. Funding rates are not a guaranteed yield. You can lose money from basis moves, liquidation, fees, funding reversals, or venue risk. Do your own research.

MIT licensed. See [LICENSE](LICENSE).
