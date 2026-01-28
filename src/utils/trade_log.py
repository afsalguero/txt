import os
import csv
from datetime import datetime

LOG_PATH = os.path.join("data", "trades.csv")

def ensure_header():
    if not os.path.exists("data"):
        os.makedirs("data", exist_ok=True)
    if not os.path.exists(LOG_PATH):
        with open(LOG_PATH, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["ts", "symbol", "side", "price", "qty", "reason", "pnl_usdt"])

def log_trade(symbol, side, price, qty, reason="", pnl_usdt=None):
    ensure_header()
    with open(LOG_PATH, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([datetime.utcnow().isoformat(), symbol, side, f"{price:.8f}", f"{qty:.6f}", reason, "" if pnl_usdt is None else f"{pnl_usdt:.2f}"])
