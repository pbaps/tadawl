"""
محرّك المؤشرات — معادلات نقية على pandas/numpy (بلا مكتبات خارجية).

كل دالة تأخذ DataFrame فيه (open, high, low, close, tick_volume) وتعيد سلسلة
أو DataFrame بنفس الفهرس. المعادلات تتبع التعريفات القياسية:

  الاتجاه : EMA(20/50/200), MACD(12,26,9), ADX(14)
  الزخم   : RSI(14), Stochastic(14,3,3)
  التذبذب : Bollinger(20,2), ATR(14)
  الحجم   : Volume + MFI(14)
  دعم/مقاومة: Fibonacci retracement, Pivot Points (كلاسيكي)
"""
import numpy as np
import pandas as pd


# ----------------------------- الاتجاه -----------------------------
def ema(close: pd.Series, period: int) -> pd.Series:
    return close.ewm(span=period, adjust=False).mean()


def macd(close: pd.Series, fast=12, slow=26, signal=9) -> pd.DataFrame:
    macd_line = ema(close, fast) - ema(close, slow)
    signal_line = macd_line.ewm(span=signal, adjust=False).mean()
    hist = macd_line - signal_line
    return pd.DataFrame({"macd": macd_line, "signal": signal_line, "hist": hist})


def _wilder_rma(series: pd.Series, period: int) -> pd.Series:
    """
    تنعيم وايلدر القياسي (يُستخدم في ADX و ATR و RSI).

    إصلاح v6.0: النسخة السابقة استخدمت ewm من أول قيمة، فاختلفت القيم
    المبكرة عن المرجع العالمي (Wilder/TA-Lib). المعيار الصحيح: البذرة =
    متوسط بسيط (SMA) لأول `period` قيمة، ثم التنعيم التكراري
    RMA[i] = RMA[i-1] + (x[i] - RMA[i-1]) / period.
    تحققنا من المطابقة على سلسلة وايلدر المرجعية (RSI≈70.46).
    """
    values = series.to_numpy(dtype=float)
    out = np.full(len(values), np.nan)

    start = 0
    while start < len(values) and np.isnan(values[start]):
        start += 1
    if len(values) - start < period:
        return pd.Series(out, index=series.index)

    seed_end = start + period
    out[seed_end - 1] = np.nanmean(values[start:seed_end])
    alpha = 1.0 / period
    prev = out[seed_end - 1]
    for i in range(seed_end, len(values)):
        v = values[i]
        if np.isnan(v):
            v = prev  # قيمة مفقودة نادرة — نحملها للأمام بدل كسر السلسلة
        prev = prev + alpha * (v - prev)
        out[i] = prev
    return pd.Series(out, index=series.index)


def adx(df: pd.DataFrame, period=14) -> pd.DataFrame:
    high, low, close = df["high"], df["low"], df["close"]
    up = high.diff()
    down = -low.diff()
    plus_dm = np.where((up > down) & (up > 0), up, 0.0)
    minus_dm = np.where((down > up) & (down > 0), down, 0.0)

    tr = _true_range(high, low, close)
    atr = _wilder_rma(tr, period)
    plus_di = 100 * _wilder_rma(pd.Series(plus_dm, index=df.index), period) / atr
    minus_di = 100 * _wilder_rma(pd.Series(minus_dm, index=df.index), period) / atr
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    adx_val = _wilder_rma(dx.fillna(0), period)
    return pd.DataFrame({"adx": adx_val, "plus_di": plus_di, "minus_di": minus_di})


# ----------------------------- الزخم -----------------------------
def rsi(close: pd.Series, period=14) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = -delta.clip(upper=0)
    avg_gain = _wilder_rma(gain, period)
    avg_loss = _wilder_rma(loss, period)
    rs = avg_gain / avg_loss.replace(0, np.nan)
    out = 100 - (100 / (1 + rs))
    # إصلاح v6.0: fillna(100) القديمة كانت تملأ فترة الإحماء بـ 100 (مضلّل).
    # الآن: لا خسائر إطلاقاً → 100، سوق مسطح تماماً → 50، والإحماء يبقى NaN.
    out[(avg_loss == 0) & (avg_gain > 0)] = 100.0
    out[(avg_loss == 0) & (avg_gain == 0)] = 50.0
    return out


def stochastic(df: pd.DataFrame, k=14, d=3, smooth=3) -> pd.DataFrame:
    low_min = df["low"].rolling(k).min()
    high_max = df["high"].rolling(k).max()
    fast_k = 100 * (df["close"] - low_min) / (high_max - low_min).replace(0, np.nan)
    slow_k = fast_k.rolling(smooth).mean()
    slow_d = slow_k.rolling(d).mean()
    return pd.DataFrame({"k": slow_k, "d": slow_d})


# ----------------------------- التذبذب -----------------------------
def bollinger(close: pd.Series, period=20, mult=2.0) -> pd.DataFrame:
    mid = close.rolling(period).mean()
    std = close.rolling(period).std(ddof=0)
    upper = mid + mult * std
    lower = mid - mult * std
    width = (upper - lower) / mid.replace(0, np.nan)   # عرض الباند (للسكويز)
    return pd.DataFrame({"mid": mid, "upper": upper, "lower": lower, "width": width})


def _true_range(high, low, close) -> pd.Series:
    prev_close = close.shift(1)
    tr = pd.concat([(high - low),
                    (high - prev_close).abs(),
                    (low - prev_close).abs()], axis=1).max(axis=1)
    return tr


def atr(df: pd.DataFrame, period=14) -> pd.Series:
    tr = _true_range(df["high"], df["low"], df["close"])
    return _wilder_rma(tr, period)


# ----------------------------- الحجم -----------------------------
def mfi(df: pd.DataFrame, period=14) -> pd.Series:
    tp = (df["high"] + df["low"] + df["close"]) / 3
    rmf = tp * df["tick_volume"]
    pos = rmf.where(tp > tp.shift(1), 0.0)
    neg = rmf.where(tp < tp.shift(1), 0.0)
    pos_sum = pos.rolling(period).sum()
    neg_sum = neg.rolling(period).sum()
    ratio = pos_sum / neg_sum.replace(0, np.nan)
    return (100 - 100 / (1 + ratio)).fillna(50)


def volume_sma(df: pd.DataFrame, period=20) -> pd.Series:
    return df["tick_volume"].rolling(period).mean()


# ------------------------ دعم/مقاومة ------------------------
def fib_retracement(df: pd.DataFrame, lookback=100) -> dict:
    """مستويات فيبوناتشي على آخر nنطاق سعري (أعلى/أدنى)."""
    window = df.tail(lookback)
    hi, lo = window["high"].max(), window["low"].min()
    diff = hi - lo
    levels = {
        "0.0": hi, "0.236": hi - 0.236 * diff, "0.382": hi - 0.382 * diff,
        "0.5": hi - 0.5 * diff, "0.618": hi - 0.618 * diff,
        "0.786": hi - 0.786 * diff, "1.0": lo,
    }
    return {"high": hi, "low": lo, "levels": levels}


def pivot_points(df: pd.DataFrame) -> dict:
    """نقاط بيفوت كلاسيكية بناءً على آخر شمعة مكتملة (الشمعة قبل الأخيرة)."""
    if len(df) < 2:
        return {}
    prev = df.iloc[-2]
    h, l, c = prev["high"], prev["low"], prev["close"]
    p = (h + l + c) / 3
    return {
        "P": p,
        "R1": 2 * p - l, "S1": 2 * p - h,
        "R2": p + (h - l), "S2": p - (h - l),
        "R3": h + 2 * (p - l), "S3": l - 2 * (h - p),
    }


def compute_all(df: pd.DataFrame) -> dict:
    """يحسب كل المؤشرات دفعةً ويعيدها في قاموس واحد."""
    close = df["close"]
    out = {
        "ema20": ema(close, 20), "ema50": ema(close, 50), "ema200": ema(close, 200),
        "macd": macd(close), "adx": adx(df),
        "rsi": rsi(close), "stoch": stochastic(df),
        "boll": bollinger(close), "atr": atr(df),
        "mfi": mfi(df), "vol_sma": volume_sma(df),
        "fib": fib_retracement(df), "pivot": pivot_points(df),
    }
    return out
