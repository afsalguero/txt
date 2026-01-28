from .data_collector import fetch_ohlcv
from .strategy import generate_signal

def backtest(symbol="XRPUSDT", n=300):
    df = fetch_ohlcv(symbol=symbol, interval="1h", limit=n)
    equity = 1000.0
    pos = 0.0
    for i in range(50, len(df)):
        window = df.iloc[:i]
        sig = generate_signal(window)
        price = window["close"].iloc[-1]
        if sig["buy"] and pos == 0 and equity > 10:
            qty = 10 / price
            pos = qty
            equity -= 10
        if sig["sell"] and pos > 0:
            equity += pos * price
            pos = 0
    equity += pos * df["close"].iloc[-1]
    print("Backtest final equity:", equity)
