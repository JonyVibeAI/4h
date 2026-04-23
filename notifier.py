from __future__ import annotations

import html
import json
import logging

import httpx
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from config import Config
from models import TradingSignal
from utils import format_msk_time, format_price


logger = logging.getLogger(__name__)


class TelegramNotifier:
    def __init__(self, config: Config) -> None:
        self.config = config
        self.dry_run = config.dry_run
        self._client = httpx.Client(timeout=config.request_timeout_seconds)

    def close(self) -> None:
        self._client.close()

    def send_signal(self, signal: TradingSignal) -> None:
        text = self._format_message(signal)
        reply_markup = {
            "inline_keyboard": [
                [
                    {
                        "text": "📈 Открыть на Bybit",
                        "url": f"https://www.bybit.com/trade/usdt/{signal.symbol}",
                    }
                ]
            ]
        }

        if self.dry_run:
            logger.info("DRY_RUN Telegram signal:\n%s\nreply_markup=%s", text, json.dumps(reply_markup, ensure_ascii=False))
            return

        if not self.config.telegram_bot_token or not self.config.telegram_chat_id:
            raise RuntimeError("TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID are required when DRY_RUN=false")

        self._send(text, reply_markup)

    @retry(
        retry=retry_if_exception_type((httpx.HTTPError, RuntimeError)),
        wait=wait_exponential(multiplier=1, min=1, max=8),
        stop=stop_after_attempt(4),
        reraise=True,
    )
    def _send(self, text: str, reply_markup: dict) -> None:
        url = f"https://api.telegram.org/bot{self.config.telegram_bot_token}/sendMessage"
        response = self._client.post(
            url,
            data={
                "chat_id": self.config.telegram_chat_id,
                "text": text,
                "parse_mode": "HTML",
                "disable_web_page_preview": "true",
                "reply_markup": json.dumps(reply_markup, ensure_ascii=False),
            },
        )
        response.raise_for_status()
        payload = response.json()
        if not payload.get("ok"):
            raise RuntimeError(f"Telegram error: {payload}")

    def _format_message(self, signal: TradingSignal) -> str:
        side = html.escape(signal.side.value)
        symbol = html.escape(signal.symbol)
        rr = format_price(signal.levels.risk_reward_ratio).rstrip("0").rstrip(".")

        return "\n".join(
            [
                f"🚨 <b>СИГНАЛ: {side}</b>",
                f"💠 <b>Пара:</b> {symbol}",
                f"🕒 <b>Время (МСК):</b> {format_msk_time(signal.reclaim_candle.open_time)}",
                "",
                "━━━━━━━━━━",
                "📍 <b>Диапазон 4H</b>",
                f"Верх: {format_price(signal.range_high)}",
                f"Низ: {format_price(signal.range_low)}",
                f"Mid: {format_price(signal.range_midpoint)}",
                "",
                "━━━━━━━━━━",
                "💰 <b>Сделка</b>",
                f"Вход: {format_price(signal.levels.entry)}",
                f"Стоп: {format_price(signal.levels.stop_loss)}",
                f"Тейк: {format_price(signal.levels.take_profit)}",
                f"RR: 1:{rr}",
                "",
                "━━━━━━━━━━",
                "₿ <b>Контекст BTC</b>",
                f"Структура: {html.escape(signal.btc_context.structure.value)}",
                f"Сделка: {html.escape(signal.btc_context.relation.value)}",
            ]
        )
