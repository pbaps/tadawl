"""اختبارات وحدات للمؤشرات — قيم مرجعية محسوبة يدوياً وخصائص رياضية معروفة."""
import numpy as np
import pandas as pd
import pytest

from core import indicators as ind


def _make_df(closes, highs=None, lows=None, vols=None):
    closes = pd.Series(closes, dtype=float)
    highs = pd.Series(highs if highs is not None else closes + 1.0, dtype=float)
    lows = pd.Series(lows if lows is not None else closes - 1.0, dtype=float)
    vols = pd.Series(vols if vols is not None else [100.0] * len(closes))
    return pd.DataFrame({"open": closes, "high": highs, "low": lows,
                         "close": closes, "tick_volume": vols})


def test_ema_constant_series():
    """EMA لسلسلة ثابتة = القيمة نفسها."""
    s = pd.Series([50.0] * 100)
    assert np.allclose(ind.ema(s, 20), 50.0)


def test_rsi_bounds_and_direction():
    """RSI محصور [0,100]؛ صعود متواصل → قرب 100، هبوط → قرب 0."""
    up = pd.Series(np.arange(1, 101, dtype=float))
    down = pd.Series(np.arange(100, 0, -1, dtype=float))
    rsi_up, rsi_down = ind.rsi(up), ind.rsi(down)
    assert rsi_up.max() <= 100 and rsi_down.min() >= 0
    assert rsi_up.iloc[-1] > 90
    assert rsi_down.iloc[-1] < 10


def test_rsi_wilder_reference():
    """قيمة مرجعية: سلسلة وايلدر الكلاسيكية (14 فترة)."""
    closes = [44.34, 44.09, 44.15, 43.61, 44.33, 44.83, 45.10, 45.42,
              45.84, 46.08, 45.89, 46.03, 45.61, 46.28, 46.28, 46.00,
              46.03, 46.41, 46.22, 45.64]
    r = ind.rsi(pd.Series(closes), 14)
    # المرجع المعروف لهذه السلسلة ≈ 70.46 عند الشمعة 14
    assert abs(r.iloc[14] - 70.46) < 1.0


def test_macd_zero_on_flat():
    s = pd.Series([100.0] * 60)
    m = ind.macd(s)
    assert np.allclose(m["macd"].iloc[-1], 0.0, atol=1e-9)
    assert np.allclose(m["hist"].iloc[-1], 0.0, atol=1e-9)


def test_bollinger_symmetry():
    rng = np.random.default_rng(0)
    s = pd.Series(100 + rng.normal(0, 1, 200).cumsum())
    bb = ind.bollinger(s)
    mid, up, lo = bb["mid"].iloc[-1], bb["upper"].iloc[-1], bb["lower"].iloc[-1]
    assert abs((up - mid) - (mid - lo)) < 1e-9


def test_atr_positive():
    df = _make_df(list(np.linspace(100, 120, 60)))
    assert ind.atr(df).dropna().iloc[-1] > 0


def test_stochastic_bounds():
    rng = np.random.default_rng(1)
    closes = 100 + rng.normal(0, 1, 100).cumsum()
    df = _make_df(closes, closes + abs(rng.normal(0, .5, 100)),
                  closes - abs(rng.normal(0, .5, 100)))
    st = ind.stochastic(df).dropna()
    assert (st["k"] >= -1e-9).all() and (st["k"] <= 100 + 1e-9).all()


def test_adx_strong_trend_detection():
    """ترند صاعد نظيف → ADX مرتفع و +DI > -DI."""
    closes = list(np.linspace(100, 200, 120))
    df = _make_df(closes, [c + 0.5 for c in closes], [c - 0.5 for c in closes])
    a = ind.adx(df).dropna()
    assert a["adx"].iloc[-1] > 25
    assert a["plus_di"].iloc[-1] > a["minus_di"].iloc[-1]


def test_pivot_points_classic():
    df = _make_df([10.0, 12.0, 11.0])  # الشمعة قبل الأخيرة: H=13, L=11, C=12
    pp = ind.pivot_points(df)
    assert abs(pp["P"] - 12.0) < 1e-9
    assert abs(pp["R1"] - (2 * 12 - 11)) < 1e-9
