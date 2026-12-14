"""Heartbeat: alert if today's trading run did not complete.

Runs from cron on weekdays at HEARTBEAT_DEADLINE (10:15 ET). A silent failure is the most dangerous
kind: if cron never fired, the server rebooted, or the bot crashed before logging anything, nothing
else would notice. This does.

    python3 heartbeat.py
"""
from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import alerts
import config
import db

NY = ZoneInfo("America/New_York")


def check(conn, now_ny: datetime, notify=None) -> str:
    """Returns 'ok', 'skipped' (weekend) or 'missed'."""
    if now_ny.weekday() >= 5:
        return "skipped"
    today = now_ny.date().isoformat()
    # events.ts is UTC; compare on the NY date of the message itself, which bot.py writes.
    done = conn.execute(
        "SELECT 1 FROM events WHERE component = 'bot' AND message LIKE ? LIMIT 1",
        (f"run complete: {{'date': '{today}'%",),
    ).fetchone()
    closed = conn.execute(
        "SELECT 1 FROM events WHERE component = 'bot' AND message = 'market closed; nothing to do' "
        "AND ts >= ? LIMIT 1",
        (now_ny.replace(hour=0, minute=0).astimezone(timezone.utc).isoformat(timespec="seconds"),),
    ).fetchone()
    if done or closed:
        db.log_event(conn, "heartbeat", "INFO", f"heartbeat ok for {today}")
        return "ok"
    alerts.raise_alert(conn, "missed_run", "CRIT",
                       f"no completed trading run logged for {today} by {config.HEARTBEAT_DEADLINE} ET",
                       notify=notify)
    return "missed"


if __name__ == "__main__":
    conn = db.connect(config.DB_PATH)
    print(check(conn, datetime.now(NY)))
