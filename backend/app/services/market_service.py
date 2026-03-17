from typing import Optional
import requests
from flask import current_app


class MarketService:
    """
    行情数据服务。
    当前返回 mock 数据，后续对接真实数据源（如 AKShare、Tushare、BaoStock 等）。
    """

    def get_indices(self) -> list[dict]:
        # TODO: 对接行情 API
        return [
            {"code": "000001.SH", "name": "上证指数", "value": 3200.00, "change": 12.5, "change_pct": 0.39},
            {"code": "399001.SZ", "name": "深证成指", "value": 10500.00, "change": -30.2, "change_pct": -0.29},
            {"code": "399006.SZ", "name": "创业板指", "value": 2100.00, "change": 8.1, "change_pct": 0.39},
            {"code": "000300.SH", "name": "沪深300", "value": 3900.00, "change": 15.3, "change_pct": 0.39},
        ]

    def search(self, keyword: str) -> list[dict]:
        # TODO: 对接行情搜索 API
        return []

    def get_quote(self, symbol: str) -> Optional[dict]:
        # TODO: 对接实时报价 API
        return None

    def get_kline(self, symbol: str, period: str, limit: int) -> list[dict]:
        # TODO: 对接 K 线数据 API（AKShare / Tushare）
        return []
