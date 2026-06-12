"""
جلسات السوق — تحديد الجلسة النشطة حالياً (سيدني/طوكيو/لندن/نيويورك).

جلسات الفوركس الرئيسية بتوقيت UTC (تقريبية، تتغيّر ساعة مع التوقيت الصيفي):
  - سيدني:   22:00 → 07:00
  - طوكيو (آسيا): 00:00 → 09:00
  - لندن:    07:00 → 16:00
  - نيويورك: 12:00 → 21:00

التداخلات المهمّة (أعلى سيولة):
  - لندن/نيويورك: 12:00 → 16:00 (الأقوى)
  - سيدني/طوكيو: 00:00 → 07:00
"""
from datetime import datetime, timezone

SESSIONS = [
    {"name": "سيدني", "key": "sydney", "start": 22, "end": 7},
    {"name": "طوكيو (آسيا)", "key": "tokyo", "start": 0, "end": 9},
    {"name": "لندن", "key": "london", "start": 7, "end": 16},
    {"name": "نيويورك", "key": "newyork", "start": 12, "end": 21},
]


def _in_session(hour: int, start: int, end: int) -> bool:
    """هل الساعة (UTC) ضمن الجلسة؟ يتعامل مع الجلسات العابرة لمنتصف الليل."""
    if start <= end:
        return start <= hour < end
    return hour >= start or hour < end


def current_sessions(now: datetime = None) -> dict:
    """
    يعيد الجلسات النشطة الآن ومعلومات مفيدة:
      {utc_hour, active: [..], overlap: bool, label, next_session, next_in_hours}
    """
    now = now or datetime.now(timezone.utc)
    hour = now.hour

    active = [s for s in SESSIONS if _in_session(hour, s["start"], s["end"])]
    active_names = [s["name"] for s in active]

    # كشف التداخل القوي لندن/نيويورك
    keys = {s["key"] for s in active}
    overlap = False
    overlap_label = None
    if "london" in keys and "newyork" in keys:
        overlap = True
        overlap_label = "تداخل لندن/نيويورك (أعلى سيولة)"
    elif "sydney" in keys and "tokyo" in keys:
        overlap = True
        overlap_label = "تداخل سيدني/طوكيو (آسيوي)"

    if active_names:
        label = " + ".join(active_names)
    else:
        label = "خارج الجلسات الرئيسية (سيولة منخفضة)"

    # الجلسة التالية ومتى تبدأ
    next_session, next_in = None, None
    for delta in range(1, 25):
        h = (hour + delta) % 24
        starting = [s for s in SESSIONS if s["start"] == h]
        if starting:
            next_session = starting[0]["name"]
            next_in = delta
            break

    return {
        "utc_hour": hour,
        "utc_time": now.strftime("%H:%M UTC"),
        "active": active_names,
        "active_keys": list(keys),
        "overlap": overlap,
        "overlap_label": overlap_label,
        "label": label,
        "next_session": next_session,
        "next_in_hours": next_in,
    }


def session_table():
    """يعيد جدول الجلسات بأوقاتها (للعرض في الواجهة)."""
    return [{"name": s["name"], "key": s["key"],
             "start": f"{s['start']:02d}:00", "end": f"{s['end']:02d}:00"}
            for s in SESSIONS]
