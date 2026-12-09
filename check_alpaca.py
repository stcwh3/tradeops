import config
from alpaca.trading.client import TradingClient

client = TradingClient(config.ALPACA_KEY, config.ALPACA_SECRET, paper=True)
acct = client.get_account()
print("status:", acct.status, "| equity:", acct.equity, "| buying power:", acct.buying_power)
print("market open:", client.get_clock().is_open)