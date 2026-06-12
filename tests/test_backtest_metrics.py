"""اختبارات محرك الباكتيست والمقاييس ومدير المخاطر."""
import numpy as np
import pandas as pd
import pytest

from core import backtest as bt
from core import metrics as mtx
from core.risk_manager import RiskManager, RiskLimits


def test_to_float_no_eval_safe():
    assert bt._to_float("3950-3960") is not None
    assert bt._to_float("100/0") is not None or bt._to_float("100/0") is None  # لا انهيار
    assert abs(bt._to_float("10*2") - 20.0) < 1e-9
    assert bt._to_float(None) is None


def _future(prices):
    return pd.DataFrame({
        "high": [p + 1 for p in prices],
        "low": [p - 1 for p in prices],
        "close": prices,
    })


def test_simulate_trade_entry_bar_excluded_from_management():
    """شمعة التفعيل لا تُدير الصفقة — الوقف لا يُضرب على شمعة الدخول نفسها."""
    # الشمعة 0 تلامس الدخول (100) وتلامس الوقف (99.5) في مداها،
    # لكن الإدارة تبدأ من الشمعة 1 الصاعدة → يجب ألا تنتهي الصفقة خاسرة فوراً
    future = _future([100, 103, 106, 110, 113, 116])
    res = bt.simulate_trade(future, "buy", entry=100.0, stop_loss=99.5,
                            targets={"TP1": 104.0, "TP2": 108.0, "TP3": 112.0},
                            atr14=1.0, commission_percent=0.0)
    assert res["activated"]
    assert res["exit_reason"] != "Stop Loss" or res["bars_to_exit"] > 0
    assert "TP1" in res["hit"]


def test_max_drawdown_known_curve():
    curve = np.array([100, 120, 90, 110, 80, 130], dtype=float)
    dd = mtx.max_drawdown(curve)
    assert dd["max_dd_value"] == 40.0           # 120 → 80
    assert abs(dd["max_dd_percent"] - 33.33) < 0.1


def test_profit_factor_and_expectancy():
    pnls = [100, -50, 200, -50]
    assert mtx.profit_factor(pnls) == 3.0
    exp = mtx.expectancy(pnls, risk_per_trade=50)
    assert exp["expectancy_value"] == 50.0
    assert exp["expectancy_r"] == 1.0


def test_sharpe_zero_variance():
    assert mtx.sharpe_ratio([10, 10, 10]) == 0.0


def test_monte_carlo_deterministic_seed():
    pnls = [50, -30, 80, -20, 60, -40, 70, -10]
    a = mtx.monte_carlo(pnls, runs=500, seed=7)
    b = mtx.monte_carlo(pnls, runs=500, seed=7)
    assert a == b
    assert 0 <= a["prob_dd_exceeds_limit"] <= 100


def test_risk_manager_correlation_adjustment():
    rm = RiskManager(initial_capital=10000,
                     limits=RiskLimits(max_open_risk_percent=3.0,
                                       max_risk_per_trade_percent=1.0))
    c1 = rm.can_open("XAUUSD", risk_amount=100)
    assert c1["allowed"]
    rm.register_open("XAUUSD", 100)
    # أصل مرتبط 0.9 — التعرض الفعلي 100×1.9=190 + 100 قائمة = 290 < 300 سقف
    c2 = rm.can_open("XAGUSD", risk_amount=100, corr_with_open=0.9)
    assert c2["allowed"]
    # نفس الأصل مرفوض
    assert not rm.can_open("XAUUSD", risk_amount=50)["allowed"]


def test_risk_manager_daily_kill_switch():
    rm = RiskManager(initial_capital=10000,
                     limits=RiskLimits(max_daily_loss_percent=2.0))
    rm.register_open("EURUSD", 100)
    rm.register_close("EURUSD", pnl=-250)   # خسارة 2.5% > حدّ 2%
    assert rm.kill_switch_active
    assert not rm.can_open("GBPUSD", 50)["allowed"]
