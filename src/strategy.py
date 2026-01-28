import numpy as np
import pandas as pd
from typing import Dict, Any, Tuple

from .config import RSI_MAX_LONG, MIN_ATR_NORM, IA_MIN_LONG


# ==========================
# Helpers de indicadores
# ==========================

def compute_rsi(close: pd.Series, period: int = 14) -> pd.Series:
    close = close.astype(float)
    delta = close.diff()

    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)

    avg_gain = gain.rolling(period).mean()
    avg_loss = loss.rolling(period).mean()

    rs = avg_gain / avg_loss.replace(0.0, np.nan)
    rsi = 100.0 - (100.0 / (1.0 + rs))

    return rsi


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    prev_close = close.shift(1)

    tr1 = high - low
    tr2 = (high - prev_close).abs()
    tr3 = (low - prev_close).abs()

    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.rolling(period).mean()

    return atr


def compute_trend_and_momentum(
    close: pd.Series,
    fast: int = 20,
    slow: int = 50,
    lookback: int = 5,
) -> Tuple[str, float]:
    close = close.astype(float)

    if len(close) < slow + lookback:
        return "side", 0.0

    ema_fast = close.ewm(span=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, adjust=False).mean()

    last_fast = float(ema_fast.iloc[-1])
    last_slow = float(ema_slow.iloc[-1])

    up_thresh = 1.003
    down_thresh = 0.997

    if last_fast > last_slow * up_thresh:
        trend = "up"
    elif last_fast < last_slow * down_thresh:
        trend = "down"
    else:
        trend = "side"

    if len(close) > lookback and close.iloc[-lookback] != 0:
        momentum = (close.iloc[-1] - close.iloc[-lookback]) / close.iloc[-lookback]
    else:
        momentum = 0.0

    return trend, float(momentum)


def detect_manipulation(
    df: pd.DataFrame,
    atr_series: pd.Series,
    atr_mult_range: float = 2.5,
    wick_ratio: float = 0.6,
) -> Tuple[bool, str]:
    """
    Detecta velas raras (wicks largos, rango muy grande vs ATR).
    Devuelve:
      - flag (bool): True si hay patrón raro
      - reason (str): descripción ("range>>ATR", "wick_long", etc.)
    """
    if len(df) < 2 or atr_series is None or atr_series.isna().all():
        return False, ""

    last = df.iloc[-1]
    high = float(last["high"])
    low = float(last["low"])
    close = float(last["close"])
    open_ = float(last["open"])

    atr_vals = atr_series.dropna()
    if atr_vals.empty:
        return False, ""

    atr = float(atr_vals.iloc[-1])

    full_range = high - low
    if full_range <= 0 or atr <= 0:
        return False, ""

    body = abs(close - open_)
    upper_wick = high - max(close, open_)
    lower_wick = min(close, open_) - low

    reasons = []

    # Rango exagerado vs ATR
    if full_range > atr_mult_range * atr:
        reasons.append("range>>ATR")

    # Mecha superior muy larga, cuerpo pequeño
    if upper_wick > wick_ratio * full_range and body < 0.3 * full_range:
        reasons.append("wick_long")

    # Mecha inferior muy larga, cuerpo pequeño
    if lower_wick > wick_ratio * full_range and body < 0.3 * full_range:
        reasons.append("wick_short")

    if reasons:
        return True, ",".join(reasons)

    return False, ""


# ==========================
# Señal principal
# ==========================

def generate_signal(
    df: pd.DataFrame,
    ia_prob: float,
    # nombres antiguos usados por scanner.py
    rsi_buy: float = None,
    atr_min: float = None,
    ia_min: float = None,
    # nombres nuevos más claros
    rsi_max_long: float = None,
    min_atr_norm: float = None,
    ia_min_long: float = None,
    **_ignored,
) -> Dict[str, Any]:
    """
    Devuelve un dict con:
      - buy / sell
      - rsi, ia_prob, atr_norm
      - trend, momentum
      - manipulation, manip_reason
      - score (para ranking / debug)
    """

    if df is None or len(df) < 60:
        return {
            "buy": False,
            "sell": False,
            "rsi": 50.0,
            "ia_prob": ia_prob,
            "atr_norm": 0.0,
            "trend": "side",
            "momentum": 0.0,
            "manipulation": False,
            "manip_reason": "",
            "score": 0.0,
        }

    # Toleramos tanto nombres viejos (rsi_buy, atr_min, ia_min)
    # como nuevos (rsi_max_long, min_atr_norm, ia_min_long)
    if rsi_max_long is None:
        rsi_max_long = rsi_buy
    if min_atr_norm is None:
        min_atr_norm = atr_min
    if ia_min_long is None:
        ia_min_long = ia_min

    # Defaults desde config si siguen siendo None
    rsi_max_long = float(rsi_max_long if rsi_max_long is not None else RSI_MAX_LONG)
    min_atr_norm = float(min_atr_norm if min_atr_norm is not None else MIN_ATR_NORM)
    ia_min_long = float(ia_min_long if ia_min_long is not None else IA_MIN_LONG)

    close = df["close"].astype(float)

    # --- RSI ---
    rsi_series = compute_rsi(close, period=14)
    rsi = float(rsi_series.iloc[-1])

    # --- ATR & ATR normalizado ---
    atr_series = compute_atr(df, period=14)
    atr = float(atr_series.iloc[-1]) if not atr_series.isna().all() else 0.0
    price = float(close.iloc[-1])
    atr_norm = atr / price if price > 0 and atr > 0 else 0.0

    # --- Tendencia + momentum ---
    trend, momentum = compute_trend_and_momentum(close)

    # --- “Manipulación” ---
    manipulation, manip_reason = detect_manipulation(df, atr_series)

    # ==========================
    # Scoring multi-estrategia
    # ==========================

    # Más sobreventa → mayor score
    oversold_score = max(0.0, (rsi_max_long - rsi) / max(rsi_max_long, 1.0))

    # A mayor prob IA sobre el mínimo → más score
    ia_score = max(0.0, ia_prob - ia_min_long) * 2.0

    # A mayor ATR_norm sobre el mínimo → más score, pero cap a 2.0
    vol_score = min(2.0, atr_norm / max(min_atr_norm, 1e-6))

    # Momentum: positivo suma, ligeramente negativo casi neutro, muy negativo castiga
    if momentum > 0:
        mom_score = min(1.0, momentum * 10.0)
    elif momentum > -0.03:
        mom_score = 0.2
    else:
        mom_score = 0.0

    # Bonus: mecha superior larga después de caída (wick_long + RSI bajo)
    wick_bonus = 0.0
    if "wick_long" in (manip_reason or "") and rsi < rsi_max_long:
        wick_bonus = 0.3

    score = oversold_score + ia_score + vol_score + mom_score + wick_bonus

    # ==========================
    # Condición de compra
    # ==========================
    buy = (
        ia_prob >= ia_min_long
        and rsi <= rsi_max_long
        and atr_norm >= min_atr_norm
        and score >= 0.5
    )

    # Las ventas las controlan TP/STOP, aquí no forzamos sells
    sell = False

    return {
        "buy": bool(buy),
        "sell": bool(sell),
        "rsi": float(rsi),
        "ia_prob": float(ia_prob),
        "atr_norm": float(atr_norm),
        "trend": trend,
        "momentum": float(momentum),
        "manipulation": bool(manipulation),
        "manip_reason": manip_reason,
        "score": float(score),
    }

