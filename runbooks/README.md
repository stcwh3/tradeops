# Runbooks

What to do when something goes wrong for real. Each one is rehearsed by a failure drill
(`python3 drills/run_drills.py`, results in `drills/LAST_RUN.md`), so the steps below are known to work.

| Runbook | You'll see | Drill |
|---|---|---|
| [Broker outage](broker-outage.md) | `failed_orders` alert; orders in `error` | 1 |
| [Order sent but reply lost](reply-lost.md) | Orders in `error` that later show as filled | 2 |
| [All orders rejected](orders-rejected.md) | `failed_orders` alert; orders in `rejected` | 3 |
| [Missed run](missed-run.md) | `missed_run` alert at 10:15 ET | 4 |
| [Duplicate run](duplicate-run.md) | Two run starts in one day's log | 5 |
| [Crash mid-submit](crash-mid-submit.md) | Orders stuck in `pending_submit` | 6 |
| [Unexpected position](unexpected-position.md) | `unknown_position` and `recon_break` alerts | 7 |

**First move, every time:** don't re-run anything until you know what the broker actually has.
Every check below starts on the server: `ssh trader@<server-ip>`, then `cd ~/tradeops`.

Useful queries (run with `sqlite3 tradeops.db "<query>"`):

```sql
-- today's orders and their status
SELECT client_order_id, status, filled_qty, error FROM orders WHERE trade_date = date('now','localtime');
-- the last 20 events
SELECT ts, component, level, message FROM events ORDER BY id DESC LIMIT 20;
-- open alerts
SELECT ts, rule, severity, message FROM alerts WHERE resolved_at IS NULL ORDER BY id DESC;
```
