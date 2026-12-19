"""
لایه رابط کاربری (Presentation Layer) - کارخانه و ارجاع ورکر پس‌زمینه تحلیل آزمون
(مسیر: ui/assessment/workers.py)

مسئولیت:
- ارجاع مستقیم به ورکر رسمی لایه هسته (`core.workers.AssessmentWorker`) بدون تکرار کد و پرامپت.
- حفظ Alias سازگار `_LocalAssessmentEvalWorker` و کارخانه `create_assessment_eval_worker`
  برای حفظ ۱۰۰٪ سازگاری معکوس با `ui/assessment/__init__.py` و `ui/assessment_panel.py`.
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import QObject

from core.workers import AssessmentWorker


# Alias سازگار با `ui/assessment/__init__.py` و `ui/assessment_panel.py` (حذف کلاس تکراری)
_LocalAssessmentEvalWorker = AssessmentWorker


def create_assessment_eval_worker(
    exam_payload: dict,
    model_id: str = "",
    parent: Optional[QObject] = None,
) -> AssessmentWorker:
    """ساخت ورکر رسمی ارزیابی آزمون تعیین سطح (`core.workers.AssessmentWorker`)."""
    return AssessmentWorker(exam_payload=exam_payload, model_id=model_id, parent=parent)


__all__ = [
    "AssessmentWorker",
    "_LocalAssessmentEvalWorker",
    "create_assessment_eval_worker",
]