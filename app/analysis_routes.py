import re
from datetime import datetime, timezone

from flask import Blueprint, current_app, jsonify, render_template, request
from flask_login import login_required

from app import STOCKS, db
from app.analysis import analyze_stock
from app.market_data import get_history, get_quote
from app.models import AIRecommendation


analysis_bp = Blueprint("analysis", __name__)
PERIODS = {
    "1d": (1, "60"),
    "1w": (7, "D"),
    "1m": (30, "D"),
    "1y": (365, "D"),
}


def _analyze(symbol):
    api_key = current_app.config.get("MARKET_DATA_API_KEY", "")
    quote = get_quote(symbol, api_key)
    history = get_history(symbol, api_key, days=365)
    return analyze_stock(symbol, quote, history)


@analysis_bp.route("/analysis")
@login_required
def analysis_page():
    symbol = request.args.get("symbol", "NVDA").upper()
    if symbol not in STOCKS:
        symbol = "NVDA"
    return render_template("analysis.html", symbol=symbol, result=_analyze(symbol))


@analysis_bp.route("/api/analysis/<symbol>")
@login_required
def analysis_api(symbol):
    symbol = symbol.upper()
    if symbol not in STOCKS:
        return jsonify({"error": "Unknown stock symbol."}), 404
    result = _analyze(symbol)
    db.session.add(AIRecommendation(
        symbol=symbol,
        recommendation=result["recommendation"],
        confidence=result["confidence"],
        data_source=result["data_source"],
        explanation=result["explanation"],
    ))
    db.session.commit()
    return jsonify(result)


@analysis_bp.route("/api/market/<symbol>/history")
@login_required
def market_data_api(symbol):
    symbol = symbol.upper()
    if symbol not in STOCKS:
        return jsonify({"error": "Unknown stock symbol."}), 404
    period = request.args.get("period", "1m")
    if period not in PERIODS:
        return jsonify({"error": "Choose a supported range: 1d, 1w, 1m, or 1y."}), 400
    days, resolution = PERIODS[period]
    api_key = current_app.config.get("MARKET_DATA_API_KEY", "")
    return jsonify({
        "symbol": symbol,
        "period": period,
        "quote": get_quote(symbol, api_key),
        "history": get_history(symbol, api_key, days=days, resolution=resolution),
    })


@analysis_bp.route("/chatbot")
@login_required
def chatbot_page():
    return render_template("chatbot.html")


@analysis_bp.route("/api/chat", methods=["POST"])
@login_required
def chatbot_api():
    payload = request.get_json(silent=True) or {}
    question = str(payload.get("question", "")).strip()
    if not question or len(question) > 500:
        return jsonify({"error": "Enter a question of 1 to 500 characters."}), 400

    symbols = list(dict.fromkeys(re.findall(r"\b[A-Z]{1,5}\b", question.upper())))
    symbols = [symbol for symbol in symbols if symbol in STOCKS]
    if any(term in question.lower() for term in ("news", "financial statements", "fundamentals", "earnings")):
        answer = (
            "I can’t verify company news, earnings, or fundamentals from the data currently connected. "
            "This assistant only uses the configured quote and price-history provider; it won’t invent those details."
        )
    elif "compare" in question.lower() and len(symbols) >= 2:
        comparisons = []
        for symbol in symbols[:2]:
            result = _analyze(symbol)
            quote = get_quote(symbol, current_app.config.get("MARKET_DATA_API_KEY", ""))
            comparisons.append(
                f"{symbol}: ${quote['price']:,.2f}, {quote['change_pct']:+.2f}% today; "
                f"technical signal {result['recommendation']} ({result['data_source']})."
            )
        answer = " ".join(comparisons) + " These are not personalized investment advice."
    elif symbols:
        symbol = symbols[0]
        result = _analyze(symbol)
        indicators = result["indicators"]
        details = [
            f"{symbol}: {result.get('recommendation', 'INSUFFICIENT DATA')}.",
            result["explanation"],
        ]
        if indicators["rsi_14"] is not None:
            details.append(f"RSI (14): {indicators['rsi_14']}.")
        if result.get("price") is not None:
            details.append(f"Last price: ${result['price']:,.2f}.")
        details.append("This is educational information, not financial advice or a promise of returns.")
        answer = " ".join(details)
    else:
        quotes = [(symbol, get_quote(symbol, current_app.config.get("MARKET_DATA_API_KEY", ""))) for symbol in STOCKS]
        quotes.sort(key=lambda item: item[1]["change_pct"], reverse=True)
        top = ", ".join(f"{symbol} ({quote['change_pct']:+.2f}%)" for symbol, quote in quotes[:3])
        source = "provider quotes (may be delayed)" if quotes and all(quote["live"] for _, quote in quotes) else "illustrative demo quotes"
        answer = f"Top movers in the current STOCKER list are {top}, based on {source}. Daily moves do not predict future performance."

    return jsonify({"answer": answer, "as_of": datetime.now(timezone.utc).isoformat()})
