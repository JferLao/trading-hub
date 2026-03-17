from app.api.auth import auth_bp
from app.api.market import market_bp
from app.api.portfolio import portfolio_bp
from app.api.trading import trading_bp
from app.api.ai import ai_bp

__all__ = ["auth_bp", "market_bp", "portfolio_bp", "trading_bp", "ai_bp"]
