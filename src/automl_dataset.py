import pandas as pd
from pathlib import Path

# Intentamos leer tu config, pero SIN depender de SYMBOLS_SPOT
try:
    from src import config
except ImportError:
    config = None


# Símbolos que usaremos para el dataset (los que ya vimos en tu bot / trades.csv)
DEFAULT_SYMBOLS = [
    "BTCUSDT",
    "ETHUSDT",
    "AVAXUSDT",
    "BNBUSDT",
    "DOGEUSDT",
    "SOLUSDT",
    "LINKUSDT",
    "ADAUSDT",
    "XRPUSDT",
    "TONUSDT",
    "ARBUSDT",
]

# Si en tu config hubiera alguna lista de símbolos, en el futuro la podemos usar:
if config is not None and hasattr(config, "SYMBOLS_SPOT"):
    SYMBOLS_FOR_DATASET = getattr(config, "SYMBOLS_SPOT")
else:
    SYMBOLS_FOR_DATASET = DEFAULT_SYMBOLS


from src.data_collector import fetch_ohlcv  # tu función existente


INTERVAL = "1h"      # timeframe para entrenar
HORIZON = 4          # cuántas velas hacia adelante miramos (4h)
TARGET_TH = 0.01     # +1% objetivo para considerar que “valía la pena” el long


def add_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    df debe traer al menos: open_time, open, high, low, close, volume
    """
    df = df.copy()

    # Retornos simples
    df["ret_1"] = df["close"].pct_change(1)
    df["ret_3"] = df["close"].pct_change(3)
    df["ret_6"] = df["close"].pct_change(6)

    # Medias móviles relativas
    df["ma_10"] = df["close"].rolling(10).mean() / df["close"] - 1
    df["ma_20"] = df["close"].rolling(20).mean() / df["close"] - 1
    df["ma_50"] = df["close"].rolling(50).mean() / df["close"] - 1

    # Volumen normalizado
    vol_mean_20 = df["volume"].rolling(20).mean()
    df["vol_norm_20"] = df["volume"] / vol_mean_20

    # Rango intradía
    df["range"] = (df["high"] - df["low"]) / df["close"]

    # Label: ¿sube al menos TARGET_TH en HORIZON velas?
    df["future_close"] = df["close"].shift(-HORIZON)
    future_ret = df["future_close"] / df["close"] - 1
    df["target_up"] = (future_ret > TARGET_TH).astype(int)

    return df


def build_dataset(symbols=None, out_path="data/automl_dataset.csv"):
    if symbols is None:
        symbols = SYMBOLS_FOR_DATASET

    all_rows = []

    for sym in symbols:
        print(f"[DATASET] Descargando {sym} ({INTERVAL})...")
        df = fetch_ohlcv(sym, INTERVAL, limit=1000)
        # Aseguramos el orden temporal
        df = df.sort_values("open_time").reset_index(drop=True)

        df = add_features(df)
        df["symbol"] = sym
        all_rows.append(df)

    full = pd.concat(all_rows, ignore_index=True)
    # Quitamos las filas con NaN (por rolling, shift, etc.)
    full = full.dropna().reset_index(drop=True)

    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    full.to_csv(out_path, index=False, encoding="utf-8")

    print(f"[DATASET] Guardado en {out_path} con shape={full.shape}")


if __name__ == "__main__":
    build_dataset()
