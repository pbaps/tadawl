import os
"""
غلاف للاتصال بميتاتريد 5.

نفصل الاتصال إلى خطوتين لتوضيح سبب أي فشل:
  1) initialize  -> تشغيل/إيجاد الطرفية (terminal64.exe)
  2) login       -> المصادقة بالحساب + كلمة المرور + السيرفر

ملاحظة: مكتبة MetaTrader5 تعمل على ويندوز فقط، وتتطلب أن تكون طرفية
ميتاتريد 5 مثبّتة، ويُفضّل أن تكون مفتوحة ومُفعّل فيها التداول الآلي.
لذلك نستورد المكتبة بحذر حتى يبقى باقي المشروع قابلاً للفحص على أنظمة أخرى.
"""

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
    MT5_IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001
    mt5 = None
    MT5_AVAILABLE = False
    MT5_IMPORT_ERROR = str(exc)


class MT5Client:
    """يدير دورة حياة الاتصال بميتاتريد 5."""

    def __init__(self):
        self.connected = False
        self.account = None  # dict بمعلومات الحساب بعد النجاح

    def connect(self, login, password, server, path=None, timeout=60_000):
        """
        يحاول الاتصال ويعيد قاموساً موحّداً:
        {
          "ok": bool,
          "stage": "import" | "initialize" | "login" | "done",
          "code": int | None,
          "message": str,
          "account": dict | None
        }
        """
        if not MT5_AVAILABLE:
            return {
                "ok": False, "stage": "import", "code": None,
                "message": f"تعذّر تحميل مكتبة MetaTrader5: {MT5_IMPORT_ERROR}",
                "account": None,
            }

        # 1) تشغيل/إيجاد الطرفية
        init_kwargs = {"timeout": timeout}
        env_path = os.getenv("MT5_TERMINAL_PATH")
        default_path = r"C:\Program Files\MetaTrader 5\terminal64.exe"
        
        final_path = path or env_path or default_path
        init_kwargs["path"] = final_path



        if not mt5.initialize(**init_kwargs):
            code, msg = mt5.last_error()
            return {
                "ok": False, "stage": "initialize", "code": code,
                "message": self._humanize(code, msg),
                "account": None,
            }

        # 2) المصادقة
        try:
            login_int = int(login)
        except (TypeError, ValueError):
            mt5.shutdown()
            return {
                "ok": False, "stage": "login", "code": None,
                "message": "رقم الحساب (Login) يجب أن يكون رقماً صحيحاً.",
                "account": None,
            }

        authorized = mt5.login(login_int, password=password, server=server)
        if not authorized:
            code, msg = mt5.last_error()
            mt5.shutdown()
            return {
                "ok": False, "stage": "login", "code": code,
                "message": self._humanize(code, msg),
                "account": None,
            }

        # نجاح
        info = mt5.account_info()
        self.account = info._asdict() if info is not None else None
        self.connected = True
        return {
            "ok": True, "stage": "done", "code": 0,
            "message": "تم الاتصال بنجاح.",
            "account": self.account,
        }

    def disconnect(self):
        if MT5_AVAILABLE and self.connected:
            mt5.shutdown()
        self.connected = False

    @staticmethod
    def _humanize(code, msg):
        """رسائل أوضح لأكواد الأخطاء الشائعة."""
        hints = {
            -10003: "تعذّر إيجاد/تشغيل الطرفية. تأكّد من صحة مسار terminal64.exe.",
            -10004: "فشل التهيئة. هل ميتاتريد 5 مفتوح؟",
            -6:     "فشل تسجيل الدخول. تحقّق من رقم الحساب وكلمة المرور والسيرفر.",
        }
        base = f"[{code}] {msg}"
        return f"{base}\n{hints[code]}" if code in hints else base
