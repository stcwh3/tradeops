"""Run with:  python -m pytest -q   (or just: python test_bot.py)"""
import os
import tempfile
from datetime import date

import bot
import config
import db
from broker import MockBroker

DAY1 = date(2026, 12, 10)
DAY2 = date(2026, 12, 11)


def make_env():
    tmp = tempfile.mkdtemp()
    conn = db.connect(os.path.join(tmp, "t.db"))
    broker = MockBroker(os.path.join(tmp, "mock.json"), seed=1)
    return conn, broker


def count(conn, where="1=1"):
    return conn.execute(f"SELECT COUNT(*) FROM orders WHERE {where}").fetchone()[0]


def test_first_run_buys_target_basket():
    conn, broker = make_env()
    summary = bot.run_once(broker, conn, today=DAY1)
    assert summary["submitted"] == config.HOLDINGS_PER_DAY
    assert count(conn, "status = 'filled'") == config.HOLDINGS_PER_DAY
    assert len(broker.get_positions()) == config.HOLDINGS_PER_DAY


def test_rerun_same_day_is_idempotent():
    conn, broker = make_env()
    bot.run_once(broker, conn, today=DAY1)
    before = count(conn)
    bot.run_once(broker, conn, today=DAY1)  # second run must not trade again
    assert count(conn) == before


def test_next_day_rotates_basket_with_sells_and_buys():
    conn, broker = make_env()
    bot.run_once(broker, conn, today=DAY1)
    bot.run_once(broker, conn, today=DAY2)
    assert count(conn, "side = 'sell'") >= 1
    assert count(conn, "side = 'buy' AND trade_date = '2026-12-11'") >= 1


def test_pretrade_guard_blocks_oversized_orders():
    conn, broker = make_env()
    original = config.MAX_ORDER_NOTIONAL
    config.MAX_ORDER_NOTIONAL = 1_000.0
    try:
        summary = bot.run_once(broker, conn, today=DAY1)
    finally:
        config.MAX_ORDER_NOTIONAL = original
    assert summary["blocked"] == config.HOLDINGS_PER_DAY
    assert summary["submitted"] == 0
    assert len(broker.get_positions()) == 0


def test_rejections_are_recorded_not_swallowed():
    conn, broker = make_env()
    os.environ["MOCK_FAIL"] = "reject"
    try:
        bot.run_once(broker, conn, today=DAY1)
    finally:
        del os.environ["MOCK_FAIL"]
    assert count(conn, "status = 'rejected'") == config.HOLDINGS_PER_DAY


def test_broker_outage_marks_errors_and_logs():
    conn, broker = make_env()
    os.environ["MOCK_FAIL"] = "raise"
    try:
        summary = bot.run_once(broker, conn, today=DAY1)
    finally:
        del os.environ["MOCK_FAIL"]
    assert summary["errors"] == config.HOLDINGS_PER_DAY
    assert conn.execute("SELECT COUNT(*) FROM events WHERE level = 'ERROR'").fetchone()[0] >= 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
