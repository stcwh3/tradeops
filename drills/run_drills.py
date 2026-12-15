"""Failure drills: break the system on purpose, one way at a time, and check it is caught.

Every drill runs against the MockBroker in its own temporary folder, so the real account and the
real database are never touched. Each prints what happened and PASS or FAIL, and the results are
written to drills/LAST_RUN.md.

    python3 drills/run_drills.py            # all drills
    python3 drills/run_drills.py 3          # one drill
"""
from __future__ import annotations

import os
import sys
import tempfile
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import bot  # noqa: E402
import db  # noqa: E402
import heartbeat  # noqa: E402
import recon  # noqa: E402
import risk  # noqa: E402
from broker import MockBroker  # noqa: E402
import config  # noqa: E402

# Drills never read real data: no corporate-actions explanations from the live monitor database.
config.CORP_ACTIONS_DB = ""

NY = ZoneInfo("America/New_York")
DAY = date(2026, 12, 16)


class Pushes(list):
    def __call__(self, severity, rule, message):
        self.append(f"{severity} {rule}: {message}")


@contextmanager
def mock_fail(mode: str):
    old = os.environ.get("MOCK_FAIL")
    os.environ["MOCK_FAIL"] = mode
    try:
        yield
    finally:
        if old is None:
            os.environ.pop("MOCK_FAIL", None)
        else:
            os.environ["MOCK_FAIL"] = old


def env():
    tmp = tempfile.mkdtemp()
    return db.connect(os.path.join(tmp, "drill.db")), MockBroker(os.path.join(tmp, "mock.json"), seed=7)


def statuses(conn):
    return [f"{r['client_order_id']}={r['status']}" for r in
            conn.execute("SELECT client_order_id, status FROM orders ORDER BY id")]


# ---- the drills ------------------------------------------------------------------------------

def drill_1_broker_outage():
    """The broker is unreachable for the whole run, then comes back."""
    conn, broker = env()
    pushes = Pushes()
    with mock_fail("raise"):
        s = bot.run_once(broker, conn, today=DAY)
        risk.run(conn, broker, today=DAY.isoformat(), notify=pushes)
    errors = conn.execute("SELECT COUNT(*) FROM events WHERE level='ERROR'").fetchone()[0]
    evidence = [f"run summary during outage: {s}", f"orders: {statuses(conn)}",
                f"ERROR events: {errors}", f"alerts: {pushes}"]
    # Broker back: the sync confirms none of the failed orders reached it; the re-run retries them.
    bot.sync_orders(broker, conn)
    s2 = bot.run_once(broker, conn, today=DAY)
    evidence += [f"after recovery, re-run: {s2}", f"orders: {statuses(conn)}"]
    ok = (s["errors"] == 3 and errors >= 3 and any("failed_orders" in p for p in pushes)
          and s2["submitted"] == 3
          and conn.execute("SELECT COUNT(*) FROM orders WHERE status='filled'").fetchone()[0] == 3)
    return ok, evidence


def drill_2_reply_lost_after_send():
    """The broker accepts and fills the order, but the reply is lost: the bot sees an error."""
    conn, broker = env()
    with mock_fail("raise_after_send"):
        s = bot.run_once(broker, conn, today=DAY)          # submit "fails"; the run's own sync then checks
    caught = [r["message"] for r in conn.execute(
        "SELECT message FROM events WHERE message LIKE '%marked error but is live%' ORDER BY id")]
    s2 = bot.run_once(broker, conn, today=DAY)
    evidence = [f"run summary (submits looked failed): {s}", *[f"sync: {m}" for m in caught],
                f"orders after sync: {statuses(conn)}", f"re-run: {s2}",
                f"broker positions: {[(p['symbol'], p['qty']) for p in broker.get_positions()]}"]
    filled = conn.execute("SELECT COUNT(*) FROM orders WHERE status='filled'").fetchone()[0]
    ok = (s["errors"] == 3 and len(caught) == 3 and filled == 3 and s2["submitted"] == 0
          and len(broker.get_positions()) == 3)
    return ok, evidence


def drill_3_all_orders_rejected():
    """The broker rejects every order (e.g. account restricted)."""
    conn, broker = env()
    pushes = Pushes()
    with mock_fail("reject"):
        s = bot.run_once(broker, conn, today=DAY)
    risk.run(conn, broker, today=DAY.isoformat(), notify=pushes)
    rejected = conn.execute("SELECT COUNT(*) FROM orders WHERE status='rejected'").fetchone()[0]
    evidence = [f"run summary: {s}", f"rejected orders recorded: {rejected}", f"alerts: {pushes}"]
    ok = rejected == 3 and any("failed_orders" in p for p in pushes)
    return ok, evidence


def drill_4_missed_run():
    """Cron never fires (server down, crontab lost): nothing runs, so nothing errors."""
    conn, _ = env()
    pushes = Pushes()
    at = datetime(2026, 12, 16, 10, 15, tzinfo=NY)
    result = heartbeat.check(conn, at, notify=pushes)
    evidence = [f"heartbeat at 10:15: {result}", f"alerts: {pushes}"]
    return result == "missed" and any("missed_run" in p for p in pushes), evidence


def drill_5_duplicate_run():
    """Cron fires twice, or someone re-runs the bot by hand."""
    conn, broker = env()
    s1 = bot.run_once(broker, conn, today=DAY)
    s2 = bot.run_once(broker, conn, today=DAY)
    positions = [(p["symbol"], p["qty"]) for p in broker.get_positions()]
    evidence = [f"first run: {s1}", f"second run (targets already met, so nothing to send): {s2}",
                f"broker positions: {positions}"]
    ok = s1["submitted"] == 3 and s2["submitted"] == 0 and len(positions) == 3
    return ok, evidence


def drill_6_crash_between_send_and_save():
    """The bot dies after sending an order but before saving the broker's reply."""
    conn, broker = env()
    cid = f"{DAY.isoformat()}-SPY-buy"
    db.insert_order(conn, client_order_id=cid, trade_date=DAY.isoformat(), symbol="SPY", side="buy",
                    qty=10, status="pending_submit")            # intent was recorded...
    broker.get_prices(["SPY"])
    broker.submit_market_order("SPY", 10, "buy", cid)          # ...the order went out... then the crash
    before = statuses(conn)
    bot.sync_orders(broker, conn)                              # next run's sync
    after = statuses(conn)
    evidence = [f"after crash: {before}", f"after next sync: {after}"]
    return after == [f"{cid}=filled"], evidence


def drill_7_position_outside_the_bot():
    """A position appears that the bot never traded (manual trade, transfer, corporate action)."""
    conn, broker = env()
    bot.run_once(broker, conn, today=DAY)
    broker.state["positions"]["BLNK"] = {"qty": 45, "avg_entry_price": 0.1928}
    broker.state["prices"]["BLNK"] = 5.84
    pushes = Pushes()
    r = recon.run(conn, broker, DAY.isoformat(), notify=pushes)
    breaches = risk.evaluate(conn, broker.get_positions(), broker.get_account(), DAY.isoformat())
    evidence = [f"recon breaks: {[(b['symbol'], b['break_type'], b['diff']) for b in r['breaks']]}",
                f"risk: {[rule for rule, _, _ in breaches]}", f"alerts: {pushes}"]
    ok = ([(b["symbol"], b["break_type"]) for b in r["breaks"]] == [("BLNK", "BROKER_ONLY")]
          and "unknown_position" in [rule for rule, _, _ in breaches])
    return ok, evidence


DRILLS = [drill_1_broker_outage, drill_2_reply_lost_after_send, drill_3_all_orders_rejected,
          drill_4_missed_run, drill_5_duplicate_run, drill_6_crash_between_send_and_save,
          drill_7_position_outside_the_bot]


def main() -> None:
    pick = {int(a) for a in sys.argv[1:]}
    lines, passed = ["# Failure drill results", "", f"Run: {datetime.now(NY):%Y-%m-%d %H:%M} ET", ""], 0
    chosen = [(i, d) for i, d in enumerate(DRILLS, 1) if not pick or i in pick]
    for i, drill in chosen:
        ok, evidence = drill()
        passed += ok
        title = drill.__doc__.strip().splitlines()[0]
        print(f"\n[{'PASS' if ok else 'FAIL'}] Drill {i}: {title}")
        for e in evidence:
            print(f"    {e}")
        lines += [f"## Drill {i}: {'PASS' if ok else 'FAIL'}", "", title, "", "```"] + evidence + ["```", ""]
    print(f"\n{passed}/{len(chosen)} drills passed")
    lines.insert(3, f"**{passed}/{len(chosen)} passed.** See `runbooks/` for what to do when each happens for real.\n")
    (Path(__file__).parent / "LAST_RUN.md").write_text("\n".join(lines))
    sys.exit(0 if passed == len(chosen) else 1)


if __name__ == "__main__":
    main()
