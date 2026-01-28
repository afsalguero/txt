import os
from dotenv import load_dotenv

load_dotenv()


# ==== Helpers para leer variables de entorno ====

def _get_env_bool(name: str, default: bool = False) -> bool:
    val = os.getenv(name)
    if val is None:
        return default
    return val.lower() in ("1", "true", "yes", "y", "t")


def _get_env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except ValueError:
        return default


def _get_env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except ValueError:
        return default


# ==== Modo / entorno base ====

ENV = os.getenv("ENV", "testnet")

# Soporte legado de símbolo único (por si algún módulo lo usa)
SYMBOL = os.getenv("SYMBOL", "XRPUSDT")
INTERVAL = os.getenv("INTERVAL", "1h")

USDT_RISK_PER_TRADE = _get_env_float("USDT_RISK_PER_TRADE", 10.0)
MAX_DAILY_DRAWDOWN_PCT = _get_env_float("MAX_DAILY_DRAWDOWN_PCT", 3.0)

# ==== Claves Binance Spot / Futures ====

BINANCE_API_KEY = os.getenv("BINANCE_API_KEY", "")
BINANCE_API_SECRET = os.getenv("BINANCE_API_SECRET", "")

# Futuros Testnet / Prod
BINANCE_FUTURES_API_KEY = os.getenv("BINANCE_FUTURES_API_KEY", "")
BINANCE_FUTURES_API_SECRET = os.getenv("BINANCE_FUTURES_API_SECRET", "")

# ==== Telegram ====

TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ==== Futuros ====

FUTURES_ENABLED = _get_env_bool("FUTURES_ENABLED", False)
FUTURES_MODE = os.getenv("FUTURES_MODE", "testnet")  # "testnet" o "prod"
FUTURES_DEFAULT_LEVERAGE = _get_env_int("FUTURES_DEFAULT_LEVERAGE", 3)
FUTURES_ISOLATED = _get_env_bool("FUTURES_ISOLATED", True)

# ==== Orden de prueba (solo para debug) ====

DO_PLACE_TEST_ORDER = _get_env_bool("DO_PLACE_TEST_ORDER", False)
TEST_ORDER_SYMBOL = os.getenv("TEST_ORDER_SYMBOL", "BTCUSDT")
TEST_ORDER_SIDE = os.getenv("TEST_ORDER_SIDE", "BUY")
TEST_ORDER_QUANTITY = _get_env_float("TEST_ORDER_QUANTITY", 0.0001)

# ==== Scanner & Multi-symbol Spot ====

WATCHLIST = os.getenv(
    "WATCHLIST",
    "BTCUSDT,ETHUSDT,SOLUSDT,XRPUSDT,BNBUSDT,DOGEUSDT,TONUSDT,ARBUSDT,OPUSDT,SEIUSDT,AVAXUSDT,ADAUSDT,LINKUSDT",
)

MAX_CONCURRENT = _get_env_int("MAX_CONCURRENT", 6)

# Capital fijo por operación spot (lo usa el control de exposición)
CAPITAL_PER_TRADE_USDT = _get_env_float("CAPITAL_PER_TRADE_USDT", 15.0)

# Cooldown global entre operaciones nuevas (scanner)
COOLDOWN_SEC = _get_env_int("COOLDOWN_SEC", 180)

IA_MIN_LONG = _get_env_float("IA_MIN_LONG", 0.55)
RSI_MAX_LONG = _get_env_float("RSI_MAX_LONG", 45.0)
MIN_ATR_NORM = _get_env_float("MIN_ATR_NORM", 0.0015)

# ==== Re-entries & exposición por símbolo ====

# Máximo número de re-entries por símbolo (además de la entrada base)
MAX_REENTRIES = _get_env_int("MAX_REENTRIES", 3)

# Caída mínima desde el avg_price para permitir re-entry (%)
REENTRY_MIN_DROP_PCT = _get_env_float("REENTRY_MIN_DROP_PCT", 0.7)

# Cooldown mínimo ENTRE entradas en el mismo símbolo (segundos)
REENTRY_COOLDOWN_SEC = _get_env_int("REENTRY_COOLDOWN_SEC", 600)

# Exposición máxima por símbolo (aprox. en USDT)
MAX_SYMBOL_EXPOSURE_USDT = _get_env_float("MAX_SYMBOL_EXPOSURE_USDT", 90.0)

# ==== Alpaca Markets ====

ALPACA_ENABLED = _get_env_bool("ALPACA_ENABLED", False)
ALPACA_API_KEY = os.getenv("ALPACA_API_KEY", "")
ALPACA_API_SECRET = os.getenv("ALPACA_API_SECRET", "")
ALPACA_PAPER = _get_env_bool("ALPACA_PAPER", True)
ALPACA_BASE_URL = os.getenv("ALPACA_BASE_URL", "https://paper-api.alpaca.markets")

ALPACA_WATCHLIST = [
    s.strip()
    for s in os.getenv(
        "ALPACA_WATCHLIST",
        "SPY,QQQ,TSLA,NVDA,META,AAPL,AMZN,GOOGL",
    ).split(",")
    if s.strip()
]

try:
    ALPACA_CAPITAL_PER_TRADE_USD = _get_env_float(
        "ALPACA_CAPITAL_PER_TRADE_USD", CAPITAL_PER_TRADE_USDT
    )
except NameError:
    # fallback por si en algún contexto aún no existe CAPITAL_PER_TRADE_USDT
    ALPACA_CAPITAL_PER_TRADE_USD = _get_env_float(
        "ALPACA_CAPITAL_PER_TRADE_USD", 50.0
    )

# ==============================
# Parámetros para el scanner standalone
# ==============================

# WATCHLIST ya existe en tu config / .env como string tipo:
# "BTCUSDT,ETHUSDT,SOLUSDT,XRPUSDT,BNBUSDT,DOGEUSDT,TONUSDT,ARBUSDT,OPUSDT,SEIUSDT,AVAXUSDT,ADAUSDT,LINKUSDT"

try:
    SCANNER_SYMBOLS = [s.strip() for s in WATCHLIST.split(",") if s.strip()]
except Exception:
    # fallback por si WATCHLIST no está
    SCANNER_SYMBOLS = ["BTCUSDT", "ETHUSDT", "BNBUSDT", "XRPUSDT", "SOLUSDT"]

# Podemos reutilizar tu INTERVAL y MAX_CONCURRENT del bot
try:
    SCANNER_INTERVAL = INTERVAL      # por ejemplo "1h" o "15m"
except Exception:
    SCANNER_INTERVAL = "15m"

try:
    SCANNER_MAX_CONCURRENT = MAX_CONCURRENT
except Exception:
    SCANNER_MAX_CONCURRENT = 5
