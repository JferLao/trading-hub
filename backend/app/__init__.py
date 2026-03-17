from flask import Flask
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate
from flask_jwt_extended import JWTManager

from config import config

db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()


def create_app(config_name: str = "default") -> Flask:
    app = Flask(__name__)
    app.config.from_object(config[config_name])

    # 扩展初始化
    db.init_app(app)
    migrate.init_app(app, db)
    jwt.init_app(app)
    CORS(app, origins=app.config["CORS_ORIGINS"])

    # 注册蓝图
    from app.api.auth import auth_bp
    from app.api.market import market_bp
    from app.api.portfolio import portfolio_bp
    from app.api.trading import trading_bp
    from app.api.ai import ai_bp

    app.register_blueprint(auth_bp, url_prefix="/api/auth")
    app.register_blueprint(market_bp, url_prefix="/api/market")
    app.register_blueprint(portfolio_bp, url_prefix="/api/portfolio")
    app.register_blueprint(trading_bp, url_prefix="/api/trading")
    app.register_blueprint(ai_bp, url_prefix="/api/ai")

    # 健康检查
    @app.get("/api/health")
    def health():
        return {"status": "ok", "version": "0.1.0"}

    return app
