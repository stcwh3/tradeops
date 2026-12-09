# Incident log

Newest first. Each entry is written blameless-postmortem style: what happened, how it was
detected, why it happened, what fixed it, and what stops it happening again.

| # | Date | Severity | Summary | Status |
|---|---|---|---|---|
| 1 | 2026-12-09 | Medium | Test data in the production database blocked the first live orders | Resolved |

---

## INC-1: Test data in the production database blocked the first live orders

**Date:** 2026-12-09 · **Severity:** Medium (no orders sent, no money at risk) · **Status:** Resolved

### Summary
The first run against the Alpaca paper account submitted nothing. The bot reported
`skipped_duplicate: 3` and placed zero orders, because the production database already
contained three orders for the same day. Those rows were left behind by an earlier offline
test run against the mock broker.

### Impact
- The day's three orders (SPY, QQQ, TLT) were not sent on the first live attempt.
- No incorrect trades were placed. The duplicate check failed safe: it blocked orders rather than doubling them.
- Detected and fixed the same day; the orders were placed and filled on the next run.

### Detection
The run summary itself flagged it: `{'submitted': 0, 'skipped_duplicate': 3, ...}` on a day that
should have had three new orders. Zero submissions plus three duplicates on a first-ever live run
can only mean the database held orders that never went to the broker.

### Root cause
Two things combined:
1. **Shared database.** Mock runs (`python3 bot.py --mock`) and live runs both wrote to `tradeops.db`.
2. **Deterministic order IDs.** Order IDs are built as `<date>-<symbol>-<side>` so that re-runs are
   idempotent. The mock run generated exactly the IDs the live run needed that day, so the live run
   correctly treated them as already done.

The idempotency design worked as intended. The bug was that test and production shared state.

### Investigation
```sql
SELECT client_order_id, broker_order_id, status FROM orders;
```
Every `broker_order_id` started with `mock-`, which the real broker never issues. That confirmed the
rows came from the mock run and that nothing had reached Alpaca.

### Resolution
1. Deleted the contaminated `tradeops.db` and the mock broker's state file.
2. Changed `bot.py` and `config.py` so mock runs write to a separate database (`tradeops_mock.db`).
   The live database is now only ever written by live runs.
3. Re-ran the bot. All three orders were submitted at 12:01 ET and filled
   (13 SPY, 15 QQQ, 123 TLT), confirmed in both the local database and the Alpaca dashboard.

### Prevention and lessons
- **Isolate environments by default.** Test and production never share a database, file or credentials.
- **Idempotency keys must be unique per environment.** A key that is safe within one environment can
  collide across two.
- **Follow-up:** add an environment column to the `orders` table and a startup check that refuses to run
  if the live database contains `mock-` broker IDs.
