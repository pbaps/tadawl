# -*- coding: utf-8 -*-
"""
أداة تشخيص الثلاثيات — تكشف بالضبط أين تنقطع السلسلة.

التشغيل (والخادم يعمل في نافذة أخرى):
    venv\\Scripts\\activate
    python diagnose_triplets.py

سيطلب منك كلمة مرور admin ثم يطبع تقريراً مرحلياً.
"""
import sys
import getpass
import requests

BASE = "http://127.0.0.1:8000/api"


def main():
    print("=" * 60)
    print("🔬 تشخيص خط أنابيب الثلاثيات — Athena v6.0.1")
    print("=" * 60)

    # 0) الخادم حي؟
    try:
        h = requests.get(f"{BASE}/health", timeout=5).json()
    except Exception as e:
        print(f"❌ الخادم لا يستجيب على {BASE} — شغّل python main.py أولاً.\n   ({e})")
        sys.exit(1)
    print(f"[0] الخادم يعمل ✓   اتصال MT5 من جهة المكتبة: {'متاح' if h.get('mt5') else 'غير متاح ❌'}")
    if not h.get("mt5"):
        print("    ← مكتبة MetaTrader5 لم تُحمَّل في الخادم. توقف هنا وأخبرني.")
        sys.exit(1)

    # 1) تسجيل الدخول — يمكن تمرير كلمة المرور كوسيط:
    #    python diagnose_triplets.py "Athena!Trade#2026"
    if len(sys.argv) > 1:
        pw = sys.argv[1]
    else:
        pw = getpass.getpass("كلمة مرور admin (الكتابة مخفية تماماً — اكتب ثم Enter): ")
    r = requests.post(f"{BASE}/auth/login", json={"username": "admin", "password": pw})
    if r.status_code != 200:
        print(f"❌ فشل الدخول: {r.json().get('detail', r.status_code)}")
        sys.exit(1)
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    print("[1] تسجيل الدخول ✓")

    # 2) كم رمزاً يرى النظام في Market Watch؟
    d = requests.get(f"{BASE}/diagnostics", headers=headers, timeout=30).json()
    mt5d = d.get("mt5", {})
    n_syms = mt5d.get("symbol_count", 0)
    print(f"[2] الرموز الظاهرة في Market Watch: {n_syms}   (عينة: {mt5d.get('sample')})")
    if n_syms < 15:
        print("    ⚠️ العدد قليل جداً! في MT5: كليك يمين داخل Market Watch ← Show All")
        print("       (أو Ctrl+Shift+H) ثم أعد تشغيل هذا التشخيص.")

    # 3) توليد بشروط مخففة جداً + إطار H1 (تاريخه متوفر دائماً)
    for tf in ("H1", "D1"):
        print(f"\n[3] تجربة التوليد على {tf} بعتبة 0.30 ...")
        body = {"timeframe": tf, "bars": 300, "top_n": 60,
                "threshold": 0.30, "primary": "spearman", "debug": True}
        r = requests.post(f"{BASE}/triplets", json=body, headers=headers, timeout=300)
        if r.status_code != 200:
            print(f"    ❌ خطأ {r.status_code}: {r.text[:200]}")
            continue
        data = r.json()
        assets = data.get("assets", [])
        trips = data.get("triplets", [])
        print(f"    أصول اجتازت قياس التقلب: {len(assets)}")
        fd = data.get("frame_debug")
        if fd and fd.get("columns"):
            print(f"    🔬 تشريح الإطار (اتحاد {fd['union_rows']} طابعاً):")
            cols = sorted(fd["columns"].items(), key=lambda kv: -kv[1]["rows"])
            for name, c in cols[:12]:
                mark = "✓" if c["kept"] else "✗ مستبعد"
                print(f"       {mark} {name:<12} rows={c['rows']:<5} "
                      f"{c['from']} ← {c['to']}  دقائق الشموع={c['minute_offsets']}")
            if len(cols) > 12:
                print(f"       ... و{len(cols)-12} أعمدة أخرى")
        if "frame_rows" in data:
            warn = "   ⚠️ قليل جداً — تنافر جلسات!" if data["frame_rows"] < 60 else ""
            print(f"    📐 الإطار المشترك: {data['frame_rows']} صفاً × {data['frame_cols']} أصلاً{warn}")
        for a in assets[:5]:
            print(f"      • {a.get('symbol'):<12} شموع={a.get('bars')}  تقلب={a.get('volatility')}")
        print(f"    ثلاثيات مولّدة: {len(trips)}")
        if trips:
            t = trips[0]
            print(f"      🏆 الأفضل: {t['symbol_a']}/{t['symbol_b']}/{t['symbol_c']}  "
                  f"CI={t['ci']}  استقرار={t.get('corr_stability')}  valid={t['valid']}")
            print("\n✅ النظام يعمل! ارفع العتبة تدريجياً في الواجهة (0.4 ثم 0.5).")
            return
        if len(assets) < 3:
            print("    🔎 التشخيص: المشكلة في *البيانات* لا في الارتباط —")
            print("       أقل من 3 أصول لديها 20 شمعة فأكثر. الحلول:")
            print("       أ) Market Watch ← Show All (إن لم تفعل).")
            print("       ب) افتح في MT5 رسوماً بيانية لعدة رموز (EURUSD, XAUUSD, GBPUSD...)")
            print("          على نفس الإطار واتركها ثواني لتنزيل التاريخ من الوسيط.")
            print("       ج) أعد التشخيص.")
        else:
            print("    🔎 التشخيص: البيانات سليمة لكن لا مثلث ارتباط كاملاً فوق 0.30 —")
            print("       غير معتاد. جرّب bars=500 أو أخبرني بأسماء الأصول أعلاه.")

    print("\nانسخ هذا التقرير كاملاً وأرسله لي إن لم تظهر ثلاثيات.")


if __name__ == "__main__":
    main()
