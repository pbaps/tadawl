"""
النافذة الرئيسية: تستضيف البطاقات وتدير التنقّل بينها.
حالياً تعرض بطاقة تسجيل الدخول. عند النجاح تنتقل إلى عنصر نائب
للمرحلة الأولى (الأصول والثلاثيات) الذي سنبنيه لاحقاً.
"""
import customtkinter as ctk

from config import settings
from ui import theme
from ui.utils import ar
from ui.cards.login_card import LoginCard
from ui.cards.assets_card import AssetsCard
from ui.cards.triplet_select_card import TripletSelectCard
from ui.cards.data_fetch_card import DataFetchCard
from ui.cards.signals_card import SignalsCard
from ui.cards.decision_card import DecisionCard


class App(ctk.CTk):
    def __init__(self):
        super().__init__()
        ctk.set_appearance_mode(theme.APPEARANCE_MODE)
        ctk.set_default_color_theme(theme.COLOR_THEME)

        self.title(f"{settings.APP_NAME}  v{settings.APP_VERSION}")
        self.geometry("560x760")
        self.minsize(520, 720)
        self.configure(fg_color=theme.BG)

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)

        self._show_login()
        self._check_arabic_support()

    def _check_arabic_support(self):
        """ملاحظة لمرّة واحدة إن كان التطبيق يستخدم المعالج الاحتياطي."""
        from ui.utils import AR_MODE
        if AR_MODE == "lib":
            return
        banner = ctk.CTkLabel(
            self, fg_color="#1e3a5f", corner_radius=8,
            text="ℹ يعمل العرض العربي بالمعالج المدمج. للأفضل ثبّت: "
                 "pip install arabic-reshaper python-bidi",
            font=theme.FONT_BODY, text_color="#bfdbfe", wraplength=520)
        banner.grid(row=1, column=0, sticky="ew", padx=12, pady=(0, 8))
        self.grid_rowconfigure(1, weight=0)

    def _clear(self):
        for w in self.winfo_children():
            w.destroy()

    def _show_login(self):
        self._clear()
        card = LoginCard(self, on_success=self._on_connected)
        card.grid(row=0, column=0, padx=24, pady=24, sticky="n")

    def _on_connected(self, client):
        """نجح الاتصال — انتقل إلى المرحلة الأولى (الأصول والثلاثيات)."""
        self._clear()
        card = AssetsCard(self, on_success=self._on_triplets_ready)
        card.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")

    def _on_triplets_ready(self, triplets):
        """انتقل إلى المرحلة الثانية: اختيار ثلاثية وعرض النِسب."""
        self._clear()
        card = TripletSelectCard(self, triplets=triplets,
                                 on_success=self._on_triplet_selected)
        card.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")

    def _on_triplet_selected(self, triplet):
        """انتقل إلى جلب البيانات على الأطر الثمانية + COT."""
        self._clear()
        card = DataFetchCard(self, triplet=triplet,
                             on_success=self._on_data_ready)
        card.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")

    def _on_data_ready(self, triplet):
        """انتقل إلى حساب الإشارات (المؤشرات)."""
        self._clear()
        card = SignalsCard(self, triplet=triplet,
                           on_back=self._on_triplet_selected,
                           on_next=self._on_signals_ready)
        card.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")

    def _on_signals_ready(self, triplet):
        """انتقل إلى القرار المُجمّع للمجموعتين."""
        self._clear()
        card = DecisionCard(self, triplet=triplet,
                            on_back=self._on_data_ready)
        card.grid(row=0, column=0, padx=20, pady=20, sticky="nsew")


def run():
    App().mainloop()
