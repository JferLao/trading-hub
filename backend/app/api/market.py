from flask import Blueprint, request, jsonify
from app.services.market_service import MarketService

market_bp = Blueprint("market", __name__)
market_service = MarketService()


@market_bp.get("/indices")
def get_indices():
    """获取主要指数行情"""
    data = market_service.get_indices()
    return jsonify(data)


@market_bp.get("/search")
def search_stocks():
    """搜索股票"""
    keyword = request.args.get("q", "").strip()
    if not keyword:
        return jsonify([])
    results = market_service.search(keyword)
    return jsonify(results)


@market_bp.get("/quote/<symbol>")
def get_quote(symbol: str):
    """获取实时报价"""
    data = market_service.get_quote(symbol)
    if not data:
        return jsonify({"message": "股票不存在"}), 404
    return jsonify(data)


@market_bp.get("/kline/<symbol>")
def get_kline(symbol: str):
    """获取 K 线数据"""
    period = request.args.get("period", "1d")
    limit = int(request.args.get("limit", 500))
    data = market_service.get_kline(symbol, period, limit)
    return jsonify(data)
