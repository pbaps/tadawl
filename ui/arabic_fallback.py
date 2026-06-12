"""
معالج عربي احتياطي خالص (بلا أي مكتبة خارجية).

يقوم بأمرين تحتاجهما Tkinter لعرض العربية صحيحة:
  1) تشكيل الحروف (Shaping): تحويل كل حرف إلى صورته الصحيحة حسب موضعه
     (منفصل/أولي/وسطي/نهائي) باستخدام جدول الصور التقديمية في يونيكود
     (Arabic Presentation Forms-B)، مع التعامل مع اللامات (لا، لأ، لإ، لآ).
  2) ترتيب الاتجاه (BiDi مبسّط): عكس تسلسل المقاطع العربية لتظهر من اليمين
     لليسار، مع إبقاء المقاطع اللاتينية/الأرقام بترتيبها الطبيعي وعكس
     أزواج الأقواس.

هذا تقريب عملي يكفي لواجهة التطبيق (عناوين، تسميات، جُمل قصيرة). للنصوص
الطويلة المعقّدة تبقى مكتبتا arabic-reshaper/python-bidi أدقّ، لكن هذا
الاحتياطي يضمن ألا يظهر النص مقلوباً أبداً حتى بدون تثبيت أي شيء.
"""

# جدول التشكيل: حرف الأساس -> (منفصل، أولي، وسطي، نهائي)
# القيم من Arabic Presentation Forms-B (U+FE70..U+FEFF) و -A عند اللزوم.
_FORMS = {
    "\u0621": ("\uFE80", "\uFE80", "\uFE80", "\uFE80"),  # ء
    "\u0622": ("\uFE81", "\uFE81", "\uFE82", "\uFE82"),  # آ
    "\u0623": ("\uFE83", "\uFE83", "\uFE84", "\uFE84"),  # أ
    "\u0624": ("\uFE85", "\uFE85", "\uFE86", "\uFE86"),  # ؤ
    "\u0625": ("\uFE87", "\uFE87", "\uFE88", "\uFE88"),  # إ
    "\u0626": ("\uFE89", "\uFE8B", "\uFE8C", "\uFE8A"),  # ئ
    "\u0627": ("\uFE8D", "\uFE8D", "\uFE8E", "\uFE8E"),  # ا
    "\u0628": ("\uFE8F", "\uFE91", "\uFE92", "\uFE90"),  # ب
    "\u0629": ("\uFE93", "\uFE93", "\uFE94", "\uFE94"),  # ة
    "\u062A": ("\uFE95", "\uFE97", "\uFE98", "\uFE96"),  # ت
    "\u062B": ("\uFE99", "\uFE9B", "\uFE9C", "\uFE9A"),  # ث
    "\u062C": ("\uFE9D", "\uFE9F", "\uFEA0", "\uFE9E"),  # ج
    "\u062D": ("\uFEA1", "\uFEA3", "\uFEA4", "\uFEA2"),  # ح
    "\u062E": ("\uFEA5", "\uFEA7", "\uFEA8", "\uFEA6"),  # خ
    "\u062F": ("\uFEA9", "\uFEA9", "\uFEAA", "\uFEAA"),  # د
    "\u0630": ("\uFEAB", "\uFEAB", "\uFEAC", "\uFEAC"),  # ذ
    "\u0631": ("\uFEAD", "\uFEAD", "\uFEAE", "\uFEAE"),  # ر
    "\u0632": ("\uFEAF", "\uFEAF", "\uFEB0", "\uFEB0"),  # ز
    "\u0633": ("\uFEB1", "\uFEB3", "\uFEB4", "\uFEB2"),  # س
    "\u0634": ("\uFEB5", "\uFEB7", "\uFEB8", "\uFEB6"),  # ش
    "\u0635": ("\uFEB9", "\uFEBB", "\uFEBC", "\uFEBA"),  # ص
    "\u0636": ("\uFEBD", "\uFEBF", "\uFEC0", "\uFEBE"),  # ض
    "\u0637": ("\uFEC1", "\uFEC3", "\uFEC4", "\uFEC2"),  # ط
    "\u0638": ("\uFEC5", "\uFEC7", "\uFEC8", "\uFEC6"),  # ظ
    "\u0639": ("\uFEC9", "\uFECB", "\uFECC", "\uFECA"),  # ع
    "\u063A": ("\uFECD", "\uFECF", "\uFED0", "\uFECE"),  # غ
    "\u0641": ("\uFED1", "\uFED3", "\uFED4", "\uFED2"),  # ف
    "\u0642": ("\uFED5", "\uFED7", "\uFED8", "\uFED6"),  # ق
    "\u0643": ("\uFED9", "\uFEDB", "\uFEDC", "\uFEDA"),  # ك
    "\u0644": ("\uFEDD", "\uFEDF", "\uFEE0", "\uFEDE"),  # ل
    "\u0645": ("\uFEE1", "\uFEE3", "\uFEE4", "\uFEE2"),  # م
    "\u0646": ("\uFEE5", "\uFEE7", "\uFEE8", "\uFEE6"),  # ن
    "\u0647": ("\uFEE9", "\uFEEB", "\uFEEC", "\uFEEA"),  # ه
    "\u0648": ("\uFEED", "\uFEED", "\uFEEE", "\uFEEE"),  # و
    "\u0649": ("\uFEEF", "\uFEEF", "\uFEF0", "\uFEF0"),  # ى
    "\u064A": ("\uFEF1", "\uFEF3", "\uFEF4", "\uFEF2"),  # ي
}

# لامات خاصة: لام + ألف بأشكالها -> صورة واحدة (منفصلة، نهائية)
_LAM_ALEF = {
    "\u0622": ("\uFEF5", "\uFEF6"),  # لآ
    "\u0623": ("\uFEF7", "\uFEF8"),  # لأ
    "\u0625": ("\uFEF9", "\uFEFA"),  # لإ
    "\u0627": ("\uFEFB", "\uFEFC"),  # لا
}

# الحروف التي لا تتّصل بما بعدها (تقطع الاتصال)
_NON_CONNECTING = set("\u0621\u0622\u0623\u0624\u0625\u0627"
                      "\u0629\u062F\u0630\u0631\u0632\u0648\u0649")

_HARAKAT = set("\u064B\u064C\u064D\u064E\u064F\u0650\u0651\u0652\u0670")
_LAM = "\u0644"
_BRACKET_SWAP = {"(": ")", ")": "(", "[": "]", "]": "[",
                 "{": "}", "}": "{", "<": ">", ">": "<"}


def _is_arabic_letter(ch):
    return ch in _FORMS or ch == _LAM


def _shape(text):
    """يحوّل الحروف العربية إلى صورها التقديمية حسب موضعها."""
    # نزيل الحركات من التحليل لكن لا نعرضها (تبسيط للواجهة)
    chars = [c for c in text if c not in _HARAKAT]
    n = len(chars)
    out = []
    i = 0
    while i < n:
        ch = chars[i]
        # دمج لام + ألف
        if ch == _LAM and i + 1 < n and chars[i + 1] in _LAM_ALEF:
            prev = chars[i - 1] if i > 0 else ""
            connect_before = _is_arabic_letter(prev) and prev not in _NON_CONNECTING
            iso, fin = _LAM_ALEF[chars[i + 1]]
            out.append(fin if connect_before else iso)
            i += 2
            continue
        if ch in _FORMS:
            prev = chars[i - 1] if i > 0 else ""
            nxt = chars[i + 1] if i + 1 < n else ""
            connect_before = _is_arabic_letter(prev) and prev not in _NON_CONNECTING
            connect_after = _is_arabic_letter(nxt) and ch not in _NON_CONNECTING
            iso, ini, med, fin = _FORMS[ch]
            if connect_before and connect_after:
                out.append(med)
            elif connect_before:
                out.append(fin)
            elif connect_after:
                out.append(ini)
            else:
                out.append(iso)
        else:
            out.append(ch)
        i += 1
    return out


def _is_shaped_arabic(ch):
    return "\uFE70" <= ch <= "\uFEFF"


def _is_strong_ltr(ch):
    return ("a" <= ch <= "z") or ("A" <= ch <= "Z")


def _is_digit(ch):
    return "0" <= ch <= "9"


def _bidi(shaped_chars):
    """
    ترتيب اتجاهي مبسّط لسطر أساسُه RTL:
      1) نعكس كامل التسلسل (يجعل العربي يُقرأ صحيحاً من اليمين لليسار).
      2) نُعيد عكس كل مقطع لاتيني/رقمي ليُقرأ يساراً ليمين كما يجب،
         ونقلب الأقواس لتناسب السياق RTL.
    """
    rev = [_BRACKET_SWAP.get(c, c) for c in reversed(shaped_chars)]
    out = []
    i = 0
    n = len(rev)
    while i < n:
        ch = rev[i]
        if _is_strong_ltr(ch) or _is_digit(ch):
            j = i
            while j < n and (_is_strong_ltr(rev[j]) or _is_digit(rev[j])
                             or rev[j] in ".,/:%+-"):
                j += 1
            seg = rev[i:j]
            # نزيل الرموز المعلّقة في نهاية المقطع لتبقى ملاصقة للعربي
            while seg and seg[-1] in ".,/:%+-" and len(seg) > 1:
                trailing = seg.pop()
                out.extend(reversed(seg))
                out.append(trailing)
                seg = []
                break
            else:
                out.extend(reversed(seg))
            i = j
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def reshape_rtl(text):
    """يعيد نصاً عربياً مُشكّلاً ومرتّباً من اليمين لليسار (احتياطي)."""
    shaped = _shape(text)
    return _bidi(shaped)
