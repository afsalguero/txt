import logging
import sys
import os
from logging.handlers import RotatingFileHandler


def get_logger(name: str = "bot"):
    """
    Crea (o devuelve) un logger con:
      - Salida a consola (stdout)
      - Salida a archivo rotativo en ./logs/<name>.log
    """
    logger = logging.getLogger(name)

    # Si ya tiene handlers, lo devolvemos tal cual para no duplicar logs
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)

    # Formato único para consola y archivo
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    # --- Handler a consola ---
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(fmt)
    logger.addHandler(console_handler)

    # --- Handler a archivo rotativo ---
    # Ruta: ./logs/<name>.log  (ej: logs/runner.log, logs/order_manager.log, etc.)
    logs_dir = os.path.join(os.path.dirname(__file__), "..", "..", "logs")
    os.makedirs(logs_dir, exist_ok=True)

    log_file_path = os.path.join(logs_dir, f"{name}.log")

    file_handler = RotatingFileHandler(
        log_file_path,
        maxBytes=5_000_000,   # ~5 MB por archivo
        backupCount=5,        # hasta 5 archivos viejos
        encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    logger.addHandler(file_handler)

    # Para que no se dupliquen los logs en el root logger
    logger.propagate = False

    return logger
