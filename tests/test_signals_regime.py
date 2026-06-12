"""اختبار المنطق المشروط بالنظام في محرك الإشارات."""
import numpy as np
import pandas as pd

from core import signals as sg


def _trend_df(n=250, slope=0.5, seed=0):
    rng = np.random.default_rng(seed)
    closes = 100 + slope * np.arange(n) + rng.normal(0, 0.3, n)
    return pd.DataFrame({
        "open": closes, "close": closes,
        "high": closes + 0.6, "low": closes - 0.6,
        "tick_volume": rng.integers(80, 120, n).astype(float),
    })


def test_strong_uptrend_not_sabotaged_by_rsi():
    """في الترند الصاعد القوي يجب ألا يصوّت RSI ضد الاتجاه (الإصلاح الجوهري)."""
    res = sg.evaluate(_trend_df())
    assert res["regime"]["mode"] == "trend"
    rsi_row = next(r for r in res["indicators"] if r["name"] == "RSI")
    assert rsi_row["signal"] >= 0          # لم يعد BEAR رغم التشبّع الشرائي
    assert res["combined"]["signal"] == 1  # القرار الكلي صعود


def test_neutral_on_insufficient_data():
    df = _trend_df(n=10)
    res = sg.evaluate(df)
    assert res["combined"]["signal"] == 0
