from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from datetime import datetime

from bybit_client import BybitClient
from config import Config, load_config
from market_context import MarketContextAnalyzer
from models import SessionState, SignalCandidate, SignalSide, TradingSignal
from notifier import TelegramNotifier
from state_manager import StateManager
from strategy import ReclaimStrategy
from utils import ensure_utc, latest_closed_interval_close_time, ny_session_bounds_utc, ny_session_date, now_utc


logger = logging.getLogger(__name__)
STOP_REQUESTED = False


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )


def request_stop(signum: int, _frame: object) -> None:
    global STOP_REQUESTED
    STOP_REQUESTED = True
    logger.info("Stop requested by signal=%s", signum)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Bybit 4H NY range reclaim Telegram bot")
    parser.add_argument("--symbol", help="Process only one symbol, for example BNBUSDT")
    parser.add_argument("--once", action="store_true", help="Run one market check and exit")
    parser.add_argument("--dry-run", action="store_true", help="Force dry-run mode without Telegram sending")
    parser.add_argument("--log-level", help="Override LOG_LEVEL")
    return parser.parse_args()


def ensure_daily_range(
    bybit: BybitClient,
    strategy: ReclaimStrategy,
    state: SessionState,
    current_utc: datetime,
) -> bool:
    if state.range_active:
        return True

    range_open_utc, range_close_utc = ny_session_bounds_utc(state.session_date_ny)
    if current_utc < range_close_utc:
        logger.debug(
            "Range not active yet symbol=%s session_date_ny=%s range_close_utc=%s",
            state.symbol,
            state.session_date_ny,
            range_close_utc.isoformat(),
        )
        return False

    candles = bybit.get_klines(state.symbol, "5", start=range_open_utc, end=range_close_utc, limit=60)
    range_candles = [
        candle
        for candle in candles
        if candle.open_time >= range_open_utc and candle.close_time <= range_close_utc
    ]

    if len(range_candles) < 48:
        logger.warning(
            "Not enough closed 5m candles to activate range symbol=%s session_date_ny=%s expected=48 got=%s",
            state.symbol,
            state.session_date_ny,
            len(range_candles),
        )
        return False

    strategy.activate_range(state, range_candles)
    if state.created_at and ensure_utc(state.created_at) > range_close_utc:
        live_start = latest_closed_interval_close_time(current_utc, "5")
        state.last_processed_5m_close_time = max(range_close_utc, live_start)
        logger.info(
            "Live start without historical backfill symbol=%s session_date_ny=%s last_processed_5m_close_time=%s",
            state.symbol,
            state.session_date_ny,
            state.last_processed_5m_close_time.isoformat(),
        )
    else:
        state.last_processed_5m_close_time = range_close_utc
    return True


def load_new_5m_candles(bybit: BybitClient, state: SessionState, current_utc: datetime) -> list:
    _, range_close_utc = ny_session_bounds_utc(state.session_date_ny)
    start = state.last_processed_5m_close_time or range_close_utc
    candles = bybit.get_klines(state.symbol, "5", start=start, end=current_utc, limit=1000)
    start_utc = ensure_utc(start)
    return [
        candle
        for candle in candles
        if candle.open_time >= range_close_utc and candle.close_time > start_utc and candle.close_time <= current_utc
    ]


def build_signal(
    candidate: SignalCandidate,
    state: SessionState,
    context_analyzer: MarketContextAnalyzer,
) -> TradingSignal:
    if state.range_high is None or state.range_low is None or state.range_midpoint is None:
        raise RuntimeError(f"Range is not initialized for {state.symbol}")

    btc_context = context_analyzer.analyze(candidate.side)
    return TradingSignal(
        side=candidate.side,
        symbol=state.symbol,
        session_date_ny=state.session_date_ny,
        range_high=state.range_high,
        range_low=state.range_low,
        range_midpoint=state.range_midpoint,
        reclaim_candle=candidate.reclaim_candle,
        levels=candidate.levels,
        btc_context=btc_context,
    )


def mark_sent(state: SessionState, side: SignalSide) -> None:
    # Legacy fields are kept in SQLite for compatibility, but no longer gate signals.
    return None


def process_symbol(
    symbol: str,
    bybit: BybitClient,
    state_manager: StateManager,
    strategy: ReclaimStrategy,
    context_analyzer: MarketContextAnalyzer,
    notifier: TelegramNotifier,
    current_utc: datetime,
) -> None:
    session_date = ny_session_date(current_utc)
    state = state_manager.get_or_create(session_date, symbol)

    try:
        if not ensure_daily_range(bybit, strategy, state, current_utc):
            state_manager.save(state)
            return

        candles = load_new_5m_candles(bybit, state, current_utc)
        if not candles:
            state_manager.save(state)
            return

        for candle in candles:
            candidates = strategy.process_5m_candles(state, [candle])
            for candidate in candidates:
                if state_manager.was_signal_sent(
                    state.session_date_ny,
                    state.symbol,
                    candidate.side.value,
                    candidate.reclaim_candle.open_time,
                ):
                    logger.info(
                        "Duplicate signal skipped symbol=%s side=%s session_date_ny=%s reclaim_candle_open_time_utc=%s",
                        state.symbol,
                        candidate.side.value,
                        state.session_date_ny,
                        candidate.reclaim_candle.open_time.isoformat(),
                    )
                    strategy.complete_signal_cycle(state, candidate.side)
                    continue

                signal_model = build_signal(candidate, state, context_analyzer)
                notifier.send_signal(signal_model)
                state_manager.record_signal(
                    state.session_date_ny,
                    state.symbol,
                    candidate.side.value,
                    candidate.reclaim_candle.open_time,
                )
                mark_sent(state, candidate.side)
                strategy.complete_signal_cycle(state, candidate.side)
                logger.info(
                    "Signal sent symbol=%s side=%s session_date_ny=%s reclaim_candle_open_time_utc=%s",
                    state.symbol,
                    candidate.side.value,
                    state.session_date_ny,
                    candidate.reclaim_candle.open_time.isoformat(),
                )
    except Exception:
        logger.exception("Failed to process symbol=%s session_date_ny=%s", symbol, session_date)
    finally:
        state_manager.save(state)


def resolve_symbols(config: Config, cli_symbol: str | None, bybit: BybitClient) -> tuple[str, ...]:
    requested = (cli_symbol.upper(),) if cli_symbol else config.symbols
    available = bybit.get_tradable_usdt_perpetuals()
    symbols = tuple(symbol for symbol in requested if symbol in available)
    missing = sorted(set(requested) - set(symbols))
    if missing:
        logger.warning("Symbols are not tradable USDT perpetuals on Bybit and will be skipped: %s", ",".join(missing))
    return symbols


def run() -> int:
    args = parse_args()
    config = load_config()
    if args.dry_run:
        config = Config(**{**config.__dict__, "dry_run": True})
    if args.log_level:
        config = Config(**{**config.__dict__, "log_level": args.log_level.upper()})

    setup_logging(config.log_level)
    signal.signal(signal.SIGINT, request_stop)
    signal.signal(signal.SIGTERM, request_stop)

    bybit = BybitClient(config)
    state_manager = StateManager(config.state_db_path)
    strategy = ReclaimStrategy(config)
    context_analyzer = MarketContextAnalyzer(bybit)
    notifier = TelegramNotifier(config)

    try:
        symbols = resolve_symbols(config, args.symbol, bybit)
        if not symbols:
            logger.error("No symbols to process")
            return 1

        logger.info(
            "Bot started symbols=%s dry_run=%s poll_interval=%s once=%s",
            ",".join(symbols),
            config.dry_run,
            config.poll_interval_seconds,
            args.once,
        )

        while not STOP_REQUESTED:
            current_utc = now_utc()
            for symbol in symbols:
                process_symbol(
                    symbol,
                    bybit,
                    state_manager,
                    strategy,
                    context_analyzer,
                    notifier,
                    current_utc,
                )

            if args.once:
                break
            time.sleep(config.poll_interval_seconds)
    finally:
        notifier.close()
        state_manager.close()
        bybit.close()

    return 0


if __name__ == "__main__":
    sys.exit(run())
