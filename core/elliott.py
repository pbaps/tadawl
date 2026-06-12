"""
مدرسة موجات إليوت — تقدير احتمالي (ليس قاطعاً).

تنبيه صريح ومهم: عدّ موجات إليوت ذاتيّ بطبيعته، وأتمتته الكاملة غير موثوقة
علمياً. لذلك لا نُعطي "عدّاً نهائياً" بل **تلميحاً احتمالياً** بوزن منخفض جداً
في القرار. المنهج هنا مبسّط عمداً:

  - نكشف نقاط التأرجح (نفس فكرة الهارمونيك/ICT).
  - ننظر لآخر 5-6 تمايلات: هل تشبه دافعة صاعدة (5 موجات) أم هابطة؟
  - نتحقّق من بعض قواعد إليوت الأساسية (الموجة 2 لا تتجاوز بداية 1،
    الموجة 3 ليست الأقصر) كفلتر جودة فقط.
  - نُخرج إشارة باتجاه الموجة الدافعة المُقدّرة، بثقة منخفضة.

النتيجة دائماً "احتمال"، والوزن في محرّك القرار منخفض (0.3) عمداً.
"""
import numpy as np
import pandas as pd

BULL, BEAR, NEUTRAL = 1, -1, 0


def _swings(df, pct=0.012):
    """نقاط تأرّج بسيطة بالإغلاق (مشابهة لمحرّك الهارمونيك)."""
    closes = df["close"].values
    n = len(closes)
    if n < 6:
        return []
    piv = []
    ext_i, ext_p, direction = 0, closes[0], 0
    seeded = False
    for i in range(1, n):
        p = closes[i]
        if direction >= 0:
            if p > ext_p:
                ext_p, ext_i = p, i
            elif p <= ext_p * (1 - pct):
                if not seeded:
                    piv.append((0, closes[0], "L")); seeded = True
                piv.append((ext_i, ext_p, "H")); direction = -1; ext_p, ext_i = p, i
        if direction <= 0:
            if p < ext_p:
                ext_p, ext_i = p, i
            elif p >= ext_p * (1 + pct):
                if not seeded:
                    piv.append((0, closes[0], "H")); seeded = True
                piv.append((ext_i, ext_p, "L")); direction = 1; ext_p, ext_i = p, i
    piv.append((ext_i, ext_p, "H" if direction >= 0 else "L"))
    # تنظيف التكرار
    out = []
    for p in piv:
        if out and out[-1][2] == p[2]:
            if (p[2] == "H" and p[1] > out[-1][1]) or (p[2] == "L" and p[1] < out[-1][1]):
                out[-1] = p
        else:
            out.append(p)
    return out


def _impulse_score(points):
    """
    يقيس مدى شبه آخر 6 نقاط بموجة دافعة (5 موجات).
    points: قائمة أسعار آخر 6 نقاط تأرّج (P0..P5).
    يعيد (direction, quality) حيث quality ∈ [0,1].
    """
    if len(points) < 6:
        return NEUTRAL, 0.0
    p0, p1, p2, p3, p4, p5 = points[-6:]

    # دافعة صاعدة متوقّعة: p0<p1>p2<p3>p4<p5 مع تصاعد عام
    up_shape = p1 > p0 and p2 < p1 and p3 > p2 and p4 < p3 and p5 > p4
    dn_shape = p1 < p0 and p2 > p1 and p3 < p2 and p4 > p3 and p5 < p4

    if not up_shape and not dn_shape:
        return NEUTRAL, 0.0

    # موجات: 1=p0→p1, 3=p2→p3, 5=p4→p5
    w1 = abs(p1 - p0); w3 = abs(p3 - p2); w5 = abs(p5 - p4)
    # قاعدة: الموجة 3 ليست الأقصر بين 1،3،5
    rule3 = not (w3 < w1 and w3 < w5)
    # قاعدة: الموجة 2 لا تُرجع كامل الموجة 1 (التصحيح جزئي)
    if up_shape:
        rule2 = p2 > p0
        direction = BULL
    else:
        rule2 = p2 < p0
        direction = BEAR

    quality = (0.5 + 0.25 * rule3 + 0.25 * rule2)  # 0.5..1.0
    if not (rule3 and rule2):
        quality *= 0.6   # خصم إن خُرقت قاعدة
    return direction, round(quality, 3)


def detect(df: pd.DataFrame) -> dict:
    """
    تقدير احتمالي لاتجاه الموجة الدافعة.
    يعيد {signal, score, note, confidence} — الثقة منخفضة دائماً (احتمالي).
    """
    if df is None or len(df) < 30:
        return {"signal": NEUTRAL, "score": 0.0,
                "note": "بيانات غير كافية", "confidence": 0.0}

    piv = _swings(df)
    if len(piv) < 6:
        return {"signal": NEUTRAL, "score": 0.0,
                "note": "تمايلات غير كافية لعدّ احتمالي", "confidence": 0.0}

    prices = [p[1] for p in piv[-6:]]
    direction, quality = _impulse_score(prices)
    if direction == NEUTRAL:
        return {"signal": NEUTRAL, "score": 0.0,
                "note": "لا نمط دافع واضح (احتمالي)", "confidence": 0.0}

    # نضرب الجودة في معامل تخفيف (إليوت احتمالي) → score منخفض
    score = round(direction * quality * 0.6, 3)
    label = "دافعة صاعدة محتملة" if direction > 0 else "دافعة هابطة محتملة"
    note = f"{label} (احتمالي، جودة {int(quality*100)}%)"
    return {"signal": direction, "score": score,
            "note": note, "confidence": round(quality * 0.6, 3)}


def signal_for(df, **kw) -> dict:
    """شكل الإشارة الذي يتوقّعه محرّك القرار."""
    # جلب الإطار الزمني إذا تم تمريره في المعاملات
    tf = kw.get("tf", "")
    
    # تعطيل الخوارزمية للفريمات اللحظية لتجنب الضوضاء السعرية (Market Noise)
    if tf in ["M1", "M5", "M15"]:
        return {
            "signal": NEUTRAL, 
            "score": 0.0, 
            "note": f"تجاهل إليوت (ضوضاء عالية على {tf})"
        }
        
    r = detect(df)
    return {"signal": r["signal"], "score": r["score"], "note": r["note"]}
