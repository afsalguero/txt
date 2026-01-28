# src/test_automl_gate.py

from src.data_collector import fetch_ohlcv
from src.automl_dataset import INTERVAL
from src.automl_gate import should_open_long

def main():
    symbol = "BTCUSDT"

    print(f"[TEST] Descargando velas de {symbol} ({INTERVAL})...")
    df = fetch_ohlcv(symbol, INTERVAL, limit=300)

    print(f"[TEST] df shape={df.shape}")
    # Esto llama internamente a score_last_row y a _log_decision
    decision = should_open_long(symbol, df, min_prob=0.16)

    print(f"[TEST] should_open_long({symbol}) -> {decision}")

if __name__ == "__main__":
    main()
