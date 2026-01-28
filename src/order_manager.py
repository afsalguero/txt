# src/order_manager.py

import time
import csv
import os
from datetime import datetime
from typing import Optional, Tuple, Dict, Any

from .position_manager import can_open_long, update_on_fill
from .binance_client import get_spot_client, get_futures_client, get_symbol_price
from .config import (
    ENV,  # USDT_RISK_PER_TRADE no se usa aquí realmente
    FUTURES_DEFAULT_LEVERAGE,
    FUTURES_ISOLATED,
)
from .utils.logger import get_logger
from .module_exchange import get_exchange_filters  # ← integra exchangeInfo/stepSize/minNotional

log = get_logger("order_manager")


# ======================================================================
# Logger de trades → trades.csv  (antes usado por SPOT)
# ======================================================================

TRADES_CSV_PATH = "trades.csv"  # se crea en la raíz del proyecto (BootIA)


def log_trade(symbol: str, side: str, price: float, qty: float, reason: str) -> None:
    """
    Registra un mensaje simple en trades.csv con columnas:
    time, symbol, side, price, qty, reason

    NOTA IMPORTANTE:
    - Actualmente el bot principal ya usa src/trade_log.py para logs más completos
      (stop, tp1, R, etc.). Para no volver a romper el formato de trades.csv,
      en las funciones SPOT de abajo ya NO llamamos a esta función.
    - La dejamos aquí por compatibilidad, pero en la práctica SPOT/futures
      deberían ser logueados por trade_log, no por este helper.
    """
    try:
        ts = datetime.utcnow().isoformat()
        file_exists = os.path.isfile(TRADES_CSV_PATH)

        with open(TRADES_CSV_PATH, mode="a", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            if not file_exists:
                writer.writerow(["time", "symbol", "side", "price", "qty", "reason"])
            writer.writerow([ts, symbol, side, price, qty, reason])

    except Exception as e:
        log.warning(f"No se pudo escribir en {TRADES_CSV_PATH}: {e}")


# ======================================================================
# Helpers para aplicar filtros de Binance (Spot / Futures)
# ======================================================================

def _apply_filters_spot(symbol: str, price: float, qty: float) -> Tuple[float, float, bool, float]:
    """
    Aplica tickSize, stepSize y minNotional usando module_exchange
    para órdenes SPOT / simuladas.

    Devuelve: (precio_ajustado, qty_ajustada, ok_min_notional, notional)
    """
    filters = get_exchange_filters()
    symbol_u = symbol.upper()

    if not filters.has_symbol(symbol_u):
        notional = price * qty
        return price, qty, True, notional

    adj_price = filters.adjust_price(symbol_u, price)
    adj_qty = filters.adjust_quantity(symbol_u, qty)
    ok_notional, notional = filters.check_min_notional(symbol_u, adj_price, adj_qty)

    return adj_price, adj_qty, ok_notional, notional


def _apply_filters_futures(symbol: str, price: float, qty: float) -> Tuple[float, float, bool, float]:
    """
    Igual que _apply_filters_spot, pero semánticamente para FUTURES.
    En la práctica los filtros vienen de exchangeInfo de Futures
    (MARKET_LOT_SIZE, NOTIONAL, etc.).
    """
    filters = get_exchange_filters()
    symbol_u = symbol.upper()

    if not filters.has_symbol(symbol_u):
        notional = price * qty
        return price, qty, True, notional

    adj_price = filters.adjust_price(symbol_u, price)
    adj_qty = filters.adjust_quantity(symbol_u, qty)
    ok_notional, notional = filters.check_min_notional(symbol_u, adj_price, adj_qty)

    return adj_price, adj_qty, ok_notional, notional


# ======================================================================
# Órdenes SPOT
# ======================================================================

def place_spot_market_buy(symbol: str, usdt_amount: float) -> Optional[Dict[str, Any]]:
    """
    Orden de compra SPOT con control de:
      - re-entries por símbolo
      - cooldown por símbolo
      - caída mínima vs avg_price
      - exposición máxima por símbolo

    En modo testnet/DEV (ENV != "prod") se simula (PAPER).
    En PROD se manda orden real a Binance Spot.

    AHORA:
    - Aplica stepSize / tickSize / minNotional con module_exchange.
    - Ya no escribe en trades.csv (para no mezclar formatos),
      el logging de trades lo hace src/trade_log.py.
    """
    client = get_spot_client()
    symbol_u = symbol.upper()

    price = get_symbol_price(symbol_u)
    if price is None or price <= 0:
        log.error(f"[SPOT BUY] No se pudo obtener precio válido para {symbol_u}, abortando buy.")
        return None

    # Filtro de re-entries / exposición
    allowed, why = can_open_long(symbol_u, price)
    if not allowed:
        log.info(f"[SKIP REENTRY] {symbol_u} motivo={why}")
        return {"status": "skipped", "reason": why, "symbol": symbol_u}

    raw_qty = usdt_amount / price
    reason_tag = "entry" if why == "base_entry" else "reentry"

    adj_price, adj_qty, ok_notional, notional = _apply_filters_spot(symbol_u, price, raw_qty)

    if adj_qty <= 0:
        log.warning(f"[SPOT BUY] {symbol_u} qty ajustada <= 0, se omite orden.")
        return None

    if not ok_notional:
        log.warning(
            f"[SPOT BUY] {symbol_u} notional={notional:.8f} < minNotional, "
            "se omite orden para evitar error de Binance."
        )
        return {"status": "rejected_notional", "symbol": symbol_u, "notional": notional}

    if ENV != "prod":
        notional_paper = adj_price * adj_qty
        log.info(
            f"[PAPER SPOT] Buy {symbol_u} ~{notional_paper:.2f} USDT @ {adj_price:.4f} "
            f"qty={adj_qty} ({reason_tag})"
        )

        # Simulamos fill inmediato (solo para position_manager)
        update_on_fill(symbol_u, "BUY", adj_price, adj_qty)

        return {
            "status": "paper",
            "symbol": symbol_u,
            "qty": adj_qty,
            "price": adj_price,
            "reason": reason_tag,
            "notional": notional_paper,
        }

    # Modo producción: orden real
    try:
        order = client.order_market_buy(symbol=symbol_u, quantity=adj_qty)
        log.info(f"[REAL SPOT BUY] {order}")

        # Intentamos sacar precio/qty ejecutados reales
        try:
            fills = order.get("fills") or []
            if fills:
                fill_price = float(fills[0]["price"])
            else:
                fill_price = adj_price
            executed_qty = float(order.get("executedQty", adj_qty))
        except Exception:
            fill_price = adj_price
            executed_qty = adj_qty

        update_on_fill(symbol_u, "BUY", fill_price, executed_qty)
        return order

    except Exception as e:
        log.error(f"[SPOT BUY] Error enviando orden real en {symbol_u}: {e}")
        return None


def place_spot_market_sell(symbol: str, quantity: float, tag: str = "exit") -> Optional[Dict[str, Any]]:
    """
    Orden de venta SPOT.
    En testnet/DEV se simula (PAPER).
    En PROD se manda orden real.

    `tag` se usa solo como metadata (exit / stop / tp, etc.).
    Ahora también aplica filtros y ya no escribe en trades.csv.
    """
    client = get_spot_client()
    symbol_u = symbol.upper()

    price = get_symbol_price(symbol_u)
    if price is None or price <= 0:
        log.warning(
            f"[SPOT SELL] {symbol_u} sin precio válido, usando 0 como placeholder."
        )
        price = 0.0

    adj_price, adj_qty, ok_notional, notional = _apply_filters_spot(symbol_u, price, quantity)

    if adj_qty <= 0:
        log.warning(f"[SPOT SELL] {symbol_u} qty ajustada <= 0, se omite orden.")
        return None

    if not ok_notional:
        log.warning(
            f"[SPOT SELL] {symbol_u} notional={notional:.8f} < minNotional, "
            "se omite orden de venta."
        )
        return {"status": "rejected_notional", "symbol": symbol_u, "notional": notional}

    if ENV != "prod":
        notional_paper = adj_price * adj_qty
        log.info(
            f"[PAPER SPOT] Sell {symbol_u} qty={adj_qty} @ {adj_price:.4f} "
            f"({tag}), notional≈{notional_paper:.4f}"
        )
        update_on_fill(symbol_u, "SELL", adj_price, adj_qty)
        return {
            "status": "paper",
            "symbol": symbol_u,
            "qty": adj_qty,
            "price": adj_price,
            "reason": tag,
            "notional": notional_paper,
        }

    try:
        order = client.order_market_sell(symbol=symbol_u, quantity=adj_qty)
        log.info(f"[REAL SPOT SELL] {order}")

        try:
            fills = order.get("fills") or []
            if fills:
                fill_price = float(fills[0]["price"])
            else:
                fill_price = adj_price
            executed_qty = float(order.get("executedQty", adj_qty))
        except Exception:
            fill_price = adj_price
            executed_qty = adj_qty

        update_on_fill(symbol_u, "SELL", fill_price, executed_qty)
        return order

    except Exception as e:
        log.error(f"[SPOT SELL] Error enviando orden real en {symbol_u}: {e}")
        return None


# ======================================================================
# Órdenes FUTURES (con leverage / isolated y filtros de exchange)
# ======================================================================

def place_futures_market_order(
    symbol: str,
    side: str,
    quantity: float,
    leverage: Optional[int] = None,
    isolated: Optional[bool] = None,
    reduce_only: bool = False,
) -> Optional[Dict[str, Any]]:
    """
    Orden de futures (LONG/SHORT) en Binance Futures.

    Parámetros:
        symbol      : 'XRPUSDT', 'BTCUSDT', etc.
        side        : 'BUY' o 'SELL'
        quantity    : tamaño de la orden (sin apalancar aún)
        leverage    : si es None, usa FUTURES_DEFAULT_LEVERAGE
        isolated    : si es None, usa FUTURES_ISOLATED
        reduce_only : True si la orden solo cierra/reduce posición

    IMPORTANTE:
        - Aquí NO hay "paper mode": se envía al cliente de futures.
          Tu get_futures_client() ya decide si es TESTNET o MAINNET.
        - Aplica stepSize, tickSize y minNotional usando module_exchange
          para evitar:
            APIError(code=-1111): Precision is over the maximum defined...
            APIError(code=-1013): Filter failure: MIN_NOTIONAL
    """
    client = get_futures_client()
    symbol_u = symbol.upper()

    # Normalizar side
    side = side.upper()
    if side not in ("BUY", "SELL"):
        raise ValueError(f"side inválido para futures: {side}")

    lev = leverage or FUTURES_DEFAULT_LEVERAGE
    iso = FUTURES_ISOLATED if isolated is None else isolated

    price = get_symbol_price(symbol_u)
    if price is None or price <= 0:
        log.error(f"[FUTURES {side}] No se pudo obtener precio válido para {symbol_u}, abortando.")
        return None

    # Aplicamos filtros reales de Binance (MARKET_LOT_SIZE, NOTIONAL, etc.)
    adj_price, adj_qty, ok_notional, notional = _apply_filters_futures(symbol_u, price, quantity)

    if adj_qty <= 0:
        log.warning(f"[FUTURES {side}] {symbol_u} qty ajustada <= 0, se omite orden.")
        return None

    if not ok_notional:
        log.warning(
            f"[FUTURES {side}] {symbol_u} notional={notional:.8f} < minNotional, "
            "se omite orden para evitar error -1013/-1111."
        )
        return None

    try:
        # 1) Ajustar leverage
        try:
            client.futures_change_leverage(symbol=symbol_u, leverage=lev)
            log.info("[FUTURES] Leverage %sx aplicado en %s", lev, symbol_u)
        except Exception as e:
            log.warning("[FUTURES] No se pudo cambiar leverage en %s: %s", symbol_u, e)

        # 2) Ajustar tipo de margen (ISOLATED / CROSSED)
        try:
            margin_type = "ISOLATED" if iso else "CROSSED"
            client.futures_change_margin_type(symbol=symbol_u, marginType=margin_type)
            log.info("[FUTURES] MarginType=%s aplicado en %s", margin_type, symbol_u)
        except Exception as e:
            # Si ya estaba en ese margin type, Binance suele devolver -4046 -> lo ignoramos
            log.warning("[FUTURES] No se pudo cambiar margin type en %s: %s", symbol_u, e)

        # 3) Crear orden de mercado
        params = {
            "symbol": symbol_u,
            "side": side,
            "type": "MARKET",
            "quantity": adj_qty,
            "reduceOnly": reduce_only,
        }

        log.info("[FUTURES] Enviando orden: %s", params)
        order = client.futures_create_order(**params)
        log.info("[FUTURES] Orden creada OK: %s", order)

        return order

    except Exception as e:
        log.error("[FUTURES] Error creando orden en %s: %s", symbol_u, e)
        return None
