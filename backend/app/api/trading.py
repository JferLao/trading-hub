from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app import db
from app.models.portfolio import Portfolio, Trade, Position

trading_bp = Blueprint("trading", __name__)


@trading_bp.post("/order")
@jwt_required()
def place_order():
    """下单"""
    user_id = int(get_jwt_identity())
    data = request.get_json()

    symbol = data.get("symbol")
    side = data.get("side")  # "buy" | "sell"
    quantity = data.get("quantity")
    price = data.get("price")

    if not all([symbol, side, quantity, price]):
        return jsonify({"message": "缺少必填字段"}), 400

    portfolio = Portfolio.query.filter_by(user_id=user_id).first()
    if not portfolio:
        return jsonify({"message": "组合不存在"}), 404

    amount = float(quantity) * float(price)

    trade = Trade(
        portfolio_id=portfolio.id,
        symbol=symbol,
        side=side,
        quantity=int(quantity),
        price=price,
        amount=amount,
        status="pending",
    )
    db.session.add(trade)
    db.session.commit()

    # TODO: 接入交易所 / 回测引擎

    return jsonify({"trade_id": trade.id, "status": trade.status}), 201
