from datetime import datetime, timezone
from app import db


class Portfolio(db.Model):
    __tablename__ = "portfolios"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    name = db.Column(db.String(64), nullable=False, default="默认组合")
    cash = db.Column(db.Numeric(18, 4), default=0)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    user = db.relationship("User", back_populates="portfolios")
    positions = db.relationship("Position", back_populates="portfolio", lazy="dynamic")
    trades = db.relationship("Trade", back_populates="portfolio", lazy="dynamic")


class Position(db.Model):
    __tablename__ = "positions"

    id = db.Column(db.Integer, primary_key=True)
    portfolio_id = db.Column(db.Integer, db.ForeignKey("portfolios.id"), nullable=False)
    symbol = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(64))
    quantity = db.Column(db.Integer, nullable=False, default=0)
    cost_price = db.Column(db.Numeric(18, 4), nullable=False)
    updated_at = db.Column(
        db.DateTime,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )

    portfolio = db.relationship("Portfolio", back_populates="positions")

    __table_args__ = (
        db.UniqueConstraint("portfolio_id", "symbol", name="uq_portfolio_symbol"),
    )


class Trade(db.Model):
    __tablename__ = "trades"

    id = db.Column(db.Integer, primary_key=True)
    portfolio_id = db.Column(db.Integer, db.ForeignKey("portfolios.id"), nullable=False)
    symbol = db.Column(db.String(20), nullable=False)
    name = db.Column(db.String(64))
    side = db.Column(db.Enum("buy", "sell", name="trade_side"), nullable=False)
    quantity = db.Column(db.Integer, nullable=False)
    price = db.Column(db.Numeric(18, 4), nullable=False)
    amount = db.Column(db.Numeric(18, 4), nullable=False)
    status = db.Column(
        db.Enum("pending", "filled", "cancelled", "failed", name="trade_status"),
        default="pending",
        nullable=False,
    )
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    filled_at = db.Column(db.DateTime, nullable=True)

    portfolio = db.relationship("Portfolio", back_populates="trades")
