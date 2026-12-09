"""Daily ops report.

    python3 report.py          # real paper-trading database
    python3 report.py --mock   # mock database
"""
import sqlite3
import sys

import config

path = config.MOCK_DB_PATH if "--mock" in sys.argv else config.DB_PATH
conn = sqlite3.connect(path)


def show(title, sql):
    cur = conn.execute(sql)
    cols = [c[0] for c in cur.description]
    rows = cur.fetchall()
    print(f"\n== {title} ==")
    if not rows:
        print("(none)")
        return
    widths = [max(len(str(x)) for x in [c] + [r[i] for r in rows]) for i, c in enumerate(cols)]
    print("  ".join(c.ljust(w) for c, w in zip(cols, widths)))
    for r in rows:
        print("  ".join(str(x).ljust(w) for x, w in zip(r, widths)))


show("Orders by day and status", """
    SELECT trade_date, status, COUNT(*) AS orders
    FROM orders GROUP BY trade_date, status ORDER BY trade_date DESC, status""")

show("Fill rate by day", """
    SELECT trade_date,
           COUNT(*) AS orders,
           SUM(status = 'filled') AS filled,
           ROUND(100.0 * SUM(status = 'filled') / COUNT(*), 1) AS fill_pct
    FROM orders GROUP BY trade_date ORDER BY trade_date DESC""")

show("Book rebuilt from our own fills", """
    SELECT symbol,
           SUM(CASE side WHEN 'buy' THEN filled_qty ELSE -filled_qty END) AS net_qty,
           ROUND(SUM(CASE side WHEN 'buy' THEN filled_qty * filled_avg_price
                               ELSE -filled_qty * filled_avg_price END), 2) AS net_cost
    FROM orders WHERE filled_qty > 0
    GROUP BY symbol HAVING net_qty != 0 ORDER BY symbol""")

show("Latest account snapshot", """
    SELECT ts, equity, cash, buying_power FROM account_snapshots ORDER BY id DESC LIMIT 1""")

show("Warnings and errors (latest 10)", """
    SELECT ts, component, level, message FROM events
    WHERE level IN ('WARNING', 'ERROR') ORDER BY id DESC LIMIT 10""")
