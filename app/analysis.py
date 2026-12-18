from statistics import mean


def _ema(values, period):
    multiplier = 2 / (period + 1)
    result = values[0]
    for value in values[1:]:
        result = value * multiplier + result * (1 - multiplier)
    return result


def analyze_stock(symbol, quote, history):
    closes = [float(row["close"]) for row in history if row.get("close") is not None]
    complete_history = len(closes) >= 26 and all(row.get("live") for row in history)
    live_quote = bool(quote and quote.get("live"))

    sma20 = mean(closes[-20:]) if len(closes) >= 20 else None
    sma50 = mean(closes[-50:]) if len(closes) >= 50 else None
    changes = [current - previous for previous, current in zip(closes, closes[1:])]
    gains = [max(change, 0) for change in changes[-14:]]
    losses = [abs(min(change, 0)) for change in changes[-14:]]
    if len(changes) >= 14:
        average_gain = mean(gains)
        average_loss = mean(losses)
        rsi = 100 if average_loss == 0 else 100 - 100 / (1 + average_gain / average_loss)
    else:
        rsi = None
    macd = _ema(closes, 12) - _ema(closes, 26) if len(closes) >= 26 else None
    volatility = None
    if len(changes) >= 2:
        returns = [change / previous for change, previous in zip(changes[-20:], closes[-21:-1]) if previous]
        volatility = (sum((item - mean(returns)) ** 2 for item in returns) / len(returns)) ** 0.5 * 100 if returns else None
    volumes = [float(row["volume"]) for row in history if row.get("volume") is not None and float(row["volume"]) > 0]
    average_volume = mean(volumes[-20:]) if volumes else None

    indicators = {
        "rsi_14": round(rsi, 2) if rsi is not None else None,
        "sma_20": round(sma20, 2) if sma20 is not None else None,
        "sma_50": round(sma50, 2) if sma50 is not None else None,
        "macd": round(macd, 4) if macd is not None else None,
        "volatility_20d_pct": round(volatility, 2) if volatility is not None else None,
        "average_volume_20d": round(average_volume, 2) if average_volume is not None else None,
    }

    if not quote or not history:
        return {
            "symbol": symbol,
            "recommendation": "INSUFFICIENT DATA",
            "confidence": None,
            "confidence_label": "Not available",
            "explanation": "There is not enough market data to calculate technical indicators.",
            "bullish_signals": [],
            "bearish_signals": [],
            "risks": ["Market data is unavailable."],
            "indicators": indicators,
            "short_term_outlook": "Unavailable until verified market data is available.",
            "long_term_outlook": "Unavailable until verified market data is available.",
            "data_source": "Unavailable",
            "data_is_live": False,
        }

    bullish = []
    bearish = []
    current_price = float(quote["price"])
    if sma20 is not None:
        (bullish if current_price > sma20 else bearish).append(
            f"Price is {'above' if current_price > sma20 else 'below'} its 20-period average."
        )
    if sma50 is not None:
        (bullish if current_price > sma50 else bearish).append(
            f"Price is {'above' if current_price > sma50 else 'below'} its 50-period average."
        )
    if macd is not None:
        (bullish if macd > 0 else bearish).append(
            f"MACD is {'positive' if macd > 0 else 'negative'}."
        )
    if rsi is not None:
        if rsi < 30:
            bullish.append("RSI is below 30, which can indicate oversold conditions.")
        elif rsi > 70:
            bearish.append("RSI is above 70, which can indicate overbought conditions.")
        else:
            bullish.append("RSI is between 30 and 70, without an extreme reading.")

    data_is_live = live_quote and complete_history
    available_votes = len(bullish) + len(bearish)
    if not data_is_live:
        recommendation = "INSUFFICIENT DATA"
        confidence = None
        explanation = (
            "A BUY/SELL/HOLD signal is withheld because the quote or historical prices are "
            "illustrative rather than verified provider data."
        )
    elif not available_votes:
        recommendation = "INSUFFICIENT DATA"
        confidence = None
        explanation = "There are not enough observations to form a technical signal."
    else:
        score = len(bullish) - len(bearish)
        recommendation = "BUY" if score >= 2 else "SELL" if score <= -2 else "HOLD"
        confidence = round(50 + 50 * abs(score) / available_votes)
        explanation = (
            f"{len(bullish)} bullish and {len(bearish)} bearish technical observations support "
            f"a {recommendation} signal. This score measures indicator agreement, not the "
            "probability of a profitable trade."
        )

    risks = [
        "Technical indicators use historical prices and can lag sudden market events.",
        "Company fundamentals and financial news are not included in this analysis.",
        "Market data may be delayed; signals are not guaranteed returns or financial advice.",
    ]
    if volatility is not None and volatility >= 3:
        risks.insert(0, f"Recent daily volatility is elevated at approximately {volatility:.2f}%.")
    return {
        "symbol": symbol,
        "price": current_price,
        "recommendation": recommendation,
        "confidence": confidence,
        "confidence_label": "Indicator agreement, not probability" if confidence is not None else "Not available",
        "explanation": explanation,
        "bullish_signals": bullish,
        "bearish_signals": bearish,
        "risks": risks,
        "indicators": indicators,
        "short_term_outlook": "The last 20 observations describe short-term momentum; they do not predict future returns.",
        "long_term_outlook": "A 50-period average is shown when enough history exists; longer-term fundamentals and news are not assessed.",
        "data_source": "Finnhub (may be delayed)" if data_is_live else "Illustrative demo data",
        "data_is_live": data_is_live,
    }
