import pandas as pd
from pathlib import Path
import joblib

from src.data_collector import fetch_ohlcv
from src.automl_dataset import add_features, INTERVAL, SYMBOLS_FOR_DATASET

MODEL_PATH = Path("models/automl_model.pkl")


def load_model():
    payload = joblib.load(MODEL_PATH)
    model = payload["model"]
    feature_cols = payload["feature_cols"]
    print(f"[AUTOML] Modelo cargado: {payload.get('model_name', 'desconocido')}")
    print(f"[AUTOML] Nº de features: {len(feature_cols)}")
    return model, feature_cols


def score_symbol(symbol: str, model, feature_cols):
    """
    Descarga velas del símbolo, genera features y devuelve
    probabilidad de subida (>1% en las próximas 4h).
    """
    print(f"[AUTOML] Procesando {symbol}...")
    # 300 velas para tener historial suficiente
    df = fetch_ohlcv(symbol, INTERVAL, limit=300)
    df = df.sort_values("open_time").reset_index(drop=True)

    df = add_features(df)
    df = df.dropna().reset_index(drop=True)

    if df.empty:
        print(f"[AUTOML] {symbol}: dataset vacío tras features")
        return None

    last = df.iloc[-1]

    # Aseguramos el orden de columnas igual que en el entrenamiento
    X = last[feature_cols].values.reshape(1, -1)
    prob_up = model.predict_proba(X)[0, 1]

    close_price = float(last["close"])
    ts = last["open_time"]

    # Convertimos a datetime legible (si viene en ms)
    try:
        ts_dt = pd.to_datetime(ts, unit="ms")
    except Exception:
        ts_dt = pd.to_datetime(ts)

    return {
        "symbol": symbol,
        "prob_up": prob_up,
        "close": close_price,
        "open_time": ts_dt,  # ← AQUÍ EL CAMBIO
    }


def main():
    model, feature_cols = load_model()

    results = []
    for sym in SYMBOLS_FOR_DATASET:
        try:
            row = score_symbol(sym, model, feature_cols)
            if row is not None:
                results.append(row)
        except Exception as e:
            print(f"[AUTOML] Error con {sym}: {e}")

    if not results:
        print("[AUTOML] No se obtuvieron resultados.")
        return

    # Ordenamos por probabilidad de subida
    results.sort(key=lambda r: r["prob_up"], reverse=True)

    print("\n[AUTOML] Ranking probabilidad de subida (>1% en ~4h):\n")
    for r in results:
        ts_str = str(r["open_time"])
        print(
            f"{r['symbol']:8}  prob={r['prob_up']:.3f}  "
            f"close={r['close']:.4f}  last_candle={ts_str}"
        )


if __name__ == "__main__":
    main()
