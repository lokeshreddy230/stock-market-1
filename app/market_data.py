import hashlib
import math
import random
from datetime import datetime, timedelta, timezone

import requests

from app import STOCKS


def get_quote(symbol, api_key=""):
    symbol = symbol.upper()
    stock = STOCKS.get(symbol)
    if not stock:
        return None

    if api_key:
        try:
            response = requests.get(
                "https://finnhub.io/api/v1/quote",
                params={"symbol": symbol, "token": api_key},
                timeout=3,
            )
            response.raise_for_status()
            payload = response.json()
            current = float(payload.get("c") or 0)
            if math.isfinite(current) and current > 0:
                previous = float(payload.get("pc") or current)
                delta = current - previous
                if math.isfinite(previous) and previous > 0:
                    return {
                        **stock,
                        "price": current,
                        "change": delta,
                        "change_pct": delta / previous * 100,
                        "live": True,
                        "data_source": "Finnhub (may be delayed)",
                        "as_of": datetime.now(timezone.utc).isoformat(),
                    }
        except (requests.RequestException, ValueError, TypeError):
            pass

    price = float(stock["price"])
    return {
        **stock,
        "change_pct": float(stock["change"]),
        "change": price * float(stock["change"]) / 100,
        "live": False,
        "data_source": "Illustrative demo data",
        "as_of": None,
    }


def get_history(symbol, api_key="", days=30, resolution="D"):
    now = datetime.now(timezone.utc)
    if api_key:
        try:
            start = int((now - timedelta(days=days)).timestamp())
            response = requests.get(
                "https://finnhub.io/api/v1/stock/candle",
                params={"symbol": symbol, "resolution": resolution, "from": start, "to": int(now.timestamp()), "token": api_key},
                timeout=4,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("s") == "ok":
                volume_values = payload.get("v", [])
                return [
                    {
                        "time": datetime.fromtimestamp(ts, timezone.utc).strftime("%b %d %H:%M" if resolution != "D" else "%b %d"),
                        "open": o,
                        "high": h,
                        "low": l,
                        "close": c,
                        "volume": volume,
                        "live": True,
                    }
                    for index, (ts, o, h, l, c) in enumerate(
                        zip(payload["t"], payload["o"], payload["h"], payload["l"], payload["c"])
                    )
                    for volume in [volume_values[index] if index < len(volume_values) else None]
                ]
        except (requests.RequestException, ValueError, TypeError, KeyError):
            pass

    base = float(STOCKS[symbol]["price"])
    seed = int(hashlib.sha256(symbol.encode()).hexdigest()[:8], 16)
    rng = random.Random(seed)
    rows = []
    current = base * 0.92
    for index in range(days):
        opened = current
        current = max(1, current * (1 + rng.uniform(-0.018, 0.021)))
        rows.append({"time": (now - timedelta(days=days - index - 1)).strftime("%b %d"), "open": round(opened, 2), "high": round(max(opened, current) * 1.009, 2), "low": round(min(opened, current) * 0.991, 2), "close": round(current, 2), "live": False})
    rows[-1]["close"] = base
    rows[-1]["high"] = max(rows[-1]["high"], base)
    rows[-1]["low"] = min(rows[-1]["low"], base)
    return rows
