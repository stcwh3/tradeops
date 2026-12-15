# Failure drill results

Run: 2026-12-15 13:10 ET
**7/7 passed.** See `runbooks/` for what to do when each happens for real.


## Drill 1: PASS

The broker is unreachable for the whole run, then comes back.

```
run summary during outage: {'date': '2026-12-16', 'submitted': 0, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 3}
orders: ['2026-12-16-QQQ-buy=error', '2026-12-16-IWM-buy=error', '2026-12-16-DIA-buy=error']
ERROR events: 4
alerts: ['CRIT failed_orders: 3 order(s) rejected or failed today; check the events log']
after recovery, re-run: {'date': '2026-12-16', 'submitted': 3, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 0}
orders: ['2026-12-16-QQQ-buy=not_sent', '2026-12-16-IWM-buy=not_sent', '2026-12-16-DIA-buy=not_sent', '2026-12-16-QQQ-buy-r1=filled', '2026-12-16-IWM-buy-r1=filled', '2026-12-16-DIA-buy-r1=filled']
```

## Drill 2: PASS

The broker accepts and fills the order, but the reply is lost: the bot sees an error.

```
run summary (submits looked failed): {'date': '2026-12-16', 'submitted': 0, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 3}
sync: 2026-12-16-QQQ-buy was marked error but is live at broker: filled
sync: 2026-12-16-IWM-buy was marked error but is live at broker: filled
sync: 2026-12-16-DIA-buy was marked error but is live at broker: filled
orders after sync: ['2026-12-16-QQQ-buy=filled', '2026-12-16-IWM-buy=filled', '2026-12-16-DIA-buy=filled']
re-run: {'date': '2026-12-16', 'submitted': 0, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 0}
broker positions: [('QQQ', 19.0), ('IWM', 43.0), ('DIA', 22.0)]
```

## Drill 3: PASS

The broker rejects every order (e.g. account restricted).

```
run summary: {'date': '2026-12-16', 'submitted': 3, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 0}
rejected orders recorded: 3
alerts: ['CRIT failed_orders: 3 order(s) rejected or failed today; check the events log']
```

## Drill 4: PASS

Cron never fires (server down, crontab lost): nothing runs, so nothing errors.

```
heartbeat at 10:15: missed
alerts: ['CRIT missed_run: no completed trading run logged for 2026-12-16 by 10:15 ET']
```

## Drill 5: PASS

Cron fires twice, or someone re-runs the bot by hand.

```
first run: {'date': '2026-12-16', 'submitted': 3, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 0}
second run (targets already met, so nothing to send): {'date': '2026-12-16', 'submitted': 0, 'skipped_duplicate': 0, 'blocked': 0, 'errors': 0}
broker positions: [('QQQ', 19.0), ('IWM', 43.0), ('DIA', 22.0)]
```

## Drill 6: PASS

The bot dies after sending an order but before saving the broker's reply.

```
after crash: ['2026-12-16-SPY-buy=pending_submit']
after next sync: ['2026-12-16-SPY-buy=filled']
```

## Drill 7: PASS

A position appears that the bot never traded (manual trade, transfer, corporate action).

```
recon breaks: [('BLNK', 'BROKER_ONLY', 45.0)]
risk: ['unknown_position']
alerts: ['WARN recon_break: BLNK BROKER_ONLY: ours 0, broker 45']
```
