"""Raise alerts: store them in SQL and, if configured, push them to a phone via ntfy.sh.

An alert with the same rule and message is raised at most once per day, so a breach that persists
does not page someone every few minutes.
"""
from __future__ import annotations

import config
import db


def raise_alert(conn, rule: str, severity: str, message: str, notify=None) -> bool:
    """Returns True if this is a new alert today (and so was sent)."""
    today = db.now()[:10]
    exists = conn.execute(
        "SELECT 1 FROM alerts WHERE rule = ? AND message = ? AND substr(ts, 1, 10) = ?",
        (rule, message, today),
    ).fetchone()
    if exists:
        return False
    conn.execute("INSERT INTO alerts (ts, rule, severity, message) VALUES (?, ?, ?, ?)",
                 (db.now(), rule, severity, message))
    conn.commit()
    db.log_event(conn, "alerts", "ERROR" if severity == "CRIT" else "WARNING", f"[{rule}] {message}")
    (notify if notify is not None else send_push)(severity, rule, message)
    return True


def send_push(severity: str, rule: str, message: str) -> None:
    """Best effort: a failed push must never break the run that raised the alert."""
    if not config.NTFY_TOPIC:
        return
    try:
        import requests

        requests.post(
            f"https://ntfy.sh/{config.NTFY_TOPIC}",
            data=message.encode("utf-8"),
            headers={"Title": f"tradeops {severity}: {rule}",
                     "Priority": "urgent" if severity == "CRIT" else "default"},
            timeout=10,
        )
    except Exception as exc:  # network down, bad topic, etc.
        print(f"push failed: {exc}")
