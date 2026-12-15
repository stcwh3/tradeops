"""Post-trade risk checks. Runs after each trading run (see run_daily.sh).

Checks the live account and positions against the limits in config.py, plus orders sent today,
and raises an alert for each breach:

  max_gross_exposure    total position value above MAX_GROSS_EXPOSURE
  max_position          any one name above MAX_POSITION_NOTIONAL
  max_orders_per_day    more orders today than MAX_ORDERS_PER_DAY
  daily_drawdown        equity down more than MAX_DAILY_DRAWDOWN_PCT since the last snapshot
  unknown_position      a position outside the strategy's universe (bought by hand, or a
                        symbol changed by a corporate action)
  failed_orders         any order rejected, errored or never received by the broker today

    python3 risk.py            # live (Alpaca paper)
    python3 risk.py --mock     # against the mock broker
"""
from __future__ import annotations

import argparse
from datetime import datetime
from zoneinfo import ZoneInfo

import alerts
import config
import db

NY = ZoneInfo("America/New_York")


def evaluate(conn, positions: list[dict], account: dict, today: str) -> list[tuple[str, str, str]]:
    """Return (rule, severity, message) for every breach. Pure: reads the DB, writes nothing."""
    found = []

    gross = sum(abs(p.get("market_value") or 0) for p in positions)
    if gross > config.MAX_GROSS_EXPOSURE:
        found.append(("max_gross_exposure", "CRIT",
                      f"gross exposure ${gross:,.0f} exceeds limit ${config.MAX_GROSS_EXPOSURE:,.0f}"))

    for p in positions:
        mv = abs(p.get("market_value") or 0)
        if mv > config.MAX_POSITION_NOTIONAL:
            found.append(("max_position", "WARN",
                          f"{p['symbol']} position ${mv:,.0f} exceeds per-name limit ${config.MAX_POSITION_NOTIONAL:,.0f}"))
        if p["symbol"] not in config.UNIVERSE:
            found.append(("unknown_position", "WARN",
                          f"{p['symbol']} ({p['qty']:g} shares, ${mv:,.2f}) is outside the strategy universe"))

    rejected = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE trade_date = ? AND status IN ('rejected', 'error', 'not_sent')",
        (today,)).fetchone()[0]
    if rejected:
        found.append(("failed_orders", "CRIT",
                      f"{rejected} order(s) rejected or failed today; check the events log"))

    n_orders = conn.execute("SELECT COUNT(*) FROM orders WHERE trade_date = ?", (today,)).fetchone()[0]
    if n_orders > config.MAX_ORDERS_PER_DAY:
        found.append(("max_orders_per_day", "CRIT",
                      f"{n_orders} orders today exceeds limit {config.MAX_ORDERS_PER_DAY}"))

    prev = conn.execute(
        "SELECT equity FROM account_snapshots WHERE substr(ts, 1, 10) < ? ORDER BY id DESC LIMIT 1", (today,)
    ).fetchone()
    if prev and prev["equity"]:
        change_pct = 100.0 * (account["equity"] - prev["equity"]) / prev["equity"]
        if change_pct < -config.MAX_DAILY_DRAWDOWN_PCT:
            found.append(("daily_drawdown", "CRIT",
                          f"equity down {abs(change_pct):.2f}% since last close (limit {config.MAX_DAILY_DRAWDOWN_PCT}%)"))
    return found


def run(conn, broker, today: str | None = None, notify=None) -> list[tuple[str, str, str]]:
    today = today or datetime.now(NY).date().isoformat()
    positions = broker.get_positions()
    account = broker.get_account()
    db.snapshot_positions(conn, positions)   # post-trade snapshot, so the record shows what was checked
    db.snapshot_account(conn, account)
    breaches = evaluate(conn, positions, account, today)
    for rule, severity, message in breaches:
        alerts.raise_alert(conn, rule, severity, message, notify=notify)
    db.log_event(conn, "risk", "INFO", f"risk check: {len(breaches)} breach(es)")
    return breaches


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mock", action="store_true")
    args = ap.parse_args()

    from bot import build_broker

    if not args.mock and not (config.ALPACA_KEY and config.ALPACA_SECRET):
        # Never fall back to the mock broker here: checking risk or reconciling against fake
        # positions would report "all clear" about an account it never looked at.
        raise SystemExit("No Alpaca keys loaded. Run inside this project's .venv "
                         "(source .venv/bin/activate) so .env is read, or pass --mock.")
    use_mock = args.mock
    conn = db.connect(config.MOCK_DB_PATH if use_mock else config.DB_PATH)
    breaches = run(conn, build_broker(use_mock))
    print(f"Risk check: {len(breaches)} breach(es)")
    for rule, severity, message in breaches:
        print(f"  {severity:<4} {rule:<20} {message}")


if __name__ == "__main__":
    main()
