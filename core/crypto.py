# core/crypto.py
"""
نظام تشفير كلمات مرور حسابات التداول (نسخة محصّنة v2).

الإصلاح الأمني الجوهري:
  المفتاح القديم كان مشتقاً من MAC Address (إنتروبيا منخفضة ويستطيع أي
  برنامج على الجهاز اشتقاقه). النظام الجديد:

  1. الأفضل: استخدام مخزن أسرار نظام التشغيل عبر مكتبة keyring
     (Windows Credential Manager / macOS Keychain / Secret Service)
     لتخزين مفتاح عشوائي حقيقي 256-bit.
  2. البديل (إن لم تتوفر keyring): مفتاح عشوائي 256-bit يُولَّد مرة واحدة
     ويُحفظ في data/.app_key بصلاحيات 600، ثم يُشتق منه مفتاح Fernet
     عبر PBKDF2-HMAC-SHA256 بـ 600,000 تكرار وملح عشوائي محفوظ.
  3. توافق خلفي: عند فشل فك التشفير بالمفتاح الجديد، يُجرَّب المفتاح
     القديم (machine-id) ثم تُعاد كتابة القيمة بالمفتاح الجديد تلقائياً
     عبر دالة الترحيل في database.py.
"""
import os
import base64
import hashlib
import secrets
import stat
import uuid
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

_DATA_DIR = Path(__file__).resolve().parent.parent / "data"
_KEY_FILE = _DATA_DIR / ".app_key"
_SALT_FILE = _DATA_DIR / ".app_salt"
_KEYRING_SERVICE = "athena-tadawl"
_KEYRING_USER = "master-key"
_PBKDF2_ITERATIONS = 600_000


def _write_secret_file(path: Path, data: bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    try:
        os.chmod(path, stat.S_IRUSR | stat.S_IWUSR)  # 600
    except OSError:
        pass


def _master_secret() -> bytes:
    """يحصل على السر الرئيسي: keyring أولاً، ثم ملف مفتاح عشوائي محلي."""
    # 1) محاولة مخزن أسرار نظام التشغيل
    try:
        import keyring  # اختيارية
        stored = keyring.get_password(_KEYRING_SERVICE, _KEYRING_USER)
        if stored:
            return stored.encode("utf-8")
        new = secrets.token_urlsafe(48)
        keyring.set_password(_KEYRING_SERVICE, _KEYRING_USER, new)
        return new.encode("utf-8")
    except Exception:
        pass  # keyring غير مثبتة أو غير مدعومة في هذه البيئة

    # 2) ملف مفتاح عشوائي (يُولَّد مرة واحدة فقط)
    if _KEY_FILE.exists():
        data = _KEY_FILE.read_bytes().strip()
        if data:
            return data
    new = secrets.token_urlsafe(48).encode("utf-8")
    _write_secret_file(_KEY_FILE, new)
    return new


def _get_salt() -> bytes:
    if _SALT_FILE.exists():
        data = _SALT_FILE.read_bytes()
        if len(data) >= 16:
            return data
    salt = secrets.token_bytes(16)
    _write_secret_file(_SALT_FILE, salt)
    return salt


def _derive_key() -> bytes:
    """اشتقاق مفتاح Fernet من السر الرئيسي عبر PBKDF2-HMAC-SHA256."""
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_get_salt(),
        iterations=_PBKDF2_ITERATIONS,
    )
    return base64.urlsafe_b64encode(kdf.derive(_master_secret()))


# ---------------- المفتاح القديم (للتوافق الخلفي فقط) ----------------
def _legacy_machine_id() -> str:
    node = uuid.getnode()
    if (node >> 40) & 1:
        import socket
        try:
            login = os.getlogin()
        except OSError:
            login = os.environ.get("USER", os.environ.get("USERNAME", "user"))
        return f"{socket.gethostname()}_{login}"
    return str(node)


def _legacy_derive_key() -> bytes:
    hashed = hashlib.sha256(_legacy_machine_id().encode("utf-8")).digest()
    return base64.urlsafe_b64encode(hashed)


# ---------------- الواجهة العامة ----------------
def encrypt_password(plain_password: str) -> str:
    """تشفير كلمة المرور بالمفتاح الجديد، جاهزة للحفظ في SQLite."""
    if not plain_password:
        return ""
    fernet = Fernet(_derive_key())
    return fernet.encrypt(plain_password.encode("utf-8")).decode("utf-8")


def decrypt_password(cipher_password: str) -> str:
    """
    فك التشفير: يجرّب المفتاح الجديد أولاً، ثم المفتاح القديم (machine-id)
    للقيم المشفّرة قبل الترقية. يطرح ValueError عند الفشل التام.
    """
    if not cipher_password:
        return ""
    token = cipher_password.encode("utf-8")

    try:
        return Fernet(_derive_key()).decrypt(token).decode("utf-8")
    except InvalidToken:
        pass

    try:  # توافق خلفي مع تشفير الإصدارات السابقة
        return Fernet(_legacy_derive_key()).decrypt(token).decode("utf-8")
    except InvalidToken as e:
        raise ValueError(
            "فشل فك تشفير كلمة مرور حساب التداول. قد تكون قاعدة البيانات "
            "نُقلت من جهاز آخر، أو حُذفت ملفات المفاتيح في مجلد data/."
        ) from e


def is_legacy_cipher(cipher_password: str) -> bool:
    """هل القيمة مشفّرة بالمفتاح القديم؟ (تُستخدم في الترحيل التلقائي)"""
    if not cipher_password:
        return False
    token = cipher_password.encode("utf-8")
    try:
        Fernet(_derive_key()).decrypt(token)
        return False
    except InvalidToken:
        try:
            Fernet(_legacy_derive_key()).decrypt(token)
            return True
        except InvalidToken:
            return False


# فحص ذاتي سريع
if __name__ == "__main__":
    test_pass = "MT5_Secure_Pass_2026"
    print("--- فحص ذاتي لنظام التشفير v2 ---")
    enc = encrypt_password(test_pass)
    print(f"النص المشفر: {enc[:40]}...")
    dec = decrypt_password(enc)
    assert test_pass == dec, "خطأ: عدم تطابق بعد فك التشفير!"
    print("✅ التشفير وفك التشفير يعملان بنجاح.")
