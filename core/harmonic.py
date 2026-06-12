"""
مدرسة الهارمونيك — كشف الأنماط التوافقية عبر نسب فيبوناتشي.
(محدثة لتعمل ديناميكياً مع مؤشر ATR لتصفية الضوضاء)
"""
import numpy as np
import pandas as pd

BULL, BEAR, NEUTRAL = 1, -1, 0

# تعريف الأنماط
PATTERNS = {
    "Gartley": {"AB_XA": 0.618, "BC_AB": (0.382, 0.886), "CD_BC": (1.13, 1.618), "AD_XA": 0.786},
    "Bat": {"AB_XA": (0.382, 0.50), "BC_AB": (0.382, 0.886), "CD_BC": (1.618, 2.618), "AD_XA": 0.886},
    "Butterfly": {"AB_XA": 0.786, "BC_AB": (0.382, 0.886), "CD_BC": (1.618, 2.618), "AD_XA": (1.27, 1.618)},
    "Crab": {"AB_XA": (0.382, 0.618), "BC_AB": (0.382, 0.886), "CD_BC": (2.618, 3.618), "AD_XA": 1.618},
}
TOLERANCE = 0.12

def zigzag(df: pd.DataFrame, atr_multiplier: float = 1.5) -> list:
    """
    يكشف نقاط التأرجح ديناميكياً باستخدام ATR للتكيف مع ضوضاء السوق.
    """
    closes = df["close"].values
    highs = df["high"].values
    lows = df["low"].values
    n = len(closes)
    if n < 5:
        return []

    # حساب ATR بسيط (14 فترة)
    tr = np.maximum(highs - lows, 
                    np.maximum(abs(highs - np.roll(closes, 1)), 
                               abs(lows - np.roll(closes, 1))))
    tr[0] = highs[0] - lows[0]
    atr = pd.Series(tr).rolling(14, min_periods=1).mean().values

    pivots = []
    ext_idx = 0
    ext_price = closes[0]
    direction = 0  # +1 صاعد، -1 هابط
    seeded = False

    for i in range(1, n):
        price = closes[i]
        
        # التذبذب الديناميكي المسموح به
        threshold = atr[i] * atr_multiplier
        if threshold == 0:
            threshold = price * 0.001

        if direction >= 0:
            if price > ext_price:
                ext_price, ext_idx = price, i
            elif price <= ext_price - threshold:
                if not seeded:
                    pivots.append((0, closes[0], "L"))
                    seeded = True
                pivots.append((ext_idx, ext_price, "H"))
                direction = -1
                ext_price, ext_idx = price, i
                
        if direction <= 0:
            if price < ext_price:
                ext_price, ext_idx = price, i
            elif price >= ext_price + threshold:
                if not seeded:
                    pivots.append((0, closes[0], "H"))
                    seeded = True
                pivots.append((ext_idx, ext_price, "L"))
                direction = 1
                ext_price, ext_idx = price, i

    pivots.append((ext_idx, ext_price, "H" if direction >= 0 else "L"))

    # تنظيف التكرار
    cleaned = []
    for p in pivots:
        if cleaned and cleaned[-1][2] == p[2]:
            if (p[2] == "H" and p[1] > cleaned[-1][1]) or \
               (p[2] == "L" and p[1] < cleaned[-1][1]):
                cleaned[-1] = p
        else:
            cleaned.append(p)
    return cleaned

def _ratio_ok(value, spec):
    if isinstance(spec, tuple):
        lo, hi = spec
        return lo * (1 - TOLERANCE) <= value <= hi * (1 + TOLERANCE)
    return abs(value - spec) <= spec * TOLERANCE + 0.02

def _match_pattern(X, A, B, C, D):
    XA = abs(A - X); AB = abs(B - A); BC = abs(C - B); CD = abs(D - C); AD = abs(D - A)
    if XA == 0 or AB == 0 or BC == 0:
        return None, 0.0
    ab_xa = AB / XA; bc_ab = BC / AB; cd_bc = CD / BC; ad_xa = AD / XA

    best, best_q = None, 0.0
    for name, spec in PATTERNS.items():
        ad_ok = _ratio_ok(ad_xa, spec["AD_XA"])
        checks = [
            _ratio_ok(ab_xa, spec["AB_XA"]),
            _ratio_ok(bc_ab, spec["BC_AB"]),
            _ratio_ok(cd_bc, spec["CD_BC"]),
            ad_ok,
        ]
        passed = sum(checks)
        q = passed / len(checks)
        if ad_ok and passed >= 3 and q > best_q:
            best, best_q = name, q
    return best, best_q

def detect(df: pd.DataFrame, tf: str = "") -> dict:
    """
    يتكيف معامل ATR بناءً على الإطار الزمني لتخفيف الضوضاء في الفريمات الصغيرة.
    """
    multiplier = 1.2 if tf in ["M1", "M5", "M15"] else 1.8
    
    pivots = zigzag(df, atr_multiplier=multiplier)
    if len(pivots) < 5:
        return {"signal": NEUTRAL, "score": 0.0, "pattern": None,
                "direction": None, "note": "لا تكفي نقاط التأرجح"}

    prices = [p[1] for p in pivots[-5:]]
    X, A, B, C, D = prices
    kinds = [p[2] for p in pivots[-5:]]

    name, quality = _match_pattern(X, A, B, C, D)
    if not name:
        return {"signal": NEUTRAL, "score": 0.0, "pattern": None,
                "direction": None, "note": "لا نمط مطابق"}

    if kinds[-1] == "L":
        signal, direction = BULL, "bullish"
    else:
        signal, direction = BEAR, "bearish"

    score = round(signal * quality, 3)
    note = f"نمط {name} ({'صاعد' if signal > 0 else 'هابط'}) جودة {int(quality*100)}%"
    return {"signal": signal, "score": score, "pattern": name,
            "direction": direction, "note": note}

def signal_for(df, **kw) -> dict:
    """الدالة المحدثة التي تستقبل الإطار الزمني tf وتتجاهل المتغيرات القديمة"""
    tf = kw.get("tf", "")
    res = detect(df, tf=tf)
    return {"signal": res["signal"], "score": res["score"],
            "pattern": res["pattern"], "note": res["note"]}