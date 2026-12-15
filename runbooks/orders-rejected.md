# Runbook: orders rejected

**You'll see:** a `failed_orders` CRIT alert; orders in status `rejected`; fill rate below 100% in the report.

**Risk:** positions are not where the strategy wants them. No money moved, but the book is stale.

## Check
1. Which orders and why: Alpaca dashboard → Orders shows the reject reason.
2. Common causes: account restricted or blocked, not enough buying power, symbol halted or not
   tradable, market closed, a bad quantity.

## Act
1. Fix the cause first (buying power, a halt lifting, an account issue with the broker).
2. A rejected order is final and is not retried automatically. Once fixed, tomorrow's run trades to
   target anyway; re-run today (`.venv/bin/python3 bot.py`) only if the cause is clearly gone and the
   market is open.
3. If every order was rejected, treat it as an account problem and stop trading until it's understood.

## Verify
The next run fills; the `failed_orders` alert doesn't repeat.

Rehearsed by drill 3: all 3 orders rejected, all 3 recorded, and a CRIT alert raised.
