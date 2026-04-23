from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

from dotenv import load_dotenv

from models import StopMode


DEFAULT_SYMBOLS = (
    "BTCUSDT",
    "ETHUSDT",
    "SOLUSDT",
    "XRPUSDT",
    "DOGEUSDT",
    "ADAUSDT",
    "AVAXUSDT",
    "LINKUSDT",
    "TONUSDT",
    "BNBUSDT",
)


def _bool_env(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw else default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name)
    return float(raw) if raw else default


def _symbols_env(name: str, default: Sequence[str]) -> tuple[str, ...]:
    raw = os.getenv(name)
    if not raw:
        return tuple(default)
    return tuple(item.strip().upper() for item in raw.split(",") if item.strip())


def _stop_mode_env() -> StopMode:
    raw = os.getenv("STOP_MODE", StopMode.SWEEP_EXTREME_WITH_BUFFER.value).strip()
    aliases = {
        "breakout_candle_extreme_with_buffer": StopMode.SIGNAL_CANDLE_EXTREME,
    }
    if raw in aliases:
        return aliases[raw]
    return StopMode(raw)


@dataclass(frozen=True)
class Config:
    bybit_base_url: str
    bybit_category: str
    bybit_api_key: str
    bybit_api_secret: str
    telegram_bot_token: str
    telegram_chat_id: str
    symbols: tuple[str, ...]
    poll_interval_seconds: int
    request_timeout_seconds: int
    state_db_path: Path
    log_level: str
    dry_run: bool
    buffer_percent: float
    risk_reward_ratio: float
    stop_mode: StopMode


def load_config() -> Config:
    load_dotenv()
    return Config(
        bybit_base_url=os.getenv("BYBIT_BASE_URL", "https://api.bybit.com").rstrip("/"),
        bybit_category=os.getenv("BYBIT_CATEGORY", "linear"),
        bybit_api_key=os.getenv("BYBIT_API_KEY", ""),
        bybit_api_secret=os.getenv("BYBIT_API_SECRET", ""),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        symbols=_symbols_env("SYMBOLS", DEFAULT_SYMBOLS),
        poll_interval_seconds=_int_env("POLL_INTERVAL_SECONDS", 45),
        request_timeout_seconds=_int_env("REQUEST_TIMEOUT_SECONDS", 12),
        state_db_path=Path(os.getenv("STATE_DB_PATH", "bot_state.sqlite3")),
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        dry_run=_bool_env("DRY_RUN", True),
        buffer_percent=_float_env("BUFFER_PERCENT", 0.05),
        risk_reward_ratio=_float_env("RISK_REWARD_RATIO", 2.0),
        stop_mode=_stop_mode_env(),
    )
