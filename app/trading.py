from decimal import Decimal, InvalidOperation

from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.models import Holding, Transaction


class TradingError(ValueError):
    pass


def execute_paper_trade(user, symbol, side, quantity, quote):
    side = side.upper()
    if side not in {"BUY", "SELL"}:
        raise TradingError("Choose buy or sell to place a paper order.")
    if not quote:
        raise TradingError("Choose a stock from the supported market list.")
    if quantity <= 0 or quantity > 1_000_000:
        raise TradingError("Enter a whole-share quantity between 1 and 1,000,000.")

    price = Decimal(str(quote["price"]))
    total = (price * quantity).quantize(Decimal("0.01"))
    holding = Holding.query.filter_by(user_id=user.id, symbol=symbol).first()
    if side == "BUY" and Decimal(user.cash_balance) < total:
        raise TradingError("Your available cash is too low for this order.")
    if side == "SELL" and (not holding or holding.quantity < quantity):
        raise TradingError("You do not have enough shares to sell that quantity.")

    try:
        if side == "BUY":
            current_quantity = holding.quantity if holding else 0
            old_cost = Decimal(holding.average_price) * current_quantity if holding else Decimal("0")
            if not holding:
                holding = Holding(user_id=user.id, symbol=symbol, company=quote["name"], quantity=0, average_price=0)
                db.session.add(holding)
            holding.quantity += quantity
            holding.average_price = ((old_cost + total) / holding.quantity).quantize(Decimal("0.0001"))
            user.cash_balance = Decimal(user.cash_balance) - total
        else:
            holding.quantity -= quantity
            user.cash_balance = Decimal(user.cash_balance) + total
            if holding.quantity == 0:
                db.session.delete(holding)

        db.session.add(Transaction(user_id=user.id, symbol=symbol, company=quote["name"], side=side,
                                   quantity=quantity, price=price, total=total))
        db.session.commit()
    except (InvalidOperation, SQLAlchemyError, ValueError) as error:
        db.session.rollback()
        raise TradingError("The order could not be completed. Please try again.") from error

    return f"{side.title()} order filled: {quantity} {symbol} share{'s' if quantity != 1 else ''} at ${price:,.2f}."
