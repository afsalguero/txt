"""
module_trade_executor.py

Capa sencilla de ejecución de órdenes que usa:
- Cliente de Binance desde module_exchange.get_client()
- Filtros de precisión / minNotional desde module_exchange.get_exchange_filters()

Por ahora:
- place_market_order_usdt(): compra/vende usando un monto en USDT
  (para SPOT) o en USDT para FUTURES (qty calculada a partir del precio).
"""

from decimal import Decimal
from typing import Dict, Any

from binance.exceptions import BinanceAPIException

from module_exchange import (
    MARKET_TYPE,
    get_client,
    get_exchange_filters,
)


def place_market_order_usdt(
    symbol: str,
    side: str,
    quote_amount_usdt: float,
    reduce_only: bool = False,
) -> Dict[str, Any]:
    """
    Lanza una ORDEN DE MERCADO usando un monto aproximado en USDT
    (quote_amount_usdt) y dejando que module_exchange ajuste la quantité.

    side: "BUY" o "SELL"
    MARKET_TYPE:
        - "spot": create_order
        - "futures": futures_create_order

    Devuelve el diccionario de respuesta de Binance.
    """
    symbol = symbol.upper()
    side = side.upper()
    if side not in ("BUY", "SELL"):
        raise ValueError(f"side inválido: {side}, usa 'BUY' o 'SELL'")

    client = get_client()
    filters = get_exchange_filters()

    # 1) Obtener precio actual del símbolo
    if MARKET_TYPE == "spot":
        ticker = client.get_symbol_ticker(symbol=symbol)
        price = float(ticker["price"])
    elif MARKET_TYPE == "futures":
        ticker = client.futures_symbol_ticker(symbol=symbol)
        price = float(ticker["price"])
    else:
        raise ValueError(f"MARKET_TYPE inválido: {MARKET_TYPE}")

    # 2) Calcular cantidad aproximada a partir del monto en USDT
    if price <= 0:
        raise RuntimeError(f"Precio inválido para {symbol}: {price}")

    raw_qty = quote_amount_usdt / price

    # 3) Ajustar cantidad según LOT_SIZE / stepSize
    adj_qty = filters.adjust_quantity(symbol, raw_qty)

    # 4) Validar minNotional
    ok, notional = filters.check_min_notional(symbol, price, adj_qty)
    if not ok:
        raise RuntimeError(
            f"Notional {notional} < minNotional para {symbol}. "
            f"Sube el monto en USDT o revisa configuración."
        )

    # 5) Ejecutar orden
    try:
        if MARKET_TYPE == "spot":
            # Orden de mercado SPOT
            order = client.create_order(
                symbol=symbol,
                side=side,
                type="MARKET",
                quantity=adj_qty,
            )

        elif MARKET_TYPE == "futures":
            # Orden de mercado FUTURES
            order = client.futures_create_order(
                symbol=symbol,
                side=side,
                type="MARKET",
                quantity=adj_qty,
                reduceOnly=reduce_only,
            )

        else:
            raise ValueError(f"MARKET_TYPE inválido: {MARKET_TYPE}")

    except BinanceAPIException as e:
        # Aquí puedes loguear mejor, guardar en BD, etc.
        print(f"[ERROR BinanceAPIException] code={e.code}, msg={e.message}")
        raise

    print(
        f"[ORDER OK] {MARKET_TYPE.upper()} {side} {symbol} "
        f"qty={adj_qty} (notional aprox={notional} USDT, price={price})"
    )

    return order


if __name__ == "__main__":
    """
    Ejemplo rápido de prueba: ejecutar sólo si corres este módulo directamente.
    Asegúrate de:
    - Tener tu .env configurado
    - MARKET_TYPE correcto
    - BINANCE_USE_TESTNET=true para no operar en real
    """
    TEST_SYMBOL = "BTCUSDT"
    TEST_SIDE = "BUY"
    TEST_AMOUNT_USDT = 10  # monto de ejemplo

    print(f"[module_trade_executor] Probando orden de mercado: {TEST_SIDE} {TEST_SYMBOL} con {TEST_AMOUNT_USDT} USDT")
    try:
        resp = place_market_order_usdt(
            symbol=TEST_SYMBOL,
            side=TEST_SIDE,
            quote_amount_usdt=TEST_AMOUNT_USDT,
        )
        print("[module_trade_executor] Respuesta de la orden:")
        print(resp)
    except Exception as ex:
        print("[module_trade_executor] Error al lanzar orden:", ex)
