"""
لایه رابط کاربری (Presentation Layer) - متمرکزسازی QSS و توکن‌های تم پنل ارزیابی
(مسیر: ui/assessment/styles.py)

مسئولیت‌ها:
۱. استخراج یکپارچه توکن‌های تم و فونت فعال از منبع واحد حقیقت (`ui.widgets.get_theme_palette`)
   جهت استفاده در ویجت‌های بومی و رندر وب کارنامه.
۲. تولید تمام رشته‌های QSS برای پوسته پنل ارزیابی، کارت‌های انتخاب تخصص ۵ سطحی،
   کارت‌های رادیویی گزینه‌ها، دکمه‌های نوار ناوبری ۲۵ تایی و بج دشواری/ضریب سوالات
   با پشتیبانی از پاس‌دهی یک‌باره توکن‌های تم (`tokens`) برای حذف فراخوانی‌های تکراری.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from data import storage
from ui import widgets as ui_widgets
from ui.widgets import hex_to_rgb_str


def get_assessment_theme_tokens() -> Dict[str, Any]:
    """واکشی کامل توکن‌های رنگی، فونت و سایز فعال برای ویجت‌های بومی و داشبورد وب کارنامه."""
    pal = ui_widgets.get_theme_palette()
    ff, slider_val = storage.get_chat_font()
    size_map = {1: 13, 2: 15, 3: 17, 4: 20, 5: 24}
    fs = size_map.get(slider_val, 15)

    return {
        **pal,
        "font_family": ff,
        "font_size": fs,
    }


def build_panel_stylesheet(tokens: Optional[Dict[str, Any]] = None) -> str:
    """تولید استایل‌شیت اصلی `AssessmentPanel` و زیرمجموعه‌های استاندارد آن."""
    t = tokens if tokens is not None else get_assessment_theme_tokens()
    return f"""
        QFrame#assessmentHeaderFrame,
        QFrame#assessmentFooterBar,
        QFrame#assessmentIntroBanner,
        QFrame#wizardCentralCard,
        QFrame#assessmentLoadingCard {{
            background-color: rgba({t['panel_rgb']}, 0.84);
            border: 1px solid rgba({t['text_rgb']}, 0.10);
            border-radius: 14px;
        }}
        QFrame#questionNavFrame {{
            background-color: rgba({t['text_rgb']}, 0.03);
            border: 1px solid rgba({t['text_rgb']}, 0.08);
            border-radius: 10px;
        }}
        QLabel#selectionCountBadge {{
            background-color: rgba({t['accent_rgb']}, 0.14);
            color: {t['accent']};
            border: 1px solid rgba({t['accent_rgb']}, 0.35);
            border-radius: 9px;
            padding: 3px 10px;
            font-size: 11.5px;
            font-weight: bold;
        }}
        QLabel#liveQuestionCounter {{
            color: {t['text']};
            font-size: 13.5px;
            font-weight: bold;
            background: transparent;
            border: none;
        }}
        QLabel#selectionSummarySub {{
            color: {t['muted']};
            font-size: 11.5px;
            background: transparent;
            border: none;
        }}
        QLabel#tierGuideChip {{
            background-color: rgba({t['text_rgb']}, 0.05);
            color: {t['muted']};
            border: 1px solid rgba({t['text_rgb']}, 0.09);
            border-radius: 8px;
            padding: 5px 8px;
            font-size: 11px;
        }}
        QLabel#wizardTopicBadge {{
            background-color: rgba({t['accent_rgb']}, 0.16);
            color: {t['accent']};
            border: 1px solid rgba({t['accent_rgb']}, 0.35);
            border-radius: 10px;
            padding: 4px 12px;
            font-size: 12px;
            font-weight: bold;
        }}
        QLabel#wizardTierBadge {{
            background-color: rgba(59, 130, 246, 0.16);
            color: #60a5fa;
            border: 1px solid rgba(59, 130, 246, 0.35);
            border-radius: 10px;
            padding: 4px 12px;
            font-size: 12px;
            font-weight: bold;
        }}
        QLabel#wizardTypeBadge {{
            background-color: rgba({t['text_rgb']}, 0.07);
            color: {t['text']};
            border: 1px solid rgba({t['text_rgb']}, 0.12);
            border-radius: 10px;
            padding: 4px 12px;
            font-size: 12px;
        }}
        QLabel#wizardCounterLabel {{
            color: {t['muted']};
            font-size: 12.5px;
            font-weight: bold;
        }}
        QPushButton#recommendedTierBtn {{
            background-color: rgba(16, 185, 129, 0.18);
            color: #10b981;
            border: 1.5px solid #10b981;
            border-radius: 8px;
            padding: 6px 14px;
            font-weight: bold;
            font-size: 12.5px;
        }}
        QPushButton#recommendedTierBtn:hover {{
            background-color: #10b981;
            color: #ffffff;
        }}
        QFrame#wizardProgressTrack {{
            background-color: rgba({t['text_rgb']}, 0.08);
            border-radius: 3px;
        }}
        QFrame#wizardProgressFill {{
            background-color: {t['accent']};
            border-radius: 3px;
        }}
        QLabel#wizardQuestionPrompt {{
            color: {t['text']};
            font-size: 16px;
            font-weight: bold;
        }}
        QTextEdit#wizardCodeBox {{
            background-color: #141419;
            color: #e2e8f0;
            border: 1px solid rgba({t['text_rgb']}, 0.16);
            border-radius: 10px;
            padding: 12px;
            font-family: Consolas, "Courier New", monospace;
            font-size: 13px;
        }}
        QTextEdit#wizardShortAnswer {{
            background-color: rgba({t['text_rgb']}, 0.04);
            color: {t['text']};
            border: 1.5px solid rgba({t['text_rgb']}, 0.15);
            border-radius: 12px;
            padding: 12px;
            font-size: 14px;
        }}
        QTextEdit#wizardShortAnswer:focus {{
            border: 1.5px solid {t['accent']};
            background-color: rgba({t['panel_rgb']}, 0.95);
        }}
        QComboBox#evalModelCombo {{
            background-color: {t['panel']};
            color: {t['text']};
            border: 1px solid {t['border']};
            border-radius: 8px;
            padding: 4px 24px 4px 6px;
            text-align: left;
        }}
        QComboBox#evalModelCombo::drop-down {{
            subcontrol-origin: padding;
            subcontrol-position: top right;
            width: 24px;
            border: none;
            background-color: transparent;
        }}
        QComboBox#evalModelCombo QAbstractItemView {{
            background-color: {t['panel']};
            color: {t['text']};
            border: 1px solid {t['border']};
            border-radius: 4px;
            selection-background-color: {t['accent']};
            outline: none;
        }}
        QComboBox#evalModelCombo QAbstractItemView::item {{
            min-height: 24px;
            padding: 6px 10px;
            background-color: {t['panel']};
            color: {t['text']};
        }}
        QComboBox#evalModelCombo QAbstractItemView::item:selected {{
            background-color: {t['accent']};
            color: white;
        }}
        QComboBox#evalModelCombo QAbstractItemView::item:hover {{
            background-color: {t['hover']};
            color: {t['text']};
        }}
        QComboBox#evalModelCombo:focus {{
            border: 1px solid {t['accent']};
        }}
    """


def build_skill_card_stylesheet(
    is_selected: bool,
    is_language: bool,
    tokens: Optional[Dict[str, Any]] = None,
) -> str:
    """تولید QSS کارت انتخاب تخصص (زبان یا مهارت) با نشانگر رادیویی/چک‌باکسی."""
    t = tokens if tokens is not None else get_assessment_theme_tokens()
    if is_selected:
        card_bg = f"rgba({t['accent_rgb']}, 0.12)"
        card_border = f"1.5px solid {t['accent']}"
        badge_bg = t["accent"]
        badge_color = "#ffffff"
    else:
        card_bg = f"rgba({t['panel_rgb']}, 0.72)"
        card_border = f"1px solid rgba({t['text_rgb']}, 0.10)"
        badge_bg = f"rgba({t['text_rgb']}, 0.06)"
        badge_color = "transparent"

    badge_radius = "11px" if is_language else "6px"
    return f"""
        QFrame#skillSelectorCard {{
            background-color: {card_bg};
            border: {card_border};
            border-radius: 14px;
        }}
        QFrame#skillSelectorCard:hover {{
            border: 1.5px solid rgba({t['accent_rgb']}, 0.65);
            background-color: rgba({t['accent_rgb']}, 0.08);
        }}
        QLabel#skillCardTitle {{
            color: {t['text']};
            font-size: 14px;
            font-weight: bold;
            background: transparent;
            border: none;
        }}
        QLabel#skillCardSub {{
            color: {t['muted']};
            font-size: 11px;
            background: transparent;
            border: none;
        }}
        QLabel#skillCheckBadge {{
            background-color: {badge_bg};
            color: {badge_color};
            border-radius: {badge_radius};
            font-size: 11px;
            font-weight: bold;
            border: 1px solid rgba({t['text_rgb']}, 0.18);
        }}
        QLabel#skillScopeHint {{
            color: {t['muted']};
            font-size: 10.5px;
            background: transparent;
            border: none;
            padding-top: 2px;
        }}
    """


def build_skill_icon_stylesheet(tokens: Optional[Dict[str, Any]] = None) -> str:
    """تولید استایل کادر آیکون روی کارت انتخاب تخصص."""
    t = tokens if tokens is not None else get_assessment_theme_tokens()
    return (
        f"background-color: rgba({t['text_rgb']}, 0.06); "
        f"border: 1px solid rgba({t['text_rgb']}, 0.10); "
        f"border-radius: 10px; color: {t['accent']}; font-weight: bold; font-size: 13px;"
    )


def build_tier_chip_stylesheet(
    is_active: bool,
    tokens: Optional[Dict[str, Any]] = None,
) -> str:
    """تولید استایل دکمه‌های چیپ ۵ سطح روی کارت انتخاب تخصص."""
    t = tokens if tokens is not None else get_assessment_theme_tokens()
    if is_active:
        return f"""
            QPushButton {{
                background-color: {t['accent']};
                color: #ffffff;
                border: none;
                border-radius: 11px;
                padding: 2px 7px;
                font-size: 10.5px;
                font-weight: bold;
            }}
        """
    return f"""
        QPushButton {{
            background-color: rgba({t['text_rgb']}, 0.06);
            color: {t['text']};
            border: 1px solid rgba({t['text_rgb']}, 0.12);
            border-radius: 11px;
            padding: 2px 7px;
            font-size: 10.5px;
        }}
        QPushButton:hover {{
            border: 1px solid {t['accent']};
        }}
    """


def build_radio_option_styles(
    is_checked: bool,
    tokens: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """تولید دیکشنری استایل‌های کارت، دایره رادیویی و برچسب متن یک گزینه چهارگزینه‌ای."""
    t = tokens if tokens is not None else get_assessment_theme_tokens()
    if is_checked:
        bg = f"rgba({t['accent_rgb']}, 0.14)"
        border = f"2px solid {t['accent']}"
        circle_bg = t["accent"]
    else:
        bg = f"rgba({t['panel_rgb']}, 0.65)"
        border = f"1px solid rgba({t['text_rgb']}, 0.12)"
        circle_bg = "transparent"

    return {
        "card": f"""
            QFrame#radioOptionCard {{
                background-color: {bg};
                border: {border};
                border-radius: 12px;
            }}
            QFrame#radioOptionCard:hover {{
                border: 1.5px solid {t['accent']};
                background-color: rgba({t['accent_rgb']}, 0.08);
            }}
        """,
        "circle": (
            f"background-color: {circle_bg}; color: #ffffff; "
            f"border: 2px solid {t['accent'] if is_checked else t['muted']}; "
            f"border-radius: 11px; font-size: 10px;"
        ),
        "label": (
            f"color: {t['text']}; font-size: 14px; font-weight: {'bold' if is_checked else 'normal'}; "
            f"background: transparent; border: none;"
        ),
    }


def build_nav_button_stylesheet(
    is_current: bool,
    is_answered: bool,
    tokens: Optional[Dict[str, Any]] = None,
) -> str:
    """تولید QSS دکمه شماره‌ای در نوار ناوبری ۲۵ سوالی."""
    if not is_current and is_answered:
        return """
            QPushButton {
                background-color: rgba(16, 185, 129, 0.18);
                color: #10b981;
                border: 1px solid rgba(16, 185, 129, 0.55);
                border-radius: 7px;
                font-size: 11.5px;
                font-weight: bold;
                padding: 0px;
            }
            QPushButton:hover {
                background-color: rgba(16, 185, 129, 0.30);
            }
        """

    t = tokens if tokens is not None else get_assessment_theme_tokens()
    if is_current:
        return f"""
            QPushButton {{
                background-color: {t['accent']};
                color: #ffffff;
                border: 1.5px solid {t['accent']};
                border-radius: 7px;
                font-size: 11.5px;
                font-weight: bold;
                padding: 0px;
            }}
        """

    return f"""
        QPushButton {{
            background-color: rgba({t['text_rgb']}, 0.05);
            color: {t['muted']};
            border: 1px solid rgba({t['text_rgb']}, 0.12);
            border-radius: 7px;
            font-size: 11.5px;
            padding: 0px;
        }}
        QPushButton:hover {{
            border: 1px solid {t['accent']};
            color: {t['text']};
        }}
    """


def build_weight_badge_stylesheet(sub_color: str) -> str:
    """تولید QSS بج دشواری و ضریب سوال با فرمت استاندارد rgba() (سازگار با QSS کیوت)."""
    rgb = hex_to_rgb_str(sub_color, "245, 158, 11")
    return (
        f"background-color: rgba({rgb}, 0.14); color: {sub_color}; "
        f"border: 1px solid rgba({rgb}, 0.35); border-radius: 10px; "
        f"padding: 4px 10px; font-size: 11.5px; font-weight: bold;"
    )


__all__ = [
    "get_assessment_theme_tokens",
    "build_panel_stylesheet",
    "build_skill_card_stylesheet",
    "build_skill_icon_stylesheet",
    "build_tier_chip_stylesheet",
    "build_radio_option_styles",
    "build_nav_button_stylesheet",
    "build_weight_badge_stylesheet",
]