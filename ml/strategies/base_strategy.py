"""
策略基类 - 所有量化策略继承此基类
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional
import pandas as pd


@dataclass
class Signal:
    symbol: str
    action: str          # "buy" | "sell" | "hold"
    confidence: float    # 0.0 ~ 1.0
    price: float
    reason: str


class BaseStrategy(ABC):
    """所有量化策略的基类"""

    def __init__(self, name: str, params: Optional[dict] = None):
        self.name = name
        self.params = params or {}

    @abstractmethod
    def generate_signals(self, data: pd.DataFrame) -> list[Signal]:
        """根据行情数据生成交易信号"""
        ...

    def validate_data(self, data: pd.DataFrame) -> bool:
        required_cols = {"open", "high", "low", "close", "volume"}
        return required_cols.issubset(data.columns)
