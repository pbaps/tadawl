"""
أدوات معالجة النص العربي للعرض في Tkinter/CustomTkinter.

ترتيب الأفضلية:
  1) arabic-reshaper + python-bidi إن كانتا مثبّتتين (الأدقّ).
  2) معالج احتياطي مدمج (ui/arabic_fallback.py) — يعمل بلا أي مكتبة خارجية،
     فيضمن ألا يظهر النص مقلوباً أبداً حتى دون تثبيت شيء.

AR_MODE يخبر بقية البرنامج بالوضع الحالي ("lib" / "fallback") لعرضه إعلامياً.
"""

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    _LIB_OK = True
except Exception:  # noqa: BLE001
    _LIB_OK = False

from ui.arabic_fallback import reshape_rtl as _fallback_reshape

if _LIB_OK:
    _reshaper = arabic_reshaper.ArabicReshaper(configuration={
        "delete_harakat": False, "support_ligatures": True,
    })

AR_MODE = "lib" if _LIB_OK else "fallback"
# نُبقي AR_OK دائماً True لأن لدينا احتياطياً يعمل دائماً
AR_OK = True


def _has_arabic(text):
    return any("\u0600" <= ch <= "\u06FF" or "\uFE70" <= ch <= "\uFEFF"
               for ch in text)


def ar(text):
    """نص عربي جاهز للعرض الصحيح (موصول ومن اليمين لليسار)."""
    if text is None:
        return ""
    text = str(text)
    if not _has_arabic(text):
        return text
    try:
        if _LIB_OK:
            return get_display(_reshaper.reshape(text))
        return _fallback_reshape(text)
    except Exception:  # noqa: BLE001
        try:
            return _fallback_reshape(text)
        except Exception:  # noqa: BLE001
            return text
