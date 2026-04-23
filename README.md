# Bybit 4H NY Range Reclaim Telegram Bot

Python 3.11+ бот для Telegram, который ищет reclaim-сигналы на USDT perpetual парах Bybit.

Стратегия не торгует пробой. Она ждёт ложный выход за диапазон первой 4H-сессии суток и вход цены обратно внутрь диапазона.

## Что делает бот

- Подключается к публичному Bybit API.
- Отслеживает whitelist USDT perpetual пар.
- Считает торговые сутки строго по `America/New_York`.
- Строит диапазон первой 4H-свечи суток: `00:00-04:00` New York.
- Работает только после закрытия этого диапазона.
- Проверяет только закрытые 5m свечи.
- Ищет LONG после sweep ниже `range_low` и возврата внутрь диапазона.
- Ищет SHORT после sweep выше `range_high` и возврата внутрь диапазона.
- Отправляет компактное Telegram-сообщение на русском языке с inline-кнопкой Bybit.
- Хранит состояние в SQLite и защищается от дублей конкретных сигналов.
- Поддерживает dry-run и проверку одной пары.

## Почему диапазон строится из 5m свечей

Bybit 4H свечи обычно выровнены по UTC. Стратегии нужен диапазон свечи, которая открылась ровно в `00:00 America/New_York`. Во время DST это может быть `04:00 UTC`, а зимой `05:00 UTC`, что не всегда совпадает с биржевой 4H-сеткой.

Поэтому бот агрегирует закрытые 5m свечи за интервал `00:00-04:00 New York`. Так диапазон всегда соответствует правилам стратегии и корректно переживает DST.

## Логика LONG

1. Диапазон первой 4H NY-свечи уже активен.
2. Хотя бы одна закрытая 5m свеча сделала downside sweep:
   - `low < range_low`, или
   - `close < range_low`.
3. Первая закрытая 5m свеча после sweep закрылась внутри диапазона:
   - `range_low <= close <= range_high`.
4. Entry равен close этой первой reclaim-свечи.
5. Entry обязательно валидируется как цена внутри диапазона.
6. После отправки бот снова ждёт новый downside sweep и может дать следующий LONG в тот же день.

## Логика SHORT

1. Диапазон первой 4H NY-свечи уже активен.
2. Хотя бы одна закрытая 5m свеча сделала upside sweep:
   - `high > range_high`, или
   - `close > range_high`.
3. Первая закрытая 5m свеча после sweep закрылась внутри диапазона:
   - `range_low <= close <= range_high`.
4. Entry равен close этой первой reclaim-свечи.
5. Entry обязательно валидируется как цена внутри диапазона.
6. После отправки бот снова ждёт новый upside sweep и может дать следующий SHORT в тот же день.

## Stop Loss и Take Profit

Настройки находятся в `.env`:

- `BUFFER_PERCENT=0.05`
- `RISK_REWARD_RATIO=2.0`
- `STOP_MODE=sweep_extreme_with_buffer`

Поддерживаемые режимы стопа:

- `sweep_extreme_with_buffer` - за экстремум sweep-движения с буфером.
- `signal_candle_extreme` - за экстремум сигнальной 5m свечи с буфером.
- `fixed_percent_buffer` - фиксированный процент от entry.

Для LONG:

- `risk = entry - stop`
- `take_profit = entry + RR * risk`

Для SHORT:

- `risk = stop - entry`
- `take_profit = entry - RR * risk`

## BTC Context

Модуль `market_context.py` оценивает BTCUSDT по EMA20/EMA50 на 1H и 4H.

В Telegram выводятся только два поля:

- `Структура`: `Бычья`, `Медвежья`, `Нейтральная`
- `Сделка`: `По рынку`, `Против рынка`, `Смешанно`

Правила:

- LONG + bullish BTC = `По рынку`
- SHORT + bearish BTC = `По рынку`
- LONG + bearish BTC = `Против рынка`
- SHORT + bullish BTC = `Против рынка`
- neutral BTC = `Смешанно`

## Установка

```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
```

## Bybit API key

Для публичных market data ключи не обязательны. Если позже добавите приватные методы, создайте ключ в Bybit:

1. Откройте Bybit.
2. Перейдите в `Account & Security` -> `API Management`.
3. Создайте API key.
4. Для этого бота права торговли не нужны.
5. Заполните `BYBIT_API_KEY` и `BYBIT_API_SECRET` в `.env`, если они понадобятся.

## Telegram bot

1. Откройте Telegram и найдите `@BotFather`.
2. Отправьте `/newbot`.
3. Скопируйте token в `TELEGRAM_BOT_TOKEN`.
4. Напишите любое сообщение вашему боту.
5. Узнайте chat id через:

```bash
https://api.telegram.org/bot<YOUR_TOKEN>/getUpdates
```

6. Вставьте id чата в `TELEGRAM_CHAT_ID`.

## Настройка `.env`

```env
TELEGRAM_BOT_TOKEN=123456:ABC
TELEGRAM_CHAT_ID=123456789
DRY_RUN=false
SYMBOLS=BTCUSDT,ETHUSDT,SOLUSDT,BNBUSDT
POLL_INTERVAL_SECONDS=45
BUFFER_PERCENT=0.05
RISK_REWARD_RATIO=2.0
STOP_MODE=sweep_extreme_with_buffer
```

## Запуск

Обычный режим:

```bash
python main.py
```

Один проход и выход:

```bash
python main.py --once
```

Dry-run без отправки Telegram:

```bash
python main.py --dry-run
```

Проверка одной пары:

```bash
python main.py --symbol BNBUSDT --once --dry-run
```

## Список монет

По умолчанию:

```text
BTCUSDT,ETHUSDT,SOLUSDT,XRPUSDT,DOGEUSDT,ADAUSDT,AVAXUSDT,LINKUSDT,TONUSDT,BNBUSDT
```

Изменить список можно через `SYMBOLS` в `.env`.

## SQLite state

Состояние хранится в `bot_state.sqlite3`.

Для каждой пары и торговой даты NY сохраняются:

- `session_date_ny`
- `symbol`
- `range_high`, `range_low`, `range_midpoint`
- `range_active`
- `downside_swept`, `upside_swept`
- `downside_sweep_extreme`, `upside_sweep_extreme`
- `long_sent`, `short_sent`
- `first_reclaim_candle_time`
- `last_processed_5m_close_time`
- `created_at`, `updated_at`

Отдельная таблица `sent_signals` хранит уже отправленные reclaim-свечи. Это защищает от дубля одного и того же сигнала, но не ограничивает количество новых sweep/reclaim циклов в течение дня.

## Защитные проверки

Бот не отправит сигнал, если:

- диапазон ещё не активирован;
- первая 4H NY-свеча ещё не закрыта;
- не было предварительного sweep;
- entry находится вне диапазона;
- LONG пытается появиться без sweep ниже `range_low`;
- SHORT пытается появиться без sweep выше `range_high`;
- свеча не закрыта;
- конкретная reclaim-свеча уже была отправлена ранее.

Критическое анти-баг правило:

- SHORT никогда не формируется просто потому, что цена ниже нижней границы.
- LONG никогда не формируется просто потому, что цена выше верхней границы.
- Правильно только: sweep -> первая закрытая reclaim-свеча внутри диапазона.

## Логи

Для каждого валидного или отклонённого кандидата логируются:

- `symbol`
- `session_date_ny`
- `range_high`
- `range_low`
- `reclaim_candle_open_time_utc`
- `reclaim_candle_open_time_msk`
- `reclaim_candle_close`
- `downside_swept`
- `upside_swept`
- `entry_price`
- `validation_result`
- `rejection_reason`

## Ограничения стратегии

- Это сигнальный бот, не торговый execution engine.
- Он не учитывает комиссии, funding, проскальзывание и ликвидность стакана.
- BTC context упрощён и не является самостоятельной торговой системой.
- В периоды сильного тренда reclaim может давать ранние контртрендовые входы.
- Любая стратегия требует отдельного бэктеста и риск-менеджмента.
