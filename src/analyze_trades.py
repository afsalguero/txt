# src/analyze_trades.py

import pandas as pd
from pathlib import Path

TRADES_PATH = Path("trades.csv")


def main():
    if not TRADES_PATH.exists():
        print(f"[TRADES] No existe {TRADES_PATH.resolve()}")
        return

    # Tus líneas son tipo:
    # 2025-12-08T16:58:51.673113,LINKUSDT,BUY,13.73,1.0,entry
    # → separador por defecto: coma
    df = pd.read_csv(
        TRADES_PATH,
        header=None,
        names=["timestamp", "symbol", "side", "price", "qty", "reason"],
    )

    print(f"[TRADES] Cargado {TRADES_PATH} con shape={df.shape}")
    print(f"[TRADES] Símbolos distintos: {df['symbol'].nunique()}")
    print(f"[TRADES] Razones: {df['reason'].value_counts().to_dict()}")

    print("\n[TRADES] Tipos de datos:")
    print(df.dtypes)

    print("\n[TRADES] Últimas 10 filas:")
    print(df.tail(10))


if __name__ == "__main__":
    main()
