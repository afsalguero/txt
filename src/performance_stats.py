# src/performance_stats.py

"""
Analiza el archivo trades.csv generado por el bot.

Columnas esperadas en trades.csv (máx. 8 por fila):
- timestamp / time : datetime ISO
- symbol           : par (BTCUSDT, AVAXUSDT, etc.)
- side             : BUY / SELL
- price            : precio de la orden
- qty              : tamaño de la posición
- reason           : entry / tp / sl / exit / ...
- stop   (opt)     : stop inicial de la operación
- tp1    (opt)     : primer take profit

El loader es tolerante: hay filas con 6 columnas (sin stop/tp1)
y filas con 8 columnas; se rellenan stop/tp1 con NaN cuando falten.

Además de las métricas de PnL y R-múltiple, se hace un análisis
del “canal” definido por [stop, tp1] para las filas de entrada.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
TRADES_FILE = BASE_DIR / "trades.csv"

REQUIRED_BASE_COLS = {"timestamp", "symbol", "side", "price", "qty", "reason"}


# ---------------------------------------------------------------------------
# LECTURA ROBUSTA DE trades.csv
# ---------------------------------------------------------------------------

def load_trades() -> pd.DataFrame:
    if not TRADES_FILE.exists():
        print(f"[PERF] No existe {TRADES_FILE}, aún no hay trades.")
        return pd.DataFrame()

    # Asignamos siempre estos nombres y saltamos el header original.
    # engine="python" permite filas con distinto número de columnas.
    cols = [
        "timestamp",  # antes 'time'
        "symbol",
        "side",
        "price",
        "qty",
        "reason",
        "stop",       # columna 7 opcional
        "tp1",        # columna 8 opcional
    ]

    df = pd.read_csv(
        TRADES_FILE,
        names=cols,
        header=None,
        skiprows=1,           # saltar línea de encabezado real
        engine="python",
        skipinitialspace=True,
    )

    # Elimina filas totalmente vacías
    df = df.dropna(how="all")
    if df.empty:
        print("[PERF] trades.csv está vacío tras limpiar filas vacías.")
        return pd.DataFrame(columns=cols)

    # Tipos
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["price"] = pd.to_numeric(df["price"], errors="coerce")
    df["qty"] = pd.to_numeric(df["qty"], errors="coerce")
    df["stop"] = pd.to_numeric(df["stop"], errors="coerce")
    df["tp1"] = pd.to_numeric(df["tp1"], errors="coerce")

    # Filtros básicos
    df = df.dropna(subset=["timestamp", "symbol", "side", "price", "qty"])
    df = df.sort_values("timestamp").reset_index(drop=True)

    missing = REQUIRED_BASE_COLS - set(df.columns)
    if missing:
        print(f"[PERF] Faltan columnas obligatorias en trades.csv: {missing}")
        return pd.DataFrame()

    return df


# ---------------------------------------------------------------------------
# MÉTRICAS DE PnL / R-MÚLTIPLE (TU LÓGICA ORIGINAL)
# ---------------------------------------------------------------------------

def compute_max_drawdown(equity: pd.Series) -> float:
    """
    equity: serie de equity acumulada (0, pnl1, pnl1+pnl2, ...).
    Devuelve el max drawdown en USDT (valor negativo o 0).
    """
    if equity.empty:
        return 0.0

    peak = equity.cummax()
    drawdown = equity - peak  # será <= 0
    max_dd = drawdown.min()
    return float(max_dd)


def analyze_symbol(df_sym: pd.DataFrame, sym: str) -> Optional[pd.DataFrame]:
    """
    Reconstruye trades completos (posición pasa de 0 → >0 → 0)
    y calcula PnL y R por trade para un símbolo.
    """
    df_sym = df_sym.sort_values("timestamp")

    pos_qty = 0.0
    cash_flow = 0.0
    entry_notional = 0.0
    entry_qty = 0.0
    entry_stop = np.nan

    trades = []

    for _, row in df_sym.iterrows():
        side = str(row["side"]).upper()
        price = float(row["price"])
        qty = float(row["qty"])
        stop_row = row.get("stop", np.nan)

        # Entradas: cualquier BUY (BUY, BUY_REENTRY, etc.)
        if side.startswith("BUY"):
            if pos_qty == 0.0:
                # Nuevo ciclo
                cash_flow = 0.0
                entry_notional = 0.0
                entry_qty = 0.0
                entry_stop = stop_row if not np.isnan(stop_row) else np.nan

            pos_qty += qty
            entry_qty += qty
            entry_notional += price * qty
            cash_flow -= price * qty

        # Salidas: SELL, SELL_PARTIAL, SELL_STOP, etc.
        elif side.startswith("SELL"):
            pos_qty -= qty
            cash_flow += price * qty

            # Cierre de posición
            if pos_qty <= 1e-10:
                pos_qty = 0.0

                if entry_qty > 0:
                    entry_price = entry_notional / entry_qty
                else:
                    entry_price = np.nan

                pnl_usdt = cash_flow
                notional_entry = entry_notional

                pnl_pct = np.nan
                if notional_entry > 0:
                    pnl_pct = pnl_usdt / notional_entry * 100.0

                # R-multiple con stop inicial
                r_mult = np.nan
                risk_usdt = np.nan
                if not np.isnan(entry_stop) and not np.isnan(entry_price):
                    risk_per_unit = entry_price - entry_stop  # longs
                    if risk_per_unit > 0:
                        risk_usdt = risk_per_unit * entry_qty
                        r_mult = pnl_usdt / risk_usdt

                trades.append(
                    {
                        "symbol": sym,
                        "pnl_usdt": pnl_usdt,
                        "pnl_pct": pnl_pct,
                        "r_mult": r_mult,
                        "entry_price": entry_price,
                        "entry_stop": entry_stop,
                        "notional_entry": notional_entry,
                    }
                )

                # reset ciclo
                cash_flow = 0.0
                entry_notional = 0.0
                entry_qty = 0.0
                entry_stop = np.nan

        else:
            # lados raros se ignoran
            continue

    if not trades:
        print(f"[PERF] {sym}: sin trades cerrados completos.")
        return None

    df_trades = pd.DataFrame(trades)

    # Métricas por símbolo
    n = len(df_trades)
    wins = (df_trades["pnl_usdt"] > 0).sum()
    winrate = wins / n * 100.0

    avg_pnl_pct = df_trades["pnl_pct"].mean()
    total_pnl = df_trades["pnl_usdt"].sum()

    r_clean = df_trades["r_mult"].dropna()
    avg_r = r_clean.mean() if not r_clean.empty else np.nan
    med_r = r_clean.median() if not r_clean.empty else np.nan

    equity = df_trades["pnl_usdt"].cumsum()
    max_dd = compute_max_drawdown(equity)

    print(
        f"[PERF] {sym}: trades={n:3d}  winrate={winrate:5.1f}%  "
        f"avg_pnl={avg_pnl_pct:6.2f}%  total_pnl={total_pnl:8.2f} USDT  "
        f"avg_R={avg_r if not np.isnan(avg_r) else float('nan'):.2f}  "
        f"med_R={med_r if not np.isnan(med_r) else float('nan'):.2f}  "
        f"max_DD={max_dd:8.2f} USDT"
    )

    df_trades["equity"] = equity
    df_trades["max_dd"] = max_dd

    return df_trades


# ---------------------------------------------------------------------------
# ANÁLISIS DE STOP / TP1 COMO “BANDA”
# ---------------------------------------------------------------------------

def _compute_band_features(df: pd.DataFrame) -> pd.DataFrame:
    """
    Usa stop/tp1 como banda [banda_baja, banda_alta] para las filas de entrada.

    Para tus longs típicos:
    banda_baja ~ stop
    banda_alta ~ tp1
    """
    mask_valid = (
        df["reason"].eq("entry")
        & df["stop"].notna()
        & df["tp1"].notna()
        & (df["tp1"] > df["stop"])
    )

    df_bands = df.loc[mask_valid].copy()
    if df_bands.empty:
        return df_bands

    # Distancias absolutas
    df_bands["dist_from_low"] = df_bands["price"] - df_bands["stop"]
    df_bands["dist_to_high"] = df_bands["tp1"] - df_bands["price"]

    # Porcentajes respecto al precio de entrada
    df_bands["dist_from_low_pct"] = df_bands["dist_from_low"] / df_bands["price"]
    df_bands["dist_to_high_pct"] = df_bands["dist_to_high"] / df_bands["price"]

    # Posición relativa en el canal [stop, tp1]
    df_bands["position_in_band"] = (
        (df_bands["price"] - df_bands["stop"])
        / (df_bands["tp1"] - df_bands["stop"])
    )

    return df_bands


def _print_band_stats(df_bands: pd.DataFrame) -> None:
    if df_bands.empty:
        print("[PERF] No hay suficientes datos de stop/tp1 para análisis de bandas.")
        return

    n = len(df_bands)
    print("\n" + "=" * 80)
    print("ANÁLISIS DE ENTRADAS VS. BANDA [stop, tp1]")
    print("=" * 80)
    print(f"[PERF] Entradas con stop & tp1 válidos: {n}\n")

    mean_pos = df_bands["position_in_band"].mean()
    mean_low_pct = df_bands["dist_from_low_pct"].mean() * 100
    mean_high_pct = df_bands["dist_to_high_pct"].mean() * 100

    print(f"[PERF] Posición promedio en el canal (0=stop, 1=tp1): {mean_pos:0.3f}")
    print(
        f"[PERF] Distancia media desde stop:  {mean_low_pct:6.3f}% del precio de entrada"
    )
    print(
        f"[PERF] Distancia media hasta tp1:  {mean_high_pct:6.3f}% del precio de entrada"
    )
    print()

    # Distribución por terciles
    bins = [0.0, 1 / 3, 2 / 3, 1.0]
    labels = ["tercio_bajo", "tercio_medio", "tercio_alto"]
    df_bands["band_zone"] = pd.cut(
        df_bands["position_in_band"], bins=bins, labels=labels, include_lowest=True
    )

    zone_counts = df_bands["band_zone"].value_counts().reindex(labels).fillna(0)
    zone_pct = (zone_counts / n * 100).round(2)

    print("[PERF] Distribución de entradas dentro del canal [stop, tp1]:")
    for zone in labels:
        print(f"  {zone:12s}: {int(zone_counts[zone])} trades ({zone_pct[zone]}%)")
    print()

    print("[PERF] Posición promedio en banda por símbolo:")
    by_symbol = (
        df_bands.groupby("symbol")["position_in_band"]
        .agg(["count", "mean"])
        .rename(columns={"count": "trades", "mean": "pos_promedio"})
        .sort_values("pos_promedio")
    )
    print(by_symbol.to_string(float_format=lambda x: f"{x:0.3f}"))
    print()


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------

def main() -> None:
    df = load_trades()
    if df.empty:
        return

    symbols = sorted(df["symbol"].dropna().unique())
    print(f"[PERF] Símbolos en trades.csv: {list(symbols)}\n")

    all_trades = []

    for sym in symbols:
        df_sym = df[df["symbol"] == sym].copy()
        res = analyze_symbol(df_sym, sym)
        if res is not None:
            all_trades.append(res)

    if not all_trades:
        print("[PERF] No se encontraron trades completos (posición no vuelve a 0).")
    else:
        all_trades_df = pd.concat(all_trades, ignore_index=True)

        # Resumen global
        n = len(all_trades_df)
        wins = (all_trades_df["pnl_usdt"] > 0).sum()
        winrate = wins / n * 100.0
        avg_pnl_pct = all_trades_df["pnl_pct"].mean()
        total_pnl = all_trades_df["pnl_usdt"].sum()

        r_clean = all_trades_df["r_mult"].dropna()
        avg_r = r_clean.mean() if not r_clean.empty else np.nan
        med_r = r_clean.median() if not r_clean.empty else np.nan

        equity_global = all_trades_df["pnl_usdt"].cumsum()
        max_dd_global = compute_max_drawdown(equity_global)

        print("\n[PERF] === RESUMEN GLOBAL ===")
        print(
            f"[PERF] trades={n:3d}  winrate={winrate:5.1f}%  "
            f"avg_pnl={avg_pnl_pct:6.2f}%  total_pnl={total_pnl:8.2f} USDT  "
            f"avg_R={avg_r if not np.isnan(avg_r) else float('nan'):.2f}  "
            f"med_R={med_r if not np.isnan(med_r) else float('nan'):.2f}  "
            f"max_DD_global={max_dd_global:8.2f} USDT"
        )

    # Análisis de banda stop/tp1
    df_bands = _compute_band_features(df)
    _print_band_stats(df_bands)


if __name__ == "__main__":
    main()
