# src/automl_gate.py

from pathlib import Path
from functools import lru_cache
from datetime import datetime
import csv
import logging

import joblib
import pandas as pd

from .automl_dataset import add_features  # relativo dentro de src

logger = logging.getLogger("automl_gate")

MODEL_PATH = Path("models/automl_model.pkl")
DECISIONS_FILE = Path("automl_decisions.csv")   # se crea en la raíz del proyecto


@lru_cache(maxsize=1)
def _load_payload():
    """
    Carga el modelo AutoML una sola vez (cacheado en memoria).
    """
    payload = joblib.load(MODEL_PATH)
    return payload


def score_last_row(df: pd.DataFrame) -> float | None:
    """
    Genera features y devuelve prob_up para la ÚLTIMA vela.
    Si no hay datos suficientes, devuelve None.
    """
    payload = _load_payload()
    model = payload["model"]
    feature_cols = payload["feature_cols"]

    fdf = add_features(df.copy())
    fdf = fdf.dropna().reset_index(drop=True)

    if fdf.empty:
        logger.warning("[AUTOML] DataFrame vacío tras add_features().")
        return None

    last = fdf.iloc[-1]
    X = last[feature_cols].values.reshape(1, -1)
    prob_up = model.predict_proba(X)[0, 1]
    return prob_up


# src/automl_gate.py  (solo esta función cambia)

def _log_decision(symbol: str, prob: float | None, min_prob: float, decision: str) -> None:
    """
    Guarda cada decisión en automl_decisions.csv
    decision: 'open', 'block' o 'no_data'
    Maneja PermissionError para cuando el archivo está bloqueado (Excel/OneDrive).
    """
    is_new = not DECISIONS_FILE.exists()

    try:
        with DECISIONS_FILE.open("a", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            if is_new:
                w.writerow(["timestamp", "symbol", "prob_up", "min_prob", "decision"])

            ts = datetime.utcnow().isoformat()
            w.writerow([
                ts,
                symbol,
                "" if prob is None else f"{prob:.6f}",
                f"{min_prob:.6f}",
                decision,
            ])
    except PermissionError:
        logger.error(
            "[AUTOML] No se pudo escribir en %s (PermissionError). "
            "¿Está abierto en Excel o bloqueado por OneDrive?",
            DECISIONS_FILE,
        )



def should_open_long(symbol: str, df: pd.DataFrame, min_prob: float = 0.10) -> bool:
    """
    Devuelve True/False según si abrimos long o no usando min_prob
    y LOGUEA cada decisión en automl_decisions.csv.
    """
    prob = score_last_row(df)

    # Caso sin datos suficientes
    if prob is None:
        logger.info(f"[AUTOML] {symbol}: sin score (prob=None), no se bloquea por modelo.")
        _log_decision(symbol, None, min_prob, "no_data")
        return True  # aquí puedes poner False si quieres ser ultra conservador

    logger.info(f"[AUTOML] {symbol}: prob_up={prob:.3f} (umbral={min_prob:.2f})")

    if prob < min_prob:
        logger.info(f"[AUTOML] BLOQUEANDO long en {symbol}: prob_up={prob:.3f} < {min_prob:.2f}")
        _log_decision(symbol, prob, min_prob, "block")
        return False

    _log_decision(symbol, prob, min_prob, "open")
    return True

