"""
لایه رابط کاربری (UI Layer) - مسیر: ui/animations.py

این ماژول به عنوان «جعبه ابزار انیمیشن» برنامه عمل می‌کند.
تمام افکت‌های بصری، ترانزیشن‌ها (Transitions) و لودینگ‌های مدرن
(چه برای ویجت‌های بومی PySide6 و چه برای موتور وب داخلی) در این فایل متمرکز شده‌اند
تا هسته اصلی UI تمیز و قابل نگهداری باقی بماند.
"""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QPushButton


# ===================================================================
# بخش اول: انیمیشن‌ها و لودینگ‌های بومی (Native PySide6)
# ===================================================================

class ButtonSpinner(QObject):
    """
    انیمیشن مدرن برای دکمه‌ها (جایگزین دکمه خاکستری و ساعت شنی).
    از کاراکترهای مینیمال برای ساخت یک اسپینر نرم استفاده می‌کند،
    در حالت پردازش دکمه را برای لغو کردن (Cancel) فعال نگه می‌دارد و با
    تایمر قابل‌لغو (`_reset_timer`) و بازگردانی کامل استایل، از تداخل متن و رنگ جلوگیری می‌کند.
    """

    def __init__(self, button: QPushButton, default_text: str = "ارسال") -> None:
        super().__init__(button)
        self.button = button
        self.default_text = default_text
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.current_frame = 0
        self.original_stylesheet = ""
        self.loading_text = ""
        self._is_running = False

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_text)

        self._reset_timer = QTimer(self)
        self._reset_timer.setSingleShot(True)
        self._reset_timer.timeout.connect(self._on_reset_timeout)

    def start(self, loading_text: str = "توقف", accent_color: str = "#007acc") -> None:
        """شروع اسپینر روی دکمه، لغو تایمرهای بازگشتی قبلی و ذخیره امن استایل اولیه."""
        self._reset_timer.stop()
        self.loading_text = loading_text

        if not self._is_running:
            self.original_stylesheet = self.button.styleSheet()
            self._is_running = True

        self.current_frame = 0
        self.button.setEnabled(True)
        self.button.setStyleSheet(f"""
            QPushButton {{
                background-color: {accent_color};
                color: rgba(255, 255, 255, 0.9);
                border: none;
                border-radius: 4px;
            }}
            QPushButton:hover {{
                background-color: #d32f2f; /* رنگ قرمز برای القای حس لغو */
                color: #ffffff;
            }}
        """)
        self.timer.start(80)

    def _update_text(self) -> None:
        # بررسی اینکه آیا کاربر موس را برای کلیک کردن روی دکمه فشار داده است؛
        # در این حالت آپدیت متن متوقف می‌شود تا رویداد کلیک بلعیده نشود.
        try:
            if self.button.isDown():
                return

            frame = self.spinner_frames[self.current_frame]
            self.button.setText(f"{self.loading_text} {frame}")
            self.current_frame = (self.current_frame + 1) % len(self.spinner_frames)
        except RuntimeError:
            self.timer.stop()
            self._is_running = False

    def stop(self, end_text: str = "") -> None:
        """توقف کامل اسپینر، بازگردانی بدون شرط استایل اولیه دکمه و نمایش اختیاری پیام کوتاه."""
        self.timer.stop()
        self._reset_timer.stop()
        was_running = self._is_running
        self._is_running = False

        try:
            self.button.setEnabled(True)
            if was_running:
                self.button.setStyleSheet(self.original_stylesheet)

            if end_text:
                self.button.setText(end_text)
                self._reset_timer.start(2000)
            else:
                self.button.setText(self.default_text)
        except RuntimeError:
            pass

    def trigger_success(self, text: str = "✅ انجام شد") -> None:
        """نمایش بازخورد کوتاه روی دکمه (فقط در صورتی که اسپینر در حال اجرا نباشد)."""
        if self._is_running:
            return

        self._reset_timer.stop()
        try:
            self.button.setText(text)
            self._reset_timer.start(2000)
        except RuntimeError:
            pass

    def _on_reset_timeout(self) -> None:
        """بازگرداندن متن دکمه به حالت پیش‌فرض پس از پایان مهلت ۲ ثانیه‌ای (در صورت عدم اجرا بودن اسپینر)."""
        if self._is_running:
            return
        try:
            self.button.setText(self.default_text)
        except RuntimeError:
            pass


# ===================================================================
# بخش دوم: انیمیشن‌های مبتنی بر وب (CSS / JavaScript)
# ===================================================================

def get_web_message_animation_js() -> str:
    return """
    setTimeout(() => {
        let els = document.querySelectorAll('.animate-msg');
        if (els.length > 0) {
            let el = els[els.length - 1];
            
            if (!document.getElementById('web-anim-style')) {
                let style = document.createElement('style');
                style.id = 'web-anim-style';
                style.innerHTML = `
                    .fade-slide-start {
                        opacity: 0;
                        transform: translateY(-20px);
                    }
                    .fade-slide-end {
                        opacity: 1;
                        transform: translateY(0);
                        transition: opacity 0.4s ease-out, transform 0.4s ease-out;
                    }
                `;
                document.head.appendChild(style);
            }
            
            el.classList.add('fade-slide-start');
            
            requestAnimationFrame(() => {
                requestAnimationFrame(() => {
                    el.classList.remove('fade-slide-start');
                    el.classList.add('fade-slide-end');
                    const sc = document.getElementById('scroll-container');
                    if (sc) {
                        sc.scrollTo({ top: sc.scrollHeight, behavior: 'smooth' });
                    } else {
                        window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
                    }
                });
            });
        }
    }, 10);
    """