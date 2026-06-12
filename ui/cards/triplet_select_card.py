"""
بطاقة المرحلة الثانية (الخطوة 1): اختيار ثلاثية وعرض نِسب الترابط.

تعرض الثلاثيات المتولّدة من المرحلة الأولى. عند اختيار ثلاثية تُفصّل:
  - نِسب الترابط الزوجية (A-B, A-C, B-C) لكل مقياس: سبيرمان/بيرسون/كندال.
  - تفكيك كل أصل إلى ذرّاته مع كود COT (CFTC) لكل ذرّة (أو "بلا كود").
كما يمكن ضبط "نسبة الترابط المطلوبة" (فلتر) لإبراز الأزواج القوية.
"""
import customtkinter as ctk

from core.database import Database
from core.cot_codes import atoms_with_codes
from ui import theme
from ui.utils import ar

METHODS_AR = {"spearman": "سبيرمان", "pearson": "بيرسون", "kendall": "كندال"}
PAIR_AR = {"ab": "أ-ب", "ac": "أ-ج", "bc": "ب-ج"}


class TripletSelectCard(ctk.CTkScrollableFrame):
    def __init__(self, master, triplets=None, on_success=None):
        super().__init__(master, fg_color=theme.CARD_BG, corner_radius=18)
        self.on_success = on_success
        self.db = Database()
        # إن لم تُمرّر ثلاثيات نقرؤها من قاعدة البيانات
        raw = triplets or self.db.list_triplets()
        # توحيد المفاتيح: الذاكرة تستخدم 'primary' وقاعدة البيانات 'primary_m'
        self.triplets = [self._normalize(t) for t in raw]
        self.selected = None
        self.req_ratio = 0.5

        self.grid_columnconfigure(0, weight=1)
        self._build()

    @staticmethod
    def _normalize(t):
        """يضمن وجود كلٍّ من 'primary' و'primary_m' مهما كان مصدر الثلاثية."""
        t = dict(t)
        pm = t.get("primary_m") or t.get("primary") or "spearman"
        t["primary_m"] = pm
        t["primary"] = pm
        return t

    # -------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 24}
        r = 0
        ctk.CTkLabel(self, text=ar("🎯 المرحلة 2: اختيار الثلاثية ونِسب الترابط"),
                     font=theme.FONT_TITLE).grid(row=r, column=0, sticky="e",
                                                 pady=(22, 6), **pad); r += 1

        if not self.triplets:
            ctk.CTkLabel(self, text=ar("لا توجد ثلاثيات. ارجع للمرحلة 1 وولّدها أولاً."),
                         font=theme.FONT_SUBTITLE, text_color=theme.NEUTRAL_ORANGE).grid(
                row=r, column=0, sticky="e", pady=20, **pad)
            return

        ctk.CTkLabel(self, text=ar(f"عدد الثلاثيات المتاحة: {len(self.triplets)}"),
                     font=theme.FONT_SUBTITLE, text_color=theme.TEXT_MUTED).grid(
            row=r, column=0, sticky="e", pady=(0, 12), **pad); r += 1

        # اختيار الثلاثية من قائمة
        self._labels = [self._triplet_label(t) for t in self.triplets]
        self.menu = ctk.CTkOptionMenu(self, values=self._labels,
                                      command=self._on_select,
                                      font=theme.FONT_BODY, dynamic_resizing=False)
        self.menu.grid(row=r, column=0, sticky="ew", **pad); r += 1

        # نسبة الترابط المطلوبة
        rr = ctk.CTkFrame(self, fg_color="transparent")
        rr.grid(row=r, column=0, sticky="ew", pady=(12, 0), **pad); r += 1
        rr.grid_columnconfigure(0, weight=1)
        self.ratio_label = ctk.CTkLabel(rr, text=ar("نسبة الترابط المطلوبة: 0.50"),
                                        font=theme.FONT_BODY)
        self.ratio_label.grid(row=0, column=1, sticky="e")
        self.ratio_slider = ctk.CTkSlider(rr, from_=0.1, to=0.95,
                                          command=self._on_ratio)
        self.ratio_slider.set(0.5)
        self.ratio_slider.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        # منطقة التفاصيل
        self.detail = ctk.CTkFrame(self, fg_color="transparent")
        self.detail.grid(row=r, column=0, sticky="ew", pady=(14, 0), **pad); r += 1
        self.detail.grid_columnconfigure(0, weight=1)

        # زر المرحلة التالية
        self.next_btn = ctk.CTkButton(
            self, text=ar("التالي: جلب البيانات على الأطر الثمانية  ➜"),
            height=46, font=theme.FONT_BUTTON, state="disabled",
            fg_color=theme.UP_GREEN, hover_color="#16A34A", command=self._go_next)
        self.next_btn.grid(row=r, column=0, sticky="ew", pady=(16, 24), **pad)

        # اختَر الأولى تلقائياً
        self.menu.set(self._labels[0])
        self._on_select(self._labels[0])

    # -------------------------------------------------------- أدوات
    def _triplet_label(self, t):
        return (f"{t['symbol_a']} · {t['symbol_b']} · {t['symbol_c']}  "
                f"(score {t['score']})")

    def _on_ratio(self, val):
        self.req_ratio = round(float(val), 2)
        self.ratio_label.configure(text=ar(f"نسبة الترابط المطلوبة: {self.req_ratio:.2f}"))
        if self.selected:
            self._render_detail(self.selected)

    def _on_select(self, label):
        idx = self._labels.index(label)
        self.selected = self.triplets[idx]
        self._render_detail(self.selected)
        self.next_btn.configure(state="normal")

    def _color_for(self, value):
        v = abs(value)
        if v >= max(self.req_ratio, 0.75):
            return theme.UP_GREEN
        if v >= self.req_ratio:
            return theme.NEUTRAL_ORANGE
        return theme.DOWN_RED

    # -------------------------------------------------------- التفاصيل
    def _render_detail(self, t):
        for w in self.detail.winfo_children():
            w.destroy()
        row = 0

        # أسماء الأصول
        names = f"{t['symbol_a']}   —   {t['symbol_b']}   —   {t['symbol_c']}"
        ctk.CTkLabel(self.detail, text=ar(names), font=theme.FONT_TITLE).grid(
            row=row, column=0, sticky="e", pady=(0, 2)); row += 1
        ctk.CTkLabel(self.detail,
                     text=ar(f"المقياس الأساسي للتوليد: {METHODS_AR.get(t['primary_m'], t['primary_m'])}"),
                     font=theme.FONT_BODY, text_color=theme.TEXT_MUTED).grid(
            row=row, column=0, sticky="e", pady=(0, 10)); row += 1

        # جدول النِسب: صف لكل زوج، عمود لكل مقياس
        table = ctk.CTkFrame(self.detail, fg_color=theme.BG, corner_radius=12)
        table.grid(row=row, column=0, sticky="ew", pady=(0, 12)); row += 1
        for c in range(4):
            table.grid_columnconfigure(c, weight=1)

        # رؤوس الأعمدة
        ctk.CTkLabel(table, text=ar("الزوج"), font=theme.FONT_LABEL).grid(
            row=0, column=3, padx=8, pady=8)
        for ci, m in enumerate(("spearman", "pearson", "kendall")):
            ctk.CTkLabel(table, text=ar(METHODS_AR[m]), font=theme.FONT_LABEL).grid(
                row=0, column=2 - ci, padx=8, pady=8)

        pair_names = {
            "ab": f"{t['symbol_a']}–{t['symbol_b']}",
            "ac": f"{t['symbol_a']}–{t['symbol_c']}",
            "bc": f"{t['symbol_b']}–{t['symbol_c']}",
        }
        for ri, pair in enumerate(("ab", "ac", "bc"), start=1):
            ctk.CTkLabel(table, text=pair_names[pair], font=theme.FONT_BODY).grid(
                row=ri, column=3, padx=8, pady=6)
            for ci, m in enumerate(("spearman", "pearson", "kendall")):
                val = t[f"{m}_{pair}"]
                ctk.CTkLabel(table, text=f"{val:+.3f}", font=theme.FONT_BODY,
                             text_color=self._color_for(val)).grid(
                    row=ri, column=2 - ci, padx=8, pady=6)

        # صف المتوسطات
        ctk.CTkLabel(table, text=ar("المتوسط |r|"), font=theme.FONT_LABEL).grid(
            row=4, column=3, padx=8, pady=6)
        for ci, m in enumerate(("spearman", "pearson", "kendall")):
            ctk.CTkLabel(table, text=f"{t[f'{m}_avg']:.3f}", font=theme.FONT_LABEL,
                         text_color=self._color_for(t[f"{m}_avg"])).grid(
                row=4, column=2 - ci, padx=8, pady=6)

        # تفكيك الذرّات وأكواد COT
        ctk.CTkLabel(self.detail, text=ar("تفكيك الذرّات وأكواد COT (CFTC):"),
                     font=theme.FONT_LABEL).grid(row=row, column=0, sticky="e",
                                                 pady=(4, 6)); row += 1
        for sym in (t["symbol_a"], t["symbol_b"], t["symbol_c"]):
            self._atoms_row(sym, row); row += 1

    def _atoms_row(self, symbol, grid_row):
        box = ctk.CTkFrame(self.detail, fg_color=theme.BG, corner_radius=10)
        box.grid(row=grid_row, column=0, sticky="ew", pady=3)
        box.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(box, text=ar(symbol), font=theme.FONT_LABEL).grid(
            row=0, column=0, sticky="e", padx=12, pady=(8, 2))

        parts = []
        for a in atoms_with_codes(symbol):
            if a["has_code"]:
                parts.append(f"{a['atom']} → {a['code']} ({a['description']})")
            elif a["known_no_code"]:
                parts.append(f"{a['atom']} → {ar('بلا عقد COT')}")
            else:
                parts.append(f"{a['atom']} → {ar('كود غير معروف')}")
        txt = "   |   ".join(parts)
        # لون: أخضر إن كل الذرّات لها كود، برتقالي إن بعضها بلا كود
        allcoded = all(a["has_code"] for a in atoms_with_codes(symbol))
        ctk.CTkLabel(box, text=ar(txt), font=theme.FONT_BODY,
                     text_color=theme.UP_GREEN if allcoded else theme.NEUTRAL_ORANGE,
                     justify="right", wraplength=440).grid(
            row=1, column=0, sticky="e", padx=12, pady=(0, 8))

    def _go_next(self):
        if callable(self.on_success):
            self.on_success(self.selected)
