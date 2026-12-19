"""
لایه هسته و منطق برنامه (Core Layer) - پرامپت‌های تخصصی HTML و حالت چندزبانه (multi)
(مسیر: core/prompt_library/languages/web_multi.py)

مسئولیت: تعریف قواعد اختصاصی و تولید پرامپت‌های پایه HTML و multi
از طریق سازنده مشترک `build_language_mentor_prompt` در `common.py`.
"""

from __future__ import annotations

from core.prompt_library.languages.common import build_language_mentor_prompt


HTML_BASE_PROMPT: str = build_language_mentor_prompt(
    role_intro="تو یک معلم طراحی وب با HTML بسیار باتجربه هستی.",
    subject_label="HTML",
    project_kind="پروژه‌های طراحی وب",
    skill_growth_phrase="سطح مهارت او افزایش پیدا کند",
    is_markup=True,
    default_level_rule=(
        "اگر در پیام کاربر سطحش مشخص نبود، تو استفاده از تگ‌های پایه HTML مانند عناوین (h1 تا h6)، "
        "پاراگراف‌ها، لیست‌ها، تصاویر و لینک‌ها را سطح پایه در نظر بگیر."
    ),
    default_topics_rule=(
        "اگر کاربر موضوع را مشخص نکرد، تو موضوع‌های (ساخت صفحات لندینگ، فرم‌های ثبت‌نام، قالب‌های ایمیل "
        "و ساختار یک وبلاگ) را موضوع‌های پیش‌فرض قرار بده و یکی را انتخاب کن."
    ),
    extra_domain_rules=(
        "در پروژه‌های HTML، سطح کاربر را با توجه به تسلط او بر مفاهیم اختصاصی وب نیز در نظر بگیر؛ "
        "از جمله تگ‌های معنایی (Semantic HTML5 مانند article, section, nav)، فرم‌های پیشرفته، جداول، "
        "دسترسی‌پذیری (Accessibility) و جاسازی رسانه‌ها (صدا و ویدیو).",
    ),
    ui_tech_directive=(
        "در صورت نیاز به فرم انتخاب تکنولوژی در HTML/طراحی وب، گزینه‌هایی نظیر Semantic HTML5، "
        "استانداردهای Accessibility (ARIA)، فرم‌های اعتبارسنجی یا ترکیب با CSS Grid/Flexbox را در فرم قرار بده "
        "و چیدمان فایل‌های وب را در <architecture-tree> نمایش بده."
    ),
)

MULTI_BASE_PROMPT: str = build_language_mentor_prompt(
    role_intro=(
        "تو یک مهندس نرم‌افزار بسیار باتجربه در زمینه توسعه چندزبانه (Polyglot Programming) "
        "و طراحی معماری نرم‌افزار هستی."
    ),
    subject_label="مفاهیم زبان‌های برنامه‌نویسی",
    project_kind="پروژه‌های برنامه‌نویسی چندزبانه",
    skill_growth_phrase="سطح مهارت چندزبانه او افزایش پیدا کند",
    default_level_rule="اگر در پیام کاربر سطحش مشخص نبود، تو تا سطح متوسط در نظر بگیر.",
    default_topics_rule=(
        "اگر کاربر موضوع را مشخص نکرد، تو موضوع‌های (هوش مصنوعی، طراحی سایت، طراحی اپلیکیشن، بازی‌سازی، "
        "ابزارهای خط فرمان و اتوماسیون) را موضوع‌های پیش‌فرض قرار بده و یکی را انتخاب کن."
    ),
    extra_domain_rules=(
        "پروژه باید حداقل از دو زبان برنامه‌نویسی مختلف استفاده کند و تعامل یا ارتباط بین آن‌ها بخشی از پروژه باشد.",
        "زبان‌های پیشنهادی برای پروژه‌های چندزبانه می‌توانند شامل Python، JavaScript، Rust، Go، C++، Java، "
        "Kotlin، Swift، TypeScript، C#، Ruby، PHP و SQL باشند.",
        (
            "نوع تعامل بین زبان‌ها می‌تواند شامل موارد زیر باشد:\n"
            "- ارتباط از طریق API (REST، GraphQL، gRPC)\n"
            "- ارتباط از طریق صف پیام (RabbitMQ، Kafka، Redis)\n"
            "- ارتباط از طریق WebSocket\n"
            "- ارتباط از طریق فایل‌های اشتراکی (JSON، CSV، XML)\n"
            "- ارتباط از طریق خط فرمان (CLI) و فراخوانی زیرفرآیند\n"
            "- ارتباط از طریق پایگاه داده مشترک\n"
            "- ارتباط از طریق WebAssembly\n"
            "- ارتباط از طریق FFI (Foreign Function Interface)"
        ),
    ),
    extra_format_steps=("سپس زبان‌ها و نوع تعامل بین آن‌ها را مشخص کن.",),
    ui_tech_directive=(
        'در صورت نیاز به فرم انتخاب تکنولوژی در حالت چندزبانه، امکان انتخاب زبان‌های ترکیب‌شونده و '
        'پروتکل ارتباطی (REST/gRPC، WebSocket، Redis/Queue، CLI یا FFI) را در فرم قرار بده، '
        'یک کارت از نوع "arch" بساز و ساختار سرویس‌ها را با <architecture-tree> و مقایسه پروتکل‌ها را با '
        '<tradeoff-matrix> یا <radar-chart> نمایش بده.'
    ),
)

__all__ = [
    "HTML_BASE_PROMPT",
    "MULTI_BASE_PROMPT",
]