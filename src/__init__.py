import ta
def compute_indicators(df):
    df = df.copy()
    df["ema_fast"] = df["close"].ewm(span=12).mean()
    df["ema_slow"] = df["close"].ewm(span=26).mean()
    df["rsi"] = ta.momentum.RSIIndicator(df["close"], window=14).rsi()
    return df

def generate_signal(df, ia_prob=0.0):
    df = compute_indicators(df)
    last = df.iloc[-1]
    buy = False; sell = False
    if last["ema_fast"] > last["ema_slow"] and last["rsi"] < 60 and ia_prob >= 0.65:
        buy = True
    if last["ema_fast"] < last["ema_slow"] and last["rsi"] > 70:
        sell = True
    return {"buy": buy, "sell": sell, "rsi": last["rsi"], "ia_prob": ia_prob}
