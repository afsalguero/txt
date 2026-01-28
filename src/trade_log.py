# src/trade_log.py

from pathlib import Path
from datetime import datetime
import csv

from .utils.logger import get_logger

log = get_logger("trade_log")

TRADES_FILE = Path("trades.csv")


def log_trade(symbol, side, price, qty, reason="", stop=None, tp1=None):
    """
    Registra un trade en trades.csv.

    Nuevas columnas:
      - stop: stop inicial asociado al trade (normalmente solo en BUY de entrada)
      - tp1:  TP1 inicial asociado al trade

    Para SELL, SELL_STOP, SELL_PARTIAL, etc., puedes dejar stop/tp1 en None
    o, si quieres, mandar el stop/tp1 vigente.
    """
    TRADES_FILE.parent.mkdir(parents=True, exist_ok=True)

    is_new = not TRADES_FILE.exists()

    with TRADES_FILE.open("a", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)

        # Cabecera si el archivo se crea por primera vez
        if is_new:
            writer.writerow([
                "timestamp",
                "symbol",
                "side",
                "price",
                "qty",
                "reason",
                "stop",
                "tp1",
            ])

        ts = datetime.utcnow().isoformat()

        writer.writerow([
            ts,
            symbol,
            str(side),
            f"{float(price):.8f}",
            f"{float(qty):.8f}",
            reason,
            "" if stop is None else f"{float(stop):.8f}",
            "" if tp1 is None else f"{float(tp1):.8f}",
        ])

    log.info(
        "[TRADE] %s %s price=%.8f qty=%.8f reason=%s stop=%s tp1=%s",
        symbol,
        side,
        float(price),
        float(qty),
        reason,
        "None" if stop is None else f"{float(stop):.8f}",
        "None" if tp1 is None else f"{float(tp1):.8f}",
    )
