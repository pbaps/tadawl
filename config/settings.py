"""
الإعدادات المركزية للمشروع.
كل المسارات تُحسب نسبةً إلى جذر المشروع حتى يعمل البرنامج من أي مكان.
"""
from pathlib import Path

# جذر المشروع = مجلد trading_app/
BASE_DIR = Path(__file__).resolve().parent.parent

# مجلد البيانات وقاعدة SQLite
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
DB_PATH = DATA_DIR / "trading.db"

# معلومات التطبيق
APP_NAME = "نظام تحليل الثلاثيات - MT5"
APP_VERSION = "0.1.0"

# مهلة الاتصال بميتاتريد (ميلي ثانية)
MT5_TIMEOUT = 60_000
