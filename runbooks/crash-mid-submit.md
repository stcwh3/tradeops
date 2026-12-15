# Runbook: crash mid-submit

**You'll see:** orders stuck in `pending_submit`; a log that stops partway through a run.

**Risk:** an order may be live at the broker with no confirmation in our records.

## Why it's recoverable
The bot writes each order to the database as `pending_submit` *before* sending it, so a crash can
never leave an order at the broker that we have no record of.

## Act
1. Find out why it crashed: the end of `logs/<today>.log`.
2. Run a sync: `.venv/bin/python3 bot.py --sync-only`. Each `pending_submit` order is looked up by id:
   live at the broker → its status is recorded; never received → `not_sent`, safe to retry.
3. If the market is open and anything is `not_sent`, re-run the bot.

## Verify
`SELECT COUNT(*) FROM orders WHERE status = 'pending_submit';` returns 0.

Rehearsed by drill 6: an order sent with no reply saved was found by the next sync and recorded as filled.
