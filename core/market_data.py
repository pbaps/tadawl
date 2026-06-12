"""
core/market_data.py – جلب البيانات من MetaTrader 5 و Yahoo Finance
مع تصنيف دقيق للأصول (معادن، طاقة، عملات، مؤشرات، سندات، رقمية...)
"""
import MetaTrader5 as mt5
import pandas as pd
import numpy as np
import yfinance as yf
from datetime import datetime, timedelta

MT5_AVAILABLE = False
try:
    if mt5.initialize():
        MT5_AVAILABLE = True
except Exception:
    pass

# ---------- تصنيف الرموز ----------
_QUOTE_CCY = ('', 'USD', 'USDT', 'USDC', 'EUR', 'GBP', 'JPY', 'AUD', 'CAD', 'CHF')

def _token_boundary(sym: str, codes) -> bool:
    """(v7.0.1) يطابق الكود فقط عند حدود الرمز: BTCUSD ✓ / ETHU ✗ / ADAP ✗."""
    for c in codes:
        if sym == c:
            return True
        if sym.startswith(c):
            rest = sym[len(c):].lstrip('/_-.')
            if rest in _QUOTE_CCY or rest.isdigit():
                return True
        if sym.endswith(c):
            pre = sym[:-len(c)].rstrip('/_-.')
            if pre in _QUOTE_CCY:
                return True
    return False


def _categorize(symbol: str) -> str:
    """
    يحدد فئة الأصل بناءً على رمزه (نسخة مُصلحة v6.0.1).

    الخلل السابق: البحث الجزئي عن رموز العقود القصيرة (HO, NG, CL, RB, NQ)
    داخل الاسم كان يصنّف أسهماً مثل WorkHOrse وSaNGamo وNanostriNG كـ"طاقة"!
    فتتسلل آلاف الأسهم عبر فلتر الفئات وتُغرق ترتيب التقلب.

    الإصلاح:
      1. أي رمز فيه مسافة أو أطول من 10 أحرف = اسم شركة → stocks.
      2. رموز العقود القصيرة تُطابَق كرمز كامل أو ببادئة + أرقام/شهر فقط
         (CL، CLZ5، NGF6...) — لا كحروف داخل كلمة.
    """
    import re
    sym = symbol.upper().strip()

    # 1) أسماء الشركات: مسافات أو طول غير نمطي → أسهم
    if " " in sym or len(sym) > 10:
        return 'stocks'

    # 2) المعادن
    if any(x in sym for x in ['XAU', 'GOLD', 'XAG', 'SILVER', 'XPT', 'PLAT', 'XPD', 'PALL',
                              'XCU', 'COPPER', 'ALUMINIUM', 'ZINC', 'NICKEL']):
        return 'metals'

    # 3) الطاقة — كلمات كاملة آمنة أولاً
    if any(x in sym for x in ['BRENT', 'XTI', 'XBR', 'USOIL', 'UKOIL', 'NATGAS', 'GASOLINE']):
        return 'energy'
    if _token_boundary(sym, ('WTI',)):
        return 'energy'
    # ثم رموز العقود القصيرة: مطابقة صارمة (الرمز وحده أو + شهر/سنة/رقم)
    if re.fullmatch(r'(CL|NG|HO|RB)([FGHJKMNQUVXZ]?\d{0,2})', sym):
        return 'energy'

    # 4) المؤشرات
    if any(x in sym for x in ['US30', 'US500', 'NAS100', 'GER40', 'UK100', 'JPN225',
                              'FTSE', 'DAX']):
        return 'indices'
    if _token_boundary(sym, ('SPX', 'NDX', 'DJI')):
        return 'indices'
    if re.fullmatch(r'NQ([FGHJKMNQUVXZ]?\d{0,2})', sym):
        return 'indices'

    # 5) السندات
    if any(x in sym for x in ['US10YR', 'BUND', 'TNOTE', 'BOND', 'GILT', 'BTP']):
        return 'bonds'

    # 6) العملات الرقمية — (إصلاح v7.0.1) مطابقة حدود لا حروف داخلية:
    # ADAP (سهم!) كانت تُصنّف crypto لاحتوائها ADA، وSDOT لاحتوائها DOT...
    # الشرط: الرمز يبدأ/ينتهي بكود العملة والباقي عملة تسعير أو فارغ أو أرقام.
    if _token_boundary(sym, ('BTC', 'ETH', 'LTC', 'XRP', 'BCH', 'ADA', 'DOGE', 'DOT', 'SOL')):
        return 'crypto'

    # 7) السلع الزراعية
    if any(x in sym for x in ['SUGAR', 'COFFEE', 'COCOA', 'WHEAT', 'CORN', 'SOYBEAN',
                              'COTTON']):
        return 'commodities'

    # 8) الفوركس: 6 أحرف من عملتين معروفتين، أو صيغة بشرطة EUR/USD
    _CCY = ('USD', 'EUR', 'GBP', 'JPY', 'AUD', 'NZD', 'CAD', 'CHF',
            'SEK', 'NOK', 'MXN', 'ZAR', 'CNH', 'SGD', 'HKD', 'TRY', 'PLN')
    core6 = sym.replace('/', '')[:6]
    if len(core6) == 6 and core6[:3] in _CCY and core6[3:6] in _CCY:
        return 'forex'

    # 9) ما تبقى من رموز حروف-فقط (بلا أرقام) = تيكر/اسم سهم على الأغلب
    if re.fullmatch(r'[A-Z.]{1,10}', sym):
        return 'stocks'

    return 'other'


# ---------- جلب الرموز من MT5 ----------
def _categorize_by_path(path: str) -> str | None:
    """
    (v7.1) التصنيف الجذري: قراءة تصنيف الوسيط الرسمي من مسار MT5
    (مثل "Forex\\Majors\\EURUSD" أو "Crypto\\BTCUSD") — مضمون مهما اختلف
    الوسيط وقاموس تسميته، ويُستخدم كمصدر أول قبل تحليل الاسم.
    """
    if not path:
        return None
    p = path.lower()
    if any(k in p for k in ('forex', '\\fx', 'fx\\', 'major', 'minor', 'exotic', 'currenc')):
        return 'forex'
    if any(k in p for k in ('metal', 'gold', 'silver', 'platin', 'pallad')):
        return 'metals'
    if 'crypto' in p:
        return 'crypto'
    if any(k in p for k in ('indice', 'index', 'indexes', 'idx', 'cash\\')):
        return 'indices'
    if any(k in p for k in ('energy', 'energies', 'oil', '\\gas')):
        return 'energy'
    if any(k in p for k in ('agricult', 'soft', 'grain', 'commodit')):
        return 'commodities'
    if any(k in p for k in ('bond', 'treasur', 'gilt', 'rates')):
        return 'bonds'
    if any(k in p for k in ('stock', 'share', 'equit', 'etf', 'etn', 'nyse', 'nasdaq', 'cfd\\us', 'aktien')):
        return 'stocks'
    return None


def discover_symbols(only_visible=True):
    """
    يعيد قائمة الرموز من MT5 مع فئاتها وتفاصيلها.
    only_visible=True: فقط الرموز الظاهرة في Market Watch.
    """
    if not MT5_AVAILABLE:
        return []
    symbols = mt5.symbols_get()  # جلب الكل (أو symbols_get(group="*"))
    if not symbols:
        return []

    result = []
    for s in symbols:
        # (v7.1) إعادة تفعيل الفلتر بحارس توافق — كان معطلاً فيرى النظام
        # كل رموز الوسيط (11856!) بدل المختار في Market Watch.
        if only_visible and getattr(s, "visible", True) is False:
            continue
        sym = s.name
        # (v7.1) تصنيف الوسيط الرسمي أولاً، وتحليل الاسم كاحتياط فقط
        category = _categorize_by_path(getattr(s, "path", "")) or _categorize(sym)
        # digits: عدد الأرقام بعد الفاصلة
        digits = s.digits if hasattr(s, 'digits') else 5
        result.append({
            "symbol": sym,
            "category": category,
            "path": s.path,
            "digits": digits,
            "volatility": None,  # سيتم حسابه لاحقاً
            "bars": None,
        })

    # فرز حسب الفئة لتسهيل التصفح
    result.sort(key=lambda x: (x['category'], x['symbol']))
    return result


# ---------- رسم الخرائط الزمنية ----------
def timeframe_map():
    return {
        "MN1": mt5.TIMEFRAME_MN1,
        "W1": mt5.TIMEFRAME_W1,
        "D1": mt5.TIMEFRAME_D1,
        "H4": mt5.TIMEFRAME_H4,
        "H1": mt5.TIMEFRAME_H1,
        "M15": mt5.TIMEFRAME_M15,
        "M5": mt5.TIMEFRAME_M5,
        "M1": mt5.TIMEFRAME_M1,
    }


# ---------- جلب شموع من MT5 ----------
def _resolve_tf(timeframe):
    """(إصلاح v6.0.1) يقبل الإطار نصاً ("D1") أو ثابتاً رقمياً من MT5.
    الخلل السابق: تمرير الثابت الرقمي إلى tf_map.get (مفاتيحه نصية) كان
    يفشل بصمت ويسقط دائماً على D1 مهما اختار المستخدم."""
    if isinstance(timeframe, str):
        return timeframe_map().get(timeframe, mt5.TIMEFRAME_D1 if MT5_AVAILABLE else None)
    return timeframe


def get_ohlc(symbol, timeframe, bars=250):
    """جلب بيانات شموع من MT5 لرمز معين وإطار زمني معين، وإرجاع DataFrame."""
    if not MT5_AVAILABLE:
        return None
    rates = mt5.copy_rates_from_pos(symbol, timeframe, 0, bars)
    if rates is None or len(rates) == 0:
        return None
    df = pd.DataFrame(rates)
    df['time'] = pd.to_datetime(df['time'], unit='s')
    df.rename(columns={'tick_volume': 'volume'}, inplace=True)
    return df[['time', 'open', 'high', 'low', 'close', 'volume']]


# ---------- قياس الكون (الكون المرئي) ----------
def measure_universe(symbols, timeframe, bars=250, cache=None):
    """
    يحسب التقلب (الانحراف المعياري للعوائد) لكل رمز، ويرتبهم تنازلياً.
    يعيد قائمة بالقواميس مع حقل volatility.
    """
    tf = _resolve_tf(timeframe)
    universe = []
    for sym in symbols:
        symbol_name = sym["symbol"]
        if cache and symbol_name in cache:
            df = cache[symbol_name]
        else:
            df = get_ohlc(symbol_name, tf, bars)
            if cache is not None:
                cache[symbol_name] = df
        if df is None or len(df) < 20:
            continue

        # ---------- (v7.1.3) فلتر النضارة — طرد الرموز الميتة ----------
        # بعض الوسطاء يُبقون في القائمة رموزاً متوقفة منذ سنين (وُجد لدى
        # وسيط المستخدم: SSE_Comp آخر شمعة 2017 وSP500 توقف 2022!) —
        # "آخر 300 شمعة" لها تأتي من عصر غابر فيستحيل تقاطعها زمنياً مع
        # الرموز الحية ويُباد الإطار المشترك. أي رمز آخر شمعته أقدم من
        # 10 أيام يُعتبر ميتاً ويُستبعد من الكون كلياً.
        try:
            last_bar = pd.to_datetime(df['time'].iloc[-1])
            if (pd.Timestamp.now() - last_bar).days > 10:
                continue
        except Exception:
            pass

        # حساب العوائد اليومية (أو حسب الإطار)
        returns = df['close'].pct_change().dropna()
        volatility = returns.std()  # انحراف معياري
        # (v7.0.1) سقف العقلانية: تقلب >8% للشمعة الواحدة = صندوق رافعة شاذ
        # أو بيانات تالفة — يفسد ترتيب الكون ولا يصلح للثلاثيات.
        if volatility is None or volatility > 0.08:
            continue
        sym["volatility"] = round(volatility, 6)
        sym["bars"] = len(df)
        universe.append(sym)

    # ترتيب تنازلي حسب التقلب
    universe.sort(key=lambda x: x["volatility"], reverse=True)
    return universe


# ---------- بناء إطار أسعار (DataFrame) لأفضل الأصول ----------
LAST_FRAME_DEBUG = {}


def build_price_frame(symbols, timeframe, bars=250, cache=None):
    """
    يبني DataFrame يحتوي على أسعار الإغلاق لأفضل الأصول.
    """
    tf = _resolve_tf(timeframe)
    dfs = []
    for sym in symbols:
        if cache and sym in cache:
            df = cache[sym].copy()
        else:
            df = get_ohlc(sym, tf, bars)
            if cache is not None:
                cache[sym] = df
        if df is None or df.empty:
            continue
        df = df.set_index('time')[['close']].rename(columns={'close': sym})
        dfs.append(df)

    if not dfs:
        return pd.DataFrame()

    # (إصلاح v7.1.1) كان الدمج join='inner' صارماً: أي طابع زمني ينقصه
    # أصل واحد يُحذف للجميع — وخلطُ أصول بجلسات متنافرة (مؤشر شنغهاي
    # الآسيوي + SP500 الأمريكي + فوركس 24/5) كان يفني الإطار كله فلا
    # تتكوّن أي ثلاثية. الحل المتدرج:
    #   1. دمج خارجي (outer) يحفظ كل الطوابع.
    #   2. استبعاد الأصول قليلة التغطية (<50% من أوفر عمود) — جلساتها
    #      لا تتقاطع بما يكفي مع البقية.
    #   3. ملء فجوات قصيرة (حتى شمعتين) بآخر سعر — جسر فروق الجلسات.
    #   4. ثم إسقاط ما تبقى ناقصاً.
    combined = pd.concat(dfs, axis=1, join='outer').sort_index()

    # (v7.1.3) دفاع في العمق: استبعاد أي عمود آخر طابع له أقدم بـ10 أيام
    # من أحدث طابع في الإطار — يصطاد الرموز الميتة حتى لو تسللت من مصدر آخر.
    fresh_cut = combined.index.max() - pd.Timedelta(days=10)
    fresh_cols = [c for c in combined.columns
                  if len(combined[c].dropna()) and combined[c].dropna().index.max() >= fresh_cut]
    if len(fresh_cols) >= 2:
        combined = combined[fresh_cols]

    coverage = combined.notna().sum()
    # (v7.1.3) العتبة على الوسيط لا الأقصى — عمود واحد ضخم (كبيانات ماكرو
    # يومية ممتدة سنوات) كان يرفع السقف ويُسقط الجميع.
    keep = coverage[coverage >= coverage.median() * 0.5].index
    # (v7.1.2) منظار تشخيصي: تشريح الإطار قبل/بعد الفلترة — يُقرأ من الخادم
    global LAST_FRAME_DEBUG
    try:
        dbg_cols = {}
        for c in combined.columns:
            s = combined[c].dropna()
            mins = sorted(set(s.index.minute))[:4] if len(s) else []
            dbg_cols[str(c)] = {
                "rows": int(len(s)),
                "from": str(s.index.min())[:16] if len(s) else None,
                "to": str(s.index.max())[:16] if len(s) else None,
                "minute_offsets": [int(m) for m in mins],
                "kept": bool(c in set(keep)),
            }
        LAST_FRAME_DEBUG = {"union_rows": int(len(combined)),
                            "kept_cols": [str(c) for c in keep],
                            "columns": dbg_cols}
    except Exception:
        LAST_FRAME_DEBUG = {"error": "debug failed"}
    combined = combined[keep]
    combined = combined.ffill(limit=2).dropna()
    return combined


# ---------- دوال مساعدة لجلب من Yahoo Finance ----------
def get_yahoo_data(ticker, period="1y", interval="1d"):
    """جلب بيانات Yahoo Finance لرمز معين."""
    try:
        t = yf.Ticker(ticker)
        df = t.history(period=period, interval=interval)
        if df.empty:
            return None
        df = df.reset_index()
        df = df.rename(columns={'Date': 'time', 'Open': 'open', 'High': 'high',
                                'Low': 'low', 'Close': 'close', 'Volume': 'volume'})
        return df[['time', 'open', 'high', 'low', 'close', 'volume']]
    except Exception:
        return None