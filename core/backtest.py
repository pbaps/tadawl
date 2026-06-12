"""
محرّك الاختبار الخلفي الكمّي المتوافق مع الإدارة المؤسسية.
يتضمن: Fibonacci Targets, Dynamic Time Stops, Trailing SL, Scale-out.
"""
import pandas as pd
import numpy as np
import operator
import re

_SAFE_OPS = {"+": operator.add, "-": operator.sub,
             "*": operator.mul, "/": operator.truediv}

def slice_until(df: pd.DataFrame, cutoff_iso: str) -> pd.DataFrame:
    """يعيد الشموع حتى تاريخ القطع (شاملاً)، ويُخفي ما بعده."""
    if df is None or df.empty:
        return df
    col = "time" if "time" in df.columns else "bar_time"
    return df[df[col] <= cutoff_iso].reset_index(drop=True)

def slice_after(df: pd.DataFrame, cutoff_iso: str) -> pd.DataFrame:
    """يعيد الشموع بعد تاريخ القطع (المستقبل المخفيّ — للمحاكاة)."""
    if df is None or df.empty:
        return df
    col = "time" if "time" in df.columns else "bar_time"
    return df[df[col] > cutoff_iso].reset_index(drop=True)

def _to_float(v):
    """تحويل القيم السعرية بدقة مع دعم النطاقات الرياضية البسيطة."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", " ").strip()

    expr = s.replace(" ", "")
    m = re.fullmatch(r"([\d.]+)([-+*/])([\d.]+)", expr)
    if m:
        a, op, b = float(m.group(1)), m.group(2), float(m.group(3))
        try:
            # حساب آمن بدون eval — قاموس عمليات صريح
            val = _SAFE_OPS[op](a, b)
        except (ZeroDivisionError, KeyError):
            val = None
        if val is not None and isinstance(val, (int, float)):
            if op in "+-" and b < a * 0.5:
                return float(val)
            if op in "*/":
                return float(val)

    nums = re.findall(r"\d+\.?\d*", s)
    if not nums:
        return None
    vals = [float(x) for x in nums]
    return sum(vals) / len(vals)


def simulate_trade(
    future: pd.DataFrame, 
    direction: str, 
    entry: float, 
    stop_loss: float,
    targets: dict, 
    atr14: float,
    max_bars: int = 500,
    spread: float = 0.0, 
    slippage: float = 0.0,
    commission_percent: float = 0.001,
    point_value: float = 1.0,
    risk_amount: float = 100.0,
    scale_out: tuple = (0.50, 0.30, 0.20),
    breakeven_after_tp1: bool = True,
    trail_after_tp: bool = True
) -> dict:
    """محاكاة مؤسسية تتضمن الخروج المتدرج والتعادل والتتبع وإيقاف الزمن."""
    
    is_buy = str(direction).strip() in ("صعود", "buy", "Buy", "BUY", "شراء", "Long", "long")

    if future is None or future.empty or entry is None or stop_loss is None:
        return {"activated": False, "outcome": "not_activated", "hit": [], "note": "بيانات مفقودة"}

    highs = future["high"].astype(float).values
    lows = future["low"].astype(float).values
    closes = future["close"].astype(float).values
    n = min(len(future), max_bars)

    # 1. تفعيل الدخول
    entry_idx = None
    for i in range(n):
        if lows[i] <= entry <= highs[i]:
            entry_idx = i
            break
            
    if entry_idx is None:
        return {"activated": False, "outcome": "not_activated", "hit": [], "note": "لم يُلمس سعر الدخول"}

    # 2. احتساب التكاليف والحجم (Position Sizing)
    fill_entry = entry + (slippage + spread) if is_buy else entry - (slippage + spread)
    stop_dist = abs(fill_entry - stop_loss) / point_value
    
    if stop_dist <= 0:
        return {"activated": False, "outcome": "no_trade", "hit": [], "note": "وقف الخسارة معدوم المدى"}

    position_size = risk_amount / (stop_dist * point_value)
    
    # تحويل الأهداف إلى قائمة مرتبة بالنسب الديناميكية من tuple
    tp_list = []
    if "TP1" in targets: tp_list.append(("TP1", targets["TP1"], scale_out[0]))
    if "TP2" in targets: tp_list.append(("TP2", targets["TP2"], scale_out[1] if len(scale_out) > 1 else 0))
    if "TP3" in targets: tp_list.append(("TP3", targets["TP3"], scale_out[2] if len(scale_out) > 2 else 0))

    mae, mfe = 0.0, 0.0
    cur_stop = stop_loss
    remaining_size = position_size
    realized_cash = 0.0
    hit_log = []
    
    highest_since_entry = fill_entry if is_buy else float('inf')
    lowest_since_entry = fill_entry if not is_buy else float('-inf')

    # عتبة التعادل (Breakeven Trigger)
    be_trigger = fill_entry + (1.5 * stop_dist * point_value) if is_buy else fill_entry - (1.5 * stop_dist * point_value)
    breakeven_activated = False
    trailing_activated = False

    # إصلاح منهجي (Intrabar Ambiguity): شمعة التفعيل تُستخدم للدخول فقط،
    # وإدارة الصفقة (وقف/أهداف/تعادل) تبدأ من الشمعة التالية. السبب: مدى
    # شمعة الدخول (high/low) يشمل حركة حدثت قبل لحظة التفعيل الفعلية،
    # واحتسابها كان يُدخل تحيّز استباق (Lookahead Bias) في النتائج.
    manage_start = entry_idx + 1
    if manage_start >= n:
        # الدخول على آخر شمعة متاحة — إغلاق فوري على سعر الإغلاق
        last_close = closes[n - 1]
        seg = (last_close - fill_entry) if is_buy else (fill_entry - last_close)
        cash = (seg / point_value) * remaining_size * point_value
        realized_cash += cash - (remaining_size * fill_entry * commission_percent)
        return _build_result(True, realized_cash, fill_entry, last_close,
                             entry_idx, n - 1, mae, mfe, hit_log, "End of Data")

    for i in range(manage_start, n):
        hi, lo, cl = highs[i], lows[i], closes[i]
        bars_held = i - entry_idx
        
        if is_buy:
            mfe = max(mfe, hi - fill_entry)
            mae = max(mae, fill_entry - lo)
            highest_since_entry = max(highest_since_entry, hi)
        else:
            mfe = max(mfe, fill_entry - lo)
            mae = max(mae, hi - fill_entry)
            lowest_since_entry = min(lowest_since_entry, lo)

        # فلتر Time Stop (الخروج الطارئ بعد 5 شموع إذا لم يتحرك بـ 20%)
        if bars_held >= 5: 
            moved_in_favor = (cl - fill_entry) if is_buy else (fill_entry - cl)
            required_move = 0.2 * (stop_dist * point_value)
            if moved_in_favor < required_move:
                exit_px = cl - slippage if is_buy else cl + slippage
                seg = (exit_px - fill_entry) if is_buy else (fill_entry - exit_px)
                cash = (seg / point_value) * remaining_size * point_value
                realized_cash += cash - (remaining_size * fill_entry * commission_percent)
                return _build_result(True, realized_cash, fill_entry, exit_px, entry_idx, i, mae, mfe, hit_log, "Time Stop")

        # إدارة التعادل الديناميكي
        if breakeven_after_tp1 and not breakeven_activated:
            reached_be = (hi >= be_trigger) if is_buy else (lo <= be_trigger)
            if reached_be or "TP1" in hit_log:
                cur_stop = fill_entry
                breakeven_activated = True

        # الوقف المتحرك بعد TP2 للنسبة المتبقية
        if trail_after_tp and "TP2" in hit_log:
            trailing_activated = True
            if is_buy:
                cur_stop = max(cur_stop, highest_since_entry - (2 * atr14))
            else:
                cur_stop = min(cur_stop, lowest_since_entry + (2 * atr14))

        # فحص ضرب الوقف
        stop_hit = (lo <= cur_stop) if is_buy else (hi >= cur_stop)
        if stop_hit:
            exit_px = cur_stop - slippage if is_buy else cur_stop + slippage
            seg = (exit_px - fill_entry) if is_buy else (fill_entry - exit_px)
            cash = (seg / point_value) * remaining_size * point_value
            realized_cash += cash - (remaining_size * fill_entry * commission_percent)
            reason = "Trailing SL" if trailing_activated else "Breakeven" if breakeven_activated else "Stop Loss"
            return _build_result(True, realized_cash, fill_entry, exit_px, entry_idx, i, mae, mfe, hit_log, reason)

        # فحص الأهداف المتدرجة
        for idx_tp, (name, price, portion) in enumerate(tp_list):
            if name in hit_log: continue
            
            reached = (hi >= price) if is_buy else (lo <= price)
            if reached:
                hit_log.append(name)
                exit_px = price - slippage if is_buy else price + slippage
                seg = (exit_px - fill_entry) if is_buy else (fill_entry - exit_px)
                
                close_size = position_size * portion
                if remaining_size < close_size: close_size = remaining_size
                
                cash = (seg / point_value) * close_size * point_value
                realized_cash += cash - (close_size * fill_entry * commission_percent)
                remaining_size -= close_size

                # نقل الوقف لمستوى TP1 عند بلوغ TP2 لتأمين أرباح
                if name == "TP2":
                    tp1_px = tp_list[0][1]
                    cur_stop = tp1_px - (0.25 * atr14) if is_buy else tp1_px + (0.25 * atr14)

        if remaining_size <= 0.001:
            return _build_result(True, realized_cash, fill_entry, tp_list[-1][1], entry_idx, i, mae, mfe, hit_log, "All Targets Hit")

    # إغلاق بنهاية المدى الزمني
    last_close = float(future["close"].astype(float).values[n - 1])
    seg = (last_close - fill_entry) if is_buy else (fill_entry - last_close)
    cash = (seg / point_value) * remaining_size * point_value
    realized_cash += cash - (remaining_size * fill_entry * commission_percent)
    return _build_result(True, realized_cash, fill_entry, last_close, entry_idx, n - 1, mae, mfe, hit_log, "End of Data")

def _build_result(act, cash, ent, ext, b_ent, b_ext, mae, mfe, hit, reason):
    outcome = "win" if cash > 0 else "loss" if cash < 0 else "breakeven"
    return {
        "activated": act, "outcome": outcome, "hit": hit,
        "bars_to_entry": b_ent, "bars_to_exit": b_ext,
        "fill_entry": round(ent, 5), "exit_price": round(ext, 5),
        "pnl_value": round(cash, 2), "mae": round(mae, 5), "mfe": round(mfe, 5),
        "exit_reason": reason
    }

def aggregate_stats(results: list, initial_capital: float = 10000.0,
                    risk_per_trade: float | None = None) -> dict:
    """تجميع الإحصائيات للاختبار المحلي + مقاييس الأداء المؤسسية (v6.0)."""
    from core import metrics as mtx

    activated = [r for r in results if r.get("activated")]
    wins = [r for r in activated if r["outcome"] == "win"]
    losses = [r for r in activated if r["outcome"] == "loss"]

    total = len(activated)
    win_rate = round(100 * len(wins) / total, 2) if total else 0.0

    pnls = [float(r.get("pnl_value", 0.0)) for r in activated]
    balance = initial_capital + sum(pnls)

    net_profit = balance - initial_capital
    roi = (net_profit / initial_capital) * 100 if initial_capital else 0

    advanced = mtx.full_report(pnls, initial_capital,
                               risk_per_trade=risk_per_trade) if pnls else {}

    return {
        "total_trades": total,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": win_rate,
        "initial_capital": initial_capital,
        "final_balance": round(balance, 2),
        "net_profit": round(net_profit, 2),
        "roi_percent": round(roi, 2),
        # --- مقاييس v6.0 ---
        **advanced,
    }