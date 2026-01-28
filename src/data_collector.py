from .binance_client import get_spot_client
from .utils.logger import get_logger
import pandas as pd

log = get_logger("data_collector")

def fetch_ohlcv(symbol="XRPUSDT", interval="1h", limit=500):
    client = get_spot_client()
    kl = client.get_klines(symbol=symbol, interval=interval, limit=limit)
    df = pd.DataFrame(kl, columns=["open_time","open","high","low","close","volume","close_time","qav","num_trades","taker_base","taker_quote","ignore"])
    for c in ["open","high","low","close","volume"]:
        df[c] = df[c].astype(float)
    return df[["open_time","open","high","low","close","volume"]]
