# tradeops

**A working trading-operations stack in Python and SQL.** An automated strategy trades every
weekday on an Alpaca paper account, and around it sits the tooling an operations desk relies on:
safe order placement, a complete SQL audit trail, daily reporting, monitoring, reconciliation, and
a written record of every incident.

The strategy is deliberately simple. **The project is the operations layer around it:** knowing
exactly what the system did, catching it when it is wrong, and recovering cleanly.

## Status (as of 2026-12-15)

| Area | State |
|---|---|
| Automated paper trading on Alpaca | **Live** since 2026-12-09 |
| Idempotent orders and pre-trade limits | **Done**, covered by tests |
| SQL audit trail (orders, fills, positions, events) | **Done** |
| Daily ops report (`report.py`) | **Done** |
| Scheduled weekday runs | **Running** on an always-on Linux server (cron, 9:45 ET) from 2026-12-14; on a Mac 2026-12-10 to 12-11 |
| Post-trade risk checks (exposure, per-name, order rate, drawdown, unknown positions) | **Done**, covered by tests |
| Alerts to phone, plus a heartbeat for missed runs | **Done**, covered by tests |
| Nightly reconciliation against the broker | **Done**, covered by tests; runs at 16:30 ET |
| Failure drills and runbooks | **Done**: 7 drills, all passing ([results](drills/LAST_RUN.md)); a [runbook](runbooks/README.md) for each |

**Track record:** 5 trading days, 13 orders (8 buys, 5 sells), 100% filled, 0 errors.

Incidents so far: **2**, both resolved. See [INCIDENTS.md](INCIDENTS.md).

## How a run works

```mermaid
flowchart LR
    A[Scheduler<br/>weekdays 9:45 ET] --> B[bot.py]
    B -->|1. snapshot account and positions| D[(SQLite)]
    B -->|2. compute target orders| S[strategy.py]
    B -->|3. pre-trade check| G{Over notional limit?}
    G -->|yes| X[Block and log]
    G -->|no| R[Record intent<br/>pending_submit]
    R --> D
    R --> P[Submit to Alpaca paper]
    P -->|status and fills| D
    D --> Rep[report.py<br/>daily ops report]
```

## Design decisions

- **Idempotent orders.** Each order ID is `<date>-<symbol>-<side>`. A second run on the same day
  cannot send the same order twice, whether the cause is a double-fired schedule or a manual re-run.
- **Intent is recorded before an order is sent.** A crash between "sent" and "saved" leaves a
  `pending_submit` row that the next sync resolves with the broker, so there is never an order at the
  broker that the system does not know about.
- **Pre-trade guard.** Any order above `MAX_ORDER_NOTIONAL` is blocked and logged, not sent.
- **Two layers of risk control.** A pre-trade guard blocks any single oversized order; a post-trade
  check then compares the whole book with its limits: gross exposure, size per name, orders per day,
  daily drawdown, and any position the strategy doesn't own. Limits sit above normal trading, so an
  alert means something is wrong, not that the strategy traded.
- **Reconciliation explains, not just lists.** Each night our book, rebuilt from our own fills, is
  compared with the broker's positions. Every break is classified (`QTY_BREAK`, `BROKER_ONLY`,
  `INTERNAL_ONLY`) and checked against known causes: a corporate action predicted by
  [corp-actions-monitor](https://github.com/stcwh3/corp-actions-monitor), or an acknowledgment a person
  recorded. Only unexplained breaks alert. An acknowledgment covers one exact quantity, so if the
  position changes, it alerts again.
- **Silence is an alert.** A heartbeat at 10:15 ET raises a critical alert if no run completed. A
  crashed bot, a reboot or cron never firing all look the same: nothing happens. Only an active
  check notices nothing.
- **Alerts don't spam.** Each rule and message alerts once per day, and a failed phone push never
  breaks the run that raised it.
- **Failures are recorded, not swallowed.** A broker outage marks each affected order `error`, writes an
  ERROR event and lets the run finish, so the record shows exactly what failed.
- **"Error" doesn't mean "didn't happen".** A broker can accept an order and the reply can still be
  lost. So `error` orders are looked up by id on every sync: if the broker has them, their real status
  is recorded; only orders the broker confirms it never received become `not_sent` and are retried,
  under a new id (`-r1`), so a retry can never duplicate a live order.
- **Every failure mode is rehearsed.** `drills/run_drills.py` breaks the system seven ways against the
  mock broker (outage, lost reply, rejections, missed run, duplicate run, crash mid-submit, unexpected
  position) and checks each is caught. Each has a runbook in `runbooks/`.
- **Everything lands in SQL.** Incidents are reconstructed with queries rather than by searching logs.
- **Test and production are isolated.** Mock runs use their own database (see INC-1).

## Deployment

The bot runs on a small always-on Linux server (DigitalOcean, Ubuntu 24.04 LTS, New York region),
so trading never depends on a laptop being awake.

- **Least privilege.** The bot runs as an ordinary `trader` account, not root; root SSH login is
  disabled.
- **Locked down.** SSH key login only, and a firewall (`ufw`) that allows nothing but SSH in.
- **Correct clock.** The server's timezone is America/New_York, so cron's 9:45 is New York time,
  daylight saving included.
- **Secrets stay on the box.** API keys live in `.env` with permissions `600` (owner-only), never in git.
- **One runner.** The schedule was moved, not copied: the old machine's cron entry was removed so two
  databases can never diverge.
- **Code flows one way.** Changes are committed and pushed from a development machine, then `git pull`
  on the server. Data flows back the other way with `pull_from_server.sh`.

## Known gaps

Listed on purpose.

- **Alerts go to a phone only if `NTFY_TOPIC` is set.** Otherwise they're stored in SQL and the log,
  where nobody is paged.
- **No market calendar yet.** Holidays are handled by asking the broker whether the market is open; there
  is no calendar for Tokyo or Hong Kong sessions.
- **Fixed in the drill phase:** an order marked `error` could really be live at the broker, and a re-run
  after an outage couldn't retry orders the broker never got. Error orders are now re-checked on every
  sync, and only orders the broker confirms it never received (`not_sent`) are retried (drills 1 and 2).

## Quick start (macOS, Python 3.9+)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip3 install -r requirements.txt

python3 test_bot.py          # 6 tests, no network or keys needed
python3 bot.py --mock        # offline dry run against the mock broker

cp .env.example .env         # add Alpaca PAPER keys
python3 bot.py               # live paper orders (market hours; --force to override)
python3 report.py            # daily ops report
```

## Layout

| File | Purpose |
|---|---|
| `bot.py` | One run per invocation (scheduler-friendly): idempotent orders, pre-trade guard, order sync |
| `broker.py` | `AlpacaBroker` (paper) and `MockBroker` (offline, with failure injection via `MOCK_FAIL`) |
| `strategy.py` | Stand-in rotating basket that generates daily buys and sells |
| `db.py`, `schema.sql` | SQLite layer: orders, account and position snapshots, events, alerts |
| `report.py` | Daily ops report: orders by status, fill rate, book rebuilt from fills, warnings |
| `run_daily.sh` | Scheduled entry point: run, wait for fills, sync, report to a dated log |
| `track_record.py` | Rewrites the README's track-record line from the database |
| `pull_from_server.sh` | Copies the server's database and logs to your computer, then refreshes the report and track record |
| `risk.py` | Post-trade risk checks against the limits in `config.py`; raises alerts |
| `alerts.py` | Stores alerts in SQL and pushes them to a phone (ntfy.sh); one per rule per day |
| `recon.py` | Nightly reconciliation: our book (from our fills) vs the broker's positions; classifies, explains and acknowledges breaks |
| `heartbeat.py` | Raises a critical alert if no run completed by 10:15 ET on a weekday |
| `test_bot.py` | Tests for idempotency, the pre-trade guard, rejections and broker outages |
| `test_risk.py` | Tests for every risk rule, alert de-duplication and the heartbeat |
| `test_recon.py` | Tests for break types, acknowledgments and corporate-action explanations |
| `drills/run_drills.py` | Seven failure drills against the mock broker; results in `drills/LAST_RUN.md` |
| `runbooks/` | What to do when each failure happens for real |
| `INCIDENTS.md` | Postmortems for every incident |

## Roadmap

- [x] Bot placing paper orders, with SQL audit trail and tests
- [x] Daily ops report
- [x] Scheduled weekday runs (cron, 9:45 ET)
- [x] Move scheduled runs to an always-on Linux server
- [x] Risk monitor: gross exposure, per-name limits, order rate, drawdown
- [x] Alerts plus a heartbeat for missed runs
- [x] Nightly reconciliation against the broker, explaining breaks with corporate-action predictions
- [ ] Exchange calendars for Tokyo and Hong Kong sessions
- [ ] Flask status dashboard
- [x] Failure drills with a runbook for each
