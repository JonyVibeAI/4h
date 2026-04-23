from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Optional


class SignalSide(str, Enum):
    LONG = "LONG"
    SHORT = "SHORT"


class BTCStructure(str, Enum):
    BULLISH = "Бычья"
    BEARISH = "Медвежья"
    NEUTRAL = "Нейтральная"


class MarketRelation(str, Enum):
    WITH_MARKET = "По рынку"
    AGAINST_MARKET = "Против рынка"
    MIXED = "Смешанно"


class StopMode(str, Enum):
    SWEEP_EXTREME_WITH_BUFFER = "sweep_extreme_with_buffer"
    SIGNAL_CANDLE_EXTREME = "signal_candle_extreme"
    FIXED_PERCENT_BUFFER = "fixed_percent_buffer"


@dataclass(frozen=True)
class Candle:
    symbol: str
    interval: str
    open_time: datetime
    close_time: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float


@dataclass
class SessionState:
    session_date_ny: str
    symbol: str
    range_high: Optional[float] = None
    range_low: Optional[float] = None
    range_midpoint: Optional[float] = None
    range_active: bool = False
    downside_swept: bool = False
    upside_swept: bool = False
    downside_sweep_extreme: Optional[float] = None
    upside_sweep_extreme: Optional[float] = None
    long_sent: bool = False
    short_sent: bool = False
    first_reclaim_candle_time: Optional[datetime] = None
    last_processed_5m_close_time: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


@dataclass(frozen=True)
class BTCMarketContext:
    structure: BTCStructure
    relation: MarketRelation


@dataclass(frozen=True)
class TradeLevels:
    entry: float
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float


@dataclass(frozen=True)
class SignalCandidate:
    side: SignalSide
    reclaim_candle: Candle
    levels: TradeLevels


@dataclass(frozen=True)
class TradingSignal:
    side: SignalSide
    symbol: str
    session_date_ny: str
    range_high: float
    range_low: float
    range_midpoint: float
    reclaim_candle: Candle
    levels: TradeLevels
    btc_context: BTCMarketContext


@dataclass(frozen=True)
class ValidationResult:
    is_valid: bool
    reason: str = ""
