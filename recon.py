"""Nightly reconciliation: compare our book with the broker's positions.

Our book is rebuilt from tradeops' own fills. The broker's view is its live positions. Every symbol
where the two disagree is a break:

  QTY_BREAK      both hold the symbol, but the quantities differ
  BROKER_ONLY    the broker holds it and we have no record of buying it
  INTERNAL_ONLY  we think we hold it and the broker doesn't

Each break is explained when a known cause is found: a corporate action predicted by the
corp-actions-monitor (if its database is available) or an acknowledgment a person recorded. New,
unexplained breaks raise an alert.

    python3 recon.py                                    # run the reconciliation
    python3 recon.py --ack BLNK "bought by hand for the split test"
    python3 recon.py --mock
"""
from __future__ import annotations

import argparse
import os
import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

import alerts
import config
import db

NY = ZoneInfo("America/New_York")
EPS = 1e-9


def internal_positions(conn) -> dict[str, float]:
    rows = conn.execute(
        """SELECT symbol, SUM(CASE side WHEN 'buy' THEN filled_qty ELSE -filled_qty END) AS qty
           FROM orders WHERE filled_qty > 0 GROUP BY symbol"""
    ).fetchall()
    return {r["symbol"]: r["qty"] for r in rows if abs(r["qty"]) > EPS}


def expected_corporate_actions(symbols: list[str]) -> dict[str, str]:
    """Explanations from corp-actions-monitor's predictions, if its database is reachable."""
    path = config.CORP_ACTIONS_DB
    if not symbols or not path or not os.path.exists(path):
        return {}
    try:
        ca = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        ca.row_factory = sqlite3.Row
        marks = ",".join("?" for _ in symbols)
        rows = ca.execute(
            f"""SELECT symbol, action_type, event_date, qty_before, qty_after FROM expected_changes
                WHERE symbol IN ({marks}) ORDER BY event_date DESC""", symbols).fetchall()
    except sqlite3.Error:
        return {}
    out = {}
    for r in rows:
        if r["symbol"] not in out and r["qty_after"] is not None:
            out[r["symbol"]] = (f"{r['action_type']} on {r['event_date']}: expected "
                                f"{r['qty_before']:g} -> {r['qty_after']:g} shares")
    return out


def compare(internal: dict[str, float], broker: dict[str, float]) -> list[dict]:
    breaks = []
    for sym in sorted(set(internal) | set(broker)):
        ours, theirs = internal.get(sym, 0.0), broker.get(sym, 0.0)
        if abs(ours - theirs) <= EPS:
            continue
        kind = "QTY_BREAK" if ours and theirs else ("BROKER_ONLY" if theirs else "INTERNAL_ONLY")
        breaks.append({"symbol": sym, "break_type": kind, "internal_qty": ours,
                       "broker_qty": theirs, "diff": theirs - ours})
    return breaks


def ack_for(conn, b: dict):
    return conn.execute(
        "SELECT note FROM recon_acks WHERE symbol = ? AND break_type = ? AND abs(broker_qty - ?) < 1e-9",
        (b["symbol"], b["break_type"], b["broker_qty"])).fetchone()


def run(conn, broker, recon_date: str | None = None, notify=None) -> dict:
    recon_date = recon_date or datetime.now(NY).date().isoformat()
    broker_pos = {p["symbol"]: float(p["qty"]) for p in broker.get_positions()}
    internal = internal_positions(conn)
    breaks = compare(internal, broker_pos)
    ca = expected_corporate_actions([b["symbol"] for b in breaks])

    cur = conn.execute(
        "INSERT INTO recon_runs (ts, recon_date, symbols, breaks, new_breaks) VALUES (?,?,?,?,0)",
        (db.now(), recon_date, len(set(internal) | set(broker_pos)), len(breaks)))
    run_id = cur.lastrowid
    new = 0
    for b in breaks:
        notes = []
        if b["symbol"] in ca:
            notes.append(ca[b["symbol"]])
        ack = ack_for(conn, b)
        if ack:
            notes.append(f"acknowledged: {ack['note']}")
        b["explanation"] = "; ".join(notes) or None
        conn.execute(
            """INSERT INTO recon_breaks (run_id, recon_date, symbol, break_type, internal_qty, broker_qty,
               diff, explanation) VALUES (?,?,?,?,?,?,?,?)""",
            (run_id, recon_date, b["symbol"], b["break_type"], b["internal_qty"], b["broker_qty"],
             b["diff"], b["explanation"]))
        if not ack:
            new += 1
            alerts.raise_alert(
                conn, "recon_break", "WARN",
                f"{b['symbol']} {b['break_type']}: ours {b['internal_qty']:g}, broker {b['broker_qty']:g}"
                + (f" ({b['explanation']})" if b["explanation"] else ""), notify=notify)
    conn.execute("UPDATE recon_runs SET new_breaks = ? WHERE id = ?", (new, run_id))
    conn.commit()
    db.log_event(conn, "recon", "INFO" if not new else "WARNING",
                 f"reconciliation {recon_date}: {len(breaks)} break(s), {new} unacknowledged")
    return {"breaks": breaks, "new": new, "symbols": len(set(internal) | set(broker_pos))}


def acknowledge(conn, broker, symbol: str, note: str) -> str:
    """Accept the current break on `symbol` as known. A later change in quantity alerts again."""
    broker_pos = {p["symbol"]: float(p["qty"]) for p in broker.get_positions()}
    match = [b for b in compare(internal_positions(conn), broker_pos) if b["symbol"] == symbol.upper()]
    if not match:
        return f"no break on {symbol.upper()} to acknowledge"
    b = match[0]
    conn.execute("INSERT OR REPLACE INTO recon_acks VALUES (?,?,?,?,?)",
                 (b["symbol"], b["break_type"], b["broker_qty"], note, db.now()))
    conn.commit()
    return f"acknowledged {b['symbol']} {b['break_type']} at broker qty {b['broker_qty']:g}: {note}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    ap.add_argument("--ack", nargs=2, metavar=("SYMBOL", "NOTE"))
    args = ap.parse_args()

    from bot import build_broker

    if not args.mock and not (config.ALPACA_KEY and config.ALPACA_SECRET):
        # Never fall back to the mock broker here: checking risk or reconciling against fake
        # positions would report "all clear" about an account it never looked at.
        raise SystemExit("No Alpaca keys loaded. Run inside this project's .venv "
                         "(source .venv/bin/activate) so .env is read, or pass --mock.")
    use_mock = args.mock
    conn = db.connect(config.MOCK_DB_PATH if use_mock else config.DB_PATH)
    broker = build_broker(use_mock)
    if args.ack:
        print(acknowledge(conn, broker, *args.ack))
        return
    r = run(conn, broker)
    print(f"Reconciliation: {r['symbols']} symbols compared, {len(r['breaks'])} break(s), {r['new']} unacknowledged")
    for b in r["breaks"]:
        print(f"  {b['symbol']:<6} {b['break_type']:<13} ours {b['internal_qty']:>8g}  broker {b['broker_qty']:>8g}"
              f"  diff {b['diff']:>+8g}" + (f"  [{b['explanation']}]" if b["explanation"] else ""))


if __name__ == "__main__":
    main()
