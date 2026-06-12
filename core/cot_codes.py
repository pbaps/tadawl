"""
ربط الذرّات بأكواد COT (CFTC) + تفكيك الأزواج إلى ذرّات.

أكواد CFTC أدناه مُتحقَّق منها من تقارير CFTC الرسمية (Legacy) بتاريخ
بيانات 19/05/2026. إن غيّر CFTC رمزاً مستقبلاً، عدّله هنا فقط.

ملاحظات مهمة:
  - تقارير COT أسبوعية (بيانات الثلاثاء تُنشر الجمعة)، فلا تُستخدم لإشارات لحظية.
  - ليست كل ذرّة لها كود: USD يُمثّل عبر "مؤشر الدولار" (DX، رمز 098662)؛
    وعملات مثل SEK و CNH لا تملك عقوداً في COT (تبقى بلا كود).
  - الكود يُسند لـ"الذرّة" (العملة/المعدن/السلعة) لا للزوج كاملاً.
"""

# الذرّة -> (الوصف، كود CFTC أو None)
# المصدر: تقارير CFTC Legacy الرسمية (مُتحقَّق منها).
CFTC_CODES = {
    # عملات (CME)
    "EUR": ("Euro FX", "099741"),
    "JPY": ("Japanese Yen", "097741"),
    "GBP": ("British Pound", "096742"),
    "CHF": ("Swiss Franc", "092741"),
    "CAD": ("Canadian Dollar", "090741"),
    "AUD": ("Australian Dollar", "232741"),
    "NZD": ("New Zealand Dollar", "112741"),
    "MXN": ("Mexican Peso", "095741"),
    "BRL": ("Brazilian Real", "102741"),
    "RUB": ("Russian Ruble", "089741"),
    # الدولار الأمريكي عبر مؤشر الدولار (ICE)
    "USD": ("US Dollar Index", "098662"),
    # معادن (COMEX/NYMEX)
    "XAU": ("Gold", "088691"),
    "XAG": ("Silver", "084691"),
    "XPT": ("Platinum", "076651"),
    "XPD": ("Palladium", "075651"),
    "XCU": ("Copper", "085692"),
    # طاقة (NYMEX)
    "WTI": ("WTI Crude Oil", "067651"),
    "OIL": ("WTI Crude Oil", "067651"),
    "NG":  ("Natural Gas", "023651"),
}

# عملات شائعة لا تملك عقود COT (نعرف أنها "بلا كود" عمداً)
KNOWN_NO_CODE = {"SEK", "NOK", "CNH", "CNY", "HKD", "SGD", "TRY",
                 "ZAR", "PLN", "HUF", "CZK", "DKK"}

# مرادفات تسمية الذهب/الفضة عند الوسطاء
_ALIASES = {
    "GOLD": "XAU", "SILVER": "XAG", "PLATINUM": "XPT",
    "PALLADIUM": "XPD", "COPPER": "XCU",
    "USOIL": "WTI", "UKOIL": "WTI", "WTICASH": "WTI",
    "USOUSD": "WTI", "XTIUSD": "WTI", "XBRUSD": "WTI",
    "NGAS": "NG", "XNGUSD": "NG",
}

# قائمة العملات المعروفة (3 أحرف) لتفكيك أزواج الفوركس
_CURRENCIES = {"USD", "EUR", "JPY", "GBP", "CHF", "CAD", "AUD", "NZD",
               "SEK", "NOK", "CNH", "CNY", "MXN", "ZAR", "TRY", "HKD",
               "SGD", "PLN", "HUF", "CZK", "DKK", "BRL", "RUB"}


def _clean(symbol: str) -> str:
    """يزيل لاحقات الوسيط الشائعة مثل .m / .raw / _i / -5 ويرفع الحروف."""
    s = symbol.upper().strip()
    for sep in (".", "_", "-", "#", "+"):
        if sep in s:
            s = s.split(sep)[0]
    return s


def decompose(symbol: str) -> list:
    """
    يفكّك الرمز إلى ذرّاته.
    - زوج فوركس XXXYYY  -> [XXX, YYY]
    - معدن/سلعة/طاقة     -> [الذرّة] (عبر المرادفات)
    يعيد قائمة أسماء ذرّات (قد تكون فارغة إن تعذّر التفكيك).
    """
    s = _clean(symbol)

    if s in _ALIASES:                       # GOLD, USOIL...
        return [_ALIASES[s]]

    # XAUUSD / XAGUSD ... (معدن + عملة)
    if len(s) == 6 and s[:3] in {"XAU", "XAG", "XPT", "XPD", "XCU"}:
        metal, quote = s[:3], s[3:]
        atoms = [metal]
        if quote in _CURRENCIES:
            atoms.append(quote)
        return atoms

    # زوج فوركس قياسي من 6 أحرف
    if len(s) == 6 and s[:3] in _CURRENCIES and s[3:] in _CURRENCIES:
        return [s[:3], s[3:]]

    # ذرّة مفردة معروفة
    if s in CFTC_CODES or s in _ALIASES:
        return [_ALIASES.get(s, s)]

    return [s]   # غير معروف: نعيده كما هو ليظهر بلا كود


def cftc_code(atom: str):
    """يعيد (الوصف، الكود) للذرّة، أو (None, None) إن لم تكن معروفة."""
    a = _ALIASES.get(atom.upper(), atom.upper())
    if a in CFTC_CODES:
        return CFTC_CODES[a]
    return (None, None)


def atoms_with_codes(symbol: str) -> list:
    """
    يعيد قائمة قواميس لكل ذرّة في الرمز:
      {atom, description, code, has_code, known_no_code}
    """
    out = []
    for atom in decompose(symbol):
        desc, code = cftc_code(atom)
        out.append({
            "atom": atom,
            "description": desc,
            "code": code,
            "has_code": code is not None,
            "known_no_code": atom in KNOWN_NO_CODE,
        })
    return out
