"""
ثيم الواجهة: الألوان والخطوط.
نظام الألوان حسب المواصفات:
  - صعود  : أخضر  + سهم لأعلى
  - هبوط  : أحمر  + سهم لأسفل
  - محايد : برتقالي (Neutral / لا إشارة)
"""

# مظهر CustomTkinter العام
APPEARANCE_MODE = "dark"
COLOR_THEME = "blue"

# ألوان الإشارات
UP_GREEN = "#22C55E"
DOWN_RED = "#EF4444"
NEUTRAL_ORANGE = "#F59E0B"

# ألوان السطح
BG = "#0F172A"          # خلفية النافذة
CARD_BG = "#1E293B"     # خلفية البطاقة
CARD_BORDER = "#334155"
TEXT_MUTED = "#94A3B8"
ACCENT = "#3B82F6"

# الخطوط (Segoe UI يدعم العربية جيداً على ويندوز)
FONT_FAMILY = "Segoe UI"
FONT_TITLE = (FONT_FAMILY, 22, "bold")
FONT_SUBTITLE = (FONT_FAMILY, 13)
FONT_LABEL = (FONT_FAMILY, 13)
FONT_BODY = (FONT_FAMILY, 12)
FONT_BUTTON = (FONT_FAMILY, 14, "bold")

# رموز الأسهم
ARROW_UP = "▲"
ARROW_DOWN = "▼"
DOT_NEUTRAL = "●"
