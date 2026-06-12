"""
بطاقة المرحلة الثانية (الخطوة 2): جلب البيانات على الأطر الثمانية + COT.

لكل أصل في الثلاثية المختارة:
  1) جلب شموع OHLC من MT5 على الأطر الثمانية (شهري/أسبوعي/يومي/4س + ساعة/15د/5د/دقيقة)
     وتخزينها في price_data.
  2) تفكيك الأصل إلى ذرّاته، وجلب بيانات COT لكل ذرّة لها كود CFTC،
     وتخزينها في cot_data.
كل ذلك في خيط منفصل مع سجلّ حيّ، والتقاط أي خطأ بدل اختفائه.
"""
import time
import threading
import traceback

import customtkinter as ctk

from core import market_data as md
from core import cot_fetch
from core.cot_codes import atoms_with_codes
from core.database import Database
from core.logger import get_logger
from ui import theme
from ui.utils import ar

# الأطر الثمانية حسب المواصفات (مجموعتان)
GROUP1 = ["MN1", "W1", "D1", "H4"]      # شهري/أسبوعي/يومي/4 ساعات
GROUP2 = ["H1", "M15", "M5", "M1"]      # ساعة/15د/5د/دقيقة
ALL_TF = GROUP1 + GROUP2

# سقف الشموع لكل إطار (يطابق منطق المرحلة 1: يمنع بطء التنزيل)
BARS_PER_TF = {
    "MN1": 240, "W1": 500, "D1": 1000, "H4": 1500,
    "H1": 2000, "M15": 3000, "M5": 4000, "M1": 5000,
}


class DataFetchCard(ctk.CTkScrollableFrame):
    def __init__(self, master, triplet, on_success=None):
        super().__init__(master, fg_color=theme.CARD_BG, corner_radius=18)
        self.triplet = triplet
        self.on_success = on_success
        self.db = Database()
        self.log = get_logger("stage2")
        self._t0 = time.time()
        self.grid_columnconfigure(0, weight=1)
        self._build()

    # -------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 24}
        r = 0
        ctk.CTkLabel(self, text=ar("⬇️ المرحلة 2: جلب البيانات + COT"),
                     font=theme.FONT_TITLE).grid(row=r, column=0, sticky="e",
                                                 pady=(22, 4), **pad); r += 1
        names = (f"{self.triplet['symbol_a']} · {self.triplet['symbol_b']} · "
                 f"{self.triplet['symbol_c']}")
        ctk.CTkLabel(self, text=ar(names), font=theme.FONT_SUBTITLE,
                     text_color=theme.TEXT_MUTED).grid(row=r, column=0, sticky="e",
                                                       pady=(0, 12), **pad); r += 1

        # اختيار الأطر
        ctk.CTkLabel(self, text=ar("الأطر الزمنية:"), font=theme.FONT_LABEL).grid(
            row=r, column=0, sticky="e", pady=(0, 4), **pad); r += 1
        tfbox = ctk.CTkFrame(self, fg_color="transparent")
        tfbox.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.tf_vars = {}
        for i, tf in enumerate(ALL_TF):
            v = ctk.BooleanVar(value=True)
            self.tf_vars[tf] = v
            ctk.CTkCheckBox(tfbox, text=tf, variable=v, width=70,
                            font=theme.FONT_BODY).grid(
                row=i // 4, column=i % 4, sticky="w", padx=8, pady=4)

        # عدد أسابيع COT
        cotrow = ctk.CTkFrame(self, fg_color="transparent")
        cotrow.grid(row=r, column=0, sticky="ew", pady=(10, 0), **pad); r += 1
        cotrow.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(cotrow, text=ar("عدد أسابيع COT السابقة"),
                     font=theme.FONT_BODY).grid(row=0, column=1, sticky="e")
        self.weeks_entry = ctk.CTkEntry(cotrow, font=theme.FONT_BODY, justify="right")
        self.weeks_entry.insert(0, "52")
        self.weeks_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))

        self.cot_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(self, text=ar("جلب بيانات COT للذرّات (CFTC)"),
                        variable=self.cot_var, font=theme.FONT_BODY).grid(
            row=r, column=0, sticky="e", pady=(8, 0), **pad); r += 1

        # زر التنفيذ
        self.run_btn = ctk.CTkButton(self, text=ar("▶ بدء الجلب"), height=46,
                                     font=theme.FONT_BUTTON,
                                     command=self._on_run)
        self.run_btn.grid(row=r, column=0, sticky="ew", pady=(16, 6), **pad); r += 1

        self.status = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                   justify="right", wraplength=440)
        self.status.grid(row=r, column=0, sticky="e", pady=(4, 4), **pad); r += 1

        # سجلّ حيّ
        ctk.CTkLabel(self, text=ar("سجلّ التنفيذ (مباشر):"),
                     font=theme.FONT_LABEL).grid(row=r, column=0, sticky="e",
                                                 pady=(4, 2), **pad); r += 1
        self.console = ctk.CTkTextbox(self, height=180, font=("Consolas", 11),
                                      fg_color=theme.BG, wrap="word")
        self.console.grid(row=r, column=0, sticky="ew", pady=(0, 6), **pad); r += 1
        self.console.configure(state="disabled")

        # زر المرحلة التالية
        self.next_btn = ctk.CTkButton(
            self, text=ar("التالي: تطبيق المدارس الأربعة (الإشارات)  ➜"),
            height=46, font=theme.FONT_BUTTON, state="disabled",
            fg_color=theme.UP_GREEN, hover_color="#16A34A", command=self._go_next)
        self.next_btn.grid(row=r, column=0, sticky="ew", pady=(12, 24), **pad)

        self._console("جاهز. اختر الأطر وعدد أسابيع COT ثم اضغط ▶.")
        if not cot_fetch.available():
            self._console("تنبيه: مكتبة cot_reports غير مثبّتة — جلب COT سيُتخطّى. "
                          "ثبّتها بـ: pip install cot_reports", "warning")

    # -------------------------------------------------------- أدوات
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

    def _set_status(self, text, color=theme.TEXT_MUTED):
        self.after(0, lambda: self.status.configure(text=ar(text), text_color=color))

    def _int(self, entry, default):
        try:
            return max(1, int(entry.get().strip()))
        except ValueError:
            return default

    def _selected_tfs(self):
        return [tf for tf in ALL_TF if self.tf_vars[tf].get()]

    # -------------------------------------------------------- التنفيذ
    def _on_run(self):
        if not md.MT5_AVAILABLE:
            self._console("مكتبة MetaTrader5 غير متاحة.", "error")
            return
        self.run_btn.configure(state="disabled")
        self._t0 = time.time()
        threading.Thread(target=self._do_run, daemon=True).start()

    def _do_run(self):
        try:
            symbols = [self.triplet["symbol_a"], self.triplet["symbol_b"],
                       self.triplet["symbol_c"]]
            tfs = self._selected_tfs()
            if not tfs:
                self._console("لم تختر أي إطار زمني.", "warning")
                return

            tf_map = md.timeframe_map()
            self._console(f"بدء جلب الأسعار: {len(symbols)} أصول × {len(tfs)} أطر.")
            total = len(symbols) * len(tfs)
            done = 0
            for sym in symbols:
                for tf in tfs:
                    done += 1
                    bars = BARS_PER_TF.get(tf, 1000)
                    self._set_status(f"{done}/{total} — {sym} {tf}",
                                     theme.NEUTRAL_ORANGE)
                    df = md.get_ohlc(sym, tf_map.get(tf), bars)
                    if df is None or df.empty:
                        self._console(f"  {sym} {tf}: لا بيانات.", "warning")
                        continue
                    n = self.db.save_price_data(sym, tf, df)
                    self._console(f"  {sym} {tf}: حُفظت {n} شمعة "
                                  f"({df['time'].min()} ← {df['time'].max()}).")

            self._console(f"اكتمل جلب الأسعار في {time.time() - self._t0:.0f} ث.")

            # ---- COT ----
            if self.cot_var.get() and cot_fetch.available():
                self._fetch_cot(symbols)
            elif self.cot_var.get():
                self._console("تخطّي COT: المكتبة غير مثبّتة.", "warning")

            self._console("✓ انتهى الجلب بالكامل.")
            self._set_status("اكتمل الجلب بنجاح.", theme.UP_GREEN)
            self.after(0, lambda: self.next_btn.configure(state="normal"))
        except Exception as exc:  # noqa: BLE001
            self.log.error(traceback.format_exc())
            self._console(f"خطأ: {exc}", "error")
            self._set_status(f"توقّف بسبب خطأ: {exc}", theme.DOWN_RED)
        finally:
            self.after(0, lambda: self.run_btn.configure(state="normal"))

    def _fetch_cot(self, symbols):
        weeks = self._int(self.weeks_entry, 52)
        # اجمع أكواد الذرّات الفريدة عبر الأصول الثلاثة
        atom_by_code = {}
        for sym in symbols:
            for a in atoms_with_codes(sym):
                if a["has_code"]:
                    atom_by_code[a["code"]] = a["atom"]
                elif a["known_no_code"]:
                    self._console(f"  {a['atom']}: بلا عقد COT (متوقّع).")
                else:
                    self._console(f"  {a['atom']}: كود غير معروف — تخطّي.", "warning")

        if not atom_by_code:
            self._console("لا أكواد COT صالحة في هذه الثلاثية.", "warning")
            return

        self._console(f"جلب COT لـ {len(atom_by_code)} ذرّة، {weeks} أسبوعاً...")

        def prog(msg, i, n):
            self._console(f"  {msg}")
            self._set_status(msg, theme.NEUTRAL_ORANGE)

        data = cot_fetch.fetch_codes(list(atom_by_code.keys()),
                                     weeks=weeks, progress=prog)
        for code, df in data.items():
            atom = atom_by_code.get(code, "")
            if df is None or df.empty:
                self._console(f"  {atom} ({code}): لا صفوف COT.", "warning")
                continue
            n = self.db.save_cot_data(code, atom, df)
            last = df.iloc[-1]
            self._console(f"  {atom} ({code}): {n} أسبوعاً. "
                          f"آخر صافي غير تجاري = {last['net_nc']:.0f}")

    def _go_next(self):
        if callable(self.on_success):
            self.on_success(self.triplet)
