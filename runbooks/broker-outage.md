# Runbook: broker outage

**You'll see:** a `failed_orders` CRIT alert; today's orders in status `error`; ERROR events like
`submit failed for ...: connection ...`.

**Risk:** low, as long as nobody re-sends orders by hand. Orders that never reached the broker cost
nothing; orders that did reach it must not be sent twice.

## Check
1. Is it the broker or us? Check Alpaca's status page and the Alpaca dashboard. If the dashboard
   loads and shows today's orders, the broker got them (see [reply lost](reply-lost.md)).
2. Read the errors: `SELECT client_order_id, status, error FROM orders WHERE status = 'error';`

## Act
1. **Do nothing to the orders by hand.** Wait until the broker is reachable.
2. Run a sync: `.venv/bin/python3 bot.py --sync-only`. For each `error` order it asks the broker:
   - broker has it → its real status is recorded (it was live after all);
   - broker confirms it never got it → it becomes `not_sent`.
3. If the market is still open and orders are `not_sent`, run `.venv/bin/python3 bot.py`. It retries
   only `not_sent` orders, under new ids (`...-r1`), so nothing can be duplicated.

## Verify
`python3 report.py` shows today's orders filled; `python3 recon.py` shows no new breaks.

Rehearsed by drill 1: 3 orders errored during the outage; after recovery the sync marked them
`not_sent` and the re-run filled all 3 as `-r1` retries.
