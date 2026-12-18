from decimal import Decimal
import uuid
from urllib.parse import urlsplit

import boto3
from email_validator import EmailNotValidError, validate_email
from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf import FlaskForm
from wtforms import SubmitField

from app import STOCKS, db
from app.market_data import get_history, get_quote
from app.models import FaceCredential, Holding, Transaction, User, WatchlistItem
from app.trading import TradingError, execute_paper_trade


main_bp = Blueprint("main", __name__)


class ActionForm(FlaskForm):
    submit = SubmitField("Submit")


def _quote(symbol):
    return get_quote(symbol, current_app.config.get("MARKET_DATA_API_KEY", ""))


def _portfolio_summary(user):
    holdings = Holding.query.filter_by(user_id=user.id).order_by(Holding.symbol).all()
    details = []
    invested = Decimal("0")
    current_value = Decimal("0")
    for holding in holdings:
        quote = _quote(holding.symbol)
        price = Decimal(str(quote["price"] if quote else holding.average_price))
        cost = Decimal(holding.average_price) * holding.quantity
        value = price * holding.quantity
        invested += cost
        current_value += value
        details.append({"holding": holding, "quote": quote, "price": price, "cost": cost, "value": value, "pnl": value - cost})
    return details, invested, current_value


def _portfolio_performance(user):
    holdings = Holding.query.filter_by(user_id=user.id).all()
    if not holdings:
        return [], [], False

    api_key = current_app.config.get("MARKET_DATA_API_KEY", "")
    histories = {holding.symbol: get_history(holding.symbol, api_key) for holding in holdings}
    if any(not rows for rows in histories.values()):
        return [], [], False
    shared_dates = set.intersection(*(set(row["time"] for row in rows) for rows in histories.values()))
    dates = [row["time"] for row in histories[holdings[0].symbol] if row["time"] in shared_dates]
    values_by_symbol = {symbol: {row["time"]: Decimal(str(row["close"])) for row in rows} for symbol, rows in histories.items()}
    cash = Decimal(user.cash_balance)
    values = [float(cash + sum(values_by_symbol[h.symbol][day] * h.quantity for h in holdings)) for day in dates]
    live = all(row["live"] for rows in histories.values() for row in rows)
    return dates, values, live


@main_bp.route("/")
def home():
    previews = [(symbol, _quote(symbol)) for symbol in ("NVDA", "AAPL", "MSFT", "TSLA")]
    return render_template("home.html", previews=previews, data_is_live=bool(previews) and all(quote["live"] for _, quote in previews))


@main_bp.route("/dashboard")
@login_required
def dashboard():
    holdings, invested, current_value = _portfolio_summary(current_user)
    transactions = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.created_at.desc()).limit(5).all()
    watchlist = WatchlistItem.query.filter_by(user_id=current_user.id).order_by(WatchlistItem.added_at.desc()).limit(5).all()
    watchlist_data = [(item, _quote(item.symbol)) for item in watchlist]
    leaders = sorted(((symbol, _quote(symbol)) for symbol in STOCKS), key=lambda item: item[1]["change_pct"], reverse=True)
    data_is_live = all(quote["live"] for _, quote in leaders)
    return render_template("dashboard.html", holdings=holdings, invested=invested, current_value=current_value,
                           profit_loss=current_value - invested, transactions=transactions, watchlist=watchlist,
                           gainers=leaders[:3], losers=leaders[-3:], watchlist_data=watchlist_data, data_is_live=data_is_live)


@main_bp.route("/markets")
@login_required
def markets():
    search = request.args.get("q", "").strip().lower()
    stocks = []
    for symbol, stock in STOCKS.items():
        if not search or search in symbol.lower() or search in stock["name"].lower():
            stocks.append((symbol, _quote(symbol)))
    selected_symbol = request.args.get("symbol", "NVDA").upper()
    if selected_symbol not in STOCKS:
        selected_symbol = stocks[0][0] if stocks else "NVDA"
    period = request.args.get("period", "1m")
    periods = {"1d": (1, "60"), "1w": (7, "D"), "1m": (30, "D"), "1y": (365, "D")}
    if period not in periods:
        period = "1m"
    selected_quote = _quote(selected_symbol)
    days, resolution = periods[period]
    history = get_history(selected_symbol, current_app.config.get("MARKET_DATA_API_KEY", ""), days=days, resolution=resolution)
    return render_template("markets.html", stocks=stocks, selected_symbol=selected_symbol,
                           selected_quote=selected_quote,
                           data_is_live=selected_quote["live"] and bool(history) and all(row["live"] for row in history),
                           history=history, period=period)


@main_bp.route("/api/market/<symbol>")
@login_required
def market_history(symbol):
    symbol = symbol.upper()
    if symbol not in STOCKS:
        abort(404)
    return jsonify({"symbol": symbol, "quote": _quote(symbol), "history": get_history(symbol, current_app.config.get("MARKET_DATA_API_KEY", ""))})


@main_bp.route("/trade", methods=["GET", "POST"])
@login_required
def trade():
    form = ActionForm()
    symbol = request.values.get("symbol", "AAPL").upper()
    quote = _quote(symbol) if symbol in STOCKS else None
    quantity_value = request.values.get("quantity", "1")
    if request.method == "POST":
        side = request.form.get("side", "").upper()
        try:
            quantity = int(request.form.get("quantity", ""))
        except (TypeError, ValueError):
            quantity = 0
        try:
            confirmation = execute_paper_trade(current_user, symbol, side, quantity, quote)
            flash(confirmation, "success")
            return redirect(url_for("main.trade", symbol=symbol))
        except TradingError as error:
            flash(str(error), "error")
    holdings = Holding.query.filter_by(user_id=current_user.id).order_by(Holding.symbol).all()
    return render_template("trade.html", form=form, quote=quote, symbol=symbol, quantity_value=quantity_value, holdings=holdings)


@main_bp.route("/portfolio")
@login_required
def portfolio():
    holdings, invested, current_value = _portfolio_summary(current_user)
    performance_labels, performance_values, history_is_live = _portfolio_performance(current_user)
    data_is_live = all(item["quote"] and item["quote"]["live"] for item in holdings)
    return render_template("portfolio.html", holdings=holdings, invested=invested, current_value=current_value,
                           profit_loss=current_value - invested, data_is_live=data_is_live,
                           performance_labels=performance_labels, performance_values=performance_values,
                           history_is_live=history_is_live)


@main_bp.route("/watchlist", methods=["GET", "POST"])
@login_required
def watchlist():
    form = ActionForm()
    if form.validate_on_submit():
        symbol = request.form.get("symbol", "").upper()
        if symbol not in STOCKS:
            flash("That stock is not available in the demo market.", "error")
        else:
            item = WatchlistItem.query.filter_by(user_id=current_user.id, symbol=symbol).first()
            if item:
                db.session.delete(item)
                flash(f"{symbol} removed from your watchlist.", "info")
            else:
                db.session.add(WatchlistItem(user_id=current_user.id, symbol=symbol, company=STOCKS[symbol]["name"]))
                flash(f"{symbol} added to your watchlist.", "success")
            db.session.commit()
        referrer = request.referrer
        target = referrer if referrer and urlsplit(referrer).netloc == request.host else url_for("main.watchlist")
        return redirect(target)
    items = WatchlistItem.query.filter_by(user_id=current_user.id).order_by(WatchlistItem.added_at.desc()).all()
    quotes = {item.symbol: _quote(item.symbol) for item in items}
    return render_template("watchlist.html", items=items, form=form, stock_catalog=quotes,
                           data_is_live=all(quote["live"] for quote in quotes.values()))


@main_bp.route("/transactions")
@login_required
def transactions():
    page = max(request.args.get("page", 1, type=int), 1)
    pagination = Transaction.query.filter_by(user_id=current_user.id).order_by(Transaction.created_at.desc()).paginate(page=page, per_page=20, error_out=False)
    return render_template("transactions.html", pagination=pagination)


@main_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    form = ActionForm()
    if form.validate_on_submit():
        name = request.form.get("name", "").strip()
        raw_email = request.form.get("email", "").strip()
        try:
            email = validate_email(raw_email, check_deliverability=False).normalized.lower()
        except EmailNotValidError:
            email = ""
        password = request.form.get("new_password", "")
        if len(name) < 2 or len(name) > 100:
            flash("Name must be between 2 and 100 characters.", "error")
        elif User.query.filter(User.email == email, User.id != current_user.id).first():
            flash("That email is already in use.", "error")
        elif not email or len(email) > 254:
            flash("Enter a valid email address.", "error")
        elif password and len(password) < 8:
            flash("New passwords must have at least 8 characters.", "error")
        else:
            current_user.name = name
            current_user.email = email
            if password:
                current_user.set_password(password)
            db.session.commit()
            flash("Your profile has been updated.", "success")
            return redirect(url_for("main.profile"))
    return render_template(
        "profile.html",
        form=form,
        face_credentials=FaceCredential.query.filter_by(user_id=current_user.id).count(),
    )


@main_bp.route("/profile/photo", methods=["POST"])
@login_required
def upload_profile_photo():
    if not current_app.config.get("AWS_S3_BUCKET"):
        flash("Profile image storage is not configured for this deployment.", "error")
        return redirect(url_for("main.profile"))
    upload = request.files.get("profile_image")
    if not upload or not upload.filename:
        flash("Choose a JPG, PNG, or WebP image to upload.", "error")
        return redirect(url_for("main.profile"))
    content = upload.stream.read(3 * 1024 * 1024 + 1)
    image_types = (
        (content.startswith(b"\xff\xd8\xff"), "image/jpeg", "jpg"),
        (content.startswith(b"\x89PNG\r\n\x1a\n"), "image/png", "png"),
        (len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP", "image/webp", "webp"),
    )
    detected = next(((mime, extension) for valid, mime, extension in image_types if valid), None)
    if len(content) > 3 * 1024 * 1024 or not detected:
        flash("Upload a valid JPG, PNG, or WebP image up to 3 MB.", "error")
        return redirect(url_for("main.profile"))
    mime, extension = detected
    prefix = current_app.config.get("AWS_PROFILE_IMAGE_PREFIX", "profiles/").strip("/")
    key = f"{prefix}/{current_user.id}/{uuid.uuid4().hex}.{extension}"
    try:
        boto3.client("s3", region_name=current_app.config["AWS_REGION"]).put_object(
            Bucket=current_app.config["AWS_S3_BUCKET"], Key=key, Body=content, ContentType=mime,
        )
        current_user.profile_image_key = key
        db.session.commit()
        flash("Your profile image has been uploaded.", "success")
    except Exception:
        db.session.rollback()
        current_app.logger.exception("Profile image upload failed.")
        flash("The image could not be uploaded. Check the S3 bucket and instance permissions.", "error")
    return redirect(url_for("main.profile"))


@main_bp.route("/profile/photo")
@login_required
def profile_photo():
    if not current_user.profile_image_key or not current_app.config.get("AWS_S3_BUCKET"):
        abort(404)
    try:
        client = boto3.client("s3", region_name=current_app.config["AWS_REGION"])
        signed_url = client.generate_presigned_url(
            "get_object", Params={"Bucket": current_app.config["AWS_S3_BUCKET"], "Key": current_user.profile_image_key}, ExpiresIn=300,
        )
        return redirect(signed_url)
    except Exception:
        current_app.logger.exception("Profile image URL could not be generated.")
        abort(404)


@main_bp.route("/about")
def about():
    return render_template("about.html")


@main_bp.route("/contact", methods=["GET", "POST"])
def contact():
    form = ActionForm()
    if form.validate_on_submit():
        name = request.form.get("name", "").strip()
        raw_email = request.form.get("email", "").strip()
        try:
            email = validate_email(raw_email, check_deliverability=False).normalized
        except EmailNotValidError:
            email = ""
        message = request.form.get("message", "").strip()
        if not name or not email or len(message) < 10:
            flash("Please provide your name, a valid email, and a message of at least 10 characters.", "error")
        else:
            current_app.logger.info("Contact form received from %s", email)
            flash("Thanks for reaching out. Your message has been received.", "success")
            return redirect(url_for("main.contact"))
    return render_template("contact.html", form=form)
