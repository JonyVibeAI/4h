from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any

from models import SessionState
from utils import from_iso, now_utc, to_iso


class StateManager:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn = sqlite3.connect(db_path)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def close(self) -> None:
        self._conn.close()

    def _init_schema(self) -> None:
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS session_states (
                session_date_ny TEXT NOT NULL,
                symbol TEXT NOT NULL,
                range_high REAL,
                range_low REAL,
                range_midpoint REAL,
                range_active INTEGER NOT NULL DEFAULT 0,
                downside_swept INTEGER NOT NULL DEFAULT 0,
                upside_swept INTEGER NOT NULL DEFAULT 0,
                downside_sweep_extreme REAL,
                upside_sweep_extreme REAL,
                long_sent INTEGER NOT NULL DEFAULT 0,
                short_sent INTEGER NOT NULL DEFAULT 0,
                first_reclaim_candle_time TEXT,
                last_processed_5m_close_time TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (session_date_ny, symbol)
            )
            """
        )
        self._conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sent_signals (
                session_date_ny TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                reclaim_candle_time TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (session_date_ny, symbol, side, reclaim_candle_time)
            )
            """
        )
        self._migrate_legacy_daily_sent_flags()
        self._conn.commit()

    def _migrate_legacy_daily_sent_flags(self) -> None:
        # Older versions used long_sent/short_sent as one-signal-per-day gates.
        # The current bot deduplicates exact reclaim candles in sent_signals instead.
        self._conn.execute(
            """
            UPDATE session_states
            SET downside_swept = 0,
                downside_sweep_extreme = NULL,
                long_sent = 0,
                updated_at = ?
            WHERE long_sent = 1
            """,
            (to_iso(now_utc()),),
        )
        self._conn.execute(
            """
            UPDATE session_states
            SET upside_swept = 0,
                upside_sweep_extreme = NULL,
                short_sent = 0,
                updated_at = ?
            WHERE short_sent = 1
            """,
            (to_iso(now_utc()),),
        )

    def was_signal_sent(self, session_date_ny: str, symbol: str, side: str, reclaim_candle_time: datetime) -> bool:
        row = self._conn.execute(
            """
            SELECT 1 FROM sent_signals
            WHERE session_date_ny = ? AND symbol = ? AND side = ? AND reclaim_candle_time = ?
            """,
            (session_date_ny, symbol.upper(), side, to_iso(reclaim_candle_time)),
        ).fetchone()
        return row is not None

    def record_signal(self, session_date_ny: str, symbol: str, side: str, reclaim_candle_time: datetime) -> None:
        self._conn.execute(
            """
            INSERT OR IGNORE INTO sent_signals (
                session_date_ny, symbol, side, reclaim_candle_time, created_at
            ) VALUES (?, ?, ?, ?, ?)
            """,
            (session_date_ny, symbol.upper(), side, to_iso(reclaim_candle_time), to_iso(now_utc())),
        )
        self._conn.commit()

    def get_or_create(self, session_date_ny: str, symbol: str) -> SessionState:
        row = self._conn.execute(
            "SELECT * FROM session_states WHERE session_date_ny = ? AND symbol = ?",
            (session_date_ny, symbol.upper()),
        ).fetchone()
        if row:
            return self._row_to_state(row)

        current = now_utc()
        state = SessionState(
            session_date_ny=session_date_ny,
            symbol=symbol.upper(),
            created_at=current,
            updated_at=current,
        )
        self.save(state)
        return state

    def save(self, state: SessionState) -> None:
        current = now_utc()
        if state.created_at is None:
            state.created_at = current
        state.updated_at = current
        self._conn.execute(
            """
            INSERT INTO session_states (
                session_date_ny, symbol, range_high, range_low, range_midpoint,
                range_active, downside_swept, upside_swept,
                downside_sweep_extreme, upside_sweep_extreme,
                long_sent, short_sent, first_reclaim_candle_time,
                last_processed_5m_close_time, created_at, updated_at
            ) VALUES (
                :session_date_ny, :symbol, :range_high, :range_low, :range_midpoint,
                :range_active, :downside_swept, :upside_swept,
                :downside_sweep_extreme, :upside_sweep_extreme,
                :long_sent, :short_sent, :first_reclaim_candle_time,
                :last_processed_5m_close_time, :created_at, :updated_at
            )
            ON CONFLICT(session_date_ny, symbol) DO UPDATE SET
                range_high = excluded.range_high,
                range_low = excluded.range_low,
                range_midpoint = excluded.range_midpoint,
                range_active = excluded.range_active,
                downside_swept = excluded.downside_swept,
                upside_swept = excluded.upside_swept,
                downside_sweep_extreme = excluded.downside_sweep_extreme,
                upside_sweep_extreme = excluded.upside_sweep_extreme,
                long_sent = excluded.long_sent,
                short_sent = excluded.short_sent,
                first_reclaim_candle_time = excluded.first_reclaim_candle_time,
                last_processed_5m_close_time = excluded.last_processed_5m_close_time,
                updated_at = excluded.updated_at
            """,
            self._state_to_dict(state),
        )
        self._conn.commit()

    def _state_to_dict(self, state: SessionState) -> dict[str, Any]:
        return {
            "session_date_ny": state.session_date_ny,
            "symbol": state.symbol,
            "range_high": state.range_high,
            "range_low": state.range_low,
            "range_midpoint": state.range_midpoint,
            "range_active": int(state.range_active),
            "downside_swept": int(state.downside_swept),
            "upside_swept": int(state.upside_swept),
            "downside_sweep_extreme": state.downside_sweep_extreme,
            "upside_sweep_extreme": state.upside_sweep_extreme,
            "long_sent": int(state.long_sent),
            "short_sent": int(state.short_sent),
            "first_reclaim_candle_time": to_iso(state.first_reclaim_candle_time),
            "last_processed_5m_close_time": to_iso(state.last_processed_5m_close_time),
            "created_at": to_iso(state.created_at),
            "updated_at": to_iso(state.updated_at),
        }

    def _row_to_state(self, row: sqlite3.Row) -> SessionState:
        return SessionState(
            session_date_ny=row["session_date_ny"],
            symbol=row["symbol"],
            range_high=row["range_high"],
            range_low=row["range_low"],
            range_midpoint=row["range_midpoint"],
            range_active=bool(row["range_active"]),
            downside_swept=bool(row["downside_swept"]),
            upside_swept=bool(row["upside_swept"]),
            downside_sweep_extreme=row["downside_sweep_extreme"],
            upside_sweep_extreme=row["upside_sweep_extreme"],
            long_sent=bool(row["long_sent"]),
            short_sent=bool(row["short_sent"]),
            first_reclaim_candle_time=from_iso(row["first_reclaim_candle_time"]),
            last_processed_5m_close_time=from_iso(row["last_processed_5m_close_time"]),
            created_at=from_iso(row["created_at"]),
            updated_at=from_iso(row["updated_at"]),
        )
