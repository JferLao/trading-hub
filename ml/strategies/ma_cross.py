"""
双均线策略示例
"""
import pandas as pd
from .base_strategy import BaseStrategy, Signal


class MaCrossStrategy(BaseStrategy):
    """短期均线上穿长期均线买入，下穿卖出"""

    def __init__(self, short_window: int = 5, long_window: int = 20):
        super().__init__(
            name="MA Cross",
            params={"short_window": short_window, "long_window": long_window},
        )
        self.short_window = short_window
        self.long_window = long_window

    def generate_signals(self, data: pd.DataFrame) -> list[Signal]:
        if not self.validate_data(data) or len(data) < self.long_window:
            return []

        df = data.copy()
        df["ma_short"] = df["close"].rolling(self.short_window).mean()
        df["ma_long"] = df["close"].rolling(self.long_window).mean()

        signals = []
        for i in range(1, len(df)):
            prev = df.iloc[i - 1]
            curr = df.iloc[i]
            if prev["ma_short"] <= prev["ma_long"] and curr["ma_short"] > curr["ma_long"]:
                signals.append(Signal(
                    symbol=data.index.name or "UNKNOWN",
                    action="buy",
                    confidence=0.7,
                    price=curr["close"],
                    reason=f"MA{self.short_window} 上穿 MA{self.long_window}",
                ))
            elif prev["ma_short"] >= prev["ma_long"] and curr["ma_short"] < curr["ma_long"]:
                signals.append(Signal(
                    symbol=data.index.name or "UNKNOWN",
                    action="sell",
                    confidence=0.7,
                    price=curr["close"],
                    reason=f"MA{self.short_window} 下穿 MA{self.long_window}",
                ))
        return signals
