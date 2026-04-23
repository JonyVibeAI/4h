from __future__ import annotations

import logging

from config import Config
from models import Candle, SessionState, SignalCandidate, SignalSide, StopMode, TradeLevels, ValidationResult
from utils import aggregate_range_from_5m, format_msk_time, is_inside_range


logger = logging.getLogger(__name__)


class ReclaimStrategy:
    def __init__(self, config: Config) -> None:
        self.buffer_percent = config.buffer_percent
        self.risk_reward_ratio = config.risk_reward_ratio
        self.stop_mode = config.stop_mode

    def activate_range(self, state: SessionState, range_candles: list[Candle]) -> None:
        range_high, range_low, midpoint = aggregate_range_from_5m(state.symbol, range_candles)
        state.range_high = range_high
        state.range_low = range_low
        state.range_midpoint = midpoint
        state.range_active = True
        logger.info(
            "Range activated symbol=%s session_date_ny=%s range_high=%s range_low=%s midpoint=%s",
            state.symbol,
            state.session_date_ny,
            range_high,
            range_low,
            midpoint,
        )

    def process_5m_candles(self, state: SessionState, candles: list[Candle]) -> list[SignalCandidate]:
        if not state.range_active or state.range_high is None or state.range_low is None:
            return []

        candidates: list[SignalCandidate] = []
        for candle in candles:
            self._update_sweeps(state, candle)

            if is_inside_range(candle.close, state.range_low, state.range_high):
                if state.downside_swept:
                    candidate = self._build_candidate(SignalSide.LONG, state, candle)
                    if candidate:
                        candidates.append(candidate)

                if state.upside_swept:
                    candidate = self._build_candidate(SignalSide.SHORT, state, candle)
                    if candidate:
                        candidates.append(candidate)

            state.last_processed_5m_close_time = candle.close_time

        return candidates

    def complete_signal_cycle(self, state: SessionState, side: SignalSide) -> None:
        if side == SignalSide.LONG:
            state.downside_swept = False
            state.downside_sweep_extreme = None
        else:
            state.upside_swept = False
            state.upside_sweep_extreme = None

    def _update_sweeps(self, state: SessionState, candle: Candle) -> None:
        assert state.range_high is not None
        assert state.range_low is not None

        downside_sweep = candle.low < state.range_low or candle.close < state.range_low
        if downside_sweep:
            if not state.downside_swept:
                logger.info("Downside sweep detected symbol=%s session_date_ny=%s candle=%s", state.symbol, state.session_date_ny, candle.open_time.isoformat())
            state.downside_swept = True
            state.downside_sweep_extreme = (
                candle.low
                if state.downside_sweep_extreme is None
                else min(state.downside_sweep_extreme, candle.low)
            )

        upside_sweep = candle.high > state.range_high or candle.close > state.range_high
        if upside_sweep:
            if not state.upside_swept:
                logger.info("Upside sweep detected symbol=%s session_date_ny=%s candle=%s", state.symbol, state.session_date_ny, candle.open_time.isoformat())
            state.upside_swept = True
            state.upside_sweep_extreme = (
                candle.high
                if state.upside_sweep_extreme is None
                else max(state.upside_sweep_extreme, candle.high)
            )

    def _build_candidate(self, side: SignalSide, state: SessionState, candle: Candle) -> SignalCandidate | None:
        assert state.range_high is not None
        assert state.range_low is not None

        levels = self._calculate_levels(side, state, candle)
        validation = self._validate(side, state, candle, levels)
        self._log_validation(side, state, candle, levels.entry, validation)

        if not validation.is_valid:
            return None

        state.first_reclaim_candle_time = candle.open_time

        return SignalCandidate(side=side, reclaim_candle=candle, levels=levels)

    def _calculate_levels(self, side: SignalSide, state: SessionState, candle: Candle) -> TradeLevels:
        entry = candle.close
        buffer_fraction = self.buffer_percent / 100

        if side == SignalSide.LONG:
            if self.stop_mode == StopMode.SWEEP_EXTREME_WITH_BUFFER:
                base = state.downside_sweep_extreme if state.downside_sweep_extreme is not None else candle.low
                stop = base * (1 - buffer_fraction)
            elif self.stop_mode == StopMode.SIGNAL_CANDLE_EXTREME:
                stop = candle.low * (1 - buffer_fraction)
            else:
                stop = entry * (1 - buffer_fraction)
            risk = entry - stop
            take_profit = entry + self.risk_reward_ratio * risk
        else:
            if self.stop_mode == StopMode.SWEEP_EXTREME_WITH_BUFFER:
                base = state.upside_sweep_extreme if state.upside_sweep_extreme is not None else candle.high
                stop = base * (1 + buffer_fraction)
            elif self.stop_mode == StopMode.SIGNAL_CANDLE_EXTREME:
                stop = candle.high * (1 + buffer_fraction)
            else:
                stop = entry * (1 + buffer_fraction)
            risk = stop - entry
            take_profit = entry - self.risk_reward_ratio * risk

        return TradeLevels(
            entry=entry,
            stop_loss=stop,
            take_profit=take_profit,
            risk_reward_ratio=self.risk_reward_ratio,
        )

    def _validate(self, side: SignalSide, state: SessionState, candle: Candle, levels: TradeLevels) -> ValidationResult:
        assert state.range_high is not None
        assert state.range_low is not None

        if not state.range_active:
            return ValidationResult(False, "range_not_active")

        if side == SignalSide.LONG and not state.downside_swept:
            return ValidationResult(False, "long_without_downside_sweep")
        if side == SignalSide.SHORT and not state.upside_swept:
            return ValidationResult(False, "short_without_upside_sweep")

        if not is_inside_range(levels.entry, state.range_low, state.range_high):
            return ValidationResult(False, "entry_outside_range")

        if side == SignalSide.LONG and levels.stop_loss >= levels.entry:
            return ValidationResult(False, "invalid_long_stop")
        if side == SignalSide.SHORT and levels.stop_loss <= levels.entry:
            return ValidationResult(False, "invalid_short_stop")

        if candle.close_time <= candle.open_time:
            return ValidationResult(False, "candle_not_closed")

        return ValidationResult(True)

    def _log_validation(
        self,
        side: SignalSide,
        state: SessionState,
        candle: Candle,
        entry_price: float,
        validation: ValidationResult,
    ) -> None:
        assert state.range_high is not None
        assert state.range_low is not None
        logger.info(
            "Signal validation symbol=%s side=%s session_date_ny=%s range_high=%s range_low=%s "
            "reclaim_candle_open_time_utc=%s reclaim_candle_open_time_msk=%s reclaim_candle_close=%s "
            "downside_swept=%s upside_swept=%s entry_price=%s validation_result=%s rejection_reason=%s",
            state.symbol,
            side.value,
            state.session_date_ny,
            state.range_high,
            state.range_low,
            candle.open_time.isoformat(),
            format_msk_time(candle.open_time),
            candle.close,
            state.downside_swept,
            state.upside_swept,
            entry_price,
            validation.is_valid,
            validation.reason,
        )
