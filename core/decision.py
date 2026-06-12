"""
محرّك القرار المُجمّع — قرار واحد لكل مجموعة أطر عبر المدارس الثلاث المعتمدة.

المجموعتان (حسب المواصفات):
  المجموعة 1 (الكبيرة): MN1, W1, D1, H4   ← أوزان أعلى (أكثر موثوقية)
  المجموعة 2 (الصغيرة): H1, M15, M5, M1

المدارس الثلاث:
  indicators  — مبنية
  harmonic    — مبنية
  ict_smc     — مبنية
"""

GROUP1 = ["MN1", "W1", "D1", "H4"]
GROUP2 = ["H1", "M15", "M5", "M1"]

# أوزان الأطر داخل كل مجموعة (الأكبر أوثق)
TF_WEIGHT = {
    "MN1": 4.0, "W1": 3.0, "D1": 2.0, "H4": 1.0,
    "H1": 4.0, "M15": 3.0, "M5": 2.0, "M1": 1.0,
}

# أوزان المدارس في القرار النهائي (بعد إزالة إليوت)
SCHOOL_WEIGHT = {
    "ict_smc": 0.60,      # 60% (أولوية مطلقة لحركة السعر والسيولة)
    "indicators": 0.30,   # 30% (مؤشرات الزخم والاتجاه التابعة)
    "harmonic": 0.10,     # 10% (احتمالية النماذج)
}
SCHOOL_AR = {
    "indicators": "المؤشرات",
    "harmonic": "الهارمونيك",
    "ict_smc": "ICT / SMC",
}
SCHOOL_STATUS = {
    "indicators": "مبنية",
    "harmonic": "مبنية",
    "ict_smc": "مبنية",
}

BULL, BEAR, NEUTRAL = 1, -1, 0


def _aggregate_group(school_results: dict, group_tfs: list) -> dict:
    """
    يجمع نتيجة مدرسة واحدة داخل مجموعة أطر.
    """
    num = 0.0
    den = 0.0
    covered = 0
    for tf in group_tfs:
        res = school_results.get(tf)
        if not res:
            continue
        w = TF_WEIGHT.get(tf, 1.0)
        num += res.get("score", 0.0) * w
        den += w
        covered += 1
    if den == 0:
        return {"signal": NEUTRAL, "score": 0.0, "covered": 0}
    norm = num / den
    sig = BULL if norm >= 0.15 else BEAR if norm <= -0.15 else NEUTRAL
    return {"signal": sig, "score": round(norm, 3), "covered": covered}


def decide_group(schools: dict, group_tfs: list) -> dict:
    """
    قرار مجموعة واحدة عبر كل المدارس المتاحة.
    """
    num = 0.0
    den = 0.0
    per_school = []
    for name in ("indicators", "harmonic", "ict_smc"):
        sres = schools.get(name, {})
        agg = _aggregate_group(sres, group_tfs)
        w = SCHOOL_WEIGHT.get(name, 0.0)
        active = bool(sres) and agg["covered"] > 0
        if active:
            num += agg["score"] * w
            den += w
        per_school.append({
            "school": name, "status": SCHOOL_STATUS[name],
            "name_ar": SCHOOL_AR[name],
            "signal": agg["signal"] if active else NEUTRAL,
            "score": agg["score"] if active else 0.0,
            "covered": agg["covered"], "active": active,
            "weight": w,
        })

    if den == 0:
        return {"signal": NEUTRAL, "confidence": 0.0, "score": 0.0,
                "per_school": per_school}

    norm = num / den
    sig = BULL if norm >= 0.15 else BEAR if norm <= -0.15 else NEUTRAL
    confidence = min(abs(norm), 1.0)
    return {"signal": sig, "confidence": round(confidence, 3),
            "score": round(norm, 3), "per_school": per_school}


def decide_all(schools: dict) -> dict:
    """قرار المجموعتين معاً."""
    return {
        "group1": decide_group(schools, GROUP1),
        "group2": decide_group(schools, GROUP2),
    }