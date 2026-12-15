"""The trading bot. One invocation = one run (designed to be started by cron/systemd, not to loop).

Ops behaviors worth pointing at in an interview:
  * Idempotent: client_order_id = <date>-<symbol>-<side>, so re-running the same day never double-trades.
  * Pre-trade guard: oversized orders are blocked and recorded instead of sent.
  * Everything is written to SQL (orders, snapshots, events) so any incident can be reconstructed.
  * Order sync is separate from submission, so a crash between 'submit' and 'record' self-heals next run.

Usage:
    python bot.py --mock            # offline, no API keys needed
    python bot.py                   # Alpaca paper (needs ALPACA_API_KEY / ALPACA_API_SECRET)
    python bot.py --sync-only       # just refresh order statuses
    python bot.py --force           # run even if the market is closed
"""
from __future__ import annotations

import argparse
import logging
from datetime import date, datetime
from zoneinfo import ZoneInfo

import config
import db
import strategy

NY = ZoneInfo("America/New_York")
log = logging.getLogger("bot")


def sync_orders(broker, conn) -> int:
    """Refresh every non-final order from the broker, including ones marked "error".

    An "error" order may really be live: the broker can accept an order and the reply can still be
    lost. So each one is looked up by its id. If the broker has it, its real status is recorded.
    If the broker confirms it never received it, it becomes "not_sent" and the next run may retry.
    """
    updated = 0
    for row in db.open_orders(conn):
        cid = row["client_order_id"]
        try:
            res = broker.find_order(cid)
        except Exception as exc:  # network error: leave it for the next sync
            db.log_event(conn, "bot", "WARNING", f"sync failed for {cid}: {exc}")
            continue
        if res is None:
            if row["status"] in ("error", "pending_submit"):
                db.mark_order_status(conn, cid, "not_sent")
                db.log_event(conn, "bot", "WARNING", f"{cid} confirmed not at broker; marked not_sent (safe to retry)")
                updated += 1
            continue
        if row["status"] == "error":
            db.log_event(conn, "bot", "WARNING", f"{cid} was marked error but is live at broker: {res['status']}")
        db.update_order_from_broker(conn, cid, res)
        updated += 1
    return updated


def next_order_id(conn, base: str) -> str | None:
    """The id to use for this order today, or None if it was already handled.

    The first attempt uses the base id. Only an attempt the broker confirmed it never received
    ("not_sent") may be retried, under a new id (<base>-r1, -r2, ...), so a retry can never
    duplicate an order the broker actually has.
    """
    cid, n = base, 0
    while True:
        row = db.get_order(conn, cid)
        if row is None:
            return cid
        if row["status"] != "not_sent":
            return None
        n += 1
        cid = f"{base}-r{n}"


def run_once(broker, conn, today: date | None = None, force: bool = False) -> dict:
    today = today or datetime.now(NY).date()
    summary = {"date": today.isoformat(), "submitted": 0, "skipped_duplicate": 0, "blocked": 0, "errors": 0}
    db.log_event(conn, "bot", "INFO", f"run start for {today}")

    if not force and not broker.is_market_open():
        db.log_event(conn, "bot", "INFO", "market closed; nothing to do")
        return summary

    db.snapshot_account(conn, broker.get_account())
    positions = broker.get_positions()
    db.snapshot_positions(conn, positions)
    current = {p["symbol"]: p["qty"] for p in positions}

    prices = broker.get_prices(config.UNIVERSE)
    targets = strategy.target_quantities(
        today, config.UNIVERSE, config.HOLDINGS_PER_DAY, config.TARGET_GROSS_NOTIONAL, prices
    )

    for symbol, side, qty in strategy.plan_orders(targets, current):
        base = f"{today.isoformat()}-{symbol}-{side}"
        cid = next_order_id(conn, base)
        if cid is None:
            summary["skipped_duplicate"] += 1
            db.log_event(conn, "bot", "INFO", f"duplicate skipped: {base}")
            continue

        notional = qty * prices[symbol]
        if notional > config.MAX_ORDER_NOTIONAL:
            msg = f"order notional {notional:,.0f} exceeds limit {config.MAX_ORDER_NOTIONAL:,.0f}"
            db.insert_order(conn, client_order_id=cid, trade_date=today.isoformat(), symbol=symbol,
                            side=side, qty=qty, status="blocked", error=msg)
            db.log_event(conn, "bot", "WARNING", f"BLOCKED {cid}: {msg}")
            summary["blocked"] += 1
            continue

        # Record intent BEFORE sending, so a crash mid-send leaves evidence behind.
        db.insert_order(conn, client_order_id=cid, trade_date=today.isoformat(), symbol=symbol,
                        side=side, qty=qty, status="pending_submit")
        try:
            res = broker.submit_market_order(symbol, qty, side, cid)
            db.update_order_from_broker(conn, cid, res, submitted=True)
            summary["submitted"] += 1
            db.log_event(conn, "bot", "INFO", f"submitted {cid} qty={qty} -> {res['status']}")
        except Exception as exc:
            db.mark_order_error(conn, cid, str(exc))
            db.log_event(conn, "bot", "ERROR", f"submit failed for {cid}: {exc}")
            summary["errors"] += 1

    sync_orders(broker, conn)
    db.log_event(conn, "bot", "INFO", f"run complete: {summary}")
    return summary


def build_broker(use_mock: bool):
    if use_mock or not (config.ALPACA_KEY and config.ALPACA_SECRET):
        if not use_mock:
            log.warning("No Alpaca keys found; falling back to MockBroker")
        from broker import MockBroker

        return MockBroker(config.MOCK_STATE_PATH)
    from broker import AlpacaBroker

    return AlpacaBroker(config.ALPACA_KEY, config.ALPACA_SECRET, paper=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mock", action="store_true", help="use the offline MockBroker")
    parser.add_argument("--force", action="store_true", help="run even if the market is closed")
    parser.add_argument("--sync-only", action="store_true", help="only refresh order statuses")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    use_mock = args.mock or not (config.ALPACA_KEY and config.ALPACA_SECRET)
    conn = db.connect(config.MOCK_DB_PATH if use_mock else config.DB_PATH)
    broker = build_broker(use_mock)

    if args.sync_only:
        print(f"updated {sync_orders(broker, conn)} orders")
    else:
        print(run_once(broker, conn, force=args.force))


if __name__ == "__main__":
    main()