from .futures_manager import paper
from .strategy import compute_indicators
from .data_collector import fetch_ohlcv
from .config import SYMBOL, INTERVAL, USDT_RISK_PER_TRADE
from .utils.logger import get_logger

log = get_logger("paper_futures")

def paper_cycle(symbol=SYMBOL, interval=INTERVAL, ia_prob=0.7):
    df = fetch_ohlcv(symbol=symbol, interval=interval, limit=500)
    df = compute_indicators(df)
    last = df.iloc[-1]
    positions = paper.list()
    has = any(p["symbol"] == symbol for p in positions)
    if last["ema_fast"] > last["ema_slow"] and not has and ia_prob > 0.65:
        return paper.open(symbol, "LONG", USDT_RISK_PER_TRADE)
    if last["ema_fast"] < last["ema_slow"] and has:
        res = []
        for p in positions:
            if p["symbol"] == symbol:
                res.append(paper.close(p["id"]))
        return res
    return None
