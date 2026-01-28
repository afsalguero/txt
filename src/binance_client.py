import time
from binance.client import Client
from binance.exceptions import BinanceAPIException

from .config import BINANCE_API_KEY, BINANCE_API_SECRET, ENV
from .utils.logger import get_logger

log = get_logger("binance_client")

_spot_client = None
_time_offset_ms = 0


def _create_client() -> Client:
    """Crea un único cliente Binance (spot + futures) con soporte testnet."""
    global _spot_client, _time_offset_ms

    if _spot_client is not None:
        return _spot_client

    if BINANCE_API_KEY and BINANCE_API_SECRET:
        if ENV == "testnet":
            log.info("Inicializando cliente Binance SPOT/FUTURES en TESTNET")
            client = Client(
                api_key=BINANCE_API_KEY,
                api_secret=BINANCE_API_SECRET,
                testnet=True,
            )
        else:
            log.info("Inicializando cliente Binance SPOT/FUTURES en PROD")
            client = Client(
                api_key=BINANCE_API_KEY,
                api_secret=BINANCE_API_SECRET,
            )
    else:
        log.warning("Sin API KEY/SECRET, cliente en modo READ-ONLY")
        client = Client()

    # Sincroniza TIME_OFFSET contra el servidor
    try:
        server_time = client.get_server_time()["serverTime"]
        local_time = int(time.time() * 1000)
        _time_offset_ms = server_time - local_time
        client.TIME_OFFSET = _time_offset_ms
        log.info(f"TIME_OFFSET ajustado a {_time_offset_ms} ms")
    except Exception as e:
        log.error(f"No se pudo sincronizar hora con Binance: {e}")

    _spot_client = client
    return _spot_client


def get_spot_client() -> Client:
    """Devuelve el cliente principal (SPOT/testnet o PRODUCCIÓN)."""
    return _create_client()


def get_futures_client() -> Client:
    """Para compatibilidad: usamos el mismo cliente para futures."""
    return _create_client()


def _safe_call(fn, *args, **kwargs):
    """
    Envuelve llamadas a la API.
    Si ve error -1021 (timestamp), re-sincroniza TIME_OFFSET y reintenta 1 vez.
    """
    global _time_offset_ms
    client = _create_client()

    try:
        return fn(*args, **kwargs)
    except BinanceAPIException as e:
        if e.code == -1021:
            log.warning("Error -1021 (timestamp). Re-sincronizando TIME_OFFSET...")
            try:
                server_time = client.get_server_time()["serverTime"]
                local_time = int(time.time() * 1000)
                _time_offset_ms = server_time - local_time
                client.TIME_OFFSET = _time_offset_ms
                log.info(f"Nuevo TIME_OFFSET = {_time_offset_ms} ms. Reintentando llamada...")
                # Reintenta una sola vez
                return fn(*args, **kwargs)
            except Exception as e2:
                log.error(f"Fallo al re-sincronizar TIME_OFFSET: {e2}")
                raise
        # Si es otro error, lo propagamos
        raise


def get_balance_usdt() -> float:
    """
    Devuelve el balance total estimado en USDT (cuenta futures si aplica).
    En modo testnet, usa futures_account_balance; en spot, usa account().
    """
    client = _create_client()

    try:
        if ENV == "testnet":
            # En testnet generalmente trabajamos con futures
            balances = _safe_call(client.futures_account_balance)
            for b in balances:
                if b.get("asset") == "USDT":
                    return float(b.get("balance", 0.0))
            return 0.0
        else:
            info = _safe_call(client.get_account)
            for b in info.get("balances", []):
                if b.get("asset") == "USDT":
                    return float(b.get("free", 0.0))
            return 0.0
    except Exception as e:
        log.error(f"Error obteniendo balance USDT: {e}")
        return 0.0


def get_symbol_price(symbol: str) -> float:
    """Devuelve el precio spot de un símbolo como float."""
    client = _create_client()
    try:
        ticker = _safe_call(client.get_symbol_ticker, symbol=symbol)
        return float(ticker["price"])
    except Exception as e:
        log.error(f"Error obteniendo precio para {symbol}: {e}")
        return 0.0
