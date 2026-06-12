"""
إعادة إنشاء مستخدم admin — نسخة محصّنة v6.0.

الإصلاح: النسخة السابقة ثبّتت كلمة مرور معروفة (Admin@1234) في الكود.
الآن: تُقرأ من متغير البيئة ADMIN_PASSWORD، وإلا تُولَّد عشوائياً وتُطبع
مرة واحدة فقط — احفظها فوراً.
"""
import os
import secrets
import string

from core.database import Database
from core.auth import hash_password


def _gen_password(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%^&*"
    return "".join(secrets.choice(alphabet) for _ in range(length))


if __name__ == "__main__":
    password = os.getenv("ADMIN_PASSWORD", "").strip()
    generated = False
    if not password:
        password = _gen_password()
        generated = True
    if len(password) < 10:
        raise SystemExit("❌ كلمة مرور ADMIN_PASSWORD قصيرة جداً (الحد الأدنى 10 أحرف).")

    db = Database()
    db.execute("DELETE FROM users WHERE username=?", ("admin",))
    db.execute(
        "INSERT INTO users (username, password_hash) VALUES (?, ?)",
        ("admin", hash_password(password)),
    )
    if generated:
        print("✅ أُنشئ المستخدم admin بكلمة مرور عشوائية (احفظها الآن — لن تُعرض مجدداً):")
        print(f"   admin / {password}")
    else:
        print("✅ أُنشئ المستخدم admin بكلمة المرور المحددة في ADMIN_PASSWORD.")
