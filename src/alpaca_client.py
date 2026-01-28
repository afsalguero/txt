"""
Módulo de integración con Alpaca (paper trading por defecto).

Objetivos:
- Conectarse a Alpaca con alpaca-py
- Obtener saldo / buying power
- Obtener OHLCV (barras) de acciones / ETFs
- Enviar órdenes de mercado (BUY/SELL) por monto en USD

Este módulo NO se usa aún en run_bot.py.
Primero dejamos estable la integración y luego lo unificamos
con el scanner multi-mercado.
"""

from datetime import datetime, timedelta, timezone
from typing import List, Optional

import pandas as pd

from alpaca.trading.client import TradingClient
from alpaca.trading.requests import MarketOrderRequest
from alpaca.trading.enums import OrderSide, TimeInForce

from alpaca.data.historical import StockHistoricalDataClient
from alpaca.data.requests import StockBarsRequest
from alpaca.data.timeframe import TimeFrame

from .config import (
    ALPACA_ENABLED,
    ALPACA_API_KEY,
    ALPACA_API_SECRET,
    ALPACA_PAPER,
    ALPACA_WATCHLIST,
    ALPACA_CAPITAL_PER_TRADE_USD,
)

from .utils.logger import get_logger

log = get_logger("alpaca_client")

_trading_client: Optional[TradingClient] = None
_data_client: Optional[StockHistoricalDataClient] = None


def is_alpaca_enabled() -> bool:
    return bool(ALPACA_ENABLED and ALPACA_API_KEY and ALPACA_API_SECRET)


def get_trading_client() -> TradingClient:
    """
    Devuelve un TradingClient singleton para enviar órdenes.
    Usa siempre paper trading mientras ALPACA_PAPER sea True.
    """
    global _trading_client

    if not is_alpaca_enabled():
        raise RuntimeError("Alpaca no está habilitado o faltan credenciales en .env")

    if _trading_client is None:
        log.info("Inicializando TradingClient de Alpaca (paper=%s)...", ALPACA_PAPER)
        # El parámetro `paper=True` ya apunta al entorno de paper trading.
        _trading_client = TradingClient(
            ALPACA_API_KEY,
            ALPACA_API_SECRET,
            paper=ALPACA_PAPER,
        )
    return _trading_client


def get_data_client() -> StockHistoricalDataClient:
    """
    Cliente para datos históricos de acciones / ETFs (OHLCV).
    """
    global _data_client

    if not is_alpaca_enabled():
        raise RuntimeError("Alpaca no está habilitado o faltan credenciales en .env")

    if _data_client is None:
        log.info("Inicializando StockHistoricalDataClient de Alpaca...")
        _data_client = StockHistoricalDataClient(
            ALPACA_API_KEY,
            ALPACA_API_SECRET,
            # sandbox=False aquí porque data y trading se separan;
            # para paper trading no hace falta cambiar esto.
        )
    return _data_client


def get_account_summary() -> dict:
    """
    Devuelve un dict sencillo con equity, buying_power, etc.
    Útil para debug y para verificar conexión.
    """
    client = get_trading_client()
    account = client.get_account()

    summary = {
        "equity": float(account.equity),
        "cash": float(account.cash),
        "buying_power": float(account.buying_power),
        "multiplier": account.multiplier,
        "pattern_day_trader": account.pattern_day_trader,
        "portfolio_value": float(account.portfolio_value),
    }
    log.info("Cuenta Alpaca: %s", summary)
    return summary


# === Fetch de OHLCV (similar a fetch_ohlcv de Binance) ===

def _map_interval_to_timeframe(interval: str) -> TimeFrame:
    """
    Mapeo simple de tus intervalos tipo '1h', '15m', '1d' a TimeFrame de Alpaca.

    NOTA:
    - Este mapeo es básico. Empezamos soportando:
      '1m', '5m', '15m', '30m', '1h', '1d'
    - Si luego quieres 4h, 2h, etc., lo ampliamos fácil.
    """
    interval = interval.lower().strip()

    if interval in ("1d", "1day", "1D"):
        return TimeFrame.Day
    if interval in ("1h", "60m"):
        return TimeFrame.Hour
    if interval == "30m":
        return TimeFrame(30, "Min")
    if interval == "15m":
        return TimeFrame(15, "Min")
    if interval == "5m":
        return TimeFrame(5, "Min")
    if interval == "1m":
        return TimeFrame.Minute

    # Por defecto, usamos TimeFrame.Hour para no romper
    log.warning("Intervalo '%s' no reconocido, usando TimeFrame.Hour por defecto", interval)
    return TimeFrame.Hour


def fetch_alpaca_ohlcv(
    symbol: str = "SPY",
    interval: str = "1h",
    limit: int = 200,
) -> pd.DataFrame:
    """
    Descarga barras OHLCV desde Alpaca y devuelve un DataFrame con columnas:
    ['timestamp', 'open', 'high', 'low', 'close', 'volume']

    Similar a fetch_ohlcv de Binance, pero usando el cliente de Alpaca.
    """
    client = get_data_client()
    tf = _map_interval_to_timeframe(interval)

    # Ventana de tiempo hacia atrás según el límite y el intervalo.
    # Para simplificar, pedimos unos días hacia atrás amplios.
    now = datetime.now(timezone.utc)
    # Por ahora: 7 días hacia atrás. Se puede refinar luego.
    start = now - timedelta(days=7)

    from alpaca.data.requests import StockBarsRequest

    request_params = StockBarsRequest(
        symbol_or_symbols=[symbol],
        timeframe=tf,
        start=start,
        end=now,
        limit=limit,
    )

    log.info("Solicitando OHLCV Alpaca: %s interval=%s limit=%s", symbol, interval, limit)
    bars = client.get_stock_bars(request_params)
    df = bars.df  # MultiIndex: (symbol, timestamp)

    if df.empty:
        log.warning("Sin datos OHLCV para %s en Alpaca", symbol)
        return pd.DataFrame(columns=["timestamp", "open", "high", "low", "close", "volume"])

    # Reorganizamos: index → timestamp, columnas OHLCV
    df = df.reset_index()
    # Esperamos columnas: ['symbol','timestamp','open','high','low','low','close','volume',...]
    df = df.rename(columns={"symbol": "symbol", "timestamp": "timestamp"})

    return df[["timestamp", "open", "high", "low", "close", "volume"]].copy()


# === Órdenes de mercado simples ===

def place_alpaca_market_buy(symbol: str, usd_amount: float = None):
    """
    Coloca una orden de mercado de compra en Alpaca.
    Si usd_amount es None, usa ALPACA_CAPITAL_PER_TRADE_USD.
    Usa notional (monto en USD) en lugar de qty fija.
    """
    client = get_trading_client()

    if usd_amount is None:
        usd_amount = ALPACA_CAPITAL_PER_TRADE_USD

    log.info("Enviando BUY Alpaca: %s por notional=%.2f USD", symbol, usd_amount)

    order_data = MarketOrderRequest(
        symbol=symbol,
        notional=usd_amount,
        side=OrderSide.BUY,
        time_in_force=TimeInForce.DAY,
    )

    order = client.submit_order(order_data=order_data)
    return order


def place_alpaca_market_sell(symbol: str, qty: float):
    """
    Coloca una orden de mercado de venta en Alpaca.
    Aquí usamos qty (acciones completas o fraccionarias).
    """
    client = get_trading_client()

    log.info("Enviando SELL Alpaca: %s qty=%.4f", symbol, qty)

    order_data = MarketOrderRequest(
        symbol=symbol,
        qty=qty,
        side=OrderSide.SELL,
        time_in_force=TimeInForce.DAY,
    )

    order = client.submit_order(order_data=order_data)
    return order
