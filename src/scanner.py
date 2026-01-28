import logging
from typing import List, Tuple

import pandas as pd

from .config import IA_MIN_LONG, RSI_MAX_LONG, MIN_ATR_NORM
from .data_collector import fetch_ohlcv
from .ia_model import get_prob_up
from .strategy import generate_signal

logger = logging.getLogger("scanner")


def _explosive_score(sig: dict, ia_prob: float) -> float:
    """
    Score de 'moneda explosiva':
    - ATR_norm alto  -> volatilidad relativa
    - momentum positivo
    - probabilidad IA
    - votos de la multi-estrategia (score interno)
    """
    atr_norm = max(sig.get("atr_norm") or 0.0, 0.0)
    mom = max(sig.get("momentum") or 0.0, 0.0)
    votes = float(sig.get("score", 0.0) or 0.0)

    # pesos: puedes tunearlos luego
    return (
        0.40 * float(ia_prob) +
        0.30 * atr_norm +
        0.20 * mom +
        0.10 * votes
    )


def pick_candidates(
    symbols: List[str],
    interval: str,
    max_concurrent: int,
    rsi_max_long: float,
    min_atr_norm: float,
) -> List[Tuple[str, dict, float, pd.DataFrame, float]]:
    """
    Devuelve las mejores 'max_concurrent' monedas, ordenadas por explosividad.
    Cada elemento: (symbol, signal_dict, score, df, ia_prob)
    """
    results = []

    for sym in symbols:
        try:
            df = fetch_ohlcv(sym, interval, limit=300)
            if df is None or len(df) < 60:
                logger.debug(f"{sym}: histórico insuficiente, se omite.")
                continue

            ia_prob = get_prob_up(df)

            sig = generate_signal(
                df,
                ia_prob,
                rsi_buy=rsi_max_long,
                min_atr_norm=min_atr_norm,
                ia_min=IA_MIN_LONG,
            )

            # filtro mínimo: volatilidad suficiente
            if (sig.get("atr_norm") or 0.0) < MIN_ATR_NORM:
                logger.debug(f"{sym}: ATR_norm bajo ({sig.get('atr_norm')}), se omite.")
                continue

            # si detectamos manipulación fuerte, la podemos descartar completamente
            if sig.get("manipulation"):
                logger.debug(
                    f"{sym}: vela de manipulación detectada ({sig.get('manip_reason')}), se omite."
                )
                continue

            score = _explosive_score(sig, ia_prob)

            results.append((sym, sig, score, df, ia_prob))

        except Exception as e:
            logger.exception(f"Error escaneando {sym}: {e}")
            continue

    # Ordenamos por score (explosividad) descendente
    results.sort(key=lambda x: x[2], reverse=True)

    # Solo dejamos las top N monedas más prometedoras
    return results[:max_concurrent]


# ============================================================
# MODO SCRIPT: escáner real de mercado (Binance)
# ============================================================

if __name__ == "__main__":
    # Logging sencillo
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    # Intentamos leer configuración opcional desde config.py si existe;
    # si no, usamos defaults seguros.
    default_symbols = [
        "BTCUSDT",
        "ETHUSDT",
        "BNBUSDT",
        "XRPUSDT",
        "SOLUSDT",
    ]
    default_interval = "15m"
    default_max_concurrent = 5

    try:
        # Estos pueden existir o no en tu config; si no existen, se lanza ImportError
        from .config import SCANNER_SYMBOLS, SCANNER_INTERVAL, SCANNER_MAX_CONCURRENT  # type: ignore

        symbols = SCANNER_SYMBOLS or default_symbols
        interval = SCANNER_INTERVAL or default_interval
        max_concurrent = SCANNER_MAX_CONCURRENT or default_max_concurrent
    except Exception:
        symbols = default_symbols
        interval = default_interval
        max_concurrent = default_max_concurrent

    logger.info(
        f"Escaneando {len(symbols)} símbolos en {interval} (top {max_concurrent})..."
    )

    candidates = pick_candidates(
        symbols=symbols,
        interval=interval,
        max_concurrent=max_concurrent,
        rsi_max_long=RSI_MAX_LONG,
        min_atr_norm=MIN_ATR_NORM,
    )

    if not candidates:
        print("No se encontraron candidatos que cumplan filtros (volatilidad / IA / RSI).")
    else:
        print("\nTOP monedas para posible LONG (ordenadas por 'explosividad'):\n")
        for rank, (sym, sig, score, df, ia_prob) in enumerate(candidates, start=1):
            last_price = float(df["close"].astype(float).iloc[-1])
            print(
                f"{rank:2d}. {sym:10s} | "
                f"score={score:5.3f} | "
                f"ia={ia_prob:5.3f} | "
                f"rsi={sig['rsi']:5.1f} | "
                f"atr_norm={sig['atr_norm']:7.5f} | "
                f"trend={sig['trend']:4s} | "
                f"precio={last_price}"
            )
        print()

