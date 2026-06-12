"""
بطاقة القرار المُجمّع — قرار لكل مجموعة أطر عبر المدارس الأربعة (بعرض مجدول).

لكل أصل:
  - رأس بقرار المجموعتين (الكبيرة/الصغيرة) جنباً إلى جنب.
  - جدول منسّق: صف لكل مدرسة، أعمدة = [المدرسة | المجموعة 1 | المجموعة 2 | الحالة].
المدارس غير المبنية تظهر "قيد الإنشاء" بوزن صفر (لا تؤثّر على القرار).
كل النصوص العربية تمرّ عبر ar() لعرض صحيح من اليمين لليسار.
"""
import time
import threading
import traceback

import customtkinter as ctk
import pandas as pd

from core.database import Database
from core import signals as sg
from core import decision as dec
from core import harmonic as hm
from core.logger import get_logger
from ui import theme
from ui.utils import ar

ARROW = {1: theme.ARROW_UP, -1: theme.ARROW_DOWN, 0: theme.DOT_NEUTRAL}
COLOR = {1: theme.UP_GREEN, -1: theme.DOWN_RED, 0: theme.NEUTRAL_ORANGE}
WORD = {1: "صعود", -1: "هبوط", 0: "محايد"}
TINT = {1: "#14321f", -1: "#3a1717", 0: "#3a2e12"}


class DecisionCard(ctk.CTkScrollableFrame):
    def __init__(self, master, triplet, on_back=None):
        super().__init__(master, fg_color=theme.CARD_BG, corner_radius=18)
        self.triplet = triplet
        self.on_back = on_back
        self.db = Database()
        self.log = get_logger("decision")
        self.symbols = [triplet["symbol_a"], triplet["symbol_b"], triplet["symbol_c"]]
        self.grid_columnconfigure(0, weight=1)
        self._build()

    # -------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 20}
        r = 0
        ctk.CTkLabel(self, text=ar("🧭 القرار المُجمّع للمجموعتين"),
                     font=theme.FONT_TITLE).grid(row=r, column=0, sticky="e",
                                                 pady=(22, 2), **pad); r += 1
        ctk.CTkLabel(self, text=ar(" · ".join(self.symbols)),
                     font=theme.FONT_SUBTITLE, text_color=theme.TEXT_MUTED).grid(
            row=r, column=0, sticky="e", pady=(0, 12), **pad); r += 1

        self.run_btn = ctk.CTkButton(self, text=ar("▶ حساب القرار"), height=46,
                                     font=theme.FONT_BUTTON, command=self._on_run)
        self.run_btn.grid(row=r, column=0, sticky="ew", pady=(0, 6), **pad); r += 1

        self.status = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                   justify="right", wraplength=440)
        self.status.grid(row=r, column=0, sticky="e", pady=(2, 6), **pad); r += 1

        self.results = ctk.CTkFrame(self, fg_color="transparent")
        self.results.grid(row=r, column=0, sticky="ew", **pad); r += 1
        self.results.grid_columnconfigure(0, weight=1)

        ctk.CTkButton(self, text=ar("◀ رجوع"), height=40, font=theme.FONT_BUTTON,
                      fg_color="transparent", border_width=1,
                      command=self._go_back).grid(row=r, column=0, sticky="ew",
                                                  pady=(10, 24), **pad)

    # -------------------------------------------------------- أدوات
    def _set_status(self, text, color=theme.TEXT_MUTED):
        self.after(0, lambda: self.status.configure(text=ar(text), text_color=color))

    def _load_df(self, symbol, tf):
        rows = self.db.load_price_data(symbol, tf)
        if not rows:
            return None
        df = pd.DataFrame(rows).rename(columns={"bar_time": "time"})
        for c in ("open", "high", "low", "close", "tick_volume"):
            df[c] = pd.to_numeric(df[c], errors="coerce")
        return df

    def _indicator_signals(self, symbol):
        out = {}
        for tf in dec.GROUP1 + dec.GROUP2:
            df = self._load_df(symbol, tf)
            if df is not None and len(df) >= 30:
                c = sg.evaluate(df)["combined"]
                out[tf] = {"signal": c["signal"], "score": c["score"]}
        return out

    def _harmonic_signals(self, symbol):
        out = {}
        for tf in dec.GROUP1 + dec.GROUP2:
            df = self._load_df(symbol, tf)
            if df is not None and len(df) >= 30:
                r = hm.signal_for(df)
                # نُدرج فقط الأطر التي وُجد فيها نمط (إشارة غير محايدة)
                if r["signal"] != 0:
                    out[tf] = {"signal": r["signal"], "score": r["score"]}
        return out

    # -------------------------------------------------------- التنفيذ
    def _on_run(self):
        self.run_btn.configure(state="disabled")
        threading.Thread(target=self._do_run, daemon=True).start()

    def _do_run(self):
        try:
            data = {}
            t0 = time.time()
            for sym in self.symbols:
                self._set_status(f"حساب قرار {sym}...", theme.NEUTRAL_ORANGE)
                schools = {
                    "indicators": self._indicator_signals(sym),
                    "harmonic": self._harmonic_signals(sym),
                    "ict_smc": {}, "elliott": {},
                }
                data[sym] = dec.decide_all(schools)
            self.log.info(f"حساب القرار تم في {time.time() - t0:.0f} ث.")
            self.after(0, lambda: self._render(data))
            self._set_status("اكتمل حساب القرار.", theme.UP_GREEN)
        except Exception as exc:  # noqa: BLE001
            self.log.error(traceback.format_exc())
            self._set_status(f"خطأ: {exc}", theme.DOWN_RED)
        finally:
            self.after(0, lambda: self.run_btn.configure(state="normal"))

    # -------------------------------------------------------- العرض
    def _render(self, data):
        for w in self.results.winfo_children():
            w.destroy()
        row = 0
        for sym in self.symbols:
            asset = ctk.CTkFrame(self.results, fg_color=theme.CARD_BG,
                                 corner_radius=16, border_width=1,
                                 border_color=theme.CARD_BORDER)
            asset.grid(row=row, column=0, sticky="ew", pady=(8, 12)); row += 1
            asset.grid_columnconfigure(0, weight=1)
            ctk.CTkLabel(asset, text=ar(sym), font=theme.FONT_TITLE).grid(
                row=0, column=0, sticky="e", padx=16, pady=(12, 8))

            d = data[sym]
            self._verdict_row(asset, d["group1"], d["group2"], grid_row=1)
            self._school_table(asset, d["group1"], d["group2"], grid_row=2)

    def _verdict_row(self, parent, g1, g2, grid_row):
        """رأس: قرار المجموعتين جنباً إلى جنب (المجموعة 1 يميناً)."""
        wrap = ctk.CTkFrame(parent, fg_color="transparent")
        wrap.grid(row=grid_row, column=0, sticky="ew", padx=12, pady=(0, 8))
        wrap.grid_columnconfigure((0, 1), weight=1, uniform="v")
        # العمود اليميني = المجموعة 1 (column=1)، اليساري = المجموعة 2 (column=0)
        self._verdict_box(wrap, "المجموعة 1 (الكبيرة)",
                          "شهري · أسبوعي · يومي · 4س", g1, col=1)
        self._verdict_box(wrap, "المجموعة 2 (الصغيرة)",
                          "ساعة · 15د · 5د · دقيقة", g2, col=0)

    def _verdict_box(self, parent, title, subtitle, g, col):
        s = g["signal"]
        conf = int(round(g["confidence"] * 100))
        box = ctk.CTkFrame(parent, fg_color=TINT[s], corner_radius=10)
        box.grid(row=0, column=col, sticky="nsew", padx=4)
        box.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(box, text=ar(title), font=theme.FONT_LABEL,
                     text_color=COLOR[s]).grid(row=0, column=0, sticky="e",
                                               padx=12, pady=(10, 0))
        ctk.CTkLabel(box, text=ar(subtitle), font=(theme.FONT_FAMILY, 11),
                     text_color=theme.TEXT_MUTED).grid(row=1, column=0, sticky="e",
                                                       padx=12, pady=(0, 4))
        ctk.CTkLabel(box, text=f"{ARROW[s]}  {ar(WORD[s])}",
                     font=(theme.FONT_FAMILY, 22, "bold"),
                     text_color=COLOR[s]).grid(row=2, column=0, padx=12, pady=(0, 2))
        ctk.CTkLabel(box, text=ar(f"الثقة {conf}%  ·  درجة {g['score']:+.2f}"),
                     font=(theme.FONT_FAMILY, 11),
                     text_color=theme.TEXT_MUTED).grid(row=3, column=0,
                                                       padx=12, pady=(0, 10))

    def _school_table(self, parent, g1, g2, grid_row):
        """جدول: صف لكل مدرسة، أعمدة من اليمين: المدرسة | مجموعة1 | مجموعة2 | الحالة."""
        table = ctk.CTkFrame(parent, fg_color=theme.BG, corner_radius=10)
        table.grid(row=grid_row, column=0, sticky="ew", padx=12, pady=(0, 14))
        # 4 أعمدة؛ نرتّبها بصرياً من اليمين لليسار بعكس فهرس العمود
        for c in range(4):
            table.grid_columnconfigure(c, weight=1 if c == 0 else 0)

        # رؤوس الأعمدة (العمود 3 = أقصى اليمين)
        headers = ["المدرسة", "المجموعة 1", "المجموعة 2", "الحالة"]
        for ci, h in enumerate(headers):
            ctk.CTkLabel(table, text=ar(h), font=(theme.FONT_FAMILY, 12, "bold"),
                         text_color=theme.TEXT_MUTED).grid(
                row=0, column=(3 - ci), sticky="e", padx=10, pady=(8, 4))

        # صفوف المدارس (مأخوذة من per_school، نفس الترتيب في المجموعتين)
        s1 = {x["school"]: x for x in g1["per_school"]}
        s2 = {x["school"]: x for x in g2["per_school"]}
        order = ["indicators", "harmonic", "ict_smc", "elliott"]
        for ri, name in enumerate(order, start=1):
            a, b = s1[name], s2[name]
            # العمود 3 (يمين): اسم المدرسة
            ctk.CTkLabel(table, text=ar(a["name_ar"]), font=theme.FONT_BODY).grid(
                row=ri, column=3, sticky="e", padx=10, pady=3)
            # العمود 2: إشارة المجموعة 1
            self._cell(table, a, row=ri, col=2)
            # العمود 1: إشارة المجموعة 2
            self._cell(table, b, row=ri, col=1)
            # العمود 0 (يسار): الحالة
            status = "نشطة" if a["active"] else a["status"]
            scolor = theme.UP_GREEN if a["active"] else theme.TEXT_MUTED
            ctk.CTkLabel(table, text=ar(status), font=(theme.FONT_FAMILY, 11),
                         text_color=scolor).grid(row=ri, column=0, sticky="e",
                                                 padx=10, pady=3)

    def _cell(self, table, sch, row, col):
        if sch["active"]:
            s = sch["signal"]
            txt = f"{ARROW[s]} {WORD[s]}"
            chip = ctk.CTkLabel(table, text=ar(txt), font=theme.FONT_BODY,
                                fg_color=TINT[s], corner_radius=6,
                                text_color=COLOR[s])
            chip.grid(row=row, column=col, padx=6, pady=3, sticky="ew")
        else:
            ctk.CTkLabel(table, text="—", font=theme.FONT_BODY,
                         text_color=theme.TEXT_MUTED).grid(
                row=row, column=col, padx=6, pady=3)

    def _go_back(self):
        if callable(self.on_back):
            self.on_back(self.triplet)
