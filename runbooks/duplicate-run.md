# Runbook: duplicate run

**You'll see:** two `=== ... ===` run headers in one day's log, or a manual run after the scheduled one.

**Risk:** none by design. This runbook exists so nobody panics.

## Why it's safe
1. Orders are sized from the broker's actual positions, so a second run finds nothing left to do.
2. Every order id is `<date>-<symbol>-<side>`; an id already used today is skipped as a duplicate.
3. The broker itself rejects a reused order id.

## Check
`SELECT COUNT(*) FROM orders WHERE trade_date = date('now','localtime');` matches one run's orders.

## Act
Nothing. If cron fired twice, check `crontab -l` for a duplicated line and remove it.

Rehearsed by drill 5: the second run sent 0 orders; positions unchanged.
