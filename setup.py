"""
سكريبت الإعداد الأولي:
  python setup.py            # إنشاء الجداول والمستخدم الافتراضي
  python setup.py --reset    # حذف قاعدة البيانات الحالية وإعادة بنائها
"""
import sys
import os
from core.database import Database
from core.auth import hash_password
from config import settings

def initialize(reset=False):
    if reset:
        db_path = settings.DB_PATH
        if os.path.exists(db_path):
            os.remove(db_path)
            print(f"🗑️  تم حذف قاعدة البيانات: {db_path}")
        else:
            print("ℹ️  لا توجد قاعدة بيانات للحذف.")

    db = Database()
    
    # إنشاء جداول النظام (المستخدمين والذرات) مضمنة داخل schema الكلّي
    # لكننا سنتأكد من وجود مستخدم افتراضي يدوياً لأن schema يُنشئ الجدول فقط
    existing = db.fetchone("SELECT COUNT(*) FROM users")
    if existing and existing[0] == 0:
        db.execute(
            "INSERT OR IGNORE INTO users (username, password_hash) VALUES (?,?)",
            ("admin", hash_password("Admin@1234"))
        )
        print("✅ تم إنشاء المستخدم الافتراضي: admin / Admin@1234")
    else:
        print("ℹ️  المستخدمون موجودون مسبقاً.")

    print("✅ تم إعداد قاعدة البيانات بنجاح.")

if __name__ == "__main__":
    reset = "--reset" in sys.argv
    initialize(reset)