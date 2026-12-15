"""Broker adapters. The bot only talks to the small interface below, so the same code runs
against Alpaca paper trading or the offline MockBroker.

Every method returns plain dicts/floats so nothing broker-specific leaks into the rest of the app.
Order dicts always have: broker_order_id, status, filled_qty, filled_avg_price, filled_at.
"""
from __future__ import annotations

import json
import os
import random
from datetime import datetime, timezone


class AlpacaBroker:
    """Alpaca paper trading via alpaca-py. Always paper unless you explicitly change it."""

    def __init__(self, key: str, secret: str, paper: bool = True):
        from alpaca.data.historical import StockHistoricalDataClient
        from alpaca.trading.client import TradingClient

        self.trading = TradingClient(key, secret, paper=paper)
        self.data = StockHistoricalDataClient(key, secret)

    def is_market_open(self) -> bool:
        return bool(self.trading.get_clock().is_open)

    def get_account(self) -> dict:
        a = self.trading.get_account()
        return {"equity": float(a.equity), "cash": float(a.cash), "buying_power": float(a.buying_power)}

    def get_positions(self) -> list[dict]:
        return [
            {
                "symbol": p.symbol,
                "qty": float(p.qty),
                "market_value": float(p.market_value),
                "avg_entry_price": float(p.avg_entry_price),
            }
            for p in self.trading.get_all_positions()
        ]

    def get_prices(self, symbols: list[str]) -> dict[str, float]:
        from alpaca.data.requests import StockLatestTradeRequest

        trades = self.data.get_stock_latest_trade(StockLatestTradeRequest(symbol_or_symbols=symbols))
        return {sym: float(t.price) for sym, t in trades.items()}

    def submit_market_order(self, symbol: str, qty: int, side: str, client_order_id: str) -> dict:
        from alpaca.trading.enums import OrderSide, TimeInForce
        from alpaca.trading.requests import MarketOrderRequest

        req = MarketOrderRequest(
            symbol=symbol,
            qty=qty,
            side=OrderSide.BUY if side == "buy" else OrderSide.SELL,
            time_in_force=TimeInForce.DAY,
            client_order_id=client_order_id,
        )
        return self._to_dict(self.trading.submit_order(order_data=req))

    def get_order(self, client_order_id: str) -> dict:
        return self._to_dict(self.trading.get_order_by_client_id(client_order_id))

    def find_order(self, client_order_id: str) -> dict | None:
        """The order, or None if the broker has no order with this id. Other errors are raised."""
        try:
            return self.get_order(client_order_id)
        except Exception as exc:
            if getattr(exc, "status_code", None) == 404 or "not found" in str(exc).lower():
                return None
            raise

    @staticmethod
    def _to_dict(o) -> dict:
        return {
            "broker_order_id": str(o.id),
            "status": getattr(o.status, "value", str(o.status)),
            "filled_qty": float(o.filled_qty or 0),
            "filled_avg_price": float(o.filled_avg_price) if o.filled_avg_price else None,
            "filled_at": o.filled_at.isoformat() if o.filled_at else None,
        }


class MockBroker:
    """Offline fake broker with state persisted to a JSON file, so repeated runs behave like
    consecutive days. Orders fill instantly at the current (random-walk) price.

    Failure injection for the Day 8 drills, via the MOCK_FAIL environment variable:
        MOCK_FAIL=reject   -> every order comes back 'rejected'
        MOCK_FAIL=raise    -> submit_market_order raises ConnectionError
        MOCK_FAIL=raise_after_send -> the order IS accepted and filled, then the reply is lost
                              (ConnectionError): the case where "error" may really be live
    """

    START_PRICES = {"SPY": 600.0, "QQQ": 520.0, "IWM": 230.0, "DIA": 440.0, "TLT": 90.0}

    def __init__(self, state_path: str = "mock_state.json", seed: int | None = None):
        self.path = state_path
        self.rng = random.Random(seed)
        self.state = self._load()

    # -- persistence -------------------------------------------------------
    def _load(self) -> dict:
        if os.path.exists(self.path):
            with open(self.path) as f:
                return json.load(f)
        return {"cash": 100_000.0, "positions": {}, "orders": {}, "prices": {}}

    def _save(self) -> None:
        with open(self.path, "w") as f:
            json.dump(self.state, f, indent=2)

    # -- interface -----------------------------------------------------------
    def is_market_open(self) -> bool:
        return True

    def get_prices(self, symbols: list[str]) -> dict[str, float]:
        out = {}
        for s in symbols:
            p = self.state["prices"].get(s, self.START_PRICES.get(s, 100.0))
            p = round(p * (1 + self.rng.gauss(0, 0.002)), 2)
            self.state["prices"][s] = p
            out[s] = p
        self._save()
        return out

    def get_positions(self) -> list[dict]:
        out = []
        for sym, pos in self.state["positions"].items():
            if pos["qty"] == 0:
                continue
            price = self.state["prices"].get(sym, pos["avg_entry_price"])
            out.append(
                {
                    "symbol": sym,
                    "qty": float(pos["qty"]),
                    "market_value": round(pos["qty"] * price, 2),
                    "avg_entry_price": pos["avg_entry_price"],
                }
            )
        return out

    def get_account(self) -> dict:
        mv = sum(p["market_value"] for p in self.get_positions())
        equity = self.state["cash"] + mv
        return {"equity": round(equity, 2), "cash": round(self.state["cash"], 2), "buying_power": round(self.state["cash"], 2)}

    def submit_market_order(self, symbol: str, qty: int, side: str, client_order_id: str) -> dict:
        mode = os.environ.get("MOCK_FAIL", "")
        if mode == "raise":
            raise ConnectionError("MockBroker: simulated connection failure")
        if client_order_id in self.state["orders"]:
            raise ValueError("client_order_id must be unique")  # mirrors the real broker's duplicate rejection

        order = {
            "broker_order_id": f"mock-{len(self.state['orders']) + 1}",
            "status": "new",
            "filled_qty": 0.0,
            "filled_avg_price": None,
            "filled_at": None,
        }
        price = self.state["prices"].get(symbol, self.START_PRICES.get(symbol, 100.0))
        pos = self.state["positions"].setdefault(symbol, {"qty": 0, "avg_entry_price": price})

        if mode == "reject":
            order["status"] = "rejected"
        elif side == "buy" and qty * price > self.state["cash"]:
            order["status"] = "rejected"  # insufficient buying power
        elif side == "sell" and qty > pos["qty"]:
            order["status"] = "rejected"  # would go short; not allowed in the mock
        else:
            if side == "buy":
                total = pos["qty"] + qty
                pos["avg_entry_price"] = round((pos["qty"] * pos["avg_entry_price"] + qty * price) / total, 4)
                pos["qty"] = total
                self.state["cash"] -= qty * price
            else:
                pos["qty"] -= qty
                self.state["cash"] += qty * price
            order.update(
                status="filled",
                filled_qty=float(qty),
                filled_avg_price=price,
                filled_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            )

        self.state["orders"][client_order_id] = order
        self._save()
        if mode == "raise_after_send":
            raise ConnectionError("MockBroker: order accepted, then the connection dropped")
        return order

    def get_order(self, client_order_id: str) -> dict:
        if client_order_id not in self.state["orders"]:
            raise KeyError(f"order not found: {client_order_id}")
        return self.state["orders"][client_order_id]

    def find_order(self, client_order_id: str) -> dict | None:
        if os.environ.get("MOCK_FAIL", "") == "raise":
            raise ConnectionError("MockBroker: simulated connection failure")
        return self.state["orders"].get(client_order_id)
