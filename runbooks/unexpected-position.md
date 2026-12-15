# Runbook: unexpected position

**You'll see:** `unknown_position` (risk check) and a `recon_break` alert, e.g.
`BLNK BROKER_ONLY: ours 0, broker 45`.

**Risk:** a position nobody is managing. It isn't in the strategy, has no limits, and may hide a problem.

## Check
1. Where did it come from? Possible causes: a trade by hand in the dashboard, a corporate action
   (a symbol change, spin-off, merger), a transfer, or a broker error.
2. On a computer with corp-actions-monitor, `python3 recon.py` attaches the predicted corporate
   action, if there is one.

## Act
1. **Explained and intended** (e.g. bought by hand for a test): acknowledge it so it stops alerting:
   `.venv/bin/python3 recon.py --ack BLNK "reason"`. The acknowledgment covers that exact quantity
   only; any change alerts again.
2. **A corporate action the broker hasn't finished** (e.g. BLNK: price adjusted, quantity not):
   record it in corp-actions-monitor's `VALIDATION.md` and check it daily.
3. **Unexplained:** don't trade it. Raise it with the broker.

## Verify
The next 16:30 reconciliation shows the break as acknowledged, or gone.

Rehearsed by drill 7: a 45-share BLNK position appeared outside the bot; reconciliation reported a
`BROKER_ONLY` break and the risk check flagged `unknown_position`.
