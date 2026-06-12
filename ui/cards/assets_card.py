"""
بطاقة المرحلة الأولى: جمع الأصول عالية التقلّب وتوليد الثلاثيات المترابطة.

تحسينات المراقبة والأداء:
  - لوحة سجلّ حيّة (console) تعرض كل ما يجري في الخلفية لحظياً.
  - التقاط أي خطأ وإظهاره بدل اختفائه بصمت (مع كتابته في logs/app.log).
  - فحص رموز Market Watch فقط افتراضياً + سقف لعدد الرموز (تسريع كبير).
  - جلب بيانات كل رمز مرة واحدة (cache) وإعادة استخدامها في حساب الارتباط.
"""
import time
import threading
import traceback

import customtkinter as ctk

from core import market_data as md
from core.correlation import (log_returns, correlation_matrices,
                              generate_triplets)
from core.database import Database
from core.logger import get_logger
from ui import theme
from ui.utils import ar

CATEGORIES = ["forex", "metals", "energy", "crypto",
              "indices", "bonds", "commodities"]
CATEGORY_AR = {"forex": "عملات", "metals": "معادن", "energy": "طاقة/نفط",
               "crypto": "رقمية", "indices": "مؤشرات", "bonds": "سندات",
               "commodities": "سلع", "other": "أخرى"}
TIMEFRAMES = ["MN1", "W1", "D1", "H4", "H1", "M15", "M5", "M1"]
METHODS_AR = {"spearman": "سبيرمان", "pearson": "بيرسون", "kendall": "كندال"}

# سقف أعلى لعدد الشموع لكل إطار: يمنع طلب تاريخ أعمق مما يملكه الوسيط
# (الطلب الزائد يجعل MT5 ينتظر مهلة السيرفر لكل رمز = بطء شديد).
# هذه القيم كافية تماماً لحساب الارتباط.
BARS_SOFT_CAP = {
    "MN1": 240, "W1": 600, "D1": 1500, "H4": 2000,
    "H1": 3000, "M15": 5000, "M5": 6000, "M1": 10000,
}


class AssetsCard(ctk.CTkScrollableFrame):
    def __init__(self, master, on_success=None):
        super().__init__(master, fg_color=theme.CARD_BG, corner_radius=18)
        self.on_success = on_success
        self.db = Database()
        self.log = get_logger("stage1")
        self.universe = []
        self.triplets = []
        self._closes_cache = {}     # {symbol: Series} لتفادي الطلب المزدوج
        self._t0 = time.time()

        self.grid_columnconfigure(0, weight=1)
        self._build()

    # ------------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 24}
        r = 0
        ctk.CTkLabel(self, text=ar("📊 المرحلة 1: الأصول والثلاثيات المترابطة"),
                     font=theme.FONT_TITLE).grid(row=r, column=0, sticky="e",
                                                 pady=(22, 14), **pad); r += 1

        # ---- لوحة الإعدادات ----
        cfg = ctk.CTkFrame(self, fg_color="transparent")
        cfg.grid(row=r, column=0, sticky="ew", **pad); r += 1
        cfg.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(cfg, text=ar("الإطار الزمني"),
                     font=theme.FONT_BODY).grid(row=0, column=1, sticky="e")
        self.tf_menu = ctk.CTkOptionMenu(cfg, values=TIMEFRAMES, font=theme.FONT_BODY)
        self.tf_menu.set("D1")
        self.tf_menu.grid(row=0, column=0, sticky="ew", pady=4, padx=(0, 8))

        ctk.CTkLabel(cfg, text=ar("عدد الشموع"),
                     font=theme.FONT_BODY).grid(row=1, column=1, sticky="e")
        self.bars_entry = ctk.CTkEntry(cfg, font=theme.FONT_BODY, justify="right")
        self.bars_entry.insert(0, "250")
        self.bars_entry.grid(row=1, column=0, sticky="ew", pady=4, padx=(0, 8))

        ctk.CTkLabel(cfg, text=ar("أعلى تقلّباً (عدد)"),
                     font=theme.FONT_BODY).grid(row=2, column=1, sticky="e")
        self.topn_entry = ctk.CTkEntry(cfg, font=theme.FONT_BODY, justify="right")
        self.topn_entry.insert(0, "40")
        self.topn_entry.grid(row=2, column=0, sticky="ew", pady=4, padx=(0, 8))

        ctk.CTkLabel(cfg, text=ar("أقصى عدد رموز للفحص"),
                     font=theme.FONT_BODY).grid(row=3, column=1, sticky="e")
        self.maxsym_entry = ctk.CTkEntry(cfg, font=theme.FONT_BODY, justify="right")
        self.maxsym_entry.insert(0, "300")
        self.maxsym_entry.grid(row=3, column=0, sticky="ew", pady=4, padx=(0, 8))

        ctk.CTkLabel(cfg, text=ar("المقياس الأساسي"),
                     font=theme.FONT_BODY).grid(row=4, column=1, sticky="e")
        self.method_menu = ctk.CTkOptionMenu(
            cfg, values=[ar(METHODS_AR[m]) for m in ("spearman", "pearson", "kendall")],
            font=theme.FONT_BODY)
        self.method_menu.grid(row=4, column=0, sticky="ew", pady=4, padx=(0, 8))
        self._method_lookup = {ar(METHODS_AR[m]): m
                               for m in ("spearman", "pearson", "kendall")}

        self.th_label = ctk.CTkLabel(cfg, text=ar("عتبة الارتباط: 0.50"),
                                     font=theme.FONT_BODY)
        self.th_label.grid(row=5, column=1, sticky="e", pady=(8, 0))
        self.th_slider = ctk.CTkSlider(cfg, from_=0.1, to=0.95,
                                       command=self._on_threshold)
        self.th_slider.set(0.5)
        self.th_slider.grid(row=5, column=0, sticky="ew", pady=(8, 0), padx=(0, 8))

        # خيار السرعة: Market Watch فقط
        self.only_visible_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(self, text=ar("فحص رموز Market Watch فقط (أسرع وأكثر استقراراً)"),
                        variable=self.only_visible_var,
                        font=theme.FONT_BODY).grid(row=r, column=0, sticky="e",
                                                   pady=(10, 0), **pad); r += 1

        # ---- اختيار الفئات ----
        ctk.CTkLabel(self, text=ar("الفئات المشمولة:"), font=theme.FONT_LABEL).grid(
            row=r, column=0, sticky="e", pady=(10, 4), **pad); r += 1
        cats = ctk.CTkFrame(self, fg_color="transparent")
        cats.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.cat_vars = {}
        for i, c in enumerate(CATEGORIES):
            v = ctk.BooleanVar(value=True)
            self.cat_vars[c] = v
            ctk.CTkCheckBox(cats, text=ar(CATEGORY_AR[c]), variable=v,
                            font=theme.FONT_BODY).grid(
                row=i // 4, column=i % 4, sticky="e", padx=8, pady=4)

        # ---- الأزرار ----
        self.load_btn = ctk.CTkButton(
            self, text=ar("① تحميل الأصول وقياس التقلّب"), height=44,
            font=theme.FONT_BUTTON, command=self._on_load_clicked)
        self.load_btn.grid(row=r, column=0, sticky="ew", pady=(16, 6), **pad); r += 1

        self.gen_btn = ctk.CTkButton(
            self, text=ar("② توليد الثلاثيات المترابطة"), height=44,
            font=theme.FONT_BUTTON, state="disabled",
            command=self._on_generate_clicked)
        self.gen_btn.grid(row=r, column=0, sticky="ew", pady=6, **pad); r += 1

        self.status = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                   justify="right", wraplength=440)
        self.status.grid(row=r, column=0, sticky="e", pady=(4, 4), **pad); r += 1

        # ---- لوحة السجلّ الحيّة ----
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.grid(row=r, column=0, sticky="ew", **pad); r += 1
        head.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(head, text=ar("سجلّ التنفيذ (مباشر):"),
                     font=theme.FONT_LABEL).grid(row=0, column=1, sticky="e")
        ctk.CTkButton(head, text=ar("مسح"), width=60, height=26,
                      font=theme.FONT_BODY, command=self._clear_console).grid(
            row=0, column=0, sticky="w")
        self.console = ctk.CTkTextbox(self, height=150, font=("Consolas", 11),
                                      fg_color=theme.BG, wrap="word")
        self.console.grid(row=r, column=0, sticky="ew", pady=(2, 6), **pad); r += 1
        self.console.configure(state="disabled")

        # ---- منطقة النتائج ----
        self.results = ctk.CTkFrame(self, fg_color="transparent")
        self.results.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.results.grid_columnconfigure(0, weight=1)

        # ---- المرحلة التالية ----
        self.next_btn = ctk.CTkButton(
            self, text=ar("المرحلة التالية: اختيار ثلاثية وجلب البيانات  ➜"),
            height=46, font=theme.FONT_BUTTON, state="disabled",
            fg_color=theme.UP_GREEN, hover_color="#16A34A", command=self._go_next)
        self.next_btn.grid(row=r, column=0, sticky="ew", pady=(12, 24), **pad)

        self._console("جاهز. اضبط الإعدادات ثم اضغط ① للبدء.")

    # ------------------------------------------------------------ أدوات
    def _on_threshold(self, val):
        self.th_label.configure(text=ar(f"عتبة الارتباط: {float(val):.2f}"))

    def _set_status(self, text, color=theme.TEXT_MUTED):
        self.after(0, lambda: self.status.configure(text=ar(text), text_color=color))

    def _console(self, msg, level="info"):
        getattr(self.log, level, self.log.info)(msg)
        line = f"[{time.strftime('%H:%M:%S')}] {msg}\n"

        def append():
            try:
                self.console.configure(state="normal")
                self.console.insert("end", line)
                self.console.see("end")
                self.console.configure(state="disabled")
            except Exception:
                pass
        self.after(0, append)

    def _clear_console(self):
        self.console.configure(state="normal")
        self.console.delete("1.0", "end")
        self.console.configure(state="disabled")

    def _progress(self, i, total, sym):
        elapsed = time.time() - self._t0
        self._set_status(f"{i}/{total}: {sym}  —  {elapsed:.0f} ث",
                         theme.NEUTRAL_ORANGE)
        self.log.debug(f"{i}/{total} {sym}")
        step = max(1, total // 10)
        if total and (i == 1 or i == total or i % step == 0):
            self._console(f"… {i}/{total} ({100 * i // total}%) — آخر رمز: {sym}")

    def _selected_categories(self):
        return [c for c, v in self.cat_vars.items() if v.get()]

    def _tf_const(self):
        return md.timeframe_map().get(self.tf_menu.get())

    def _int(self, entry, default):
        try:
            return max(1, int(entry.get().strip()))
        except ValueError:
            return default

    # -------------------------------------------------- ① تحميل الأصول
    def _on_load_clicked(self):
        if not md.MT5_AVAILABLE:
            self._console("مكتبة MetaTrader5 غير متاحة في هذه البيئة.", "error")
            self._set_status("MetaTrader5 غير متاحة.", theme.DOWN_RED)
            return
        self.load_btn.configure(state="disabled")
        self.gen_btn.configure(state="disabled")
        self._t0 = time.time()
        threading.Thread(target=self._do_load, daemon=True).start()

    def _do_load(self):
        try:
            tf_name = self.tf_menu.get()
            tf_const = self._tf_const()
            bars = self._int(self.bars_entry, 250)
            cap = BARS_SOFT_CAP.get(tf_name, 5000)
            if bars > cap:
                self._console(f"عدد الشموع المطلوب ({bars}) يتجاوز الحدّ الآمن "
                              f"للإطار {tf_name} — سيُخفَّض إلى {cap} لتفادي "
                              f"بطء تنزيل التاريخ.", "warning")
                bars = cap
            max_sym = self._int(self.maxsym_entry, 300)
            only_visible = self.only_visible_var.get()
            cats = set(self._selected_categories())

            self._console(f"بدء التحميل | إطار={tf_name} شموع={bars} "
                          f"حد الرموز={max_sym} | Market Watch فقط={only_visible}")
            self._set_status("جلب قائمة الرموز من الوسيط...", theme.NEUTRAL_ORANGE)

            all_syms = md.discover_symbols(only_visible=only_visible)
            self._console(f"إجمالي الرموز المتاحة: {len(all_syms)}")

            symbols = [s for s in all_syms if s["category"] in cats]
            self._console(f"بعد فلترة الفئات: {len(symbols)} رمزاً")
            if not symbols:
                self._console("لا رموز ضمن الفئات المختارة. "
                              "إن كان Market Watch فارغاً ألغِ الخيار أو أضف رموزاً.",
                              "warning")
                self._set_status("لا رموز ضمن الفئات المختارة.", theme.DOWN_RED)
                return

            if len(symbols) > max_sym:
                self._console(f"تجاوز الحد — سيُفحص أول {max_sym} رمزاً فقط.",
                              "warning")
                symbols = symbols[:max_sym]

            self._console(f"قياس التقلّب لـ {len(symbols)} رمزاً...")
            self._closes_cache.clear()
            self.universe = md.measure_universe(
                symbols, tf_const, bars,
                progress=self._progress, cache=self._closes_cache)

            self.db.save_assets(self.universe, tf_name)
            self._console(f"اكتمل القياس: {len(self.universe)} أصلاً صالحاً "
                          f"في {time.time() - self._t0:.0f} ث.")
            self.after(0, self._render_assets)
        except Exception as exc:  # noqa: BLE001
            self.log.error(traceback.format_exc())
            self._console(f"خطأ أثناء التحميل: {exc}", "error")
            self._set_status(f"توقّف بسبب خطأ: {exc}", theme.DOWN_RED)
        finally:
            self.after(0, lambda: self.load_btn.configure(state="normal"))

    def _render_assets(self):
        if not self.universe:
            self._set_status("لم يُعثر على أصول ذات بيانات كافية.", theme.NEUTRAL_ORANGE)
            return
        self.gen_btn.configure(state="normal")
        counts = {}
        for a in self.universe:
            counts[a["category"]] = counts.get(a["category"], 0) + 1
        summary = "  •  ".join(f"{CATEGORY_AR.get(c, c)}: {n}"
                               for c, n in sorted(counts.items()))
        self._set_status(f"تم تحميل {len(self.universe)} أصلاً.  {summary}",
                         theme.UP_GREEN)
        self._show_top_assets()

    def _show_top_assets(self):
        for w in self.results.winfo_children():
            w.destroy()
        ctk.CTkLabel(self.results, text=ar("الأعلى تقلّباً:"),
                     font=theme.FONT_LABEL).grid(row=0, column=0, sticky="e",
                                                 pady=(0, 4))
        topn = self._int(self.topn_entry, 40)
        for i, a in enumerate(self.universe[:topn], 1):
            txt = f"{a['symbol']}  ({CATEGORY_AR.get(a['category'], a['category'])})   σ={a['volatility']}%"
            ctk.CTkLabel(self.results, text=ar(txt), font=theme.FONT_BODY,
                         text_color=theme.TEXT_MUTED).grid(
                row=i, column=0, sticky="e", pady=1)

    # -------------------------------------------- ② توليد الثلاثيات
    def _on_generate_clicked(self):
        if not self.universe:
            self._console("حمّل الأصول أولاً (الزر ①).", "warning")
            return
        self.gen_btn.configure(state="disabled")
        self.load_btn.configure(state="disabled")
        self._t0 = time.time()
        threading.Thread(target=self._do_generate, daemon=True).start()

    def _do_generate(self):
        try:
            tf_name = self.tf_menu.get()
            tf_const = self._tf_const()
            bars = self._int(self.bars_entry, 250)
            bars = min(bars, BARS_SOFT_CAP.get(tf_name, 5000))
            topn = self._int(self.topn_entry, 40)
            threshold = round(self.th_slider.get(), 2)
            primary = self._method_lookup[self.method_menu.get()]

            chosen = [a["symbol"] for a in self.universe[:topn]]
            self._console(f"توليد الثلاثيات | مقياس={METHODS_AR[primary]} "
                          f"عتبة={threshold} أصول={len(chosen)}")
            self._console("تجهيز بيانات الأسعار (من الذاكرة إن توفّرت)...")
            prices = md.build_price_frame(chosen, tf_const, bars,
                                          progress=self._progress,
                                          cache=self._closes_cache)
            self._console(f"مصفوفة الأسعار: {prices.shape[0]} صفاً × "
                          f"{prices.shape[1]} رمزاً")
            if prices.empty or prices.shape[1] < 3:
                self._console("بيانات غير كافية (نحتاج 3 رموز على الأقل).", "warning")
                self._set_status("بيانات غير كافية لتوليد الثلاثيات.", theme.DOWN_RED)
                return

            self._console("حساب مصفوفات الارتباط الثلاث وتوليد المثلّثات...")
            rets = log_returns(prices)
            mats = correlation_matrices(rets)
            self.triplets = generate_triplets(mats, primary=primary,
                                              threshold=threshold)
            self.db.save_triplets(self.triplets, tf_name)
            self._console(f"اكتمل: {len(self.triplets)} ثلاثية في "
                          f"{time.time() - self._t0:.0f} ث.")
            self.after(0, lambda: self._render_triplets(primary, threshold))
        except Exception as exc:  # noqa: BLE001
            self.log.error(traceback.format_exc())
            self._console(f"خطأ أثناء التوليد: {exc}", "error")
            self._set_status(f"توقّف بسبب خطأ: {exc}", theme.DOWN_RED)
        finally:
            self.after(0, lambda: (self.gen_btn.configure(state="normal"),
                                   self.load_btn.configure(state="normal")))

    def _render_triplets(self, primary, threshold):
        for w in self.results.winfo_children():
            w.destroy()
        if not self.triplets:
            self._set_status(f"لا ثلاثيات فوق العتبة {threshold:.2f}. جرّب خفضها.",
                             theme.NEUTRAL_ORANGE)
            self.next_btn.configure(state="disabled")
            return
        self._set_status(
            f"تم توليد {len(self.triplets)} ثلاثية بمقياس {METHODS_AR[primary]} "
            f"(عتبة {threshold:.2f}).", theme.UP_GREEN)
        ctk.CTkLabel(self.results, font=theme.FONT_LABEL,
                     text=ar("أفضل الثلاثيات (الدرجة = متوسط |الارتباط|):")).grid(
            row=0, column=0, sticky="e", pady=(0, 6))
        for i, t in enumerate(self.triplets[:25], 1):
            self._triplet_row(i, t)
        self.next_btn.configure(state="normal")

    def _triplet_row(self, i, t):
        row = ctk.CTkFrame(self.results, fg_color=theme.BG, corner_radius=10)
        row.grid(row=i, column=0, sticky="ew", pady=3)
        row.grid_columnconfigure(0, weight=1)
        names = f"{t['symbol_a']}  —  {t['symbol_b']}  —  {t['symbol_c']}"
        ctk.CTkLabel(row, text=ar(names), font=theme.FONT_LABEL).grid(
            row=0, column=0, sticky="e", padx=12, pady=(8, 2))
        detail = (f"{ar('سبيرمان')} {t['spearman_avg']}   |   "
                  f"{ar('بيرسون')} {t['pearson_avg']}   |   "
                  f"{ar('كندال')} {t['kendall_avg']}")
        color = (theme.UP_GREEN if t["score"] >= 0.75
                 else theme.NEUTRAL_ORANGE if t["score"] >= 0.55
                 else theme.TEXT_MUTED)
        ctk.CTkLabel(row, text=detail, font=theme.FONT_BODY,
                     text_color=color).grid(row=1, column=0, sticky="e",
                                            padx=12, pady=(0, 8))

    def _go_next(self):
        if callable(self.on_success):
            self.on_success(self.triplets)
