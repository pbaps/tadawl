from core.database import Database
from core.auth import hash_password

def set_custom_credentials():
    db = Database()
    
    username = "admin"
    password = "Athena!Trade#2026"
    
    # تشفير كلمة المرور باستخدام مكتبة auth الخاصة بك
    hashed_pw = hash_password(password)

    # التحقق مما إذا كان حساب admin موجوداً أصلاً
    user = db.fetchone("SELECT id FROM users WHERE username=?", (username,))
    
    if user:
        # تحديث كلمة المرور للحساب الحالي
        db.execute(
            "UPDATE users SET password_hash=? WHERE username=?",
            (hashed_pw, username)
        )
    else:
        # إنشاء الحساب من الصفر إذا لم يكن موجوداً
        db.execute(
            "INSERT INTO users (username, password_hash) VALUES (?, ?)",
            (username, hashed_pw)
        )

    print("✅ تم حقن وتشفير بيانات الدخول بنجاح!")
    print(f"👤 اسم المستخدم: {username}")
    print(f"🔑 كلمة المرور: {password}")

if __name__ == "__main__":
    set_custom_credentials()