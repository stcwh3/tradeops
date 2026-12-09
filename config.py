"""Central config. Secrets come from the environment (or a local .env file), never from code."""
import os

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:  # python-dotenv is optional
    pass

DB_PATH = os.environ.get("TRADEOPS_DB", "tradeops.db")
MOCK_DB_PATH = os.environ.get("TRADEOPS_MOCK_DB", "tradeops_mock.db")

ALPACA_KEY = os.environ.get("ALPACA_API_KEY", "")
ALPACA_SECRET = os.environ.get("ALPACA_API_SECRET", "")

# The strategy is a stand-in. Its only job is to generate realistic order flow
# (buys, sells, positions) for the ops layer to monitor.
UNIVERSE = ["SPY", "QQQ", "IWM", "DIA", "TLT"]
HOLDINGS_PER_DAY = 3
TARGET_GROSS_NOTIONAL = 30_000.0

# Pre-trade guard: any single order above this notional is blocked and logged.
MAX_ORDER_NOTIONAL = 15_000.0
