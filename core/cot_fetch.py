"""
جالب بيانات COT من CFTC (تقرير Legacy، عقود فقط).

نستخدم مكتبة cot_reports لتنزيل ملفات CFTC السنوية وتحويلها إلى DataFrame.

اكتشاف الأعمدة تلقائياً:
أسماء أعمدة ملف CFTC قد تختلف قليلاً بين الإصدارات، لذا لا نعتمد على قائمة
أسماء ثابتة. بدلاً من ذلك نبحث عن العمود المناسب بالكلمات المفتاحية في اسمه
(date / code / noncommercial+long ...). هذا يصمد أمام أي تغيير في التسمية.

ملاحظات:
  - تقارير COT أسبوعية (بيانات الثلاثاء تُنشر الجمعة). لا تصلح لإشارات لحظية.
  - نفلتر صفوف السوق حسب "كود CFTC" المخزّن لكل ذرّة في core/cot_codes.py.
"""
from datetime import datetime

import pandas as pd

try:
    import cot_reports as cot
    COT_LIB_AVAILABLE = True
    COT_LIB_ERROR = None
except Exception as exc:  # noqa: BLE001
    cot = None
    COT_LIB_AVAILABLE = False
    COT_LIB_ERROR = str(exc)


def _norm(name: str) -> str:
    """يبسّط اسم العمود للمقارنة: حروف صغيرة بلا فراغات/رموز."""
    return "".join(ch for ch in str(name).lower() if ch.isalnum())


def _find_col(df, must_all=None, must_any=None, must_not=None):
    """
    يجد أول عمود يحقق الشروط على اسمه المُبسّط:
      must_all: كل هذه الكلمات موجودة
      must_any: واحدة على الأقل موجودة
      must_not: لا شيء من هذه موجود
    يعيد اسم العمود الأصلي أو None.
    """
    must_all = must_all or []
    must_not = must_not or []
    for col in df.columns:
        n = _norm(col)
        if any(k in n for k in must_not):
            continue
        if not all(k in n for k in must_all):
            continue
        if must_any and not any(k in n for k in must_any):
            continue
        return col
    return None


def _detect_columns(df) -> dict:
    """يكتشف أعمدة CFTC المطلوبة تلقائياً ويعيد قاموساً بأسمائها الأصلية.

    تنبيه على التسمية: ملف CFTC الحديث يستخدم الاختصار 'NonComm' (=noncomm)
    وليس 'Noncommercial'. كما أن 'comm' جزء من 'noncomm'، لذا للتمييز:
      - غير التجاري: الاسم يحتوي 'noncomm'.
      - التجاري: يحتوي 'comm' و*لا* يحتوي 'noncomm'.
    ونستبعد دائماً أعمدة التغيّر/النسبة/عدد المتداولين/الفروقات.
    """
    NOISE = ["change", "pct", "percent", "trader", "spread", "spreading",
             "old", "other", "ratio", "conc"]

    cols = {
        "code": _find_col(df, must_all=["cftc"], must_any=["code", "marketcode"]),
        "date": _find_col(df, must_all=["report", "date"])
                or _find_col(df, must_all=["asofdate"])
                or _find_col(df, must_any=["yyyymmdd", "yymmdd"]),
        "oi": _find_col(df, must_all=["openinterest"], must_not=NOISE),
        # غير التجاري: يحتوي noncomm
        "nc_long": _find_col(df, must_all=["noncomm", "long"], must_not=NOISE),
        "nc_short": _find_col(df, must_all=["noncomm", "short"], must_not=NOISE),
        # التجاري: يحتوي comm ولا يحتوي noncomm
        "comm_long": _find_col(df, must_all=["comm", "long"],
                               must_not=NOISE + ["noncomm"]),
        "comm_short": _find_col(df, must_all=["comm", "short"],
                                must_not=NOISE + ["noncomm"]),
    }
    return cols


def available() -> bool:
    return COT_LIB_AVAILABLE


def fetch_year(year: int) -> pd.DataFrame:
    """ينزّل تقرير Legacy (عقود فقط) لسنة كاملة كـ DataFrame خام."""
    if not COT_LIB_AVAILABLE:
        raise RuntimeError(f"مكتبة cot_reports غير متاحة: {COT_LIB_ERROR}")
    return cot.cot_year(year=year, cot_report_type="legacy_fut")


def column_report(raw: pd.DataFrame) -> str:
    """تشخيص: يعيد أي الأعمدة اكتُشفت (للسجلّ عند الحاجة)."""
    det = _detect_columns(raw)
    return " | ".join(f"{k}={'✓' if v else '✗'}" for k, v in det.items())


def extract_code(raw: pd.DataFrame, code: str, weeks: int = 52,
                 cols: dict = None) -> pd.DataFrame:
    """
    يفلتر صفوف كودٍ معيّن ويعيد أعمدة موحّدة:
      report_date, code, oi, nc_long, nc_short, comm_long, comm_short, net_nc
    مرتّبة تصاعدياً بالتاريخ، وآخر `weeks` صفاً فقط.
    """
    cols = cols or _detect_columns(raw)
    code_col = cols.get("code")
    date_col = cols.get("date")
    if not code_col:
        raise RuntimeError(f"تعذّر إيجاد عمود كود CFTC. الأعمدة: {list(raw.columns)[:8]}…")
    if not date_col:
        raise RuntimeError(f"تعذّر إيجاد عمود التاريخ. الأعمدة: {list(raw.columns)[:8]}…")

    code = str(code).strip().zfill(6)
    series_code = raw[code_col].astype(str).str.strip().str.zfill(6)
    sub = raw[series_code == code].copy()
    if sub.empty:
        return pd.DataFrame()

    # التاريخ قد يكون بصيغ مختلفة (YYYY-MM-DD أو YYMMDD رقمي) — to_datetime يتعامل معها
    sub["report_date"] = pd.to_datetime(sub[date_col], errors="coerce",
                                        format="mixed", dayfirst=False)
    sub = sub.dropna(subset=["report_date"]).sort_values("report_date")
    if sub.empty:
        return pd.DataFrame()

    def num(key):
        c = cols.get(key)
        if c and c in sub.columns:
            return pd.to_numeric(sub[c], errors="coerce")
        return pd.Series([None] * len(sub), index=sub.index, dtype="float64")

    out = pd.DataFrame({
        "report_date": sub["report_date"].dt.strftime("%Y-%m-%d"),
        "code": code,
        "oi": num("oi"),
        "nc_long": num("nc_long"),
        "nc_short": num("nc_short"),
        "comm_long": num("comm_long"),
        "comm_short": num("comm_short"),
    })
    out["net_nc"] = out["nc_long"] - out["nc_short"]   # صافي غير التجاري
    return out.tail(weeks).reset_index(drop=True)


def fetch_codes(codes, weeks: int = 52, progress=None) -> dict:
    """
    يجلب بيانات COT لمجموعة أكواد. ينزّل السنوات اللازمة لتغطية weeks
    مرة واحدة ثم يفلتر كل كود منها.
    يعيد: {code: DataFrame موحّد}. الأكواد بلا بيانات تعطي DataFrame فارغاً.
    """
    if not COT_LIB_AVAILABLE:
        raise RuntimeError(f"مكتبة cot_reports غير متاحة: {COT_LIB_ERROR}")

    this_year = datetime.now().year
    years = [this_year]
    if weeks > 45:                      # أكثر من سنة تقريباً
        years.append(this_year - 1)
    if weeks > 95:
        years.append(this_year - 2)

    frames = []
    for i, y in enumerate(years, 1):
        if progress:
            progress(f"تنزيل بيانات COT لسنة {y}...", i, len(years))
        try:
            frames.append(fetch_year(y))
        except Exception:               # سنة قد لا تكون منشورة بعد
            continue
    if not frames:
        raise RuntimeError("تعذّر تنزيل أي بيانات COT من CFTC.")
    raw = pd.concat(frames, ignore_index=True)

    # نكتشف الأعمدة مرة واحدة للكل (أسرع وأوضح للتشخيص)
    cols = _detect_columns(raw)
    if progress:
        progress("اكتشاف أعمدة COT: " + column_report(raw), len(years), len(years))

    result = {}
    for code in codes:
        result[str(code)] = extract_code(raw, code, weeks=weeks, cols=cols)
    return result
