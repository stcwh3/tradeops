# tradeops: a miniature trading-operations stack

A small, working version of the day-to-day tooling around an algorithmic trading system:
a bot that places orders on a paper account, a SQL record of everything it does, monitoring
and alerting, nightly reconciliation, and runbooks for what breaks.

The strategy is a stand-in. **The project is the operations layer around it.**

## Quick start

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python test_bot.py            # 6 tests, no network needed
python bot.py --mock          # offline dry run against the MockBroker

cp .env.example .env          # add Alpaca PAPER keys
python bot.py                 # real paper orders (market hours only; --force to override)
```

Inspect what happened:

```bash
sqlite3 tradeops.db "select trade_date, symbol, side, qty, status, filled_avg_price from orders order by id desc limit 20;"
sqlite3 tradeops.db "select ts, level, message from events order by id desc limit 20;"
```

## Layout

| File | Purpose |
|---|---|
| `bot.py` | One run = one invocation (cron-friendly). Idempotent order placement, pre-trade guard, order sync |
| `broker.py` | `AlpacaBroker` (paper) and `MockBroker` (offline, with failure injection via `MOCK_FAIL`) |
| `strategy.py` | Stand-in rotating-basket strategy that creates daily order flow |
| `db.py`, `schema.sql` | SQLite layer: orders, account/position snapshots, events, alerts |
| `test_bot.py` | Idempotency, pre-trade guard, rejection and outage handling |

## Design decisions

- **Idempotent orders.** `client_order_id = <date>-<symbol>-<side>`; re-running a day cannot double-trade.
- **Intent is recorded before the order is sent.** A crash mid-submit leaves a `pending_submit` row that the next sync resolves.
- **Pre-trade guard.** Orders above `MAX_ORDER_NOTIONAL` are blocked and logged, not sent.
- **Everything in SQL.** Incidents are reconstructed with queries, not log-grepping.

## Roadmap (10 days)

- [ ] Day 1: repo, schema, bot placing paper orders
- [ ] Day 2: scheduled daily run, order sync verified on live paper fills
- [ ] Day 3: deploy to a Linux VM (cron/systemd), start the uptime clock; risk monitor v1
- [ ] Day 4-5: alerting (Slack/email), reconciliation against broker, corporate-action test
- [ ] Day 6: market-data staleness checks, exchange calendar (Tokyo/Hong Kong sessions)
- [ ] Day 7: Flask dashboard
- [ ] Day 8-9: failure drills with runbooks and an incident log
- [ ] Day 10: README polish, architecture diagram, submit

## Runbooks and incidents

_(added during the failure drills: `runbooks/` and `INCIDENTS.md`)_
