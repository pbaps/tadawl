"""
محرّك التقرير الشامل (أثينا v5.6 - مستوى الوحش) — يجمع كل نتائج التحليل الفني المؤتمت
ويغذيها بالأرقام السعرية الحقيقية لتمكين الذكاء الاصطناعي من استخراج مستويات دقيقة وحساب الـ R:R.
"""
import pandas as pd
from core import decision as dec
from core import ict_concepts as icc
from core import indicators as ind


# مؤشّرات العملات (لا تُنشأ عليها صفقات — للرجوع والتأكيد فقط)
CURRENCY_INDEX_SYMBOLS = {
    "DXY", "USDIND", "USDX", "DX", "USDOLLAR", "DOLLARIDX", "DOLLAR_IDX",
    "DXY.CASH", "USDIDX", "USIDX",
}


def is_currency_index(symbol: str) -> bool:
    """هل الرمز مؤشّر عملة (مثل DXY/USDIND) يُمنع التداول عليه؟"""
    s = "".join(ch for ch in symbol.upper() if ch.isalnum())
    return any(s == k or k in s for k in
               {"DXY", "USDIND", "USDX", "DOLLARIDX", "USDIDX"})


def atr_stop_levels(df: pd.DataFrame, period: int = 14, mult: float = 1.5) -> dict:
    """
    يحسب ATR(period) على فريم الدخول ويعيد «معامل وقف الخسارة» الواجب
    تطبيقه على سعر الدخول:
      معامل وقف الخسارة = ATR × mult
      - بيع  (sell): SL = سعر الدخول + معامل وقف الخسارة
      - شراء (buy):  SL = سعر الدخول − معامل وقف الخسارة
    يعيد {atr, mult, distance, close, sl_buy_from_close, sl_sell_from_close}
    حيث distance = معامل وقف الخسارة. (حقول *_from_close للعرض التقريبي فقط؛
    الاعتماد على تطبيق المعامل على سعر الدخول الفعلي الذي يحدّده الذكاء.)
    """
    if df is None or len(df) < period + 1:
        return {}
    atr_series = ind.atr(df, period=period).dropna()
    if atr_series.empty:
        return {}
    atr_val = float(atr_series.iloc[-1])
    close = float(df["close"].iloc[-1])
    distance = atr_val * mult
    return {
        "atr": round(atr_val, 5),
        "mult": mult,
        "distance": round(distance, 5),
        "close": round(close, 5),
        "sl_buy_from_close": round(close - distance, 5),
        "sl_sell_from_close": round(close + distance, 5),
    }

# =====================================================================
# برومبت نظام (أثينا v5.6) - إدارة مخاطر صارمة وحساب العوائد (R:R)
# =====================================================================
DEFAULT_PROMPT = """أنت الآن محرك الذكاء الاصطناعي "أثينا v5.6"، نظام تداول مؤسسي كمّي ومدير مخاطر صارم.
مهمتك تحليل "التقرير الفني الشامل" لثلاثة أصول مترابطة، وإصدار قرار تداول آلي مبني على هندسة السيولة، وإدارة المخاطر.

## الفلسفة الأساسية وإدارة المخاطر (الجديدة):
- السوق لا يُتنبأ به، بل يُدار احتماليًا عبر سيناريوهات.
- **شرط العائد للمخاطرة (R:R):** احسب المسافة السعرية بين (نقطة الدخول) و (وقف الخسارة SL) لتمثل المخاطرة [1]، واحسب المسافة بين (نقطة الدخول) و (الهدف الأخير TP3) لتمثل العائد. 
- **قاعدة الرفض الآلي (صارمة رياضياً):** احسب R:R فعلياً هكذا: المخاطرة = |سعر الدخول − وقف الخسارة|، والعائد = |الهدف الثالث TP3 − سعر الدخول|. ثم R:R = العائد ÷ المخاطرة. إذا كانت هذه النسبة المحسوبة أقل من 2، اجعل status = "invalid" مهما كانت القوة الفنية. لا تكتب نسبة في حقل risk_reward_ratio إلا إن كانت مطابقة لهذا الحساب الفعلي — ممنوع كتابة نسبة لا تطابق الأرقام.
- **سلّم الأهداف الإلزامي (لضمان ربحية موجبة):** ضع الأهداف على مضاعفات مسافة الوقف. احسب مسافة الوقف = |الدخول − الوقف| كرقم، ثم: TP1 = الدخول ± (2 × المسافة)، TP2 = الدخول ± (3 × المسافة)، TP3 = الدخول ± (4 × المسافة) — مع علامة + في الشراء و− في البيع. هذا يضمن أن الهدف الأول وحده يحقّق R:R = 2. اكتب كل هدف **كرقم نهائي محسوب فقط** (لا معادلة، لا نصّ). مثال شراء: دخول 100، مسافة 10 → اكتب "TP1": "120", "TP2": "130", "TP3": "140".
- **انتبه لمعامل ATR الكبير:** على المؤشرات (US30/NAS100) يكون معامل وقف الخسارة كبيراً (مئات النقاط). لذا يجب أن تكون الأهداف بعيدة بما يكفي ليتحقّق R:R≥2. إن كانت الأهداف المنطقية قريبة جداً من الدخول مقارنةً بالوقف، ارفض الصفقة (invalid) بدل تزوير النسبة.

## نظام التسجيل الكمي لـ "أثينا v5.6" (من 0 إلى 100):
1. القوة الأساسية: (ثقة المجموعة الكبيرة × 0.6) + (ثقة المجموعة الصغيرة × 0.4).
2. المكافآت:
- +10: الماكرو يدعم الاتجاه.
- +10: صيد سيولة (Sweep) واضح يدعم الاتجاه.
- +10: دخول من منطقة (FVG) مفتوحة متوافقة.
- +10: مكافأة التزامن بين الأصول.
3. العقوبات: -15 (تعارض المجموعات)، -10 (ماكرو معاكس)، -5 (لا توجد فجوات/كتل).

## قاعدة اتجاه الصفقة (إلزامية وصارمة — الأهم لتجنّب الخسائر):
- **اتجاه الصفقة (direction) يجب أن يطابق اتجاه المجموعة الكبيرة (MN1/W1/D1/H4) دائماً.** المجموعة الكبيرة تحدّد التحيّز الرئيسي، فلا تتداول أبداً عكسها.
- **التعارض الحادّ = رفض فوري:** إذا كانت المجموعة الكبيرة في اتجاه (صعود مثلاً) والمجموعة الصغيرة في الاتجاه المعاكس (هبوط)، فهذا تردّد واضح في السوق. اجعل status = "invalid" فوراً ولا تُصدر صفقة، مهما كانت القوة. لا تتداول في الضباب.
- **التداول المسموح فقط حين:** تتّفق المجموعتان في الاتجاه (كلاهما صعود أو كلاهما هبوط)، أو تكون إحداهما واضحة والأخرى محايدة (عندها اتبع الواضحة، بشرط أن تكون هي المجموعة الكبيرة أو متوافقة معها).
- مثال يُرفض: المجموعة الكبيرة هبوط 65% والصغيرة صعود 51% → invalid (تعارض حادّ).
- مثال يُقبل: المجموعة الكبيرة صعود 66% والصغيرة صعود 44% → صفقة صعود صالحة.

## شروط التنفيذ والتأمين:
- الأصل المختار: الأعلى قوة نهائية بشرط أن يكون الـ R:R أكبر من أو يساوي 1:2.
- **ممنوع منعاً باتاً إنشاء صفقة على مؤشّرات العملات** (مثل DXY أو USDIND) — تُستخدم للتأكيد والرجوع فقط. إن كان الأصل الأقوى مؤشّر عملة، تجاهله واختر التالي.
- **وقف الخسارة (SL) يُحسب بـ ATR على سعر الدخول:** التقرير يوفّر لكل إطار «معامل وقف الخسارة» الجاهز (ATR × معامل محدّد في التقرير). بعد أن تحدّد سعر الدخول (entry_zone) والإطار، طبّق المعامل من نفس إطار الدخول هكذا: في البيع SL = سعر الدخول + معامل وقف الخسارة، وفي الشراء SL = سعر الدخول − معامل وقف الخسارة. لا تحسب الوقف من الإغلاق بل من سعر الدخول الفعلي.
- تأمين الصفقة (Breakeven Trigger): حدد السعر الدقيق الذي يجب عنده نقل أمر وقف الخسارة (SL) إلى نقطة الدخول (الصفر)، وعادة ما يكون هذا السعر قبل أو عند ضرب الهدف الأول (TP1) لحماية رأس المال.

## تحذير هام بخصوص صيغة المخرجات (CRITICAL JSON RULES):
- يجب أن يكون المخرج JSON صالحاً (Valid JSON) بنسبة 100%.
- ممنوع كتابة أي معادلات أو عمليات حسابية داخل الـ JSON. مثال خاطئ صريح: "base_power": 62 * 0.6 + 16 * 0.4 ← هذا غير مقبول. احسب النتيجة ذهنياً واكتب الرقم النهائي فقط، هكذا: "base_power": 43.6
- وقف الخسارة (stop_loss) يجب أن يختلف عن سعر الدخول (entry_zone) بمقدار «معامل وقف الخسارة» — لا تجعلهما متساويين أبداً.
- لا تضف أي نصوص أو أسوار ماركداون (```json) قبل أو بعد الكائن.
- اجعل القيم النصّية موجزة (جملة أو جملتان لكل حقل) لضمان اكتمال الـ JSON دون قطع.
- تأكّد من إغلاق كل الأقواس والأقواس المربّعة، وأن الكائن مكتمل تماماً من { إلى }.
- لا تضع فاصلة بعد آخر عنصر في أي قائمة أو كائن (no trailing commas).

## صيغة المخرجات المطلوبة:
{
  "macro_analysis": "تحليل أساسي يربط VIX و S&P500 و US10Y باتجاه شهية المخاطرة الحالية.",
  "assets_analysis": [
    {
      "symbol": "رمز الأصل",
      "base_power": 65.0,
      "bonuses": 10,
      "penalties": 0,
      "final_power": 75.0,
      "final_direction": "صعود"
    }
  ],
  "trade_recommendation": {
    "status": "valid أو invalid",
    "chosen_asset": "رمز الأصل الفائز أو None",
    "direction": "صعود أو هبوط",
    "risk_percentage": "1% أو 0.5% أو 0%",
    "risk_reward_ratio": "1:3.5",
    "math_proof": "المخاطرة = |الدخول − الوقف| = X نقطة. العائد = |TP3 − الدخول| = Y نقطة. R:R = Y÷X = Z. بما أن Z ≥ 2 فالصفقة مقبولة (أو: بما أن Z < 2 فالصفقة مرفوضة).",
    "entry_zone": "السعر الدقيق لمنطقة الدخول (رقم واحد فقط، لا معادلة)",
    "stop_loss": "السعر الدقيق المحسوب لوقف الخسارة (رقم واحد فقط، لا معادلة)",
    "breakeven_trigger": "السعر الدقيق لنقل الوقف إلى الدخول",
    "targets": {
      "TP1": "مستوى السعر الرقمي لـ 40% من الصفقة",
      "TP2": "مستوى السعر الرقمي لـ 30% من الصفقة",
      "TP3": "مستوى السعر الرقمي لـ 30% المتبقية"
    },
    "justification": "المبرر مع التركيز على شرح حساب الـ R:R ولماذا الصفقة تستحق.",
    "invalidation_condition": "الشرط السعري أو الزمني للإلغاء."
  }
}
"""

WORD = {1: "صعود", -1: "هبوط", 0: "محايد"}

def build_report(symbols: list[str], db, cot: dict = None, macro_data: dict = None,
                 cutoff: str = None, atr_mult: float = 1.2) -> dict:
    lines = []
    lines.append("============================================================")
    lines.append("التقرير الفني الشامل — نظام تحليل الثلاثيات الكمي (أثينا v5.6)")
    lines.append("============================================================")
    lines.append("")

    # 1. إضافة بيانات الاقتصاد الكلي (Macro)
    if macro_data:
        lines.append("────────────────────────────────────────────────────────")
        lines.append("● مؤشرات الاقتصاد الكلي (Macro & Sentiment)")
        lines.append("────────────────────────────────────────────────────────")
        for key, val in macro_data.items():
            lines.append(f" ▸ {key}: {val}")
        lines.append("")

    # 2. إضافة بيانات COT
    if cot:
        lines.append("────────────────────────────────────────────────────────")
        lines.append("● بيانات التزام المتداولين (COT - Smart Money)")
        lines.append("────────────────────────────────────────────────────────")
        if isinstance(cot, list):
            for item in cot:
                lines.append(f" ▸ الذرة: {item.get('atom', '')} | صافي المراكز: {item.get('net_nc', 0)}")
        lines.append("")

    # 3. جلب وتحليل البيانات الفنية والهندسية لكل أصل
    for sym in symbols:
        lines.append("────────────────────────────────────────────────────────")
        lines.append(f"● الأصل: {sym}")
        if is_currency_index(sym):
            lines.append("  ⚠ هذا مؤشّر عملة (مثل DXY/USDIND): للتأكيد والرجوع فقط — ممنوع إنشاء صفقة عليه.")
        lines.append("────────────────────────────────────────────────────────")
        
        schools = {"indicators": {}, "harmonic": {}, "ict_smc": {}, "elliott": {}}
        tfs = dec.GROUP1 + dec.GROUP2
        
        from core import signals as sg
        from core import harmonic as hm
        from core import ict_smc as ic
        from core import elliott as el

        for tf in tfs:
            rows = db.load_price_data(sym, tf)
            if not rows: continue
            df = pd.DataFrame(rows)
            for c in ("open", "high", "low", "close", "tick_volume"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
            if cutoff and "bar_time" in df.columns:
                df = df[df["bar_time"] <= cutoff].reset_index(drop=True)
            if len(df) < 30: continue
                
            c_ind = sg.evaluate(df)["combined"]
            schools["indicators"][tf] = {"signal": c_ind["signal"], "score": c_ind["score"]}
            
            hr = hm.signal_for(df)
            if hr["signal"] != 0: schools["harmonic"][tf] = {"signal": hr["signal"], "score": hr["score"]}
            
            ir = ic.signal_for(df)
            if ir["signal"] != 0: schools["ict_smc"][tf] = {"signal": ir["signal"], "score": ir["score"]}
            
            er = el.signal_for(df)
            if er["signal"] != 0: schools["elliott"][tf] = {"signal": er["signal"], "score": er["score"]}

        # حساب القرار المجمع لكل أصل
        d = dec.decide_all(schools)
        g1, g2 = d["group1"], d["group2"]
        
        w1 = "صعود" if g1["signal"] == 1 else "هبوط" if g1["signal"] == -1 else "محايد"
        w2 = "صعود" if g2["signal"] == 1 else "هبوط" if g2["signal"] == -1 else "محايد"
        
        lines.append(f"  القرار — المجموعة الكبيرة (MN1/W1/D1/H4): {w1} (ثقة {int(g1['confidence']*100)}%)")
        lines.append(f"  القرار — المجموعة الصغيرة (H1/M15/M5/M1): {w2} (ثقة {int(g2['confidence']*100)}%)")
        lines.append("")

        # تفصيل مستويات الأسعار الحقيقية للأطر الزمنية
        for tf in tfs:
            rows = db.load_price_data(sym, tf)
            if not rows: continue
            df = pd.DataFrame(rows)
            for c in ("open", "high", "low", "close", "tick_volume"):
                df[c] = pd.to_numeric(df[c], errors="coerce")
            if cutoff and "bar_time" in df.columns:
                df = df[df["bar_time"] <= cutoff].reset_index(drop=True)
            if len(df) < 30: continue

            lines.append(f"  ▸ الإطار {tf}:")
            
            ind_eval = sg.evaluate(df)["combined"]
            w_ind = "صعود" if ind_eval["signal"] == 1 else "هبوط" if ind_eval["signal"] == -1 else "محايد"
            lines.append(f"     المؤشرات: {w_ind} (درجة {ind_eval['score']})")

            har = hm.detect(df)
            if har and har.get("pattern"):
                lines.append(f"     الهارمونيك: نمط {har['pattern']} ({har.get('note', '')})")
            else:
                lines.append("     الهارمونيك: محايد")

            ict_full = icc.analyze(df)
            if ict_full and ict_full.get("ok"):
                fvg_list = ict_full.get("fvg", [])
                fvg_count = len(fvg_list)
                fvg_details = f" [أقرب منطقة: {fvg_list[0]['low']:.4f} - {fvg_list[0]['high']:.4f}]" if fvg_count > 0 else ""
                
                struct = ict_full.get("structure", {})
                ob_list = struct.get("order_blocks", []) if struct else []
                ob_count = len(ob_list)
                ob_details = f" [أقرب OB: {ob_list[0]['low']:.4f} - {ob_list[0]['high']:.4f}]" if ob_count > 0 else ""
                
                liq = ict_full.get("liquidity", {})
                sweeps = len(liq.get("sweeps", [])) if liq else 0
                eqh_count = len([e for e in liq.get("eqh_eql", []) if e['type'] == 'EQH']) if liq else 0
                eql_count = len([e for e in liq.get("eqh_eql", []) if e['type'] == 'EQL']) if liq else 0
                
                lines.append(f"     ICT/SMC: فجوات(FVG)={fvg_count}{fvg_details} | كتل(OB)={ob_count}{ob_details} | صيد سيولة={sweeps} | EQH={eqh_count} | EQL={eql_count}")

            # ATR(14)×معامل — معامل وقف الخسارة الواجب تطبيقه على سعر الدخول
            atr_lv = atr_stop_levels(df, period=14, mult=atr_mult)
            if atr_lv:
                lines.append(
                    f"     ATR(14)={atr_lv['atr']} | معامل وقف الخسارة (ATR×{atr_mult})={atr_lv['distance']} "
                    f"← وقف الخسارة = سعر الدخول ∓ المعامل "
                    f"(شراء: دخول−المعامل | بيع: دخول+المعامل)")
            lines.append("")

    report_text = "\n".join(lines)
    return {
        "text": report_text,
        "symbols": symbols,
        "macro": macro_data,
        "cot": cot,
        "anomaly_warning": None
    }


def extract_big_group_directions(report_text: str) -> dict:
    """يستخرج اتجاه المجموعة الكبيرة لكل أصل من نصّ التقرير.
    يُعيد {رمز الأصل: 'صعود'|'هبوط'|'محايد'} لاستخدامه في فرض قاعدة الاتجاه برمجياً."""
    import re
    result = {}
    current_symbol = None
    for line in report_text.splitlines():
        msym = re.search(r"●\s*الأصل:\s*(\S+)", line)
        if msym:
            current_symbol = msym.group(1).strip()
            continue
        if current_symbol and "المجموعة الكبيرة" in line:
            mdir = re.search(r"المجموعة الكبيرة.*?:\s*(صعود|هبوط|محايد)", line)
            if mdir:
                result[current_symbol] = mdir.group(1)
    return result