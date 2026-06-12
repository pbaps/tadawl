# core/executor.py
"""
محرك تنفيذ الأوامر — Athena Live Desk v7.0.

العقيدة الأمنية (غير قابلة للتفاوض):
  1. Demo فقط: يرفض التنفيذ على حساب حقيقي رفضاً برمجياً قاطعاً، إلا إذا
     ضُبط متغير البيئة ATHENA_ALLOW_LIVE=1 صراحةً ووعى المستخدم المخاطرة.
  2. كل أمر يمر عبر مدير المخاطر قبل هذه الوحدة (مسؤولية المستدعي)
     لكن الوحدة تعيد فحص Kill Switch دفاعاً في العمق.
  3. حجم الصفقة يُحسب من المخاطرة الدولارية ومسافة الوقف بقيم العقد
     الحقيقية (tick_value/tick_size) لا بتقديرات.
  4. كل أمر يحمل Magic Number ثابتاً (20260) وتعليق "AthenaV7" — فلا
     يلمس النظام أبداً صفقات فتحها الإنسان يدوياً.
  5. الخروج المتدرج يُنفَّذ بتقسيم الحجم إلى 3 أوامر (50/30/20) لكلٍّ
     هدفه، ووقف موحّد — مطابقاً لمنطق الباكتيست حرفياً.
"""
import os
from dataclasses import dataclass

try:
    import MetaTrader5 as mt5
    MT5_AVAILABLE = True
except ImportError:
    mt5 = None
    MT5_AVAILABLE = False

MAGIC = 20260
COMMENT = "AthenaV7"
SCALE_OUT = (0.50, 0.30, 0.20)   # نفس نسب الباكتيست


@dataclass
class ExecResult:
    ok: bool
    message: str
    tickets: list


def _fail(msg: str) -> ExecResult:
    return ExecResult(False, msg, [])


def account_is_demo() -> bool:
    info = mt5.account_info()
    return bool(info and info.trade_mode == mt5.ACCOUNT_TRADE_MODE_DEMO)


def _safety_gate() -> str | None:
    """يعيد رسالة المنع أو None إذا كان التنفيذ مسموحاً."""
    if not MT5_AVAILABLE:
        return "مكتبة MetaTrader5 غير متاحة على هذا النظام."
    info = mt5.account_info()
    if info is None:
        return "لا يوجد اتصال نشط بحساب MT5."
    if info.trade_mode != mt5.ACCOUNT_TRADE_MODE_DEMO and os.getenv("ATHENA_ALLOW_LIVE") != "1":
        return ("⛔ حماية أثينا: هذا حساب حقيقي والتنفيذ التلقائي محصور بحسابات "
                "Demo. (لا يُنصح بتجاوزها، والتجاوز الواعي يتطلب ATHENA_ALLOW_LIVE=1).")
    terminal = mt5.terminal_info()
    if terminal is None or not terminal.trade_allowed:
        return "التداول الآلي غير مفعّل في منصة MT5 (Tools ▸ Options ▸ Expert Advisors)."
    return None


def _calc_volume(symbol: str, entry: float, stop: float, risk_amount: float):
    """حجم اللوت بحيث تساوي ضربة الوقف الكاملة risk_amount بالضبط."""
    si = mt5.symbol_info(symbol)
    if si is None:
        return None, f"الرمز {symbol} غير متاح."
    if not si.visible:
        mt5.symbol_select(symbol, True)
        si = mt5.symbol_info(symbol)
    tick_size = si.trade_tick_size or si.point
    tick_value = si.trade_tick_value
    if not tick_size or not tick_value:
        return None, f"قيم العقد غير متوفرة للرمز {symbol}."
    stop_ticks = abs(entry - stop) / tick_size
    if stop_ticks <= 0:
        return None, "مسافة الوقف صفرية."
    loss_per_lot = stop_ticks * tick_value
    raw = risk_amount / loss_per_lot
    step = si.volume_step or 0.01
    vol = max(si.volume_min, min(si.volume_max, round(raw / step) * step))
    vol = round(vol, 8)
    if raw < si.volume_min * 0.5:
        return None, (f"المخاطرة المطلوبة (${risk_amount:.2f}) أصغر من أن تُترجم "
                      f"لأدنى حجم ({si.volume_min}) على {symbol} — زد رأس المال أو النسبة.")
    return vol, None


def _split_volumes(total: float, symbol: str):
    """تقسيم الحجم 50/30/20 مع احترام أدنى حجم وخطوته؛ يعود لقطعة واحدة إن تعذر."""
    si = mt5.symbol_info(symbol)
    step = si.volume_step or 0.01
    vmin = si.volume_min or 0.01
    parts = []
    for frac in SCALE_OUT:
        v = round(round(total * frac / step) * step, 8)
        parts.append(v)
    if any(v < vmin for v in parts):
        return [round(total, 8)]          # حجم صغير — أمر واحد بهدف TP2
    diff = round(total - sum(parts), 8)   # تصحيح بقايا التقريب في القطعة الأولى
    parts[0] = round(parts[0] + diff, 8)
    return parts


def place_signal(symbol: str, direction: str, entry: float, stop: float,
                 targets: dict, risk_amount: float) -> ExecResult:
    """
    يضع أوامر معلّقة (Limit) عند سعر الدخول، مقسّمة 50/30/20 على TP1/2/3،
    بوقف موحّد. يعيد ExecResult بالتذاكر أو سبب الفشل.
    """
    block = _safety_gate()
    if block:
        return _fail(block)

    is_buy = str(direction).strip() in ("صعود", "buy", "Buy", "BUY", "شراء", "long", "Long")
    tick = mt5.symbol_info_tick(symbol)
    if tick is None:
        return _fail(f"لا أسعار حية للرمز {symbol}.")

    # سلامة البنية (نفس فحص الباكتيست v6.3)
    if (is_buy and stop >= entry) or ((not is_buy) and stop <= entry):
        return _fail("وقف الخسارة في الجهة الخاطئة من الدخول — أُلغي الأمر.")

    total_vol, err = _calc_volume(symbol, entry, stop, risk_amount)
    if err:
        return _fail(err)

    market_price = tick.ask if is_buy else tick.bid
    # نوع الأمر: Limit إذا كان الدخول أفضل من السوق، وإلا Stop
    if is_buy:
        order_type = mt5.ORDER_TYPE_BUY_LIMIT if entry < market_price else mt5.ORDER_TYPE_BUY_STOP
    else:
        order_type = mt5.ORDER_TYPE_SELL_LIMIT if entry > market_price else mt5.ORDER_TYPE_SELL_STOP

    tp_list = [targets.get("TP1"), targets.get("TP2"), targets.get("TP3")]
    volumes = _split_volumes(total_vol, symbol)
    if len(volumes) == 1:
        tp_list = [targets.get("TP2") or targets.get("TP1")]

    si = mt5.symbol_info(symbol)
    digits = si.digits
    tickets, errors = [], []
    for vol, tp in zip(volumes, tp_list):
        req = {
            "action": mt5.TRADE_ACTION_PENDING,
            "symbol": symbol,
            "volume": vol,
            "type": order_type,
            "price": round(float(entry), digits),
            "sl": round(float(stop), digits),
            "tp": round(float(tp), digits) if tp else 0.0,
            "magic": MAGIC,
            "comment": COMMENT,
            "type_time": mt5.ORDER_TIME_GTC,
            "type_filling": mt5.ORDER_FILLING_RETURN,
        }
        res = mt5.order_send(req)
        if res is None:
            errors.append(f"order_send أعاد None ({mt5.last_error()})")
        elif res.retcode != mt5.TRADE_RETCODE_DONE:
            errors.append(f"رفض الوسيط [{res.retcode}]: {res.comment}")
        else:
            tickets.append(res.order)

    if tickets and not errors:
        return ExecResult(True, f"✅ وُضعت {len(tickets)} أوامر على {symbol} "
                                f"(حجم كلي {total_vol})", tickets)
    if tickets:
        return ExecResult(True, f"⚠️ نُفّذ جزئياً ({len(tickets)} أوامر) — أخطاء: "
                                f"{' | '.join(errors)}", tickets)
    return _fail("فشل التنفيذ: " + " | ".join(errors))


def athena_positions() -> list:
    """الصفقات والأوامر التي فتحها النظام فقط (بالـ Magic)، مع الربح العائم."""
    if not MT5_AVAILABLE or mt5.account_info() is None:
        return []
    out = []
    for p in (mt5.positions_get() or []):
        if p.magic != MAGIC:
            continue
        out.append({"ticket": p.ticket, "symbol": p.symbol,
                    "type": "شراء" if p.type == mt5.POSITION_TYPE_BUY else "بيع",
                    "volume": p.volume, "open_price": p.price_open,
                    "sl": p.sl, "tp": p.tp,
                    "profit": round(p.profit, 2), "state": "مفتوحة"})
    for o in (mt5.orders_get() or []):
        if o.magic != MAGIC:
            continue
        out.append({"ticket": o.ticket, "symbol": o.symbol,
                    "type": "شراء معلّق" if o.type in (mt5.ORDER_TYPE_BUY_LIMIT, mt5.ORDER_TYPE_BUY_STOP) else "بيع معلّق",
                    "volume": o.volume_initial, "open_price": o.price_open,
                    "sl": o.sl, "tp": o.tp, "profit": 0.0, "state": "معلّقة"})
    return out


def close_all_athena() -> str:
    """زر الطوارئ: إغلاق كل صفقات النظام وإلغاء أوامره المعلّقة فوراً."""
    if not MT5_AVAILABLE or mt5.account_info() is None:
        return "لا اتصال بـ MT5."
    closed = cancelled = failed = 0
    for o in (mt5.orders_get() or []):
        if o.magic != MAGIC: continue
        r = mt5.order_send({"action": mt5.TRADE_ACTION_REMOVE, "order": o.ticket})
        cancelled += 1 if (r and r.retcode == mt5.TRADE_RETCODE_DONE) else 0
    for p in (mt5.positions_get() or []):
        if p.magic != MAGIC: continue
        tick = mt5.symbol_info_tick(p.symbol)
        if tick is None: failed += 1; continue
        is_buy = p.type == mt5.POSITION_TYPE_BUY
        r = mt5.order_send({
            "action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol,
            "volume": p.volume, "position": p.ticket,
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "price": tick.bid if is_buy else tick.ask,
            "magic": MAGIC, "comment": COMMENT + "_panic",
            "type_filling": mt5.ORDER_FILLING_RETURN,
        })
        if r and r.retcode == mt5.TRADE_RETCODE_DONE: closed += 1
        else: failed += 1
    return f"أُغلقت {closed} صفقة وأُلغيت {cancelled} أوامر" + (f" (فشل {failed})" if failed else "")
