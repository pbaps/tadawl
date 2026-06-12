"""
نظام تسجيل بسيط: يكتب إلى ملف logs/app.log وإلى الكونسول.
البطاقات تضيف فوقه لوحة سجلّ حيّة في الواجهة عبر دالة log().
"""
import logging
import sys

from config import settings

LOG_DIR = settings.BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "app.log"

_FORMAT = "%(asctime)s | %(levelname)-7s | %(message)s"


def get_logger(name: str = "app") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:          # يُهيّأ مرة واحدة فقط
        return logger
    logger.setLevel(logging.DEBUG)

    fh = logging.FileHandler(LOG_FILE, encoding="utf-8")
    fh.setFormatter(logging.Formatter(_FORMAT, datefmt="%H:%M:%S"))
    logger.addHandler(fh)

    ch = logging.StreamHandler(sys.stdout)
    ch.setFormatter(logging.Formatter(_FORMAT, datefmt="%H:%M:%S"))
    logger.addHandler(ch)
    return logger
