# Runbook: missed run

**You'll see:** a `missed_run` CRIT alert at 10:15 ET; no `logs/<today>.log` on the server.

**Risk:** silent. Nothing errored because nothing ran, so this is the only alert that will fire.

## Check
1. Is the server up? `ssh trader@<server-ip>`. If not, check the DigitalOcean dashboard (Active?).
2. Is the schedule there? `crontab -l` should show the 9:45 line.
3. Did it start and die? `ls logs/` and `tail logs/<today>.log`.
4. Is it a market holiday? The bot logs "market closed" and the heartbeat accepts that.

## Act
1. Fix the cause: restart the droplet, restore the cron line, or fix the error in the log.
2. If the market is still open, run it by hand: `./run_daily.sh`. The run is safe to repeat (see
   [duplicate run](duplicate-run.md)).

## Verify
`tail logs/<today>.log` shows `run complete`; `.venv/bin/python3 heartbeat.py` prints `ok`.

Rehearsed by drill 4: with no run logged, the heartbeat returned `missed` and raised a CRIT alert.
