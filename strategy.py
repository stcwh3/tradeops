"""A deliberately boring stand-in strategy.

Each trading day it holds an equal-notional basket of HOLDINGS_PER_DAY symbols from the universe,
rotating the basket by one name per day. That guarantees daily buys and sells for the ops layer to
monitor, reconcile, and break on purpose. It has no alpha and is not meant to.
"""
from __future__ import annotations

import math
from datetime import date


def todays_holdings(d: date, universe: list[str], k: int) -> list[str]:
    start = d.toordinal() % len(universe)
    return [universe[(start + i) % len(universe)] for i in range(k)]


def target_quantities(
    d: date, universe: list[str], k: int, gross_notional: float, prices: dict[str, float]
) -> dict[str, int]:
    held = set(todays_holdings(d, universe, k))
    per_name = gross_notional / k
    return {s: (math.floor(per_name / prices[s]) if s in held else 0) for s in universe}


def plan_orders(targets: dict[str, int], current_qty: dict[str, float]) -> list[tuple[str, str, int]]:
    """Return (symbol, side, qty) orders, sells first so cash is freed before buys."""
    orders = []
    for symbol, target in targets.items():
        diff = target - int(current_qty.get(symbol, 0))
        if diff > 0:
            orders.append((symbol, "buy", diff))
        elif diff < 0:
            orders.append((symbol, "sell", -diff))
    orders.sort(key=lambda o: 0 if o[1] == "sell" else 1)
    return orders
