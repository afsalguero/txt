# src/analyze_automl.py

from pathlib import Path
import pandas as pd

DECISIONS_FILE = Path("automl_decisions.csv")


def main():
    if not DECISIONS_FILE.exists():
        print("[AUTO] No existe automl_decisions.csv, aún no hay decisiones guardadas.")
        return

    df = pd.read_csv(DECISIONS_FILE)

    expected = {"timestamp", "symbol", "prob_up", "min_prob", "decision"}
    missing = expected - set(df.columns)
    if missing:
        print(f"[AUTO] Faltan columnas en automl_decisions.csv: {missing}")
        print(f"[AUTO] Columnas actuales: {list(df.columns)}")
        return

    # Parseos básicos
    df["timestamp"] = pd.to_datetime(df["timestamp"], errors="coerce")
    df["prob_up"] = pd.to_numeric(df["prob_up"], errors="coerce")
    df["min_prob"] = pd.to_numeric(df["min_prob"], errors="coerce")

    df = df.dropna(subset=["prob_up", "min_prob"])

    # Campo derivado: aceptado = 1 si decision == "open"
    df["accepted"] = (df["decision"] == "open").astype(int)

    print(f"[AUTO] Total decisiones: {len(df)}")
    print("\n[AUTO] Conteo por tipo de decisión:")
    print(df["decision"].value_counts())

    print("\n[AUTO] Estadísticas globales de prob_up:")
    print(df["prob_up"].describe())

    # Estadísticas separadas por decisión
    for dec in df["decision"].unique():
        sub = df[df["decision"] == dec]
        print(f"\n[AUTO] decision='{dec}' -> n={len(sub)}")
        print(sub["prob_up"].describe())

    # Aceptación global del gate
    acc_rate = df["accepted"].mean() * 100
    print(f"\n[AUTO] Tasa de 'open' (accepted) global: {acc_rate:.2f}%")

    # Aceptación por símbolo
    print("\n[AUTO] Aceptación por símbolo:")
    by_sym = df.groupby("symbol")["accepted"].mean().sort_values(ascending=False) * 100
    for sym, rate in by_sym.items():
        print(f"  {sym}: {rate:.2f}%")


if __name__ == "__main__":
    main()
