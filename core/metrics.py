"""
مقاييس الأداء المؤسسية (Performance Metrics) — جديد في v6.0.

كانت نتائج الاختبار الخلفي تقتصر على نسبة الربح وصافي الربح، وهذا غير كافٍ
احترافياً. هذه الوحدة تضيف:

  - Sharpe Ratio   : العائد المعدّل بالمخاطرة الكلية.
  - Sortino Ratio  : العائد المعدّل بمخاطرة الهبوط فقط.
  - Max Drawdown   : أعمق تراجع في منحنى رأس المال (قيمةً ونسبةً).
  - Profit Factor  : إجمالي الأرباح ÷ إجمالي الخسائر.
  - Expectancy     : متوسط الربح المتوقع لكل صفقة (بالقيمة وبوحدة R).
  - Monte Carlo    : إعادة ترتيب الصفقات عشوائياً آلاف المرات لتقدير
                     توزيع التراجع الأقصى واحتمال تجاوز حدّ الخطر.

ملاحظة منهجية: Sharpe/Sortino محسوبان على عوائد الصفقات (trade-level)
لا العوائد اليومية، لذا يُعرضان بدون تحويل سنوي افتراضي مضلّل؛
معامل التحويل السنوي يُمرَّر اختيارياً إذا عُرف عدد الصفقات سنوياً.
"""
import numpy as np


def equity_curve(pnls: list, initial_capital: float = 10000.0) -> np.ndarray:
    """منحنى رأس المال التراكمي."""
    return initial_capital + np.cumsum(np.asarray(pnls, dtype=float))


def max_drawdown(curve: np.ndarray) -> dict:
    """أقصى تراجع: القيمة المطلقة والنسبة المئوية من القمة."""
    if curve is None or len(curve) == 0:
        return {"max_dd_value": 0.0, "max_dd_percent": 0.0}
    peaks = np.maximum.accumulate(curve)
    dd = peaks - curve
    with np.errstate(divide="ignore", invalid="ignore"):
        dd_pct = np.where(peaks > 0, dd / peaks, 0.0)
    return {
        "max_dd_value": round(float(dd.max()), 2),
        "max_dd_percent": round(float(dd_pct.max()) * 100, 2),
    }


def sharpe_ratio(pnls: list, risk_free: float = 0.0,
                 annualization: float = 1.0) -> float:
    """Sharpe على مستوى الصفقات. annualization=√(صفقات السنة) إن أردت سنوياً."""
    r = np.asarray(pnls, dtype=float)
    if len(r) < 2:
        return 0.0
    excess = r - risk_free
    sd = excess.std(ddof=1)
    if sd == 0:
        return 0.0
    return round(float(excess.mean() / sd * annualization), 3)


def sortino_ratio(pnls: list, risk_free: float = 0.0,
                  annualization: float = 1.0) -> float:
    """Sortino — يعاقب تقلب الهبوط فقط."""
    r = np.asarray(pnls, dtype=float)
    if len(r) < 2:
        return 0.0
    excess = r - risk_free
    downside = excess[excess < 0]
    if len(downside) == 0:
        return float("inf") if excess.mean() > 0 else 0.0
    dd_std = np.sqrt(np.mean(downside ** 2))
    if dd_std == 0:
        return 0.0
    return round(float(excess.mean() / dd_std * annualization), 3)


def profit_factor(pnls: list) -> float:
    r = np.asarray(pnls, dtype=float)
    gross_win = r[r > 0].sum()
    gross_loss = abs(r[r < 0].sum())
    if gross_loss == 0:
        return float("inf") if gross_win > 0 else 0.0
    return round(float(gross_win / gross_loss), 3)


def expectancy(pnls: list, risk_per_trade: float | None = None) -> dict:
    """متوسط الربح المتوقع لكل صفقة، وبوحدة R إذا عُرفت المخاطرة الثابتة."""
    r = np.asarray(pnls, dtype=float)
    if len(r) == 0:
        return {"expectancy_value": 0.0, "expectancy_r": None}
    exp_val = float(r.mean())
    exp_r = round(exp_val / risk_per_trade, 3) if risk_per_trade else None
    return {"expectancy_value": round(exp_val, 2), "expectancy_r": exp_r}


def monte_carlo(pnls: list, initial_capital: float = 10000.0,
                runs: int = 2000, ruin_dd_percent: float = 30.0,
                seed: int | None = 42) -> dict:
    """
    Bootstrap بإرجاع: سحب n صفقة عشوائياً مع التكرار من توزيع صفقاتك
    الفعلية، آلاف المرات، لتقدير حساسية النتائج للحظ:
      - توزيع أقصى تراجع (المتوسط، الوسيط، الشريحة 95%).
      - احتمال تجاوز التراجع لحدّ الخطر (ruin_dd_percent).
    """
    r = np.asarray(pnls, dtype=float)
    if len(r) < 5:
        return {"runs": 0, "note": "عدد صفقات غير كافٍ لمحاكاة مونت كارلو (الحد الأدنى 5)."}

    rng = np.random.default_rng(seed)
    dds = np.empty(runs)
    finals = np.empty(runs)
    n = len(r)
    for k in range(runs):
        # (إصلاح v6.2) Bootstrap بإرجاع بدل إعادة الترتيب: إعادة الترتيب
        # تحفظ المجموع فيخرج "الرصيد النهائي" متطابقاً في كل السيناريوهات
        # (عديم المعنى). السحب مع التكرار يولّد توزيعاً حقيقياً للنتيجتين.
        shuffled = rng.choice(r, size=n, replace=True)
        curve = initial_capital + np.cumsum(shuffled)
        peaks = np.maximum.accumulate(np.concatenate(([initial_capital], curve)))
        dd_pct = (peaks[1:] - curve) / peaks[1:]
        dds[k] = dd_pct.max() * 100
        finals[k] = curve[-1]

    return {
        "runs": runs,
        "dd_mean_percent": round(float(dds.mean()), 2),
        "dd_median_percent": round(float(np.median(dds)), 2),
        "dd_p95_percent": round(float(np.percentile(dds, 95)), 2),
        "prob_dd_exceeds_limit": round(float((dds >= ruin_dd_percent).mean()) * 100, 2),
        "ruin_dd_limit_percent": ruin_dd_percent,
        "final_balance_p5": round(float(np.percentile(finals, 5)), 2),
        "final_balance_median": round(float(np.median(finals)), 2),
        "final_balance_p95": round(float(np.percentile(finals, 95)), 2),
    }


def full_report(pnls: list, initial_capital: float = 10000.0,
                risk_per_trade: float | None = None,
                mc_runs: int = 2000) -> dict:
    """تقرير المقاييس الكامل دفعة واحدة."""
    curve = equity_curve(pnls, initial_capital)
    rep = {
        "sharpe_trade_level": sharpe_ratio(pnls),
        "sortino_trade_level": sortino_ratio(pnls),
        "profit_factor": profit_factor(pnls),
        **max_drawdown(curve),
        **expectancy(pnls, risk_per_trade),
        "monte_carlo": monte_carlo(pnls, initial_capital, runs=mc_runs),
    }
    # JSON لا يدعم inf
    if rep["profit_factor"] == float("inf"):
        rep["profit_factor"] = None
    if rep["sortino_trade_level"] == float("inf"):
        rep["sortino_trade_level"] = None
    return rep
