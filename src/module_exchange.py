"""
module_exchange.py

Capa de conexión a Binance para:
- Leer exchangeInfo (Spot o Futures) usando el mismo cliente central del bot
- Construir filtros por símbolo: tickSize, stepSize, minNotional
- Guardar/leer esos filtros desde JSON
- Ajustar precio/cantidad y validar minNotional

Este módulo se integra con:
    src/binance_client.py  → get_spot_client, get_futures_client
    src/config.py          → FUTURES_ENABLED (opcional)

No maneja credenciales directamente; las credenciales se gestionan
en binance_client.py y .env
"""

from __future__ import annotations

import os
import json
from dataclasses import dataclass, asdict
from decimal import Decimal
from typing import Dict, Optional, Tuple

from .binance_client import get_spot_client, get_futures_client

try:
    # Si tienes este flag en config.py lo usamos como ayuda,
    # si no existe, simplemente ignoramos el import.
    from .config import FUTURES_ENABLED
except Exception:
    FUTURES_ENABLED = True  # valor por defecto


# ---------------------------------------------------------------------------
# Configuración básica
# ---------------------------------------------------------------------------

# MARKET_TYPE por defecto: si FUTURES_ENABLED=True → "futures", si no → "spot"
_DEFAULT_MARKET = "futures" if FUTURES_ENABLED else "spot"
MARKET_TYPE = os.getenv("BINANCE_MARKET_TYPE", _DEFAULT_MARKET).lower()  # "spot" o "futures"

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
os.makedirs(DATA_DIR, exist_ok=True)


def _get_client_for_market(market_type: str):
    """
    Usa el MISMO cliente que el resto del bot:
    - Spot → get_spot_client()
    - Futures → get_futures_client()
    """
    mt = market_type.lower()
    if mt == "spot":
        return get_spot_client()
    elif mt == "futures":
        return get_futures_client()
    else:
        raise ValueError(f"market_type inválido: {market_type}. Usa 'spot' o 'futures'.")


# ---------------------------------------------------------------------------
# Modelo de filtros por símbolo
# ---------------------------------------------------------------------------

@dataclass
class SymbolFilters:
    symbol: str
    price_tick_size: Decimal
    qty_step_size: Decimal
    min_notional: Decimal


class ExchangeFilters:
    """
    Contenedor de filtros por símbolo y utilidades para:
    - Ajustar precios
    - Ajustar cantidades
    - Validar minNotional
    """

    def __init__(self, filters: Dict[str, SymbolFilters]):
        # Clave: símbolo (por ejemplo "BTCUSDT")
        self.filters: Dict[str, SymbolFilters] = filters

    # ---------------------- Helpers internos ---------------------- #

    @staticmethod
    def _apply_step(value: Decimal, step: Decimal) -> Decimal:
        """
        Ajusta 'value' hacia abajo al múltiplo más cercano de 'step'.
        Por ejemplo:
        - value=0.1234, step=0.01 -> 0.12
        - value=10.987, step=0.001 -> 10.987
        """
        if step <= 0:
            return value
        return (value // step) * step

    # ---------------------- API pública ---------------------- #

    def has_symbol(self, symbol: str) -> bool:
        return symbol.upper() in self.filters

    def adjust_price(self, symbol: str, price: float) -> float:
        symbol = symbol.upper()
        if symbol not in self.filters:
            return price

        f = self.filters[symbol]
        price_dec = Decimal(str(price))
        adj = self._apply_step(price_dec, f.price_tick_size)
        return float(adj)

    def adjust_quantity(self, symbol: str, quantity: float) -> float:
        symbol = symbol.upper()
        if symbol not in self.filters:
            return quantity

        f = self.filters[symbol]
        qty_dec = Decimal(str(quantity))
        adj = self._apply_step(qty_dec, f.qty_step_size)
        return float(adj)

    def check_min_notional(
        self, symbol: str, price: float, quantity: float
    ) -> Tuple[bool, float]:
        """
        Verifica si price * quantity >= minNotional para ese símbolo.
        Devuelve (ok, notional_actual).
        """
        symbol = symbol.upper()
        notional_dec = Decimal(str(price)) * Decimal(str(quantity))

        if symbol not in self.filters:
            # Si no tenemos filtros, asumimos que "ok", pero regresamos el notional
            return True, float(notional_dec)

        f = self.filters[symbol]
        return notional_dec >= f.min_notional, float(notional_dec)

    def to_dict(self) -> Dict[str, dict]:
        return {sym: asdict(f) for sym, f in self.filters.items()}

    # ---------------------- Persistencia en JSON ---------------------- #

    def save_to_json(self, filepath: str) -> None:
        serializable = {
            sym: {
                "symbol": f.symbol,
                "price_tick_size": str(f.price_tick_size),
                "qty_step_size": str(f.qty_step_size),
                "min_notional": str(f.min_notional),
            }
            for sym, f in self.filters.items()
        }
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(serializable, f, ensure_ascii=False, indent=2)

    @staticmethod
    def load_from_json(filepath: str) -> "ExchangeFilters":
        with open(filepath, "r", encoding="utf-8") as f:
            data = json.load(f)
        filters: Dict[str, SymbolFilters] = {}
        for sym, vals in data.items():
            filters[sym] = SymbolFilters(
                symbol=vals["symbol"],
                price_tick_size=Decimal(vals["price_tick_size"]),
                qty_step_size=Decimal(vals["qty_step_size"]),
                min_notional=Decimal(vals["min_notional"]),
            )
        return ExchangeFilters(filters)


# ---------------------------------------------------------------------------
# Funciones para construir filtros desde exchangeInfo
# ---------------------------------------------------------------------------

def _parse_symbol_filters(symbol_info: dict) -> Optional[SymbolFilters]:
    """
    Convierte la entrada de un símbolo de exchangeInfo en SymbolFilters.
    Soporta tanto Spot como Futures:
    - PRICE_FILTER -> tickSize
    - LOT_SIZE o MARKET_LOT_SIZE -> stepSize
    - MIN_NOTIONAL o NOTIONAL -> minNotional
    """

    symbol = symbol_info.get("symbol")
    if not symbol:
        return None

    filters = symbol_info.get("filters", [])
    price_tick_size = Decimal("0")
    qty_step_size = Decimal("0")
    min_notional = Decimal("0")

    for f in filters:
        ftype = f.get("filterType")

        # Precio
        if ftype == "PRICE_FILTER":
            tick = f.get("tickSize", "0")
            price_tick_size = Decimal(str(tick))

        # Cantidad
        if ftype in ("LOT_SIZE", "MARKET_LOT_SIZE"):
            step = f.get("stepSize", "0")
            qty_step_size = Decimal(str(step))

        # Notional mínimo
        if ftype in ("MIN_NOTIONAL", "NOTIONAL"):
            mn = f.get("minNotional", f.get("notional", "0"))
            min_notional = Decimal(str(mn))

    # Si no hay tickSize / stepSize, no tiene sentido usar este símbolo
    if price_tick_size <= 0 or qty_step_size <= 0:
        return None

    # Si min_notional sigue en 0, lo dejamos en 0 (algunos mercados no lo usan)
    return SymbolFilters(
        symbol=symbol,
        price_tick_size=price_tick_size,
        qty_step_size=qty_step_size,
        min_notional=min_notional,
    )


def fetch_exchange_filters(
    market_type: Optional[str] = None,
    status_only_trading: bool = True,
) -> ExchangeFilters:
    """
    Descarga exchangeInfo de Binance y construye ExchangeFilters.

    :param market_type: "spot" o "futures". Si es None, usa MARKET_TYPE global.
    :param status_only_trading: si True, solo símbolos con status == "TRADING"
    """
    mt = (market_type or MARKET_TYPE).lower()
    client = _get_client_for_market(mt)

    if mt == "spot":
        info = client.get_exchange_info()
    elif mt == "futures":
        info = client.futures_exchange_info()
    else:
        raise ValueError(f"market_type inválido: {mt}. Usa 'spot' o 'futures'.")

    symbols_info = info.get("symbols", [])
    filters: Dict[str, SymbolFilters] = {}

    for s_info in symbols_info:
        if status_only_trading and s_info.get("status") != "TRADING":
            continue
        sf = _parse_symbol_filters(s_info)
        if sf:
            filters[sf.symbol] = sf

    return ExchangeFilters(filters)


def get_default_filters_filepath(market_type: Optional[str] = None) -> str:
    mt = (market_type or MARKET_TYPE).lower()
    return os.path.join(DATA_DIR, f"exchange_filters_{mt}.json")


def refresh_and_save_exchange_filters(market_type: Optional[str] = None) -> str:
    """
    Descarga de Binance los filtros y los guarda en JSON.
    Devuelve la ruta del archivo.
    """
    mt = (market_type or MARKET_TYPE).lower()
    filters = fetch_exchange_filters(mt)
    filepath = get_default_filters_filepath(mt)
    filters.save_to_json(filepath)
    return filepath


def load_exchange_filters(market_type: Optional[str] = None) -> ExchangeFilters:
    """
    Carga los filtros desde el JSON. Si no existe, los descarga primero.
    """
    mt = (market_type or MARKET_TYPE).lower()
    filepath = get_default_filters_filepath(mt)
    if not os.path.exists(filepath):
        print(f"[module_exchange] No existe {filepath}, descargando filtros de Binance...")
        filepath = refresh_and_save_exchange_filters(mt)
    return ExchangeFilters.load_from_json(filepath)


# ---------------------------------------------------------------------------
# Singleton de filtros para otros módulos
# ---------------------------------------------------------------------------

_filters_instance: Optional[ExchangeFilters] = None


def get_exchange_filters(market_type: Optional[str] = None) -> ExchangeFilters:
    """
    Devuelve un ExchangeFilters singleton, cargándolo desde JSON
    (y descargándolo de Binance si aún no existe el archivo).
    """
    global _filters_instance
    if _filters_instance is None:
        _filters_instance = load_exchange_filters(market_type)
    return _filters_instance


# ---------------------------------------------------------------------------
# Ejemplo de uso en modo script
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    print(f"[module_exchange] MARKET_TYPE={MARKET_TYPE}")
    path = refresh_and_save_exchange_filters()
    print(f"[module_exchange] Filtros descargados y guardados en: {path}")

    filters = load_exchange_filters()
    example_symbol = "BTCUSDT"
    if filters.has_symbol(example_symbol):
        print(f"[module_exchange] Filtros de {example_symbol}:")
        sf = filters.filters[example_symbol]
        print("  tickSize     =", sf.price_tick_size)
        print("  stepSize     =", sf.qty_step_size)
        print("  minNotional  =", sf.min_notional)

        price = 43210.987654
        qty = 0.00123456
        adj_price = filters.adjust_price(example_symbol, price)
        adj_qty = filters.adjust_quantity(example_symbol, qty)
        ok, notional = filters.check_min_notional(example_symbol, adj_price, adj_qty)

        print(f"  Precio original: {price} -> ajustado: {adj_price}")
        print(f"  Qty original:    {qty} -> ajustado: {adj_qty}")
        print(f"  Notional: {notional} (OK minNotional? {ok})")
    else:
        print(f"[module_exchange] No hay filtros para {example_symbol}")
