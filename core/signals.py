"""
محرّك الإشارات v6.0 — تفسير مشروط بنظام السوق (Regime-Aware).

الإشارة الموحّدة:
  +1  صعود  (أخضر ▲) /  -1  هبوط  (أحمر ▼) /  0  محايد (برتقالي ●)

الإصلاح المنهجي الجوهري في هذه النسخة:
  النسخة السابقة فسّرت RSI/Stochastic/MFI دائماً كارتداد (تشبّع شرائي = هبوط)
  بينما EMA/MACD/ADX تتبّع الاتجاه — تضارب أنظمة يجعل مؤشرات الزخم تصوّت
  ضد الترند القوي باستمرار (RSI يبقى فوق 70 طويلاً في الصعود القوي).

  الحل: تحديد نظام السوق أولاً عبر ADX:
    - نظام ترند (ADX ≥ 25): التشبّع الشرائي مع +DI غالب = تأكيد قوة
      الاتجاه (إشارة مع الترند)، والعكس صحيحاً للهبوط.
    - نظام تذبذب (ADX < 25): التفسير الكلاسيكي الارتدادي يبقى صالحاً.

ملاحظة منهجية: هذه قراءة آلية للمؤشرات الفنية، ليست توصية تداول.
"""
import numpy as np
import pandas as pd

from core import indicators as ind

BULL, BEAR, NEUTRAL = 1, -1, 0

ADX_TREND_THRESHOLD = 25.0   # حدّ التمييز بين نظامي الترند والتذبذب

# أوزان أهمية المؤشرات في الدمج (قابلة للمعايرة عبر Walk-Forward — انظر UPGRADE_NOTES)
WEIGHTS = {
    "EMA200": 2.0, "EMA20/50": 1.5, "MACD": 1.5, "ADX": 1.0,
    "RSI": 1.5, "Stochastic": 1.0,
    "Bollinger": 1.0, "ATR": 0.0,        # ATR إعلامي فقط (لا اتجاه)
    "Volume": 0.5, "MFI": 1.0,
}

NEUTRAL_BAND = 0.15  # عتبة الحياد للنتيجة المطبّعة


def _last(series):
    s = series.dropna()
    return float(s.iloc[-1]) if len(s) else np.nan


def _detect_regime(adx_v: float, pdi: float, mdi: float) -> dict:
    """يحدد النظام: trend_up / trend_down / range."""
    if not np.isnan(adx_v) and adx_v >= ADX_TREND_THRESHOLD:
        if pdi > mdi:
            return {"mode": "trend", "dir": BULL, "label": "ترند صاعد"}
        return {"mode": "trend", "dir": BEAR, "label": "ترند هابط"}
    return {"mode": "range", "dir": NEUTRAL, "label": "تذبذب عرضي"}


def _overbought_oversold(value, ob, os_, regime):
    """
    تفسير مؤشر زخم محصور (RSI/Stoch/MFI) حسب النظام:
      - تذبذب: تشبّع شرائي ▼ / بيعي ▲ (ارتداد كلاسيكي).
      - ترند صاعد: تشبّع شرائي = زخم مؤكِّد ▲، والبيعي = تراجع تصحيحي (فرصة) ▲.
      - ترند هابط: معكوس.
    """
    if np.isnan(value):
        return NEUTRAL, "بيانات غير كافية"
    if regime["mode"] == "range":
        if value > ob:
            return BEAR, "تشبّع شرائي (نظام تذبذب — ارتداد محتمل)"
        if value < os_:
            return BULL, "تشبّع بيعي (نظام تذبذب — ارتداد محتمل)"
        return NEUTRAL, "محايد"
    # نظام ترند
    if regime["dir"] == BULL:
        if value > ob:
            return BULL, "زخم قوي يؤكّد الترند الصاعد"
        if value < os_:
            return BULL, "تصحيح داخل ترند صاعد (فرصة شراء)"
        return (BULL if value >= 50 else NEUTRAL), "زخم مع الترند" if value >= 50 else "زخم متراجع"
    else:
        if value < os_:
            return BEAR, "زخم قوي يؤكّد الترند الهابط"
        if value > ob:
            return BEAR, "تصحيح داخل ترند هابط (فرصة بيع)"
        return (BEAR if value <= 50 else NEUTRAL), "زخم مع الترند" if value <= 50 else "زخم متراجع"


def evaluate(df: pd.DataFrame) -> dict:
    """
    يحسب المؤشرات ويعيد:
      {regime, indicators: [...], combined: {signal, score, bull, bear, neutral}}
    """
    if df is None or len(df) < 30:
        return {"regime": {"mode": "unknown", "label": "بيانات غير كافية"},
                "indicators": [], "combined":
                {"signal": NEUTRAL, "score": 0, "bull": 0, "bear": 0, "neutral": 0}}

    close = df["close"]
    rows = []

    # ---------- النظام أولاً (ADX) ----------
    a = ind.adx(df)
    adx_v, pdi, mdi = _last(a["adx"]), _last(a["plus_di"]), _last(a["minus_di"])
    regime = _detect_regime(adx_v, pdi, mdi)

    # ---------- الاتجاه ----------
    e20, e50, e200 = _last(ind.ema(close, 20)), _last(ind.ema(close, 50)), _last(ind.ema(close, 200))
    price = _last(close)
    rows.append(_sig("EMA200", BULL if price > e200 else BEAR if price < e200 else NEUTRAL,
                     e200, f"السعر {'فوق' if price > e200 else 'تحت'} EMA200"))
    if not np.isnan(e20) and not np.isnan(e50):
        rows.append(_sig("EMA20/50", BULL if e20 > e50 else BEAR if e20 < e50 else NEUTRAL,
                         e20, "تقاطع المتوسطات القصيرة"))

    m = ind.macd(close)
    macd_v, sig_v = _last(m["macd"]), _last(m["signal"])
    hist_recent = m["hist"].dropna().tail(3).mean()
    if macd_v > sig_v and hist_recent > 0:
        macd_sig, mnote = BULL, "MACD فوق الإشارة والزخم موجب"
    elif macd_v < sig_v and hist_recent < 0:
        macd_sig, mnote = BEAR, "MACD تحت الإشارة والزخم سالب"
    else:
        macd_sig = BULL if hist_recent > 0 else BEAR if hist_recent < 0 else NEUTRAL
        mnote = "زخم غير مؤكّد — حسب متوسط الهيستوغرام"
    rows.append(_sig("MACD", macd_sig, macd_v, mnote))

    if regime["mode"] == "trend":
        rows.append(_sig("ADX", regime["dir"], adx_v, f"اتجاه قوي (ADX={adx_v:.0f}) — {regime['label']}"))
    else:
        rows.append(_sig("ADX", NEUTRAL, adx_v, f"اتجاه ضعيف (ADX={adx_v:.0f}) — نظام تذبذب"))

    # ---------- الزخم (مشروط بالنظام) ----------
    r = _last(ind.rsi(close))
    rsi_sig, note = _overbought_oversold(r, 70, 30, regime)
    rows.append(_sig("RSI", rsi_sig, r, note))

    st = ind.stochastic(df)
    k, d = _last(st["k"]), _last(st["d"])
    if not np.isnan(k) and not np.isnan(d):
        stoch_sig, note = _overbought_oversold(k, 80, 20, regime)
        if stoch_sig == NEUTRAL and regime["mode"] == "range":
            stoch_sig = BULL if k > d else BEAR if k < d else NEUTRAL
            note = "تقاطع %K/%D"
        rows.append(_sig("Stochastic", stoch_sig, k, note))

    # ---------- التذبذب ----------
    bb = ind.bollinger(close)
    upper, lower, width = _last(bb["upper"]), _last(bb["lower"]), _last(bb["width"])
    width_series = bb["width"].dropna()
    squeeze = (len(width_series) > 20 and
               width < width_series.tail(60).quantile(0.2))
    if regime["mode"] == "trend":
        # في الترند: ملامسة الباند مع الاتجاه = ركوب الباند (تأكيد)، لا انعكاس
        if price >= upper and regime["dir"] == BULL:
            bb_sig, note = BULL, "ركوب الباند العلوي (ترند صاعد قوي)"
        elif price <= lower and regime["dir"] == BEAR:
            bb_sig, note = BEAR, "ركوب الباند السفلي (ترند هابط قوي)"
        else:
            bb_sig, note = NEUTRAL, "داخل الباند"
    else:
        if price >= upper:
            bb_sig, note = BEAR, "ملامسة الباند العلوي (تذبذب — ارتداد)"
        elif price <= lower:
            bb_sig, note = BULL, "ملامسة الباند السفلي (تذبذب — ارتداد)"
        else:
            bb_sig, note = NEUTRAL, ("انضغاط (سكويز) — حركة قادمة" if squeeze else "داخل الباند")
    rows.append(_sig("Bollinger", bb_sig, width, note))

    atr_v = _last(ind.atr(df))
    rows.append(_sig("ATR", NEUTRAL, atr_v, "تقلّب (لتحديد الأهداف/الوقف)"))

    # ---------- الحجم ----------
    # تنبيه منهجي: tick_volume في الفوركس = عدد التغيرات السعرية لدى الوسيط،
    # وليس حجم تداول حقيقي — يُستخدم كمؤشر نشاط نسبي فقط بوزن منخفض.
    vol = _last(df["tick_volume"])
    vsma = _last(ind.volume_sma(df))
    if not np.isnan(vsma) and vsma > 0:
        high_vol = vol > 1.5 * vsma
        vol_sig = (regime["dir"] if (high_vol and regime["mode"] == "trend") else NEUTRAL)
        note = "نشاط مرتفع يدعم الترند" if (high_vol and regime["mode"] == "trend") \
            else "نشاط مرتفع (بلا اتجاه واضح)" if high_vol else "نشاط اعتيادي"
        rows.append(_sig("Volume", vol_sig, vol, note))

    mfi_v = _last(ind.mfi(df))
    mfi_sig, note = _overbought_oversold(mfi_v, 80, 20, regime)
    rows.append(_sig("MFI", mfi_sig, mfi_v, note))

    combined = _combine(rows)
    return {"regime": regime, "indicators": rows, "combined": combined}


def _sig(name, signal, value, note):
    return {"name": name, "signal": int(signal),
            "value": None if value is None or (isinstance(value, float) and np.isnan(value)) else round(float(value), 4),
            "note": note}


def _combine(rows: list) -> dict:
    """تصويت مُرجّح: مجموع (إشارة × وزن) ثم تطبيع إلى إشارة كلية."""
    score = 0.0
    total_w = 0.0
    bull = bear = neutral = 0
    for r in rows:
        w = WEIGHTS.get(r["name"], 1.0)
        score += r["signal"] * w
        total_w += w if w > 0 else 0
        if r["signal"] > 0:
            bull += 1
        elif r["signal"] < 0:
            bear += 1
        else:
            neutral += 1

    norm = score / total_w if total_w else 0.0   # في [-1, 1]
    if norm >= NEUTRAL_BAND:
        overall = BULL
    elif norm <= -NEUTRAL_BAND:
        overall = BEAR
    else:
        overall = NEUTRAL
    return {"signal": overall, "score": round(norm, 3),
            "bull": bull, "bear": bear, "neutral": neutral}
