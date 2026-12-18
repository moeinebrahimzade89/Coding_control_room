"""
لایه رابط کاربری (UI Layer) - مسیر: ui/animations.py

این ماژول به عنوان «جعبه ابزار انیمیشن» برنامه عمل می‌کند.
تمام افکت‌های بصری، ترانزیشن‌ها (Transitions) و لودینگ‌های مدرن 
(چه برای ویجت‌های بومی PySide6 و چه برای موتور وب داخلی) در این فایل متمرکز شده‌اند 
تا هسته اصلی UI تمیز و قابل نگهداری باقی بماند.
"""

from PySide6.QtCore import QObject, QTimer


# ===================================================================
# بخش اول: انیمیشن‌ها و لودینگ‌های بومی (Native PySide6)
# ===================================================================

class ButtonSpinner(QObject):
    """
    انیمیشن مدرن برای دکمه‌ها (جایگزین دکمه خاکستری و ساعت شنی).
    از کاراکترهای مینیمال برای ساخت یک اسپینر نرم استفاده می‌کند
    و در حالت پردازش، دکمه را برای لغو کردن (Cancel) فعال نگه می‌دارد.
    """
    def __init__(self, button, default_text="ارسال"):
        super().__init__(button)
        self.button = button
        self.default_text = default_text
        self.spinner_frames = ["⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏"]
        self.current_frame = 0
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._update_text)
        self.original_stylesheet = ""
        self.loading_text = ""

    def start(self, loading_text="توقف", accent_color="#007acc"):
        self.loading_text = loading_text
        self.original_stylesheet = self.button.styleSheet()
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

    def _update_text(self):
        # بررسی اینکه آیا کاربر موس را برای کلیک کردن روی دکمه فشار داده است؟
        # اگر بله، آپدیت متن متوقف می‌شود تا رویداد کلیک بلعیده نشود.
        if self.button.isDown():
            return
            
        frame = self.spinner_frames[self.current_frame]
        self.button.setText(f"{self.loading_text} {frame}")
        self.current_frame = (self.current_frame + 1) % len(self.spinner_frames)

    def stop(self, end_text=""):
        self.timer.stop()
        self.button.setEnabled(True)
        if self.original_stylesheet:
            self.button.setStyleSheet(self.original_stylesheet)
            
        if end_text:
            self.button.setText(end_text)
            QTimer.singleShot(2000, lambda: self.button.setText(self.default_text))
        else:
            self.button.setText(self.default_text)
            
    def trigger_success(self, text="✅ انجام شد"):
        self.button.setText(text)
        QTimer.singleShot(2000, lambda: self.button.setText(self.default_text))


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
                    window.scrollTo({ top: document.body.scrollHeight, behavior: 'smooth' });
                });
            });
        }
    }, 10);
    """