"""
مدرسة ICT / SMC — مفاهيم المال الذكي (تقريب برمجي).
"""
import numpy as np
import pandas as pd

BULL, BEAR, NEUTRAL = 1, -1, 0

def _swings(df, left=2, right=2):
    """يكشف القمم والقيعان المحلّية (fractal)"""
    highs = df["high"].values
    lows = df["low"].values
    n = len(df)
    sw = [] 
    for i in range(left, n - right):
        window_h = highs[i - left:i + right + 1]
        window_l = lows[i - left:i + right + 1]
        if highs[i] == window_h.max() and (window_h == highs[i]).sum() == 1:
            sw.append((i, float(highs[i]), "H"))
        elif lows[i] == window_l.min() and (window_l == lows[i]).sum() == 1:
            sw.append((i, float(lows[i]), "L"))
    return sw

def market_structure(df):
    """
    يحلّل آخر هيكل سوق ويعيد (signal, note, sweep_bonus):
    يفرق بين الإغلاق بالجسم (BOS) والاختراق بالذيل (Sweep).
    """
    sw = _swings(df)
    if len(sw) < 4:
        return NEUTRAL, "هيكل غير كافٍ", 0.0

    highs = [(i, p) for i, p, k in sw if k == "H"]
    lows = [(i, p) for i, p, k in sw if k == "L"]
    if len(highs) < 2 or len(lows) < 2:
        return NEUTRAL, "قمم/قيعان غير كافية", 0.0

    last_h, prev_h = highs[-1][1], highs[-2][1]
    last_l, prev_l = lows[-1][1], lows[-2][1]
    
    close_price = df["close"].values[-1]
    high_price = df["high"].values[-1]
    low_price = df["low"].values[-1]

    higher_highs = last_h > prev_h
    higher_lows = last_l > prev_l
    lower_highs = last_h < prev_h
    lower_lows = last_l < prev_l

    # اتجاه صاعد: HH + HL
    if higher_highs and higher_lows:
        if close_price > last_h:
            return BULL, "BOS صاعد (إغلاق جسم)", 0.0
        elif high_price > last_h and close_price <= last_h:
            return BEAR, "صيد سيولة علوي (Wick Sweep)", 0.20
        return BULL, "هيكل صاعد (HH/HL)", 0.0

    # اتجاه هابط: LH + LL
    if lower_highs and lower_lows:
        if close_price < last_l:
            return BEAR, "BOS هابط (إغلاق جسم)", 0.0
        elif low_price < last_l and close_price >= last_l:
            return BULL, "صيد سيولة سفلي (Wick Sweep)", 0.20
        return BEAR, "هيكل هابط (LH/LL)", 0.0

    # تغيّر الطابع (CHOCH)
    if lower_highs:
        if close_price > prev_h:
            return BULL, "CHOCH صاعد (انعكاس محتمل)", 0.10
        elif high_price > prev_h and close_price <= prev_h:
            return BEAR, "فشل CHOCH وصيد سيولة", 0.20
            
    if higher_highs:
        if close_price < prev_l:
            return BEAR, "CHOCH هابط (انعكاس محتمل)", 0.10
        elif low_price < prev_l and close_price >= prev_l:
            return BULL, "فشل CHOCH وصيد سيولة", 0.20

    return NEUTRAL, "هيكل متعادل", 0.0

def last_fvg(df, lookback=30):
    """
    يكشف آخر فجوة قيمة عادلة (FVG) ضمن آخر lookback شمعة.
    """
    n = len(df)
    start = max(2, n - lookback)
    highs = df["high"].values
    lows = df["low"].values
    for i in range(n - 1, start - 1, -1):
        if lows[i] > highs[i - 2]:
            return BULL, "فجوة قيمة صاعدة (FVG)"
        if highs[i] < lows[i - 2]:
            return BEAR, "فجوة قيمة هابطة (FVG)"
    return NEUTRAL, "لا فجوة قيمة حديثة"

def detect(df: pd.DataFrame) -> dict:
    """
    يجمع مكوّنات ICT/SMC في إشارة موحّدة مع تطبيق مكافأة السيولة.
    """
    if df is None or len(df) < 20:
        return {"signal": NEUTRAL, "score": 0.0, "note": "بيانات غير كافية", "components": []}

    ms_sig, ms_note, sweep_bonus = market_structure(df)
    fvg_sig, fvg_note = last_fvg(df)

    components = [
        {"name": "هيكل السوق", "signal": ms_sig, "note": ms_note},
        {"name": "فجوة القيمة", "signal": fvg_sig, "note": fvg_note},
    ]

    base_score = (ms_sig * 2 + fvg_sig * 1) / 3.0
    
    if sweep_bonus > 0:
        score = base_score + (ms_sig * sweep_bonus)
    else:
        score = base_score
        
    score = max(min(score, 1.0), -1.0)

    if score >= 0.34:
        sig = BULL
    elif score <= -0.34:
        sig = BEAR
    else:
        sig = NEUTRAL
        
    note = f"{ms_note} · {fvg_note}"
    return {"signal": sig, "score": round(score, 3), "note": note, "components": components}

def signal_for(df, **kw) -> dict:
    """شكل الإشارة الذي يتوقّعه محرّك القرار."""
    r = detect(df)
    return {"signal": r["signal"], "score": r["score"], "note": r["note"]}