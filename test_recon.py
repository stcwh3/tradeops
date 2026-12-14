"""Tests for nightly reconciliation. Run: python3 test_recon.py"""
import os
import sqlite3
import tempfile

import config
import db
import recon


class FakeBroker:
    def __init__(self, positions):
        self.positions = positions

    def get_positions(self):
        return [{"symbol": s, "qty": q, "market_value": 0.0, "avg_entry_price": 0.0}
                for s, q in self.positions.items()]


class Pushes(list):
    def __call__(self, severity, rule, message):
        self.append(message)


def book(*fills):
    conn = db.connect(os.path.join(tempfile.mkdtemp(), "t.db"))
    for i, (sym, side, qty) in enumerate(fills):
        db.insert_order(conn, client_order_id=f"o{i}", trade_date="2026-12-14", symbol=sym, side=side,
                        qty=qty, status="pending_submit")
        db.update_order_from_broker(conn, f"o{i}", {"status": "filled", "filled_qty": qty,
                                                    "filled_avg_price": 100.0})
    return conn


def test_matching_book_has_no_breaks():
    conn = book(("SPY", "buy", 13), ("QQQ", "buy", 15), ("QQQ", "sell", 15))
    r = recon.run(conn, FakeBroker({"SPY": 13}), "2026-12-14", notify=Pushes())
    assert r["breaks"] == [] and r["new"] == 0


def test_each_break_type_is_classified():
    conn = book(("SPY", "buy", 13), ("TLT", "buy", 122))
    pushes = Pushes()
    r = recon.run(conn, FakeBroker({"SPY": 12, "BLNK": 45}), "2026-12-14", notify=pushes)
    kinds = {b["symbol"]: (b["break_type"], b["diff"]) for b in r["breaks"]}
    assert kinds == {"BLNK": ("BROKER_ONLY", 45), "SPY": ("QTY_BREAK", -1), "TLT": ("INTERNAL_ONLY", -122)}
    assert r["new"] == 3 and len(pushes) == 3


def test_acknowledged_break_is_reported_but_not_alerted():
    conn = book(("SPY", "buy", 13))
    broker = FakeBroker({"SPY": 13, "BLNK": 45})
    recon.acknowledge(conn, broker, "BLNK", "bought by hand for the split test")
    pushes = Pushes()
    r = recon.run(conn, broker, "2026-12-14", notify=pushes)
    assert len(r["breaks"]) == 1 and r["new"] == 0 and pushes == []
    assert "acknowledged: bought by hand" in r["breaks"][0]["explanation"]


def test_ack_lapses_when_quantity_changes():
    conn = book()
    recon.acknowledge(conn, FakeBroker({"BLNK": 45}), "BLNK", "split test")
    r = recon.run(conn, FakeBroker({"BLNK": 1}), "2026-12-15", notify=Pushes())  # split finally applied
    assert r["new"] == 1   # a different quantity is a new situation that someone should look at


def test_corporate_action_prediction_explains_break():
    tmp = tempfile.mkdtemp()
    ca_path = os.path.join(tmp, "corp_actions.db")
    ca = sqlite3.connect(ca_path)
    ca.execute("""CREATE TABLE expected_changes (symbol TEXT, action_type TEXT, event_date TEXT,
                  qty_before REAL, qty_after REAL)""")
    ca.execute("INSERT INTO expected_changes VALUES ('BLNK','reverse_split','2026-12-11',45,1)")
    ca.commit(); ca.close()
    original = config.CORP_ACTIONS_DB
    config.CORP_ACTIONS_DB = ca_path
    try:
        r = recon.run(book(), FakeBroker({"BLNK": 45}), "2026-12-14", notify=Pushes())
    finally:
        config.CORP_ACTIONS_DB = original
    assert "reverse_split on 2026-12-11: expected 45 -> 1 shares" in r["breaks"][0]["explanation"]


def test_runs_and_breaks_are_stored():
    conn = book(("SPY", "buy", 13))
    recon.run(conn, FakeBroker({"SPY": 12}), "2026-12-14", notify=Pushes())
    assert conn.execute("SELECT breaks, new_breaks FROM recon_runs").fetchone()[:] == (1, 1)
    assert conn.execute("SELECT break_type FROM recon_breaks").fetchone()[0] == "QTY_BREAK"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok ", name)
