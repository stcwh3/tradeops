"""Rewrite the README's track-record line from the database.

    python3 track_record.py          # update README.md in place
    python3 track_record.py --check  # print the line without changing anything

pull_from_server.sh calls this after copying the server's database, so the README matches the
data. It runs on your own computer, never on the server, so the server's copy of the repo stays
clean and `git pull` there always works. Committing the change is left to a person.
"""
import re
import sqlite3
import sys
from pathlib import Path

import config

LINE_RE = re.compile(r"^\*\*Track record:\*\*.*$", re.MULTILINE)


def build_line(conn) -> str:
    days, orders, buys, sells, filled = conn.execute(
        """SELECT COUNT(DISTINCT trade_date), COUNT(*),
                  SUM(side = 'buy'), SUM(side = 'sell'), SUM(status = 'filled')
           FROM orders"""
    ).fetchone()
    errors = conn.execute("SELECT COUNT(*) FROM events WHERE level = 'ERROR'").fetchone()[0]
    fill_pct = 100.0 * (filled or 0) / orders if orders else 0.0
    def n(count, word):
        count = count or 0
        return f"{count} {word}{'' if count == 1 else 's'}"

    return (f"**Track record:** {n(days, 'trading day')}, {n(orders, 'order')} "
            f"({n(buys, 'buy')}, {n(sells, 'sell')}), {fill_pct:.0f}% filled, {n(errors, 'error')}.")


def main() -> None:
    conn = sqlite3.connect(f"file:{config.DB_PATH}?mode=ro", uri=True)
    line = build_line(conn)
    if "--check" in sys.argv:
        print(line)
        return
    readme = Path(__file__).with_name("README.md")
    text = readme.read_text()
    if not LINE_RE.search(text):
        sys.exit("README has no '**Track record:**' line to update")
    readme.write_text(LINE_RE.sub(line, text, count=1))
    print(line)


if __name__ == "__main__":
    main()
