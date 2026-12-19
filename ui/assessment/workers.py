"""
لایه رابط کاربری (Presentation Layer) - ورکر پس‌زمینه تحلیل آزمون تعیین سطح
(مسیر: ui/assessment/workers.py)

مسئولیت:
- پیاده‌سازی `_LocalAssessmentEvalWorker(QThread)` به‌عنوان ورکر پشتیبان ایمن در کنار
  `api_client.AssessmentWorker` با پشتیبانی از `cancel()` و عدم افشای کلید API.
- کارخانه `create_assessment_eval_worker` برای انتخاب خودکار ورکر استاندارد لایه API یا پشتیبان محلی.
"""

from __future__ import annotations

import json
import traceback
from typing import Optional

from PySide6.QtCore import QObject, QThread, Signal

from core import api_client
from ui.assessment.engine import (
    ensure_five_tier_fields,
    parse_and_normalize_ai_evaluation,
)


class _LocalAssessmentEvalWorker(QThread):
    """
    ورکر پس‌زمینه مبتنی بر QThread برای ارسال سوالات، سطح هدف (`target_level`)،
    ضرایب وزنی (`weight`)، پاسخ‌های کاربر و `ai_rubric` به مدل هوش مصنوعی.
    """

    result_ready = Signal(bool, dict, str)  # (success, profile_data_dict, error_message)

    def __init__(
        self,
        exam_payload: dict,
        model_id: str,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.exam_payload = dict(exam_payload or {})
        self.model_id = str(model_id or "")
        self._is_cancelled = False

    def cancel(self) -> None:
        self._is_cancelled = True

    def stop(self) -> None:
        """نام معادل استاندارد جهت سازگاری با قرارداد توقف ایمن تردها."""
        self.cancel()
        self.requestInterruption()

    def run(self) -> None:
        if self._is_cancelled or self.isInterruptionRequested():
            return
        try:
            # ۱. اولویت اول: استفاده از تابع اختصاصی evaluate_skill_assessment در core.api_client
            if hasattr(api_client, "evaluate_skill_assessment"):
                res = api_client.evaluate_skill_assessment(self.exam_payload, model_id=self.model_id)
                if self._is_cancelled or self.isInterruptionRequested():
                    return
                if isinstance(res, tuple) and len(res) >= 2:
                    ok, data_or_err = res[0], res[1]
                    if ok and isinstance(data_or_err, dict):
                        ensured = ensure_five_tier_fields(data_or_err, self.exam_payload)
                        self.result_ready.emit(True, ensured, "")
                    else:
                        self.result_ready.emit(False, {}, str(data_or_err))
                    return
                if isinstance(res, dict):
                    ensured = ensure_five_tier_fields(res, self.exam_payload)
                    self.result_ready.emit(True, ensured, "")
                    return

            # ۲. پشتیبان مستقیم: ارزیابی با پرامپت سیستم ASSESSMENT_EVALUATOR_PROMPT و دمای 0.2
            from core import prompts as core_prompts

            eval_system_prompt = getattr(
                core_prompts,
                "ASSESSMENT_EVALUATOR_PROMPT",
                self._default_evaluator_prompt(),
            )
            user_json_str = json.dumps(self.exam_payload, ensure_ascii=False, indent=2)
            messages = [
                {"role": "system", "content": eval_system_prompt},
                {
                    "role": "user",
                    "content": (
                        "داده‌های آزمون ۵ سطحی، ضرایب وزنی (weight) و پاسخ‌های کاربر جهت تحلیل:\n"
                        f"{user_json_str}"
                    ),
                },
            ]

            ok, raw_reply = api_client.get_chat_response(messages, self.model_id, regen_mode="focused")
            if self._is_cancelled or self.isInterruptionRequested():
                return
            if not ok:
                self.result_ready.emit(False, {}, str(raw_reply))
                return

            parsed_profile = parse_and_normalize_ai_evaluation(raw_reply, self.exam_payload)
            self.result_ready.emit(True, parsed_profile, "")
        except Exception as e:
            traceback.print_exc()
            if not self._is_cancelled:
                self.result_ready.emit(False, {}, f"خطا در تحلیل آزمون تعیین سطح:\n{str(e)}")

    @staticmethod
    def _default_evaluator_prompt() -> str:
        return (
            "تو یک ارزیاب ارشد مهندسی نرم‌افزار هستی. سوالات آزمون ۵ سطحی (novice, beginner, intermediate, advanced, expert)، "
            "ضرایب وزنی هر سوال (weight: 1.0, 1.5, 2.0)، معیارهای تصحیح (ai_rubric) و پاسخ‌های کاربر را بررسی کن "
            "و فقط یک JSON معتبر با ساختار زیر برگردان:\n"
            "{\n"
            '  "overall_score": 0-100,\n'
            '  "overall_level": "تازه‌کار | مبتدی | متوسط | پیشرفته | متخصص",\n'
            '  "target_level": "novice | beginner | intermediate | advanced | expert",\n'
            '  "tier_recommendation": "promote | stay | demote",\n'
            '  "radar_metrics": {\n'
            '    "تسلط سینتکس و مفاهیم": 0-100,\n'
            '    "حل مسئله و الگوریتم": 0-100,\n'
            '    "دیباگ و شکار باگ": 0-100,\n'
            '    "معماری و استاندارد کد": 0-100,\n'
            '    "ابزارها و عملیات (DevOps/Git)": 0-100\n'
            "  },\n"
            '  "language_scores": [{"name": "Python", "target_level": "intermediate", "claimed": "متوسط", "score": 78, "verified_level": "متوسط", "tier_recommendation": "stay"}],\n'
            '  "skill_scores": [{"name": "Git", "target_level": "intermediate", "claimed": "متوسط", "score": 80, "verified_level": "متوسط", "tier_recommendation": "stay"}],\n'
            '  "strengths": ["نقطه قوت ۱", "نقطه قوت ۲"],\n'
            '  "weaknesses": ["نقطه قابل بهبود ۱", "نقطه قابل بهبود ۲"],\n'
            '  "recommended_topics": ["موضوع پیشنهادی ۱", "موضوع پیشنهادی ۲"],\n'
            '  "mentor_summary": "تحلیل متنی جامع و دقیق از سطح واقعی کاربر برای تزریق مستقیم به سیستم پرامپت مربی هوش مصنوعی."\n'
            "}"
        )

    @classmethod
    def _ensure_five_tier_fields(cls, profile: dict, payload: dict) -> dict:
        return ensure_five_tier_fields(profile, payload)


def create_assessment_eval_worker(
    exam_payload: dict,
    model_id: str,
    parent: Optional[QObject] = None,
) -> QThread:
    """ساخت ورکر ارزیابی با اولویت `api_client.AssessmentWorker` و پشتیبان `_LocalAssessmentEvalWorker`."""
    worker_cls = getattr(api_client, "AssessmentWorker", _LocalAssessmentEvalWorker)
    try:
        return worker_cls(exam_payload, model_id, parent)
    except TypeError:
        return _LocalAssessmentEvalWorker(exam_payload, model_id, parent)


__all__ = [
    "_LocalAssessmentEvalWorker",
    "create_assessment_eval_worker",
]