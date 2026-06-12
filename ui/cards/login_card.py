"""
بطاقة 🔑 تسجيل الدخول إلى MetaTrader 5.

تعطي المستخدم مرونة كاملة في إدخال:
  - مسار الطرفية terminal64.exe (اختياري، مع زر تصفّح)
  - رقم الحساب (Login)
  - كلمة المرور
  - اسم السيرفر
وتسمح بحفظ الإعدادات كـ "ملف اتصال" في SQLite لإعادة استخدامها لاحقاً.
عند نجاح الاتصال تُعرض معلومات الحساب ويُفعّل زر الانتقال للمرحلة التالية.
"""
import threading
from tkinter import filedialog

import customtkinter as ctk

from core.mt5_connection import MT5Client
from core.database import Database
from ui import theme
from ui.utils import ar


class LoginCard(ctk.CTkFrame):
    def __init__(self, master, on_success=None):
        super().__init__(master, fg_color=theme.CARD_BG,
                         corner_radius=18, border_width=1,
                         border_color=theme.CARD_BORDER)
        self.on_success = on_success
        self.db = Database()
        self.client = MT5Client()

        self.grid_columnconfigure(0, weight=1)
        self._build()
        self._load_profiles()

    # ----------------------------------------------------------------- بناء
    def _build(self):
        pad = {"padx": 28}

        ctk.CTkLabel(self, text=ar("🔑 تسجيل الدخول إلى MetaTrader 5"),
                     font=theme.FONT_TITLE).grid(
            row=0, column=0, sticky="e", pady=(26, 2), **pad)
        ctk.CTkLabel(self, text=ar("أدخل بيانات حسابك للاتصال بالسيرفر"),
                     font=theme.FONT_SUBTITLE, text_color=theme.TEXT_MUTED).grid(
            row=1, column=0, sticky="e", pady=(0, 18), **pad)

        # اختيار ملف اتصال محفوظ
        self.profile_menu = ctk.CTkOptionMenu(
            self, values=[ar("— ملف اتصال جديد —")],
            command=self._on_profile_selected, font=theme.FONT_BODY)
        self.profile_menu.grid(row=2, column=0, sticky="ew", pady=(0, 14), **pad)

        # مسار الطرفية + تصفّح
        path_row = ctk.CTkFrame(self, fg_color="transparent")
        path_row.grid(row=3, column=0, sticky="ew", **pad)
        path_row.grid_columnconfigure(0, weight=1)
        self.path_entry = ctk.CTkEntry(
            path_row, placeholder_text=ar("مسار terminal64.exe (اختياري)"),
            height=40, justify="right", font=theme.FONT_BODY)
        self.path_entry.grid(row=0, column=0, sticky="ew")
        ctk.CTkButton(path_row, text=ar("تصفّح"), width=84, height=40,
                      command=self._browse_path,
                      font=theme.FONT_BODY).grid(row=0, column=1, padx=(8, 0))

        # رقم الحساب
        self.login_entry = ctk.CTkEntry(
            self, placeholder_text=ar("رقم الحساب (Login)"),
            height=40, justify="right", font=theme.FONT_BODY)
        self.login_entry.grid(row=4, column=0, sticky="ew", pady=(12, 0), **pad)

        # كلمة المرور
        self.password_entry = ctk.CTkEntry(
            self, placeholder_text=ar("كلمة المرور"), show="•",
            height=40, justify="right", font=theme.FONT_BODY)
        self.password_entry.grid(row=5, column=0, sticky="ew", pady=(12, 0), **pad)

        # السيرفر
        self.server_entry = ctk.CTkEntry(
            self, placeholder_text=ar("اسم السيرفر (مثل: Broker-Server)"),
            height=40, justify="right", font=theme.FONT_BODY)
        self.server_entry.grid(row=6, column=0, sticky="ew", pady=(12, 0), **pad)

        # خيارات الحفظ
        opts = ctk.CTkFrame(self, fg_color="transparent")
        opts.grid(row=7, column=0, sticky="ew", pady=(14, 0), **pad)
        opts.grid_columnconfigure(0, weight=1)
        self.save_profile_var = ctk.BooleanVar(value=False)
        self.save_password_var = ctk.BooleanVar(value=False)
        ctk.CTkCheckBox(opts, text=ar("حفظ كملف اتصال"),
                        variable=self.save_profile_var,
                        font=theme.FONT_BODY).grid(row=0, column=0, sticky="e")
        ctk.CTkCheckBox(opts, text=ar("حفظ كلمة المرور (غير آمن)"),
                        variable=self.save_password_var,
                        font=theme.FONT_BODY).grid(row=0, column=1, sticky="e",
                                                   padx=(0, 14))

        # زر الاتصال
        self.connect_btn = ctk.CTkButton(
            self, text=ar("اتصال"), height=46, font=theme.FONT_BUTTON,
            command=self._on_connect_clicked)
        self.connect_btn.grid(row=8, column=0, sticky="ew", pady=(18, 4), **pad)

        # رسالة الحالة
        self.status = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                   justify="right", wraplength=420)
        self.status.grid(row=9, column=0, sticky="e", pady=(4, 8), **pad)

        # معلومات الحساب (تظهر بعد النجاح)
        self.account_box = ctk.CTkLabel(self, text="", font=theme.FONT_BODY,
                                        justify="right", text_color=theme.UP_GREEN)
        self.account_box.grid(row=10, column=0, sticky="e", **pad)

        # زر المرحلة التالية (معطّل حتى ينجح الاتصال)
        self.next_btn = ctk.CTkButton(
            self, text=ar("المرحلة التالية: الأصول والثلاثيات  ➜"),
            height=46, font=theme.FONT_BUTTON, state="disabled",
            fg_color=theme.UP_GREEN, hover_color="#16A34A",
            command=self._go_next)
        self.next_btn.grid(row=11, column=0, sticky="ew", pady=(8, 26), **pad)

    # --------------------------------------------------------------- أحداث
    def _browse_path(self):
        path = filedialog.askopenfilename(
            title="اختر terminal64.exe",
            filetypes=[("MetaTrader 5", "terminal64.exe"), ("All files", "*.*")])
        if path:
            self.path_entry.delete(0, "end")
            self.path_entry.insert(0, path)

    def _load_profiles(self):
        self._profiles = {p["name"]: p for p in self.db.list_profiles()}
        values = [ar("— ملف اتصال جديد —")] + list(self._profiles.keys())
        self.profile_menu.configure(values=values)

    def _on_profile_selected(self, choice):
        profile = self._profiles.get(choice)
        if not profile:
            return
        self._set_entry(self.path_entry, profile.get("terminal_path") or "")
        self._set_entry(self.login_entry, str(profile["login"]))
        self._set_entry(self.server_entry, profile["server"])
        self._set_entry(self.password_entry, profile.get("password") or "")

    @staticmethod
    def _set_entry(entry, value):
        entry.delete(0, "end")
        entry.insert(0, value)

    def _on_connect_clicked(self):
        login = self.login_entry.get().strip()
        password = self.password_entry.get()
        server = self.server_entry.get().strip()
        path = self.path_entry.get().strip() or None

        if not login or not password or not server:
            self._set_status(ar("الرجاء تعبئة رقم الحساب وكلمة المرور والسيرفر."),
                             theme.DOWN_RED)
            return

        self.connect_btn.configure(state="disabled", text=ar("جارٍ الاتصال..."))
        self._set_status(ar("جارٍ الاتصال بالسيرفر..."), theme.NEUTRAL_ORANGE)

        # الاتصال في خيط منفصل حتى لا تتجمّد الواجهة
        threading.Thread(
            target=self._do_connect,
            args=(login, password, server, path),
            daemon=True,
        ).start()

    def _do_connect(self, login, password, server, path):
        result = self.client.connect(login, password, server, path)
        # العودة لخيط الواجهة لتحديثها بأمان
        self.after(0, lambda: self._handle_result(result, login, password,
                                                  server, path))

    def _handle_result(self, result, login, password, server, path):
        self.connect_btn.configure(state="normal", text=ar("اتصال"))

        if not result["ok"]:
            self._set_status(ar(result["message"]), theme.DOWN_RED)
            self.next_btn.configure(state="disabled")
            return

        # نجاح
        self._set_status(ar("✓ تم الاتصال بنجاح."), theme.UP_GREEN)
        self._show_account(result["account"])
        self.next_btn.configure(state="normal")

        # الحفظ إن طُلب
        if self.save_profile_var.get():
            name = f"{login}@{server}"
            self.db.save_profile(
                name=name, login=login, server=server,
                terminal_path=path, password=password,
                save_password=self.save_password_var.get())
            self.db.touch_profile(name)
            self._load_profiles()

    def _show_account(self, acc):
        if not acc:
            self.account_box.configure(text="")
            return
        lines = [
            f"{ar('الاسم')}: {acc.get('name', '-')}",
            f"{ar('الرصيد')}: {acc.get('balance', '-')} {acc.get('currency', '')}",
            f"{ar('الرافعة')}: 1:{acc.get('leverage', '-')}",
            f"{ar('السيرفر')}: {acc.get('server', '-')}",
        ]
        self.account_box.configure(text=ar("  |  ").join(lines))

    def _set_status(self, text, color):
        self.status.configure(text=text, text_color=color)

    def _go_next(self):
        if callable(self.on_success):
            self.on_success(self.client)
