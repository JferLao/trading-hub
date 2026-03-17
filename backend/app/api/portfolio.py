from flask import Blueprint, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity
from app.models.portfolio import Portfolio, Position, Trade

portfolio_bp = Blueprint("portfolio", __name__)


@portfolio_bp.get("")
@jwt_required()
def get_portfolio():
    """获取持仓概览"""
    user_id = int(get_jwt_identity())
    portfolio = Portfolio.query.filter_by(user_id=user_id).first()
    if not portfolio:
        return jsonify({"message": "组合不存在"}), 404
    # TODO: 结合实时行情计算盈亏
    return jsonify({
        "id": portfolio.id,
        "name": portfolio.name,
        "cash": float(portfolio.cash),
    })


@portfolio_bp.get("/positions")
@jwt_required()
def get_positions():
    """获取持仓列表"""
    user_id = int(get_jwt_identity())
    portfolio = Portfolio.query.filter_by(user_id=user_id).first()
    if not portfolio:
        return jsonify([])
    positions = portfolio.positions.all()
    return jsonify([
        {
            "id": p.id,
            "symbol": p.symbol,
            "name": p.name,
            "quantity": p.quantity,
            "cost_price": float(p.cost_price),
        }
        for p in positions
    ])


@portfolio_bp.get("/trades")
@jwt_required()
def get_trades():
    """获取交易记录"""
    user_id = int(get_jwt_identity())
    portfolio = Portfolio.query.filter_by(user_id=user_id).first()
    if not portfolio:
        return jsonify([])
    trades = portfolio.trades.order_by(Trade.created_at.desc()).limit(50).all()
    return jsonify([
        {
            "id": t.id,
            "symbol": t.symbol,
            "name": t.name,
            "side": t.side,
            "quantity": t.quantity,
            "price": float(t.price),
            "amount": float(t.amount),
            "status": t.status,
            "created_at": t.created_at.isoformat(),
        }
        for t in trades
    ])
