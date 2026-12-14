"""Tests for risk checks, alerts and the heartbeat. Run: python3 test_risk.py"""
import os
import tempfile
from datetime import datetime
from zoneinfo import ZoneInfo

import alerts
import bot
import db
import heartbeat
import risk
from broker import MockBroker

NY = ZoneInfo("America/New_York")
TODAY = "2026-12-14"


class Pushes(list):
    def __call__(self, severity, rule, message):
        self.append((severity, rule, message))


def fresh():
    return db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))


def pos(symbol, qty, mv):
    return {"symbol": symbol, "qty": qty, "market_value": mv, "avg_entry_price": mv / qty}


def rules(found):
    return sorted(r for r, _, _ in found)


def test_normal_book_raises_nothing():
    conn = fresh()
    book = [pos("SPY", 13, 9_400), pos("QQQ", 15, 9_800), pos("IWM", 37, 9_950)]
    assert risk.evaluate(conn, book, {"equity": 100_000}, TODAY) == []


def test_gross_and_single_name_limits():
    conn = fresh()
    book = [pos("SPY", 30, 21_000), pos("QQQ", 25, 16_000)]
    assert rules(risk.evaluate(conn, book, {"equity": 100_000}, TODAY)) == [
        "max_gross_exposure", "max_position", "max_position"]


def test_position_outside_universe_is_flagged():
    conn = fresh()
    found = risk.evaluate(conn, [pos("BLNK", 45, 262.8)], {"equity": 100_000}, TODAY)
    assert rules(found) == ["unknown_position"] and "BLNK (45 shares" in found[0][2]


def test_order_rate_limit():
    conn = fresh()
    for i in range(11):
        db.insert_order(conn, client_order_id=f"x{i}", trade_date=TODAY, symbol="SPY", side="buy",
                        qty=1, status="filled")
    assert rules(risk.evaluate(conn, [], {"equity": 100_000}, TODAY)) == ["max_orders_per_day"]


def test_daily_drawdown_compares_to_previous_day():
    conn = fresh()
    conn.execute("INSERT INTO account_snapshots (ts, equity, cash, buying_power) VALUES (?,?,?,?)",
                 ("2026-12-11T20:00:00+00:00", 100_000, 0, 0))
    conn.commit()
    assert rules(risk.evaluate(conn, [], {"equity": 97_500}, TODAY)) == ["daily_drawdown"]
    assert risk.evaluate(conn, [], {"equity": 99_000}, TODAY) == []   # -1% is within the 2% limit


def test_same_alert_is_sent_once_per_day():
    conn, pushes = fresh(), Pushes()
    assert alerts.raise_alert(conn, "max_position", "WARN", "SPY too big", notify=pushes)
    assert not alerts.raise_alert(conn, "max_position", "WARN", "SPY too big", notify=pushes)
    assert len(pushes) == 1 and conn.execute("SELECT COUNT(*) FROM alerts").fetchone()[0] == 1


def test_run_against_mock_broker_snapshots_and_passes():
    tmp = tempfile.mkdtemp()
    conn = db.connect(os.path.join(tmp, "t.db"))
    broker = MockBroker(os.path.join(tmp, "m.json"), seed=1)
    bot.run_once(broker, conn, today=datetime(2026, 12, 14).date())
    pushes = Pushes()
    assert risk.run(conn, broker, today=TODAY, notify=pushes) == [] and pushes == []
    assert conn.execute("SELECT COUNT(*) FROM account_snapshots").fetchone()[0] == 2  # pre- and post-trade


def test_heartbeat_ok_after_a_run_and_alerts_when_missing():
    conn, pushes = fresh(), Pushes()
    at = datetime(2026, 12, 14, 10, 15, tzinfo=NY)                        # a Monday
    assert heartbeat.check(conn, at, notify=pushes) == "missed"
    assert pushes and pushes[0][1] == "missed_run"
    db.log_event(conn, "bot", "INFO", "run complete: {'date': '2026-12-14', 'submitted': 2}")
    assert heartbeat.check(conn, at, notify=pushes) == "ok"


def test_heartbeat_skips_weekends():
    assert heartbeat.check(fresh(), datetime(2026, 12, 12, 10, 15, tzinfo=NY)) == "skipped"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
