import os, json, time
from .config import FUTURES_ENABLED, FUTURES_DEFAULT_LEVERAGE, ENV
from .binance_client import get_spot_client
from .utils.logger import get_logger

log = get_logger("futures_manager")
DATA_FILE = os.path.join(os.path.dirname(__file__), "..", "data", "futures_positions.json")

def _ensure():
    d = os.path.dirname(DATA_FILE)
    if not os.path.exists(d):
        os.makedirs(d, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE,"w") as f:
            json.dump({"positions":[]}, f)

def _load():
    _ensure()
    with open(DATA_FILE,"r") as f:
        return json.load(f)

def _save(data):
    _ensure()
    with open(DATA_FILE,"w") as f:
        json.dump(data, f, indent=2)

class FuturesPaper:
    def __init__(self):
        self.data = _load()
        self.next_id = int(time.time())

    def list(self):
        return self.data.get("positions", [])

    def open(self, symbol, side, usdt_risk, leverage=FUTURES_DEFAULT_LEVERAGE):
        price = float(get_spot_client().get_symbol_ticker(symbol=symbol)["price"])
        qty = round((usdt_risk * leverage) / price, 6)
        pos = {"id": self.next_id, "symbol": symbol, "side": side, "entry_price": price, "qty": qty, "lev": leverage, "ts": int(time.time())}
        self.next_id += 1
        self.data.setdefault("positions", []).append(pos)
        _save(self.data)
        log.info(f"Opened paper future {pos}")
        return pos

    def close(self, pid):
        positions = self.data.get("positions", [])
        for p in positions:
            if p.get("id") == pid:
                price = float(get_spot_client().get_symbol_ticker(symbol=p["symbol"])["price"])
                if p["side"].upper() == "LONG":
                    pnl = (price - p["entry_price"]) * p["qty"] * p["lev"]
                else:
                    pnl = (p["entry_price"] - price) * p["qty"] * p["lev"]
                positions.remove(p)
                _save(self.data)
                log.info(f"Closed pos {pid} pnl={pnl}")
                return {"closed": p, "pnl": pnl}
        return None

paper = FuturesPaper()
