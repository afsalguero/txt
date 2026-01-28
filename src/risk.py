import pandas as pd
from .utils.ta import atr


def entry_stop_targets(
    entry_price: float,
    df: pd.DataFrame,
    atr_k: float = 2.0,
    rr_tp: float = 1.0,
):
    """
    Smart Stop:
    - ATR_norm = ATR / precio.
    - Ajusta atr_k según volatilidad:
        * baja volatilidad -> stop algo más corto
        * alta volatilidad -> stop un poco más holgado
    """
    atr_series = atr(df, 14)
    atr_val = float(atr_series.iloc[-1])
    if entry_price <= 0 or atr_val <= 0:
        stop = round(entry_price * 0.99, 8)
        tp1 = round(entry_price * 1.01, 8)
        return {
            "atr": atr_val,
            "atr_norm": 0.0,
            "stop": stop,
            "tp1": tp1,
            "atr_k_effective": atr_k,
        }

    atr_norm = atr_val / entry_price

    if atr_norm < 0.005:         # < 0.5% rango medio -> tranquilo
        atr_k_eff = max(1.5, atr_k - 0.5)
    elif atr_norm < 0.02:        # 0.5% - 2% -> normal
        atr_k_eff = atr_k
    else:                        # > 2% -> muy volátil
        atr_k_eff = atr_k + 0.5

    stop = round(entry_price - atr_k_eff * atr_val, 8)
    tp1 = round(entry_price + rr_tp * (entry_price - stop), 8)  # 1R

    return {
        "atr": atr_val,
        "atr_norm": atr_norm,
        "stop": stop,
        "tp1": tp1,
        "atr_k_effective": atr_k_eff,
    }


def trail_stop(current_stop: float, price_now: float, atr_val: float, trail_k: float = 2.0) -> float:
    """
    Trailing stop:
    - Nuevo stop candidato = price_now - trail_k * ATR
    - Nunca baja el stop, solo lo sube.
    """
    if atr_val <= 0 or price_now <= 0:
        return current_stop

    candidate = price_now - trail_k * atr_val
    return max(current_stop, candidate)
