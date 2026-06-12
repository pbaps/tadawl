# -*- coding: utf-8 -*-
# (v7.1.3) تحصين الترميز: خدمات ويندوز توجه الإخراج بترميز cp1256 الذي
# يجهل الإيموجي والكثير من المحارف — فينهار الخادم قبل الإقلاع.
import sys
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

"""
نقطة تشغيل النظام المركزية (Athena v6.0).

التشغيل الافتراضي (خادم الويب للوحة تحكم React):
    python main.py

وضع التطوير (إعادة تحميل تلقائية عند تعديل الكود — لا يُستخدم في الإنتاج):
    set ATHENA_DEV=1   (ويندوز)  ثم  python main.py

واجهة سطح المكتب القديمة (للتشخيص فقط):
    python main.py --ui
"""
import os
import sys
import uvicorn

if __name__ == "__main__":
    if "--ui" in sys.argv:
        print("==> تشغيل واجهة Tkinter (لوضع التشخيص)...")
        from ui.app import run
        run()
    else:
        dev_mode = os.getenv("ATHENA_DEV", "0") == "1"
        print("==> بدء تشغيل خادم Athena v6.0 (FastAPI)...")
        print("==> تأكد من تشغيل الواجهة الأمامية عبر 'npm run dev' في مجلد frontend.")
        if dev_mode:
            print("==> ⚠️ وضع التطوير مفعّل (reload).")
        # (v7.0) للنشر على سيرفر: ضع ATHENA_HOST=0.0.0.0 في .env ليُرى من الشبكة
        host = os.getenv("ATHENA_HOST", "0.0.0.0")
        port = int(os.getenv("ATHENA_PORT", "8000"))
        if host == "0.0.0.0":
            print(f"==> [NETWORK] وضع الخادم الشبكي: الواجهة متاحة على http://<IP-السيرفر>:{port}")
        # إصلاح أمني v6.0: reload معطّل افتراضياً (كان مفعّلاً دائماً)
        uvicorn.run("api.server:app", host=host, port=port, reload=dev_mode)