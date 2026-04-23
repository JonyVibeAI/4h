from __future__ import annotations

import logging

from bybit_client import BybitClient
from models import BTCMarketContext, BTCStructure, Candle, MarketRelation, SignalSide


logger = logging.getLogger(__name__)


def ema(values: list[float], period: int) -> float:
    if len(values) < period:
        raise ValueError(f"Need at least {period} values for EMA")
    multiplier = 2 / (period + 1)
    result = sum(values[:period]) / period
    for value in values[period:]:
        result = (value - result) * multiplier + result
    return result


class MarketContextAnalyzer:
    def __init__(self, bybit: BybitClient) -> None:
        self.bybit = bybit

    def analyze(self, signal_side: SignalSide) -> BTCMarketContext:
        structure = self._btc_structure()
        relation = self._relation(signal_side, structure)
        return BTCMarketContext(structure=structure, relation=relation)

    def _btc_structure(self) -> BTCStructure:
        try:
            h1 = self.bybit.get_klines("BTCUSDT", "60", limit=120)
            h4 = self.bybit.get_klines("BTCUSDT", "240", limit=120)
            h1_score = self._trend_score(h1)
            h4_score = self._trend_score(h4)
        except Exception:
            logger.exception("Failed to calculate BTC market context")
            return BTCStructure.NEUTRAL

        if h1_score > 0 and h4_score > 0:
            return BTCStructure.BULLISH
        if h1_score < 0 and h4_score < 0:
            return BTCStructure.BEARISH
        return BTCStructure.NEUTRAL

    def _trend_score(self, candles: list[Candle]) -> int:
        closes = [candle.close for candle in candles]
        if len(closes) < 60:
            return 0
        ema20 = ema(closes, 20)
        ema50 = ema(closes, 50)
        last_close = closes[-1]
        if last_close > ema20 > ema50:
            return 1
        if last_close < ema20 < ema50:
            return -1
        return 0

    def _relation(self, signal_side: SignalSide, structure: BTCStructure) -> MarketRelation:
        if structure == BTCStructure.NEUTRAL:
            return MarketRelation.MIXED
        if signal_side == SignalSide.LONG and structure == BTCStructure.BULLISH:
            return MarketRelation.WITH_MARKET
        if signal_side == SignalSide.SHORT and structure == BTCStructure.BEARISH:
            return MarketRelation.WITH_MARKET
        return MarketRelation.AGAINST_MARKET
