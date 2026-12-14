-- tradeops schema (SQLite). Applied automatically by db.connect().
-- All timestamps are ISO-8601 UTC strings.

CREATE TABLE IF NOT EXISTS orders (
    id                INTEGER PRIMARY KEY,
    client_order_id   TEXT    NOT NULL UNIQUE,   -- our idempotency key: <date>-<symbol>-<side>
    broker_order_id   TEXT,
    trade_date        TEXT    NOT NULL,
    symbol            TEXT    NOT NULL,
    side              TEXT    NOT NULL CHECK (side IN ('buy', 'sell')),
    qty               INTEGER NOT NULL,
    order_type        TEXT    NOT NULL DEFAULT 'market',
    status            TEXT    NOT NULL,          -- pending_submit | blocked | error | broker statuses
    filled_qty        REAL    NOT NULL DEFAULT 0,
    filled_avg_price  REAL,
    submitted_at      TEXT,
    filled_at         TEXT,
    updated_at        TEXT    NOT NULL,
    error             TEXT
);
CREATE INDEX IF NOT EXISTS idx_orders_date   ON orders (trade_date);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders (status);

CREATE TABLE IF NOT EXISTS account_snapshots (
    id            INTEGER PRIMARY KEY,
    ts            TEXT NOT NULL,
    equity        REAL NOT NULL,
    cash          REAL NOT NULL,
    buying_power  REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS position_snapshots (
    id                INTEGER PRIMARY KEY,
    ts                TEXT NOT NULL,
    symbol            TEXT NOT NULL,
    qty               REAL NOT NULL,
    market_value      REAL,
    avg_entry_price   REAL
);
CREATE INDEX IF NOT EXISTS idx_pos_ts ON position_snapshots (ts);

-- Generic structured log: every component writes here so incidents can be reconstructed with SQL.
CREATE TABLE IF NOT EXISTS events (
    id         INTEGER PRIMARY KEY,
    ts         TEXT NOT NULL,
    component  TEXT NOT NULL,
    level      TEXT NOT NULL,                    -- INFO | WARNING | ERROR
    message    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_ts ON events (ts);

-- Raised by the monitor (Day 3+). Kept here so the schema is stable from day one.
CREATE TABLE IF NOT EXISTS alerts (
    id           INTEGER PRIMARY KEY,
    ts           TEXT NOT NULL,
    rule         TEXT NOT NULL,                  -- e.g. max_gross_exposure, stale_data, rejected_orders
    severity     TEXT NOT NULL,                  -- WARN | CRIT
    message      TEXT NOT NULL,
    resolved_at  TEXT
);

-- Nightly reconciliation: our book (rebuilt from our own fills) vs the broker's positions.
CREATE TABLE IF NOT EXISTS recon_runs (
    id          INTEGER PRIMARY KEY,
    ts          TEXT NOT NULL,
    recon_date  TEXT NOT NULL,
    symbols     INTEGER NOT NULL,          -- symbols compared
    breaks      INTEGER NOT NULL,          -- symbols that disagree
    new_breaks  INTEGER NOT NULL           -- of those, not acknowledged before
);

CREATE TABLE IF NOT EXISTS recon_breaks (
    id            INTEGER PRIMARY KEY,
    run_id        INTEGER NOT NULL REFERENCES recon_runs(id),
    recon_date    TEXT NOT NULL,
    symbol        TEXT NOT NULL,
    break_type    TEXT NOT NULL,           -- QTY_BREAK | BROKER_ONLY | INTERNAL_ONLY
    internal_qty  REAL NOT NULL,
    broker_qty    REAL NOT NULL,
    diff          REAL NOT NULL,           -- broker minus internal
    explanation   TEXT                     -- known cause, if one was found
);

-- Breaks a person has looked at and accepted, e.g. a position bought by hand outside the bot.
-- An acknowledged break stays in every report but no longer raises an alert.
CREATE TABLE IF NOT EXISTS recon_acks (
    symbol        TEXT NOT NULL,
    break_type    TEXT NOT NULL,
    broker_qty    REAL NOT NULL,           -- the ack covers this exact quantity only
    note          TEXT NOT NULL,
    acked_at      TEXT NOT NULL,
    PRIMARY KEY (symbol, break_type, broker_qty)
);
