# src/position_manager.py

from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, Tuple, Optional
import time
import logging

from .config import (
    MAX_REENTRIES,
    REENTRY_MIN_DROP_PCT,
    REENTRY_COOLDOWN_SEC,
    MAX_SYMBOL_EXPOSURE_USDT,
    CAPITAL_PER_TRADE_USDT,
)

logger = logging.getLogger("position_manager")

# =====================================================================================
# 1) LEGACY: gestión de posición para trailing stop / parciales (tu código original)
# =====================================================================================

_legacy_positions: Dict[str, dict] = {}  # sym -> dict(entry, qty, stop, tp1, atr, took_partial)


def set_long(sym, entry, qty, stop, tp1, atr_val):
    _legacy_positions[sym] = {
        "entry": float(entry),
        "qty": float(qty),
        "stop": float(stop),
        "tp1": float(tp1),
        "atr": float(atr_val),
        "took_partial": False,
    }


def get_position(sym):
    """Versión legacy: devuelve el dict con entry/qty/stop/tp1/atr/took_partial."""
    return _legacy_positions.get(sym)


def reduce_qty(sym, q):
    if sym in _legacy_positions:
        _legacy_positions[sym]["qty"] = max(0.0, _legacy_positions[sym]["qty"] - q)


def update_stop(sym, new_stop):
    if sym in _legacy_positions:
        _legacy_positions[sym]["stop"] = float(new_stop)


def mark_partial(sym):
    if sym in _legacy_positions:
        _legacy_positions[sym]["took_partial"] = True


def close_position(sym):
    if sym in _legacy_positions:
        _legacy_positions.pop(sym, None)


# =====================================================================================
# 2) NUEVO: estado por símbolo para re-entries / exposición (usado por order_manager)
# =====================================================================================

@dataclass
class PositionState:
    total_qty: float = 0.0         # cantidad total abierta
    avg_price: float = 0.0         # precio promedio
    reentries: int = 0             # re-entries hechos (sin contar la entrada base)
    last_entry_ts: float = 0.0     # timestamp último BUY
    total_notional: float = 0.0    # exposición aproximada en USDT


# estado en memoria mientras corre el bot (nuevo)
_state_positions: Dict[str, PositionState] = {}


def get_position_state(symbol: str) -> PositionState:
    """Devuelve el estado NUEVO de un símbolo, creando uno vacío si no existe."""
    if symbol not in _state_positions:
        _state_positions[symbol] = PositionState()
    return _state_positions[symbol]


def can_open_long(symbol: str, price: float, now: Optional[float] = None) -> Tuple[bool, str]:
    """
    Decide si se permite abrir un nuevo BUY (entrada o re-entry) en este símbolo.

    Aplica:
      - límite de re-entries
      - mínimo % de caída vs. avg_price
      - cooldown por símbolo
      - exposición máxima por símbolo

    Devuelve (True/False, motivo).
    """
    if now is None:
        now = time.time()

    pos = get_position_state(symbol)

    # Caso 1: sin posición (entrada base)
    new_notional = pos.total_notional + CAPITAL_PER_TRADE_USDT
    if pos.total_qty <= 0.0:
        if new_notional > MAX_SYMBOL_EXPOSURE_USDT:
            return False, f"max_exposure_base({new_notional:.2f}>{MAX_SYMBOL_EXPOSURE_USDT:.2f})"
        return True, "base_entry"

    # Caso 2: ya hay posición → sólo permitimos re-entries si pasan los filtros

    # 1) límite de re-entries
    if pos.reentries >= MAX_REENTRIES:
        return False, f"max_reentries({pos.reentries} >= {MAX_REENTRIES})"

    # 2) cooldown desde el último entry
    dt_sec = now - pos.last_entry_ts
    if dt_sec < REENTRY_COOLDOWN_SEC:
        return False, f"cooldown({int(dt_sec)}<{REENTRY_COOLDOWN_SEC}s)"

    # 3) caída mínima desde el precio promedio para permitir DCA
    drop_pct = (pos.avg_price - price) / pos.avg_price * 100.0 if pos.avg_price > 0 else 0.0
    if drop_pct < REENTRY_MIN_DROP_PCT:
        return False, f"drop_pct({drop_pct:.2f}% < {REENTRY_MIN_DROP_PCT:.2f}%)"

    # 4) exposición máxima por símbolo
    if new_notional > MAX_SYMBOL_EXPOSURE_USDT:
        return False, f"max_exposure_reentry({new_notional:.2f}>{MAX_SYMBOL_EXPOSURE_USDT:.2f})"

    return True, "reentry_allowed"


def update_on_fill(symbol: str, side: str, price: float, qty: float, now: Optional[float] = None) -> None:
    """
    Actualiza el estado interno NUEVO cuando una orden se ejecuta.
    Debes llamar esto DESPUÉS de un BUY/SELL (aunque sea paper).
    """
    if now is None:
        now = time.time()

    pos = get_position_state(symbol)
    side = side.upper()

    if side.startswith("BUY"):  # BUY o BUY_MARKET, etc.
        trade_notional = price * qty
        new_total_notional = pos.total_notional + trade_notional
        new_total_qty = pos.total_qty + qty

        if new_total_qty > 0:
            pos.avg_price = new_total_notional / new_total_qty
        else:
            pos.avg_price = 0.0

        already_had_qty = pos.total_qty > 0.0

        pos.total_qty = new_total_qty
        pos.total_notional = new_total_notional
        pos.last_entry_ts = now

        if already_had_qty:
            pos.reentries += 1

        logger.info(
            "[POSITION] %s BUY filled qty=%.8f price=%.8f avg_price=%.8f reentries=%d notional=%.2f",
            symbol, qty, price, pos.avg_price, pos.reentries, pos.total_notional
        )

    elif side.startswith("SELL"):
        pos.total_qty -= qty
        if pos.total_qty <= 0:
            logger.info("[POSITION] %s position closed", symbol)
            _state_positions[symbol] = PositionState()
        else:
            pos.total_notional = pos.avg_price * pos.total_qty
            logger.info(
                "[POSITION] %s SELL filled qty=%.8f price=%.8f remaining_qty=%.8f notional=%.2f",
                symbol, qty, price, pos.total_qty, pos.total_notional
            )


def debug_dump() -> None:
    """Imprime el estado de todas las posiciones NUEVAS (para debugging manual)."""
    logger.info("=== POSITIONS STATE DUMP ===")
    for sym, pos in _state_positions.items():
        logger.info(
            "%s: qty=%.8f avg_price=%.8f reentries=%d last_entry_ts=%.0f notional=%.2f",
            sym, pos.total_qty, pos.avg_price, pos.reentries, pos.last_entry_ts, pos.total_notional
        )
