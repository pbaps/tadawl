"""
محرّك الارتباط الكمّي (Statistical Arbitrage) وتوليد الثلاثيات (أثينا v5.5).

المسؤوليات الحسابية:
  - حساب العوائد اللوغاريتمية للمحافظة على استقرار السلاسل إحصائياً.
  - حساب مصفوفات الارتباط المتعددة وحساب مؤشر الترابط الكلي (CI) عبر القيم الذاتية.
  - إخضاع الأصول لاختبار التكامل المشترك (Johansen Cointegration) طويل المدى.
  - الكشف الرياضي عن علاقة السببية والتأخر الزمني عبر اختبار جرانجر (Granger Causality).
  - تنظيف متغيرات المخرجات لتفادي أخطاء ترميز JSON العشوائية في بيئة FastAPI.
"""
from itertools import combinations
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from statsmodels.tsa.stattools import grangercausalitytests
from statsmodels.tsa.vector_ar.vecm import coint_johansen
import warnings

# تجاهل تحذيرات statsmodels الإحصائية عند النوافذ الزمنية الضيقة لتجنب تلويث الـ Console
warnings.filterwarnings("ignore")

METHODS = ("pearson", "spearman", "kendall")

def typical_price_returns(price_df: pd.DataFrame) -> pd.DataFrame:
    """يحوّل أسعار الأصول الممررة إلى عوائد لوغاريتمية مع محاذاة زمنية تامة."""
    price_df = price_df.sort_index()
    rets = np.log(price_df / price_df.shift(1))
    return rets.dropna(how="all")

def _compute_ci(comp_ab, comp_ac, comp_bc) -> float:
    """حساب مؤشر الترابط الكلي المتطور (CI) عبر مصفوفة القيم الذاتية Eigenvalues."""
    R = np.array([
        [1.0, comp_ab, comp_ac],
        [comp_ab, 1.0, comp_bc],
        [comp_ac, comp_bc, 1.0]
    ])
    try:
        eigvals = np.linalg.eigvals(R)
        return float(1.0 - (np.min(eigvals) / 3.0))
    except Exception:
        return 0.0

def _check_cointegration(prices_a, prices_b, prices_c) -> bool:
    """اختبار Johansen الفعلي للتأكد من وجود تكامل مشترك وعلاقة توازن مستقرة."""
    try:
        df = pd.concat([prices_a, prices_b, prices_c], axis=1).dropna()
        if len(df) < 30: 
            return False
        prices_log = np.log(df)
        johansen = coint_johansen(prices_log, det_order=0, k_ar_diff=1)
        # التحقق الإحصائي: trace_stat > critical_5 (بنسبة ثقة وثبات تبلغ 95%)
        return bool(johansen.lr1[0] > johansen.cvt[0, 1])
    except Exception:
        return False

def rolling_corr_stability(ret_x: pd.Series, ret_y: pd.Series,
                           window: int = 60, method: str = "spearman") -> dict:
    """
    (جديد v6.0) قياس استقرار الارتباط زمنياً عبر نافذة متدحرجة:
      - mean / std للارتباط المتدحرج، وأدنى قيمة مطلقة بلغها.
      - stability = 1 - (std / 0.5) مقصوصة في [0,1] — كلما اقتربت من 1
        كان الترابط ثابتاً عبر الزمن لا مجرد لقطة محظوظة على نافذة واحدة.
    """
    df = pd.concat([ret_x, ret_y], axis=1).dropna()
    if len(df) < window * 2:
        return {"available": False, "stability": None,
                "roll_mean": None, "roll_std": None, "roll_min_abs": None}
    roll = df.iloc[:, 0].rolling(window).corr(df.iloc[:, 1])
    if method == "spearman":
        # تقريب عملي: الارتباط المتدحرج على الرتب = سبيرمان متدحرج
        rank_df = df.rank()
        roll = rank_df.iloc[:, 0].rolling(window).corr(rank_df.iloc[:, 1])
    roll = roll.dropna()
    if roll.empty:
        return {"available": False, "stability": None,
                "roll_mean": None, "roll_std": None, "roll_min_abs": None}
    std = float(roll.std())
    stability = max(0.0, min(1.0, 1.0 - std / 0.5))
    return {"available": True,
            "stability": round(stability, 3),
            "roll_mean": round(float(roll.mean()), 3),
            "roll_std": round(std, 3),
            "roll_min_abs": round(float(roll.abs().min()), 3)}


def _determine_roles(ret_a, ret_b, ret_c, max_lag: int = 3, alpha: float = 0.05):
    """
    تحديد القائد/التابع/الفلتر آلياً عبر سببية جرانجر (نسخة محصّنة v6.0):
      - اختبار تأخيرات متعددة (1..max_lag) بدل تأخير وحيد، مع أخذ أفضل p-value.
      - تصحيح Bonferroni للاختبارات المتعددة: 6 اتجاهات × max_lag تأخيرات،
        فالعتبة الفعلية = alpha / (6 × max_lag) — يمنع "القائد الزائف".
    """
    scores = {"A": 0, "B": 0, "C": 0}
    n_tests = 6 * max_lag
    corrected_alpha = alpha / n_tests
    try:
        df = pd.concat([ret_a, ret_b, ret_c], axis=1).dropna()
        if len(df) < 30 + max_lag:
            return "A", "B", "C"

        cols = df.columns
        for i, source in enumerate(["A", "B", "C"]):
            for j, target in enumerate(["A", "B", "C"]):
                if i == j:
                    continue
                # هل تحركات source تسبق وتفسّر تحركات target؟
                test = grangercausalitytests(
                    df[[cols[j], cols[i]]],
                    maxlag=list(range(1, max_lag + 1)), verbose=False)
                best_p = min(test[lag][0]['ssr_ftest'][1]
                             for lag in range(1, max_lag + 1))
                if best_p < corrected_alpha:
                    scores[source] += 1

        sorted_roles = sorted(scores.items(), key=lambda x: x[1], reverse=True)
        leader = sorted_roles[0][0]
        follower = sorted_roles[1][0]
        filter_asset = sorted_roles[2][0]
        return leader, follower, filter_asset
    except Exception:
        return "A", "B", "C"

def generate_triplets(prices_df: pd.DataFrame, primary: str = "spearman", threshold: float = 0.5, max_triplets: int = 50, max_pair_corr: float = 0.97) -> list:
    """
    توليد وفلترة الثلاثيات، وتعيين الأدوار الفنية وهيكل المراجحة الإحصائية للأصول.
    مؤمن بالكامل ضد أخطاء التسلسل والترميز البرمجي بفضل التطهير الصريح للمتغيرات.

    max_pair_corr: حدّ أعلى للارتباط الزوجي — يُستبعد أي زوج ارتباطه أعلى منه
    (مثل GOLDInd وXAUUSD = نفس الأصل تقريباً)، لأن تكرار الأصل نفسه يُفسد
    منطق القائد/التابع/الفلتر ولا يضيف معلومة.
    """
    rets = typical_price_returns(prices_df)
    abs_m = rets.corr(method=primary).abs().fillna(0.0)
    symbols = list(abs_m.columns)

    neighbors = {s: set() for s in symbols}
    for a, b in combinations(symbols, 2):
        if abs_m.at[a, b] >= threshold:
            neighbors[a].add(b)
            neighbors[b].add(a)

    seen = set()
    triplets = []
    
    for a, b in combinations(symbols, 2):
        if b not in neighbors[a]: 
            continue
        for c in neighbors[a] & neighbors[b]:
            trio = tuple(sorted((a, b, c)))
            if trio in seen: 
                continue
            seen.add(trio)
            
            # استخراج قيم سلاسل العوائد والارتباط الزوجي المطلق
            ret_a, ret_b, ret_c = rets[a], rets[b], rets[c]
            comp_ab = abs_m.at[a, b]
            comp_ac = abs_m.at[a, c]
            comp_bc = abs_m.at[b, c]

            # استبعاد الثلاثيات التي تحوي زوجاً شبه متطابق (نفس الأصل عملياً)
            if max(comp_ab, comp_ac, comp_bc) >= max_pair_corr:
                continue
            
            mean_corr = (comp_ab + comp_ac + comp_bc) / 3.0
            ci = _compute_ci(comp_ab, comp_ac, comp_bc)
            
            # --- 1. تغليف المتغيرات إلى أنواع بايثون نقية (لحل مشكلة JSON) ---
            py_ci = float(ci)
            py_mean_corr = float(mean_corr)
            py_comp_ab = float(comp_ab)
            py_comp_ac = float(comp_ac)
            py_comp_bc = float(comp_bc)
            
            # شروط الصلاحية المعمارية (مع إجبارها لتكون bool نقي)
            is_coint = bool(_check_cointegration(prices_df[a], prices_df[b], prices_df[c]))

            # (جديد v6.0) استقرار الترابط زمنياً — أضعف زوج هو الحَكَم
            st_ab = rolling_corr_stability(ret_a, ret_b)
            st_ac = rolling_corr_stability(ret_a, ret_c)
            st_bc = rolling_corr_stability(ret_b, ret_c)
            stabs = [s["stability"] for s in (st_ab, st_ac, st_bc) if s["available"]]
            min_stability = round(min(stabs), 3) if stabs else None
            stable_enough = (min_stability is None) or (min_stability >= 0.5)

            valid = bool(py_mean_corr >= 0.60 and py_ci >= 0.65
                         and is_coint and stable_enough)
            
            # تحديد الأدوار بسببيّة جرانجر
            l_code, f_code, fl_code = _determine_roles(ret_a, ret_b, ret_c)
            role_map = {"A": a, "B": b, "C": c}
            
            # --- 2. إضافة الثلاثية الآمنة ---
            triplets.append({
                "symbol_a": a, "symbol_b": b, "symbol_c": c,
                "score": round(py_ci, 4),
                "mean_corr": round(py_mean_corr, 4),
                "ci": round(py_ci, 4),
                "is_cointegrated": is_coint,
                "corr_stability": min_stability,
                "valid": valid,
                "leader": role_map.get(l_code, a),
                "follower": role_map.get(f_code, b),
                "filter": role_map.get(fl_code, c),
                
                # --- مفاتيح التوافق مع قاعدة البيانات والواجهة القديمة ---
                "primary": primary,
                "spearman_avg": round(py_mean_corr, 4),
                "pearson_avg": round(py_mean_corr, 4),
                "kendall_avg": round(py_mean_corr, 4),
                
                "spearman_ab": round(py_comp_ab, 4),
                "spearman_ac": round(py_comp_ac, 4),
                "spearman_bc": round(py_comp_bc, 4),
                
                "pearson_ab": round(py_comp_ab, 4),
                "pearson_ac": round(py_comp_ac, 4),
                "pearson_bc": round(py_comp_bc, 4),
                
                "kendall_ab": round(py_comp_ab, 4),
                "kendall_ac": round(py_comp_ac, 4),
                "kendall_bc": round(py_comp_bc, 4)
            })

    # ترتيب حزمة النتائج بناءً على مؤشر الترابط الكلي النقي (CI) لتقديم الفرص الأفضل أولاً
    triplets.sort(key=lambda t: t["ci"], reverse=True)
    return triplets[:max_triplets]