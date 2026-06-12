"""
محرّك مفاهيم ICT / SMC المتقدم.
"""
import numpy as np
import pandas as pd
from datetime import time

BULL, BEAR, NEUTRAL = 1, -1, 0

def _fractal_swings(df, left=3, right=3):
    """قمم/قيعان محلّية قوية."""
    highs, lows = df["high"].values, df["low"].values
    n = len(df)
    sw = []
    for i in range(left, n - right):
        wh, wl = highs[i - left:i + right + 1], lows[i - left:i + right + 1]
        if highs[i] == wh.max() and (wh == highs[i]).sum() == 1:
            sw.append((i, float(highs[i]), "H"))
        elif lows[i] == wl.min() and (wl == lows[i]).sum() == 1:
            sw.append((i, float(lows[i]), "L"))
    return sw

def liquidity_and_eq(df, max_items=4, eq_threshold=0.0005):
    """سيولة خارجية، صيد سيولة، و Equal Highs/Lows (EQH/EQL)."""
    sw = _fractal_swings(df)
    if not sw: return {"bsl": [], "ssl": [], "sweeps": [], "eqh_eql": []}
    
    highs = [(i, p) for i, p, k in sw if k == "H"]
    lows = [(i, p) for i, p, k in sw if k == "L"]
    price = float(df["close"].values[-1])
    last_h, last_l = float(df["high"].values[-1]), float(df["low"].values[-1])
    
    bsl = [{"level": p, "note": "BSL (سيولة شراء)"} for _, p in highs[-max_items:]]
    ssl = [{"level": p, "note": "SSL (سيولة بيع)"} for _, p in lows[-max_items:]]
    sweeps, eq = [], []
    
    # صيد السيولة (Wick Sweep)
    for _, p in highs[-3:]:
        if last_h > p and price < p:
            sweeps.append({"type": "bearish", "level": p, "note": "Turtle Soup / صيد BSL"})
    for _, p in lows[-3:]:
        if last_l < p and price > p:
            sweeps.append({"type": "bullish", "level": p, "note": "Turtle Soup / صيد SSL"})
            
    # EQH / EQL
    for i in range(len(highs)-1):
        if abs(highs[i][1] - highs[i+1][1]) / highs[i][1] < eq_threshold:
            eq.append({"type": "EQH", "level": highs[i][1], "note": "قمم متساوية (مغناطيس للسعر)"})
    for i in range(len(lows)-1):
        if abs(lows[i][1] - lows[i+1][1]) / lows[i][1] < eq_threshold:
            eq.append({"type": "EQL", "level": lows[i][1], "note": "قيعان متساوية (مغناطيس للسعر)"})
            
    return {"bsl": bsl, "ssl": ssl, "sweeps": sweeps, "eqh_eql": eq}

def fvg_and_bpr(df, lookback=60, max_items=5):
    """الفجوات العادلة (FVG) والأسعار المتوازنة (BPR)."""
    n = len(df)
    if n < 5: return {"fvg": [], "bpr": []}
    
    h, l, c = df["high"].values, df["low"].values, df["close"].values
    start = max(2, n - lookback)
    fvg = []
    
    for i in range(start, n):
        # FVG الصاعدة
        if l[i] > h[i - 2]:
            filled = bool((c[i + 1:] <= h[i-2]).any()) if i + 1 < n else False
            fvg.append({"type": "bullish", "index": i, "low": float(h[i-2]), "high": float(l[i]), "filled": filled})
        # FVG الهابطة
        elif h[i] < l[i - 2]:
            filled = bool((c[i + 1:] >= l[i-2]).any()) if i + 1 < n else False
            fvg.append({"type": "bearish", "index": i, "low": float(h[i]), "high": float(l[i-2]), "filled": filled})
    
    fvg_open = [g for g in fvg if not g["filled"]]
    fvg_open.sort(key=lambda x: -x["index"])
    return {"fvg": fvg_open[:max_items], "bpr": []} 

def kill_zones(df):
    """تحديد ما إذا كان الإغلاق الحالي ضمن مناطق السيولة (Killzones)."""
    try:
        last_time = pd.to_datetime(df["time"].iloc[-1])
        h = last_time.hour
        zone = "خارج النطاق"
        if 2 <= h < 5: zone = "Asian Killzone"
        elif 7 <= h < 10: zone = "London Killzone"
        elif 13 <= h < 16: zone = "New York Killzone (Silver Bullet)"
        return {"zone": zone}
    except:
         return {"zone": "غير متاح"}

def displacement(df):
    """قياس اندفاع الشمعة (Displacement) مقارنة بمتوسط الشموع."""
    if len(df) < 15: return {"signal": NEUTRAL, "note": "لا يوجد بيانات للاندفاع"}
    atr = (df["high"] - df["low"]).rolling(14).mean().iloc[-2]
    last_range = df["high"].iloc[-1] - df["low"].iloc[-1]
    body = abs(df["close"].iloc[-1] - df["open"].iloc[-1])
    
    if last_range > atr * 1.5 and body > (last_range * 0.7):
        if df["close"].iloc[-1] > df["open"].iloc[-1]:
            return {"signal": BULL, "note": "Displacement صاعد قوي (عنصر تأكيد)"}
        else:
            return {"signal": BEAR, "note": "Displacement هابط قوي (عنصر تأكيد)"}
    return {"signal": NEUTRAL, "note": "السعر في نطاق طبيعي"}

def structure_and_ob(df):
    """هيكل السوق (BOS/CHOCH) و Order Blocks مع استخراج Swing High/Low."""
    sw = _fractal_swings(df)
    if len(sw) < 4: return {"signal": NEUTRAL, "label": "—", "note": "هيكل غير كافٍ", "order_blocks": [], "swing_high": None, "swing_low": None}
    
    highs = [(i, p) for i, p, k in sw if k == "H"]
    lows = [(i, p) for i, p, k in sw if k == "L"]
    if len(highs) < 2 or len(lows) < 2: return {"signal": NEUTRAL, "label": "—", "note": "قمم/قيعان قليلة", "order_blocks": [], "swing_high": None, "swing_low": None}
    
    lh, ph = highs[-1][1], highs[-2][1]
    ll, pl = lows[-1][1], lows[-2][1]
    price = float(df["close"].values[-1])
    
    res = {"signal": NEUTRAL, "label": "متعادل", "note": "", "order_blocks": [], "swing_high": lh, "swing_low": ll}
    
    if lh > ph and ll > pl:
        res["signal"] = BULL
        res["label"] = "BOS صاعد" if price > lh else "هيكل صاعد"
    elif lh < ph and ll < pl:
        res["signal"] = BEAR
        res["label"] = "BOS هابط" if price < ll else "هيكل هابط"
    elif lh < ph and price > ph:
        res["signal"] = BULL
        res["label"] = "CHOCH صاعد"
    elif lh > ph and price < pl:
        res["signal"] = BEAR
        res["label"] = "CHOCH هابط"
        
    return res

def analyze(df: pd.DataFrame) -> dict:
    if df is None or len(df) < 20: return {"ok": False}
    liq = liquidity_and_eq(df)
    gaps = fvg_and_bpr(df)
    struct = structure_and_ob(df)
    disp = displacement(df)
    kz = kill_zones(df)
    
    return {
        "ok": True,
        "structure": struct,
        "fvg": gaps["fvg"],
        "liquidity": liq,
        "displacement": disp,
        "kill_zones": kz
    }