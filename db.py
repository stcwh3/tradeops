"""Thin SQLite helpers. Every write goes through here so behavior stays consistent and testable."""
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_PATH = Path(__file__).with_name("schema.sql")

# Order statuses after which nothing more will happen at the broker.
# "error" is NOT final: a submit can fail after the broker already accepted the order, so error
# orders are re-checked on every sync. "not_sent" means the broker confirmed it never got the order.
TERMINAL_STATUSES = {"filled", "canceled", "expired", "rejected", "blocked", "not_sent"}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def connect(path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA_PATH.read_text())
    return conn


def log_event(conn, component: str, level: str, message: str) -> None:
    conn.execute(
        "INSERT INTO events (ts, component, level, message) VALUES (?, ?, ?, ?)",
        (now(), component, level, message),
    )
    conn.commit()


def get_order(conn, client_order_id: str):
    return conn.execute(
        "SELECT * FROM orders WHERE client_order_id = ?", (client_order_id,)
    ).fetchone()


def insert_order(conn, *, client_order_id, trade_date, symbol, side, qty, status, error=None) -> None:
    conn.execute(
        """INSERT INTO orders
           (client_order_id, trade_date, symbol, side, qty, status, updated_at, error)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (client_order_id, trade_date, symbol, side, qty, status, now(), error),
    )
    conn.commit()


def update_order_from_broker(conn, client_order_id: str, res: dict, *, submitted: bool = False) -> None:
    conn.execute(
        """UPDATE orders SET
               broker_order_id  = COALESCE(?, broker_order_id),
               status           = ?,
               filled_qty       = ?,
               filled_avg_price = ?,
               filled_at        = ?,
               submitted_at     = CASE WHEN ? THEN ? ELSE submitted_at END,
               updated_at       = ?,
               error            = NULL
           WHERE client_order_id = ?""",
        (
            res.get("broker_order_id"),
            res["status"],
            res.get("filled_qty") or 0,
            res.get("filled_avg_price"),
            res.get("filled_at"),
            1 if submitted else 0,
            now(),
            now(),
            client_order_id,
        ),
    )
    conn.commit()


def mark_order_error(conn, client_order_id: str, error: str) -> None:
    conn.execute(
        "UPDATE orders SET status = 'error', error = ?, updated_at = ? WHERE client_order_id = ?",
        (error, now(), client_order_id),
    )
    conn.commit()


def open_orders(conn):
    placeholders = ",".join("?" for _ in TERMINAL_STATUSES)
    return conn.execute(
        f"SELECT * FROM orders WHERE status NOT IN ({placeholders})",
        tuple(TERMINAL_STATUSES),
    ).fetchall()


def snapshot_account(conn, acct: dict) -> None:
    conn.execute(
        "INSERT INTO account_snapshots (ts, equity, cash, buying_power) VALUES (?, ?, ?, ?)",
        (now(), acct["equity"], acct["cash"], acct["buying_power"]),
    )
    conn.commit()


def snapshot_positions(conn, positions: list[dict]) -> None:
    ts = now()
    conn.executemany(
        """INSERT INTO position_snapshots (ts, symbol, qty, market_value, avg_entry_price)
           VALUES (?, ?, ?, ?, ?)""",
        [(ts, p["symbol"], p["qty"], p.get("market_value"), p.get("avg_entry_price")) for p in positions],
    )
    conn.commit()


def mark_order_status(conn, client_order_id: str, status: str) -> None:
    conn.execute("UPDATE orders SET status = ?, updated_at = ? WHERE client_order_id = ?",
                 (status, now(), client_order_id))
    conn.commit()
