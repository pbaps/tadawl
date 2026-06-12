"""
مدير المخاطر المركزي (Portfolio Risk Manager) — جديد في v6.0.

كان النظام يحسب حجم الصفقة الواحدة فقط، بلا أي حماية على مستوى المحفظة —
مفارقة في نظام مبني أصلاً على الترابط: فتح 3 صفقات على ثلاثية مترابطة 0.9
يعني عملياً مخاطرة واحدة مضروبة في 3. هذه الوحدة تضيف:

  1. حدّ الخسارة اليومي (Daily Loss Limit) مع Kill Switch تلقائي.
  2. حدّ التعرض الكلي المتزامن (Max Open Risk).
  3. التعرض المعدّل بالارتباط: صفقة جديدة على أصل مرتبط بصفقة قائمة
     تُحتسب مخاطرتها الفعلية = المخاطرة الاسمية × (1 + |r|) ويُقلَّص
     حجمها أو تُرفض إذا تجاوزت السقف.
  4. حدّ عدد الصفقات المتزامنة، وحدّ صفقة واحدة لكل أصل.

الاستخدام:
    rm = RiskManager(initial_capital=10000)
    check = rm.can_open("XAUUSD", risk_amount=100, corr_with_open=0.85)
    if check["allowed"]:
        rm.register_open("XAUUSD", risk_amount=check["adjusted_risk"])
    ...
    rm.register_close("XAUUSD", pnl=-40)
"""
from dataclasses import dataclass, field
from datetime import date


@dataclass
class RiskLimits:
    max_daily_loss_percent: float = 3.0     # إيقاف اليوم عند خسارة 3% من رأس المال
    max_open_risk_percent: float = 5.0      # سقف المخاطرة المفتوحة المتزامنة
    max_risk_per_trade_percent: float = 1.0 # سقف مخاطرة الصفقة الواحدة
    max_concurrent_trades: int = 5
    correlation_threshold: float = 0.7      # فوقه يُفعَّل تعديل الارتباط


@dataclass
class OpenPosition:
    symbol: str
    risk_amount: float


@dataclass
class RiskManager:
    initial_capital: float = 10000.0
    limits: RiskLimits = field(default_factory=RiskLimits)

    _open: dict = field(default_factory=dict)        # symbol -> OpenPosition
    _daily_pnl: float = 0.0
    _daily_date: date = field(default_factory=date.today)
    _kill_switch: bool = False
    _kill_reason: str = ""

    # ---------------- حالة داخلية ----------------
    def _roll_day(self):
        today = date.today()
        if today != self._daily_date:
            self._daily_date = today
            self._daily_pnl = 0.0
            if self._kill_reason.startswith("حدّ الخسارة اليومي"):
                self._kill_switch = False
                self._kill_reason = ""

    @property
    def open_risk(self) -> float:
        return sum(p.risk_amount for p in self._open.values())

    @property
    def daily_pnl(self) -> float:
        self._roll_day()
        return self._daily_pnl

    @property
    def kill_switch_active(self) -> bool:
        self._roll_day()
        return self._kill_switch

    # ---------------- القرارات ----------------
    def can_open(self, symbol: str, risk_amount: float,
                 corr_with_open: float = 0.0) -> dict:
        """
        هل يُسمح بفتح صفقة؟ يعيد:
          {allowed, adjusted_risk, reason}
        corr_with_open: أعلى |ارتباط| بين الأصل الجديد وأي أصل مفتوح حالياً.
        """
        self._roll_day()

        if self._kill_switch:
            return self._deny(f"Kill Switch مفعّل: {self._kill_reason}")

        if symbol in self._open:
            return self._deny("توجد صفقة مفتوحة على نفس الأصل بالفعل.")

        if len(self._open) >= self.limits.max_concurrent_trades:
            return self._deny(
                f"بلوغ حدّ الصفقات المتزامنة ({self.limits.max_concurrent_trades}).")

        per_trade_cap = self.initial_capital * self.limits.max_risk_per_trade_percent / 100
        if risk_amount > per_trade_cap:
            return self._deny(
                f"مخاطرة الصفقة ({risk_amount:.2f}) تتجاوز سقف الصفقة الواحدة ({per_trade_cap:.2f}).")

        # التعديل بالارتباط: الصفقة المرتبطة بصفقة قائمة "تستهلك" مخاطرة أكبر
        corr = abs(corr_with_open)
        adjusted_risk = risk_amount
        corr_note = ""
        if corr >= self.limits.correlation_threshold:
            effective = risk_amount * (1 + corr)
            open_cap = self.initial_capital * self.limits.max_open_risk_percent / 100
            if self.open_risk + effective > open_cap:
                # محاولة تقليص الحجم بدل الرفض المباشر
                room = open_cap - self.open_risk
                shrunk = room / (1 + corr)
                if shrunk < per_trade_cap * 0.25:  # أقل من ربع المخاطرة المعيارية = لا جدوى
                    return self._deny(
                        f"التعرض المعدّل بالارتباط (|r|={corr:.2f}) يتجاوز سقف "
                        f"المخاطرة المفتوحة ({self.limits.max_open_risk_percent}%).")
                adjusted_risk = round(shrunk, 2)
                corr_note = (f" — قُلِّص حجم المخاطرة من {risk_amount:.2f} إلى "
                             f"{adjusted_risk:.2f} بسبب ارتباط |r|={corr:.2f} بصفقة قائمة.")
            else:
                adjusted_risk = risk_amount
                corr_note = f" — تنبيه: ارتباط مرتفع |r|={corr:.2f} بصفقة قائمة."

        open_cap = self.initial_capital * self.limits.max_open_risk_percent / 100
        eff = adjusted_risk * (1 + corr) if corr >= self.limits.correlation_threshold else adjusted_risk
        if self.open_risk + eff > open_cap:
            return self._deny(
                f"إجمالي المخاطرة المفتوحة ({self.open_risk:.2f} + {eff:.2f}) "
                f"يتجاوز السقف ({open_cap:.2f}).")

        return {"allowed": True, "adjusted_risk": adjusted_risk,
                "reason": "مسموح" + corr_note}

    def register_open(self, symbol: str, risk_amount: float):
        self._open[symbol] = OpenPosition(symbol, risk_amount)

    def register_close(self, symbol: str, pnl: float):
        self._roll_day()
        self._open.pop(symbol, None)
        self._daily_pnl += pnl
        daily_cap = self.initial_capital * self.limits.max_daily_loss_percent / 100
        if self._daily_pnl <= -daily_cap:
            self._kill_switch = True
            self._kill_reason = (
                f"حدّ الخسارة اليومي ({self.limits.max_daily_loss_percent}%) "
                f"تحقق: {self._daily_pnl:.2f}. لا صفقات جديدة حتى الغد.")

    def force_kill(self, reason: str = "إيقاف يدوي"):
        self._kill_switch = True
        self._kill_reason = reason

    def reset_kill(self):
        self._kill_switch = False
        self._kill_reason = ""

    def status(self) -> dict:
        self._roll_day()
        return {
            "kill_switch": self._kill_switch,
            "kill_reason": self._kill_reason,
            "daily_pnl": round(self._daily_pnl, 2),
            "open_positions": list(self._open.keys()),
            "open_risk": round(self.open_risk, 2),
            "limits": {
                "max_daily_loss_percent": self.limits.max_daily_loss_percent,
                "max_open_risk_percent": self.limits.max_open_risk_percent,
                "max_risk_per_trade_percent": self.limits.max_risk_per_trade_percent,
                "max_concurrent_trades": self.limits.max_concurrent_trades,
            },
        }

    @staticmethod
    def _deny(reason: str) -> dict:
        return {"allowed": False, "adjusted_risk": 0.0, "reason": reason}


# ====================================================================
# بوابة المخاطر التاريخية — للاختبار الخلفي (v6.1)
# ====================================================================
class HistoricalRiskGate:
    """
    نسخة من منطق RiskManager تعمل على "زمن المحاكاة" بدل ساعة النظام،
    لتُدمج داخل الاختبار الخلفي وتحاكي تاريخياً:

      1. التعرض المتزامن الحقيقي: تتبّع الصفقات المفتوحة بأوقات خروجها
         الفعلية (الحلقة القديمة كانت تعالج الصفقات تسلسلياً وتتجاهل تداخلها).
      2. التعديل بالارتباط: صفقة على أصل مرتبط ≥ العتبة بصفقة مفتوحة
         تُحتسب مخاطرتها ×(1+|r|) ويُقلَّص حجمها أو تُرفض.
      3. حدّ الخسارة اليومي + Kill Switch بتاريخ المحاكاة (يُرفع تلقائياً
         مع أول صفقة في يوم جديد).

    الاستخدام داخل حلقة الباكتيست (الأوقات pd.Timestamp تصاعدية):
        gate = HistoricalRiskGate(initial_capital, limits)
        gate.process_exits(now)                      # أغلق ما انتهى وقته
        chk = gate.can_open(sym, risk, corr, now)    # قرار + حجم معدّل
        gate.register_open(sym, chk["adjusted_risk"], exit_time, pnl)
    """

    def __init__(self, initial_capital: float, limits: RiskLimits | None = None):
        self.initial_capital = float(initial_capital)
        self.limits = limits or RiskLimits()
        self._open = []          # [{symbol, risk, exit_time, pnl}]
        self._daily_pnl = 0.0
        self._daily_date = None  # date بتوقيت المحاكاة
        self._killed = False
        self._kill_reason = ""
        self.stats = {"denied": 0, "shrunk": 0, "kill_days": 0}

    # ---------- زمن المحاكاة ----------
    def _roll_day(self, when):
        d = when.date() if hasattr(when, "date") else when
        if self._daily_date != d:
            self._daily_date = d
            self._daily_pnl = 0.0
            if self._killed:
                self._killed = False
                self._kill_reason = ""

    def process_exits(self, now):
        """يغلق كل صفقة انتهى وقت خروجها ويحجز ربحها/خسارتها في يومها."""
        still_open = []
        for p in sorted(self._open, key=lambda x: x["exit_time"]):
            if p["exit_time"] <= now:
                self._roll_day(p["exit_time"])
                self._daily_pnl += p["pnl"]
                cap = self.initial_capital * self.limits.max_daily_loss_percent / 100
                if self._daily_pnl <= -cap and not self._killed:
                    self._killed = True
                    self.stats["kill_days"] += 1
                    self._kill_reason = (
                        f"حدّ الخسارة اليومي ({self.limits.max_daily_loss_percent}%) "
                        f"تحقق يوم {self._daily_date}.")
            else:
                still_open.append(p)
        self._open = still_open

    # ---------- القرار ----------
    @property
    def open_risk(self) -> float:
        return sum(p["risk"] for p in self._open)

    def open_symbols(self) -> list:
        return [p["symbol"] for p in self._open]

    def can_open(self, symbol: str, risk_amount: float,
                 corr_with_open: float, when) -> dict:
        self._roll_day(when)

        if self._killed:
            self.stats["denied"] += 1
            return {"allowed": False, "adjusted_risk": 0.0,
                    "reason": f"🛡️ Kill Switch: {self._kill_reason}"}

        if any(p["symbol"] == symbol for p in self._open):
            self.stats["denied"] += 1
            return {"allowed": False, "adjusted_risk": 0.0,
                    "reason": "🛡️ صفقة مفتوحة على نفس الأصل لم تُغلق بعد."}

        if len(self._open) >= self.limits.max_concurrent_trades:
            self.stats["denied"] += 1
            return {"allowed": False, "adjusted_risk": 0.0,
                    "reason": f"🛡️ بلوغ حدّ الصفقات المتزامنة ({self.limits.max_concurrent_trades})."}

        corr = abs(corr_with_open or 0.0)
        open_cap = self.initial_capital * self.limits.max_open_risk_percent / 100
        factor = (1 + corr) if corr >= self.limits.correlation_threshold else 1.0
        effective = risk_amount * factor

        if self.open_risk + effective > open_cap:
            room = open_cap - self.open_risk
            shrunk = room / factor if factor > 0 else 0.0
            if shrunk < risk_amount * 0.25:
                self.stats["denied"] += 1
                return {"allowed": False, "adjusted_risk": 0.0,
                        "reason": (f"🛡️ التعرض المعدّل بالارتباط (|r|={corr:.2f}) يتجاوز "
                                   f"سقف المخاطرة المفتوحة ({self.limits.max_open_risk_percent}%).")}
            self.stats["shrunk"] += 1
            return {"allowed": True, "adjusted_risk": round(shrunk, 2),
                    "reason": (f"🛡️ قُلِّص الحجم من {risk_amount:.2f} إلى {shrunk:.2f} "
                               f"(ارتباط |r|={corr:.2f} مع {', '.join(self.open_symbols())}).")}

        note = (f"⚠️ ارتباط مرتفع |r|={corr:.2f} مع صفقة قائمة"
                if corr >= self.limits.correlation_threshold else "")
        return {"allowed": True, "adjusted_risk": risk_amount, "reason": note}

    def register_open(self, symbol: str, risk_amount: float, exit_time, pnl: float):
        """يسجل الصفقة كمفتوحة حتى exit_time مع نتيجتها المعروفة من المحاكاة."""
        self._open.append({"symbol": symbol, "risk": risk_amount,
                           "exit_time": exit_time, "pnl": pnl})

    def summary(self) -> dict:
        return {
            "trades_denied_by_risk_gate": self.stats["denied"],
            "trades_shrunk_by_correlation": self.stats["shrunk"],
            "daily_kill_switch_activations": self.stats["kill_days"],
            "limits": {
                "max_daily_loss_percent": self.limits.max_daily_loss_percent,
                "max_open_risk_percent": self.limits.max_open_risk_percent,
                "max_concurrent_trades": self.limits.max_concurrent_trades,
                "correlation_threshold": self.limits.correlation_threshold,
            },
        }
