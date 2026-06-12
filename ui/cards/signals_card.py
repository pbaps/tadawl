"""
بطاقة المرحلة الثالثة: المؤشرات والإشارات — بعرض منظّم ببطاقات وخانات.

التخطيط:
  - لكل أصل: شريط ملخّص يعرض إشارة كل إطار من الأطر الثمانية بنظرة واحدة
    (سهم ملوّن لكل إطار).
  - شبكة "بطاقات إطار": بطاقة مستقلّة لكل إطار، رأسها الإشارة المدمجة،
    وجسمها جدول مؤشرات بخانات منسّقة (مؤشر | إشارة | قيمة | ملاحظة).
الحساب في خيط منفصل؛ الرسم في خيط الواجهة.
"""
import time
import threading
import traceback

import customtkinter as ctk
import pandas as pd

from core.database import Database
from core import signals as sg
from core.logger import get_logger
from ui import theme
from ui.utils import ar

ALL_TF = ["MN1", "W1", "D1", "H4", "H1", "M15", "M5", "M1"]
TF_AR = {"MN1": "شهري", "W1": "أسبوعي", "D1": "يومي", "H4": "4 ساعات",
         "H1": "ساعة", "M15": "15 دقيقة", "M5": "5 دقائق", "M1": "دقيقة"}
ARROW = {1: theme.ARROW_UP, -1: theme.ARROW_DOWN, 0: theme.DOT_NEUTRAL}
COLOR = {1: theme.UP_GREEN, -1: theme.DOWN_RED, 0: theme.NEUTRAL_ORANGE}
WORD = {1: "صعود", -1: "هبوط", 0: "محايد"}
# لون خلفية خفيف لكل إشارة (للخانات)
TINT = {1: "#14321f", -1: "#3a1717", 0: "#3a2e12"}


class SignalsCard(ctk.CTkScrollableFrame):
    def __init__(self, master, triplet, on_back=None, on_next=None):
        super().__init__(master, fg_color=theme.CARD_BG, corner_radius=18)
        self.triplet = triplet
        self.on_back = on_back
        self.on_next = on_next
        self.db = Database()
        self.log = get_logger("signals")
        self.symbols = [triplet["symbol_a"], triplet["symbol_b"], triplet["symbol_c"]]
        self.grid_columnconfigure(0, weight=1)
        self._build()

    # -------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 20}
        r = 0
        ctk.CTkLabel(self, text=ar("📡 المرحلة 3: المؤشرات والإشارات"),
                     font=theme.FONT_TITLE).grid(row=r, column=0, sticky="e",
                                                 pady=(22, 2), **pad); r += 1
        ctk.CTkLabel(self, text=ar(" · ".join(self.symbols)),
                     font=theme.FONT_SUBTITLE, text_color=theme.TEXT_MUTED).grid(
            row=r, column=0, sticky="e", pady=(0, 12), **pad); r += 1

        # اختيار الأطر
        tfbox = ctk.CTkFrame(self, fg_color="transparent")
        tfbox.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.tf_vars = {}
        for i, tf in enumerate(ALL_TF):
            v = ctk.BooleanVar(value=True)
            self.tf_vars[tf] = v
            ctk.CTkCheckBox(tfbox, text=f"{tf}", variable=v, width=70,
                            font=theme.FONT_BODY).grid(
                row=i // 4, column=i % 4, sticky="w", padx=8, pady=4)

        self.run_btn = ctk.CTkButton(self, text=ar("▶ حساب الإشارات"), height=46,
                                     font=theme.FONT_BUTTON, command=self._on_run)
        self.run_btn.grid(row=r, column=0, sticky="ew", pady=(14, 6), **pad); r += 1

        self.status = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                   justify="right", wraplength=440)
        self.status.grid(row=r, column=0, sticky="e", pady=(2, 6), **pad); r += 1

        self.results = ctk.CTkFrame(self, fg_color="transparent")
        self.results.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.results.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(self, text=ar("القرار المُجمّع للمجموعتين  ➜"), height=46,
                      font=theme.FONT_BUTTON, fg_color=theme.UP_GREEN,
                      hover_color="#16A34A", command=self._go_next).grid(
            row=r, column=0, sticky="ew", pady=(12, 4), **pad); r += 1

        ctk.CTkButton(self, text=ar("◀ رجوع"), height=40, font=theme.FONT_BUTTON,
                      fg_color="transparent", border_width=1,
                      command=self._go_back).grid(row=r, column=0, sticky="ew",
                                                  pady=(4, 24), **pad)

    def _go_next(self):
        if callable(self.on_next):
            self.on_next(self.triplet)

    # -------------------------------------------------------- أدوات
    def _set_status(self, text, color=theme.TEXT_MUTED):
        self.after(0, lambda: self.status.configure(text=ar(text), text_color=color))

    def _selected_tfs(self):
        return [tf for tf in ALL_TF if self.tf_vars[tf].get()]

    def _load_df(self, symbol, tf):
        rows = self.db.load_price_data(symbol, tf)
        if not rows:
            return None
        df = pd.DataFrame(rows).rename(columns={"bar_time": "time"})
        for c in ("open", "high", "low", "close", "tick_volume"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        return df

    # -------------------------------------------------------- التنفيذ
    def _on_run(self):
        self.run_btn.configure(state="disabled")
        threading.Thread(target=self._do_run, daemon=True).start()

    def _do_run(self):
        try:
            tfs = self._selected_tfs()
            if not tfs:
                self._set_status("اختر إطاراً واحداً على الأقل.", theme.DOWN_RED)
                return
            data = {}
            t0 = time.time()
            for sym in self.symbols:
                data[sym] = {}
                for tf in tfs:
                    self._set_status(f"حساب {sym} {tf}...", theme.NEUTRAL_ORANGE)
                    df = self._load_df(sym, tf)
                    data[sym][tf] = (sg.evaluate(df)
                                     if df is not None and len(df) >= 30 else None)
            self.log.info(f"حساب الإشارات تم في {time.time() - t0:.0f} ث.")
            self.after(0, lambda: self._render(data, tfs))
            self._set_status("اكتمل حساب الإشارات.", theme.UP_GREEN)
        except Exception as exc:  # noqa: BLE001
            self.log.error(traceback.format_exc())
            self._set_status(f"خطأ: {exc}", theme.DOWN_RED)
        finally:
            self.after(0, lambda: self.run_btn.configure(state="normal"))

    # -------------------------------------------------------- العرض
    def _render(self, data, tfs):
        for w in self.results.winfo_children():
            w.destroy()
        row = 0
        for sym in self.symbols:
            # ===== بطاقة الأصل =====
            asset = ctk.CTkFrame(self.results, fg_color=theme.CARD_BG,
                                 corner_radius=16, border_width=1,
                                 border_color=theme.CARD_BORDER)
            asset.grid(row=row, column=0, sticky="ew", pady=(8, 12)); row += 1
            asset.grid_columnconfigure(0, weight=1)

            ctk.CTkLabel(asset, text=ar(sym), font=theme.FONT_TITLE).grid(
                row=0, column=0, sticky="e", padx=16, pady=(12, 6))

            # شريط ملخّص: سهم لكل إطار
            self._summary_strip(asset, data[sym], tfs, grid_row=1)

            # شبكة بطاقات الأطر (عمودان)
            grid = ctk.CTkFrame(asset, fg_color="transparent")
            grid.grid(row=2, column=0, sticky="ew", padx=12, pady=(6, 12))
            grid.grid_columnconfigure((0, 1), weight=1, uniform="tf")
            for i, tf in enumerate(tfs):
                self._tf_card(grid, tf, data[sym].get(tf),
                              gr=i // 2, gc=i % 2)

    def _summary_strip(self, parent, sym_data, tfs, grid_row):
        strip = ctk.CTkFrame(parent, fg_color=theme.BG, corner_radius=10)
        strip.grid(row=grid_row, column=0, sticky="ew", padx=16, pady=(0, 6))
        for i, tf in enumerate(tfs):
            strip.grid_columnconfigure(i, weight=1)
            res = sym_data.get(tf)
            s = res["combined"]["signal"] if res else 0
            cell = ctk.CTkFrame(strip, fg_color="transparent")
            cell.grid(row=0, column=i, padx=2, pady=6, sticky="nsew")
            ctk.CTkLabel(cell, text=tf, font=(theme.FONT_FAMILY, 10),
                         text_color=theme.TEXT_MUTED).pack()
            ctk.CTkLabel(cell, text=(ARROW[s] if res else "—"),
                         font=(theme.FONT_FAMILY, 18, "bold"),
                         text_color=(COLOR[s] if res else theme.TEXT_MUTED)).pack()

    def _tf_card(self, parent, tf, res, gr, gc):
        card = ctk.CTkFrame(parent, fg_color=theme.BG, corner_radius=12,
                            border_width=1, border_color=theme.CARD_BORDER)
        card.grid(row=gr, column=gc, sticky="nsew", padx=5, pady=5)
        card.grid_columnconfigure(0, weight=1)

        if not res or not res["indicators"]:
            ctk.CTkLabel(card, text=ar(f"{TF_AR.get(tf, tf)} ({tf})"),
                         font=theme.FONT_LABEL).grid(row=0, column=0, sticky="e",
                                                     padx=12, pady=(10, 2))
            ctk.CTkLabel(card, text=ar("بيانات غير كافية"), font=theme.FONT_BODY,
                         text_color=theme.TEXT_MUTED).grid(row=1, column=0,
                                                           sticky="e", padx=12,
                                                           pady=(0, 10))
            return

        comb = res["combined"]
        s = comb["signal"]

        # رأس البطاقة: الإطار + الإشارة المدمجة بخلفية ملوّنة
        header = ctk.CTkFrame(card, fg_color=TINT[s], corner_radius=8)
        header.grid(row=0, column=0, sticky="ew", padx=8, pady=(8, 6))
        header.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(header, text=f"{ARROW[s]}",
                     font=(theme.FONT_FAMILY, 20, "bold"),
                     text_color=COLOR[s]).grid(row=0, column=0, rowspan=2,
                                               padx=(10, 6), pady=6)
        ctk.CTkLabel(header, text=ar(f"{TF_AR.get(tf, tf)} · {WORD[s]}"),
                     font=theme.FONT_LABEL, text_color=COLOR[s]).grid(
            row=0, column=1, sticky="e", padx=8, pady=(6, 0))
        ctk.CTkLabel(header,
                     text=ar(f"درجة {comb['score']:+.2f}  |  ▲{comb['bull']} "
                             f"▼{comb['bear']} ●{comb['neutral']}"),
                     font=(theme.FONT_FAMILY, 11),
                     text_color=theme.TEXT_MUTED).grid(row=1, column=1, sticky="e",
                                                       padx=8, pady=(0, 6))

        # جدول المؤشرات بخانات
        table = ctk.CTkFrame(card, fg_color="transparent")
        table.grid(row=1, column=0, sticky="ew", padx=8, pady=(0, 8))
        table.grid_columnconfigure(2, weight=1)   # عمود الملاحظة يتمدّد
        # رؤوس
        for ci, htxt in enumerate([ar("المؤشر"), ar("القيمة"), ar("ملاحظة")]):
            ctk.CTkLabel(table, text=htxt, font=(theme.FONT_FAMILY, 11, "bold"),
                         text_color=theme.TEXT_MUTED).grid(
                row=0, column=(2 - ci), sticky="e", padx=6, pady=(2, 4))
        for ri, ind_row in enumerate(res["indicators"], start=1):
            sgn = ind_row["signal"]
            # خانة المؤشر (سهم + اسم) بخلفية خفيفة
            namecell = ctk.CTkFrame(table, fg_color=TINT[sgn], corner_radius=6)
            namecell.grid(row=ri, column=2, sticky="ew", padx=2, pady=1)
            ctk.CTkLabel(namecell, text=f"{ARROW[sgn]} {ind_row['name']}",
                         font=theme.FONT_BODY, text_color=COLOR[sgn]).pack(
                padx=6, pady=2)
            ctk.CTkLabel(table, text=str(ind_row["value"]),
                         font=theme.FONT_BODY).grid(row=ri, column=1, sticky="e",
                                                    padx=6, pady=1)
            ctk.CTkLabel(table, text=ar(ind_row["note"]), font=(theme.FONT_FAMILY, 11),
                         text_color=theme.TEXT_MUTED, justify="right",
                         anchor="e", wraplength=150).grid(row=ri, column=0,
                                                          sticky="e", padx=6, pady=1)

    def _go_back(self):
        if callable(self.on_back):
            self.on_back(self.triplet)
