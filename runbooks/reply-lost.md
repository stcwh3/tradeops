# Runbook: order sent but reply lost

**You'll see:** an order recorded as `error`, and later a WARNING event
`... was marked error but is live at broker: filled`.

**Risk:** the dangerous one. The bot thought the order failed, but the broker executed it. Re-sending
by hand would double the position.

## Check
1. Look it up at the broker by its id (Alpaca dashboard, or `.venv/bin/python3 bot.py --sync-only`).
2. `SELECT client_order_id, status, filled_qty FROM orders WHERE client_order_id = '<id>';`

## Act
Nothing, usually: the sync already recorded the real status. Never retry an `error` order by hand;
the bot only retries orders the broker confirmed it never received (`not_sent`).

## Verify
`python3 recon.py`: our book and the broker agree.

Rehearsed by drill 2: all 3 submits "failed" after the broker had filled them; the sync found all 3
live and recorded them as filled; the re-run sent nothing.
