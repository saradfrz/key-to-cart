import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logger(directory="logs"):
    folder = Path(directory)
    folder.mkdir(parents=True, exist_ok=True)
    handlers = [logging.StreamHandler()]
    for name, level in (("info", logging.INFO), ("error", logging.ERROR)):
        handler = RotatingFileHandler(folder / f"{name}.log", maxBytes=5_000_000,
                                      backupCount=3, encoding="utf-8")
        handler.setLevel(level)
        handlers.append(handler)
    logging.basicConfig(level=logging.INFO, handlers=handlers, force=True,
                        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s")
    return logging.getLogger("key-to-cart")
