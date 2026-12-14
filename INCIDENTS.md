# Incident log

Newest first. Each entry is written blameless-postmortem style: what happened, how it was
detected, why it happened, what fixed it, and what stops it happening again.

| # | Date | Severity | Summary | Status |
|---|---|---|---|---|
| 2 | 2026-12-14 | High (near miss) | Reconciliation silently ran against the mock broker instead of the real account | Resolved |
| 1 | 2026-12-09 | Medium | Test data in the production database blocked the first live orders | Resolved |

---

## INC-2: Reconciliation silently ran against the mock broker instead of the real account

**Date:** 2026-12-14 · **Severity:** High, near miss (caught before any result was relied on) · **Status:** Resolved

### Summary
The first manual run of the new reconciliation (`python3 recon.py`) did not check the real Alpaca
account at all. With no API keys loaded, it fell back to the offline mock broker without saying so.
It only failed because of an unrelated missing setting; had that setting existed, it would have
reconciled the book against fake positions and could have reported "no breaks" for an account it
never looked at.

### Impact
- No wrong result was produced or acted on: the run crashed before comparing anything.
- The scheduled server runs were not affected: they use the project's own environment, where the keys load.
- Exposure: any check that falls back to fake data gives false comfort, which is worse than no check.

### Detection
A traceback from the mock broker path (`MockBroker(config.MOCK_STATE_PATH)` -> `AttributeError`). A
reconciliation of the live account should never reach mock-broker code, so the stack trace itself
showed the wrong data source had been chosen.

### Root cause
Three things lined up:
1. **Wrong environment.** The terminal was still in another project's virtual environment
   (trade-lifecycle-tracker), which doesn't have `python-dotenv`, so `.env` was never read and the
   API keys were empty.
2. **Silent fallback.** `build_broker()` was written for the trading bot, where falling back to the
   mock broker when keys are missing is a convenience for offline testing. `recon.py` and `risk.py`
   reused it, inheriting a fallback that is unsafe for a control check.
3. **Latent bug.** `config.py` had lost the `MOCK_STATE_PATH` setting, so mock mode was broken. This
   is what turned a silent wrong answer into a visible crash.

### Resolution
1. `recon.py` and `risk.py` now **refuse to run without keys** instead of falling back. They stop with
   "No Alpaca keys loaded. Run inside this project's .venv ... or pass --mock." Mock mode is now only
   used when asked for explicitly.
2. Restored `MOCK_STATE_PATH` in `config.py`, so explicit `--mock` runs work again.
3. All 21 tests re-run and passing.
4. Verified on the live account, from the correct environment, the same morning:

   ```
   Reconciliation: 4 symbols compared, 1 break(s), 1 unacknowledged
     BLNK   BROKER_ONLY   ours        0  broker       45  diff      +45  [reverse_split on 2026-12-11: expected 45 -> 1 shares]
   ```

   Exactly one break: BLNK, bought by hand outside the bot, and explained automatically by the
   corp-actions-monitor's prediction for its 1-for-30 reverse split.

### Prevention and lessons
- **Control checks must fail closed.** A risk or reconciliation check that can't reach its real data
  source must stop loudly, never substitute other data.
- **A convenience in one tool can be a hazard in another.** Shared helpers need a second look when
  reused for a different purpose.
- **Operator habit:** switch environments explicitly when changing projects (`deactivate`, then
  `source .venv/bin/activate`), or call `.venv/bin/python3` directly.
- **Follow-up:** print the data source (live account or mock) as the first line of every check's
  output, so the wrong source is visible even when nothing crashes.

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
