from flask import Blueprint, request, jsonify, Response, stream_with_context
from flask_jwt_extended import jwt_required
from app.services.ai_service import AIService

ai_bp = Blueprint("ai", __name__)
ai_service = AIService()


@ai_bp.post("/chat")
@jwt_required()
def chat():
    """流式对话"""
    data = request.get_json()
    messages = data.get("messages", [])

    def generate():
        for chunk in ai_service.chat_stream(messages):
            yield f"data: {chunk}\n\n"
        yield "data: [DONE]\n\n"

    return Response(
        stream_with_context(generate()),
        mimetype="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@ai_bp.post("/analyze")
@jwt_required()
def analyze_stock():
    """股票分析报告"""
    data = request.get_json()
    symbol = data.get("symbol")
    question = data.get("question", "")

    report = ai_service.analyze_stock(symbol, question)
    return jsonify({"report": report})


@ai_bp.get("/risk/<int:portfolio_id>")
@jwt_required()
def assess_risk(portfolio_id: int):
    """组合风险评估"""
    result = ai_service.assess_risk(portfolio_id)
    return jsonify(result)
