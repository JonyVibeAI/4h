from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from config import Config
from models import Candle
from utils import ensure_utc, interval_delta, now_utc


logger = logging.getLogger(__name__)


class BybitAPIError(RuntimeError):
    pass


class BybitClient:
    def __init__(self, config: Config) -> None:
        self.config = config
        self._client = httpx.Client(
            base_url=config.bybit_base_url,
            timeout=config.request_timeout_seconds,
            headers={"Accept": "application/json"},
        )

    def close(self) -> None:
        self._client.close()

    @retry(
        retry=retry_if_exception_type((httpx.HTTPError, BybitAPIError)),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self._client.get(path, params=params)
        response.raise_for_status()
        payload = response.json()
        if payload.get("retCode") != 0:
            raise BybitAPIError(f"Bybit error {payload.get('retCode')}: {payload.get('retMsg')}")
        return payload.get("result", {})

    def get_tradable_usdt_perpetuals(self) -> set[str]:
        result = self._get(
            "/v5/market/instruments-info",
            {"category": self.config.bybit_category, "status": "Trading", "limit": 1000},
        )
        symbols: set[str] = set()
        for item in result.get("list", []):
            if item.get("quoteCoin") == "USDT" and item.get("status") == "Trading":
                symbols.add(str(item["symbol"]).upper())
        return symbols

    def get_klines(
        self,
        symbol: str,
        interval: str,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 200,
    ) -> list[Candle]:
        params: dict[str, Any] = {
            "category": self.config.bybit_category,
            "symbol": symbol.upper(),
            "interval": interval,
            "limit": limit,
        }
        if start is not None:
            params["start"] = int(ensure_utc(start).timestamp() * 1000)
        if end is not None:
            params["end"] = int(ensure_utc(end).timestamp() * 1000)

        result = self._get("/v5/market/kline", params)
        candles = [self._parse_candle(symbol.upper(), interval, row) for row in result.get("list", [])]
        candles.sort(key=lambda candle: candle.open_time)
        current = now_utc()
        return [candle for candle in candles if candle.close_time <= current]

    def _parse_candle(self, symbol: str, interval: str, row: list[str]) -> Candle:
        open_time = datetime.fromtimestamp(int(row[0]) / 1000, tz=now_utc().tzinfo)
        close_time = open_time + interval_delta(interval)
        return Candle(
            symbol=symbol,
            interval=interval,
            open_time=open_time,
            close_time=close_time,
            open=float(row[1]),
            high=float(row[2]),
            low=float(row[3]),
            close=float(row[4]),
            volume=float(row[5]),
        )
