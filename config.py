"""Central config. Secrets come from the environment (or a local .env file), never from code."""
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass

DB_PATH = os.environ.get("TRADEOPS_DB", "tradeops.db")
MOCK_DB_PATH = os.environ.get("TRADEOPS_MOCK_DB", "tradeops_mock.db")
MOCK_STATE_PATH = os.environ.get("TRADEOPS_MOCK_STATE", "mock_state.json")

ALPACA_KEY = os.environ.get("ALPACA_API_KEY", "")
ALPACA_SECRET = os.environ.get("ALPACA_API_SECRET", "")

# The strategy is a stand-in. Its only job is to generate realistic order flow
# (buys, sells, positions) for the ops layer to monitor.
UNIVERSE = ["SPY", "QQQ", "IWM", "DIA", "TLT"]
HOLDINGS_PER_DAY = 3
TARGET_GROSS_NOTIONAL = 30_000.0

# Pre-trade guard: any single order above this notional is blocked and logged.
MAX_ORDER_NOTIONAL = 15_000.0

# ---- Risk limits, checked after every run by risk.py ----------------------------------------
# The strategy targets ~$30,000 gross across 3 names (~$10,000 each); limits sit above that so a
# breach means something is wrong, not that the strategy traded normally.
MAX_GROSS_EXPOSURE = 36_000.0      # total market value of all positions, longs and shorts
MAX_POSITION_NOTIONAL = 13_000.0   # any single name
MAX_ORDERS_PER_DAY = 10            # the strategy needs at most 6 (3 sells + 3 buys)
MAX_DAILY_DRAWDOWN_PCT = 2.0       # equity drop vs the previous day's last snapshot

# Heartbeat: if no successful run is logged by this time on a weekday, raise a critical alert.
HEARTBEAT_DEADLINE = "10:15"       # New York time

# Alert delivery. ntfy.sh pushes a notification to your phone with no account; pick a long,
# hard-to-guess topic name, since anyone who knows it can read it. Leave empty to only log alerts.
NTFY_TOPIC = os.environ.get("NTFY_TOPIC", "")

# Reconciliation: corp-actions-monitor's database, used to explain breaks caused by corporate actions.
# Optional; reconciliation runs without it (e.g. on the server, where the monitor isn't installed).
CORP_ACTIONS_DB = os.environ.get("CORP_ACTIONS_DB", "../corp-actions-monitor/corp_actions.db")
