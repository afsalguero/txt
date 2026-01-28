# src/run_bot.py

import time
from datetime import datetime, timezone

from .config import (
    SYMBOL,
    INTERVAL,
    FUTURES_ENABLED,
    DO_PLACE_TEST_ORDER,
    MAX_DAILY_DRAWDOWN_PCT,
    WATCHLIST,
    MAX_CONCURRENT,
    CAPITAL_PER_TRADE_USDT,
    COOLDOWN_SEC,
    RSI_MAX_LONG,
    MIN_ATR_NORM,
    FUTURES_DEFAULT_LEVERAGE,
    FUTURES_ISOLATED,
)

from .data_collector import fetch_ohlcv
from .strategy import generate_signal
from .ia_model import get_prob_up
from .order_manager import (
    place_spot_market_buy,
    place_spot_market_sell,
    place_futures_market_order,
)

from .utils.logger import get_logger
from .utils.alerts import send_telegram_alert

from .risk import entry_stop_targets, trail_stop
from .position_manager import (
    set_long,
    get_position,
    reduce_qty,
    update_stop,
    mark_partial,
    close_position,
)

from .trade_log import log_trade
from .binance_client import get_balance_usdt

# 🔥 AutoML gate
from .automl_gate import should_open_long

log = get_logger("runner")

# Control local de cooldown por símbolo
last_order_ts = {}
exception_count = 0


def ok_cooldown(sym: str, now_ts: float) -> bool:
    """Verifica si un símbolo ya cumplió cooldown."""
    last = last_order_ts.get(sym, 0)
    return (now_ts - last) >= COOLDOWN_SEC


def _send_entry_order(sym: str, price: float):
    """
    Lanza la orden de entrada (SPOT o FUTUROS) y devuelve (order, qty)
    """
    qty = CAPITAL_PER_TRADE_USDT / max(1e-9, price)

    if FUTURES_ENABLED:
        log.info(
            f"[ORDER] FUTURES BUY {sym} qty={qty:.6f} lev={FUTURES_DEFAULT_LEVERAGE} "
            f"isolated={FUTURES_ISOLATED}"
        )
        order = place_futures_market_order(
            sym,
            "BUY",
            qty,
            leverage=FUTURES_DEFAULT_LEVERAGE,
            isolated=FUTURES_ISOLATED,
            reduce_only=False,
        )
    else:
        log.info(f"[ORDER] SPOT BUY {sym} notional={CAPITAL_PER_TRADE_USDT}USDT qty≈{qty:.6f}")
        order = place_spot_market_buy(sym, CAPITAL_PER_TRADE_USDT)

    return order, qty


def _send_exit_order(sym: str, side: str, qty: float):
    """
    Lanza orden de salida (parcial o total) según SPOT/FUTUROS.
    side: 'SELL' para cerrar long.
    """
    if FUTURES_ENABLED:
        log.info(
            f"[ORDER] FUTURES {side} {sym} qty={qty:.6f} (reduce_only)"
        )
        return place_futures_market_order(
            sym,
            side,
            qty,
            leverage=FUTURES_DEFAULT_LEVERAGE,
            isolated=FUTURES_ISOLATED,
            reduce_only=True,
        )
    else:
        log.info(f"[ORDER] SPOT {side} {sym} qty={qty:.6f}")
        if side.upper() == "SELL":
            return place_spot_market_sell(sym, qty)
        else:
            # Actualmente solo usamos SELL para cerrar longs
            return None


def main_loop():
    global exception_count

    log.info(">>> RUN_BOT v2 con AutoML gate, debug y soporte SPOT/FUTURES <<<")
    log.info("Starting bot (PAPER mode by default)")

    # Fecha actual corregida con timezone UTC (válido para Binance)
    last_reset = datetime.now(timezone.utc).date()

    # Normalizar WATCHLIST desde .env
    symbols = [s.strip().upper() for s in WATCHLIST.split(",") if s.strip()]
    log.info(f"[INIT] WATCHLIST normalizada: {symbols}")
    log.info(f"[INIT] FUTURES_ENABLED={FUTURES_ENABLED}")

    while True:
        try:
            loop_start = datetime.now(timezone.utc)
            log.info(f"[LOOP] Nuevo ciclo {loop_start.isoformat()}")

            # Reiniciar excepciones una vez al día
            if datetime.now(timezone.utc).date() != last_reset:
                last_reset = datetime.now(timezone.utc).date()
                exception_count = 0
                log.info("[LOOP] Nuevo día UTC, se resetea exception_count.")

            # Obtener balance real/paper
            balance = get_balance_usdt()
            log.info(f"[BALANCE] USDT disponible (paper/real): {balance}")

            # Elegir candidatos desde scanner
            from .scanner import pick_candidates

            picks = pick_candidates(
                symbols,
                INTERVAL,
                MAX_CONCURRENT,
                RSI_MAX_LONG,
                MIN_ATR_NORM,
            )

            log.info(f"[DEBUG] picks recibidos: {len(picks)}")

            # --------------------------------------------------------------
            #  RECORRER LOS PICKS Y OPERAR
            # --------------------------------------------------------------
            for (sym, sig, score, df, ia_prob) in picks:
                now = time.time()
                price = float(df["close"].iloc[-1])

                log.info(
                    f"[DEBUG] Pick {sym}: sig={sig}, score={score}, "
                    f"ia_prob={ia_prob}, price={price:.6f}"
                )

                if not ok_cooldown(sym, now):
                    log.info(f"[COOLDOWN] {sym} aún en cooldown, se salta.")
                    continue

                # ==========================
                #   ENTRADAS LONG
                # ==========================
                if sig.get("buy", False):
                    log.info(f"[SIGNAL] Señal BUY detectada en {sym}.")

                    # 🔥 AutoML gate
                    log.info(f"[AUTOML] Evaluando gate para {sym}...")
                    if not should_open_long(sym, df, min_prob=0.10):
                        log.info(f"[BOT] AutoML decidió NO abrir long en {sym}.")
                        continue

                    log.info(f"[AUTOML] Gate OK, se procede a calcular stop/TP1 para {sym}.")

                    # Calcular stop y TP1 profesional por ATR
                    rk = entry_stop_targets(price, df, atr_k=2.0, rr_tp=1.0)
                    stop = rk["stop"]
                    tp1 = rk["tp1"]
                    atrv = rk["atr"]

                    log.info(
                        f"[RISK] {sym} entry={price:.6f} stop={stop:.6f} "
                        f"tp1={tp1:.6f} atr={atrv:.6f}"
                    )

                    # Enviar orden (SPOT o FUTUROS)
                    order, qty = _send_entry_order(sym, price)

                    if order:
                        set_long(
                            sym,
                            entry=price,
                            qty=qty,
                            stop=stop,
                            tp1=tp1,
                            atr_val=atrv,
                        )
                        last_order_ts[sym] = now

                        # Log trade
                        log_trade(
                            sym,
                            "BUY",
                            price,
                            qty,
                            reason="entry",
                            stop=stop,
                            tp1=tp1,
                        )

                        send_telegram_alert(
                            f"🚀 LONG {sym} @ {price:.6f}\n"
                            f"Stop: {stop:.6f}\nTP1: {tp1:.6f}"
                        )

                        log.info(
                            f"[ENTRY] LONG {sym} qty={qty:.8f} "
                            f"entry={price:.6f} stop={stop:.6f} tp1={tp1:.6f}"
                        )
                    else:
                        log.warning(f"[ORDER] Orden de entrada devolvió None para {sym}.")

                # ==========================================================
                #   MANEJO DE POSICIÓN ABIERTA (TP1 / TRAILING / STOP)
                # ==========================================================
                pos = get_position(sym)

                if pos:
                    px = price
                    log.info(
                        f"[POSITION] {sym} qty={pos['qty']:.8f} "
                        f"entry={pos['entry']:.6f} stop={pos['stop']:.6f} "
                        f"tp1={pos['tp1']:.6f} atr={pos['atr']:.6f} px={px:.6f}"
                    )

                    # 1) Take parcial en TP1 (1R)
                    if (not pos.get("took_partial", False)) and px >= pos["tp1"]:
                        sell_qty = pos["qty"] * 0.5
                        if sell_qty > 0:
                            _send_exit_order(sym, "SELL", sell_qty)
                            reduce_qty(sym, sell_qty)
                            mark_partial(sym)

                            log_trade(
                                sym,
                                "SELL_PARTIAL",
                                px,
                                sell_qty,
                                reason="tp1",
                                stop=pos["stop"],
                                tp1=pos["tp1"],
                            )

                            log.info(f"[TP1] {sym} 50% @ {px:.6f}")

                    # 2) Trailing Stop dinámico
                    new_stop = trail_stop(pos["stop"], px, pos["atr"], trail_k=2.0)
                    if new_stop > pos["stop"]:
                        update_stop(sym, new_stop)
                        log.info(f"[TRAIL] {sym} stop → {new_stop:.6f}")

                    # 3) Stop loss
                    pos = get_position(sym)
                    if pos and px <= pos["stop"]:
                        sell_qty = pos["qty"]

                        if sell_qty > 0:
                            _send_exit_order(sym, "SELL", sell_qty)

                            log_trade(
                                sym,
                                "SELL_STOP",
                                px,
                                sell_qty,
                                reason="stop_hit",
                                stop=pos["stop"],
                                tp1=pos["tp1"],
                            )

                        close_position(sym)
                        log.info(f"[EXIT STOP] {sym} @ {px:.6f}")

            # Esperar 60s antes del siguiente ciclo (1 minuto)
            time.sleep(60)

        except KeyboardInterrupt:
            log.info("Bot detenido por el usuario.")
            break

        except Exception as e:
            exception_count += 1
            log.error("Loop error: %s", e)
            send_telegram_alert(f"⚠️ Error: {e}")
            time.sleep(min(60, 5 * exception_count))


if __name__ == "__main__":
    main_loop()
