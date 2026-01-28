import time
from .config import SYMBOL, INTERVAL, FUTURES_ENABLED, DO_PLACE_TEST_ORDER
from .data_collector import fetch_ohlcv
from .strategy import generate_signal
from .ia_model import get_prob_up
from .order_manager import place_spot_market_buy, place_futures_market_order
from .paper_futures import paper_cycle
from .utils.logger import get_logger

log = get_logger("runner")

def main_loop():
    log.info("Starting bot (PAPER by default)")
    while True:
        try:
            df = fetch_ohlcv(SYMBOL, INTERVAL, limit=300)
            ia = get_prob_up(df)
            sig = generate_signal(df, ia)
            log.info(f"Signal: {sig} | IA_prob: {ia}")
            if sig["buy"]:
                place_spot_market_buy(SYMBOL, 10)
            if FUTURES_ENABLED:
                res = paper_cycle(SYMBOL, INTERVAL, ia)
                if res:
                    log.info("Futures action: %s", res)
            if DO_PLACE_TEST_ORDER:
                place_futures_market_order("BTCUSDT", "BUY", 0.0001)
            time.sleep(60*60)
        except Exception as e:
            log = get_logger("runner")
            log.error("Loop error: %s", e)
            time.sleep(30)

if __name__ == "__main__":
    main_loop()
