"""
نظام المصادقة — JWT + bcrypt (نسخة محصّنة).

التحديثات الأمنية:
  1. لا يوجد مفتاح سرّي افتراضي معروف. يُقرأ JWT_SECRET من البيئة/.env،
     وإن لم يوجد يُولَّد مفتاح عشوائي قوي (256-bit) ويُحفظ في data/.jwt_secret
     بصلاحيات مقيّدة — فيبقى ثابتاً بين عمليات إعادة التشغيل.
  2. استخدام datetime.now(timezone.utc) بدل utcnow() المهجورة.
  3. إضافة iat (وقت الإصدار) للرمز.
"""
import os
import secrets
import stat
from pathlib import Path
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

ALGORITHM = "HS256"
TOKEN_EXPIRE_MINUTES = 60 * 8  # 8 ساعات

_SECRET_FILE = Path(__file__).resolve().parent.parent / "data" / ".jwt_secret"


def _load_or_create_secret() -> str:
    """يقرأ المفتاح من البيئة، وإلا من الملف، وإلا يولّده ويحفظه بأمان."""
    env_secret = os.getenv("JWT_SECRET", "").strip()
    if env_secret:
        if env_secret == "change-me-in-production":
            raise RuntimeError(
                "JWT_SECRET لا يجوز أن يكون القيمة الافتراضية القديمة. "
                "ولّد مفتاحاً قوياً: python -c \"import secrets;print(secrets.token_urlsafe(48))\""
            )
        return env_secret

    if _SECRET_FILE.exists():
        stored = _SECRET_FILE.read_text(encoding="utf-8").strip()
        if stored:
            return stored

    # توليد مفتاح جديد 256-bit وحفظه بصلاحيات مالك الملف فقط
    new_secret = secrets.token_urlsafe(48)
    _SECRET_FILE.parent.mkdir(parents=True, exist_ok=True)
    _SECRET_FILE.write_text(new_secret, encoding="utf-8")
    try:
        os.chmod(_SECRET_FILE, stat.S_IRUSR | stat.S_IWUSR)  # 600
    except OSError:
        pass  # ويندوز لا يدعم chmod بنفس الدلالة — مقبول
    return new_secret


SECRET_KEY = _load_or_create_secret()


def hash_password(plain: str) -> str:
    """تجزئة كلمة المرور باستخدام bcrypt"""
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    """التحقق من كلمة المرور"""
    try:
        return bcrypt.checkpw(plain.encode(), hashed.encode())
    except (ValueError, TypeError):
        return False


def create_token(user_id: int, username: str) -> str:
    """إنشاء رمز JWT موقّع"""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "username": username,
        "iat": now,
        "exp": now + timedelta(minutes=TOKEN_EXPIRE_MINUTES),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def decode_token(token: str) -> dict:
    """التحقق من توقيع الرمز وصلاحيته وإرجاع المحتوى"""
    return jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
