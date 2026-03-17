"""
简单回测引擎
"""
from dataclasses import dataclass, field
from typing import Optional
import pandas as pd
from strategies.base_strategy import BaseStrategy, Signal


@dataclass
class BacktestResult:
    total_return: float       # 总收益率
    annual_return: float      # 年化收益率
    max_drawdown: float       # 最大回撤
    sharpe_ratio: float       # 夏普比率
    win_rate: float           # 胜率
    total_trades: int         # 总交易次数
    equity_curve: pd.Series = field(default_factory=pd.Series)


class BacktestEngine:
    def __init__(
        self,
        initial_capital: float = 1_000_000,
        commission: float = 0.0003,  # 万三手续费
        slippage: float = 0.0001,
    ):
        self.initial_capital = initial_capital
        self.commission = commission
        self.slippage = slippage

    def run(
        self,
        strategy: BaseStrategy,
        data: pd.DataFrame,
        symbol: str = "STOCK",
    ) -> BacktestResult:
        signals = strategy.generate_signals(data)
        # TODO: 完整回测逻辑（仓位管理、撮合、统计）
        return BacktestResult(
            total_return=0.0,
            annual_return=0.0,
            max_drawdown=0.0,
            sharpe_ratio=0.0,
            win_rate=0.0,
            total_trades=len(signals),
        )
