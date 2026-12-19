"""
لایه رابط کاربری (Presentation Layer) - کنترلر خط لوله گفتگو، ویرایش پیام و حافظه میان‌چتی
(مسیر: ui/main_window/chat_controller.py)

مسئولیت‌ها:
۱. مالکیت ورکر صف‌بندی‌شده حافظه بلندمدت میان‌چتی (`MemorySyncWorker`) و مدیریت Bootstrapping اولیه،
   همگام‌سازی خودکار (تعویض چت، گفتگوی جدید، آستانه ۶ پیام) و همگام‌سازی/ویرایش/پاک‌سازی دستی.
۲. هماهنگی وضعیت دکمه ارسال نتایج آزمون (`skill_profile_toggled`) و دکمه اختصاصی حافظه هر گفتگو (`chat_memory_toggled`).
۳. مدیریت کامل جریان ویرایش درون‌خطی پیام کاربر (`on_edit_message_requested`) همراه با
   سیاست تایید هوشمند برای پیام‌های میانی، به‌روزرسانی اتمیک دیتابیس، راه‌اندازی خط لوله پاسخ و رفرش سایدبار.
۴. مدیریت توقف امن تمام تردهای پس‌زمینه چت و حافظه در `shutdown()` و `stop_workers_for_update()`
   جهت جلوگیری کامل از هشدار `QThread: Destroyed while thread '' is still running`.
"""

from __future__ import annotations

import traceback
from typing import TYPE_CHECKING, List, Optional

from PySide6.QtCore import QObject, QThread, QTimer, Qt
from PySide6.QtWidgets import QMessageBox

from core.api_client import MemorySyncWorker
from data import storage

if TYPE_CHECKING:
    from ui.main_window.window import MainWindow


class ChatController(QObject):
    """کنترلر تخصصی هماهنگی جریان گفتگو، ویرایش پیام، پروفایل آزمون و حافظه بلندمدت میان‌چتی."""

    def __init__(self, window: "MainWindow") -> None:
        super().__init__(window if isinstance(window, QObject) else None)
        self.window = window
        self._memory_sync_worker: Optional[MemorySyncWorker] = None
        self._memory_manual_sync_pending: bool = False

    def init_memory_sync_worker(self) -> None:
        """ایجاد و اتصال ورکر صف‌بندی‌شده پس‌زمینه برای همگام‌سازی حافظه بلندمدت میان‌چتی."""
        if self._memory_sync_worker is not None:
            try:
                if self._memory_sync_worker.isRunning():
                    return
            except RuntimeError:
                self._memory_sync_worker = None

        self._memory_sync_worker = MemorySyncWorker(parent=self)
        self._memory_sync_worker.sync_started.connect(self._on_memory_sync_started)
        self._memory_sync_worker.memory_updated.connect(self._on_memory_updated)
        self._memory_sync_worker.sync_finished.connect(self._on_memory_sync_finished)

    def connect_signals(self) -> None:
        """اتصال سیگنال‌های چت، ویرایش پیام، پروفایل آزمون و بخش حافظه در تنظیمات."""
        chat_panel = self.window.chat_panel
        settings_drawer = self.window.settings_drawer

        if hasattr(chat_panel, "edit_message_requested"):
            chat_panel.edit_message_requested.connect(self.on_edit_message_requested)
        if hasattr(chat_panel, "skill_profile_toggled"):
            chat_panel.skill_profile_toggled.connect(self.on_chat_skill_profile_toggled)
        if hasattr(chat_panel, "chat_memory_toggled"):
            chat_panel.chat_memory_toggled.connect(self.on_chat_memory_toggled)
        if hasattr(chat_panel, "memory_sync_requested"):
            chat_panel.memory_sync_requested.connect(self.on_memory_sync_requested)
        if hasattr(chat_panel, "code_copied"):
            chat_panel.code_copied.connect(self.on_code_copied)

        if hasattr(settings_drawer, "memory_enabled_changed"):
            settings_drawer.memory_enabled_changed.connect(self.on_memory_enabled_changed)
        if hasattr(settings_drawer, "memory_manual_sync_requested"):
            settings_drawer.memory_manual_sync_requested.connect(self.on_memory_manual_sync_requested)
        if hasattr(settings_drawer, "memory_manual_saved"):
            settings_drawer.memory_manual_saved.connect(self.on_memory_manual_saved)
        if hasattr(settings_drawer, "memory_cleared"):
            settings_drawer.memory_cleared.connect(self.on_memory_cleared)

    def on_code_copied(self) -> None:
        """نمایش اعلان کوتاه پس از کپی موفق بلوک کد از نمای وب گفتگو."""
        self.window.show_toast("✅ قطعه کد کپی شد")

    def sync_initial_states(self) -> None:
        """همگام‌سازی اولیه وضعیت دکمه‌های پروفایل آزمون و حافظه میان‌چتی با دیتابیس."""
        self.sync_skill_profile_state()
        self.sync_memory_state()

    def is_generating(self, chat_id: Optional[str] = None) -> bool:
        """بررسی فعال بودن تولید پاسخ هوش مصنوعی در گفتگوی فعلی (یا یک chat_id مشخص)."""
        chat_panel = getattr(self.window, "chat_panel", None)
        if chat_panel is not None and hasattr(chat_panel, "is_chat_processing"):
            return bool(chat_panel.is_chat_processing(chat_id))
        return False

    # ---------------------------------------------------------------
    # مدیریت ورکر حافظه بلندمدت میان‌چتی (Cross-Chat Memory)
    # ---------------------------------------------------------------

    def _on_memory_sync_started(self) -> None:
        settings_drawer = getattr(self.window, "settings_drawer", None)
        if settings_drawer is not None and hasattr(settings_drawer, "set_memory_syncing"):
            settings_drawer.set_memory_syncing(True)

    def _on_memory_updated(self, updated_summary: str) -> None:
        settings_drawer = getattr(self.window, "settings_drawer", None)
        if settings_drawer is not None and hasattr(settings_drawer, "refresh_memory_display"):
            settings_drawer.refresh_memory_display(summary_text=updated_summary, force=False)

    def _on_memory_sync_finished(self, success: bool, summary_or_error: str, status_message: str) -> None:
        settings_drawer = getattr(self.window, "settings_drawer", None)
        if settings_drawer is not None and hasattr(settings_drawer, "set_memory_syncing"):
            settings_drawer.set_memory_syncing(False)
            if success:
                settings_drawer.refresh_memory_display(force=False)

        if self._memory_manual_sync_pending:
            self._memory_manual_sync_pending = False
            if success:
                self.window.show_toast(f"✅ {status_message or 'حافظه میان‌چتی به‌روزرسانی شد.'}")
            else:
                self.window.show_toast(f"⚠️ {status_message or 'خطا در همگام‌سازی حافظه میان‌چتی.'}")

    def maybe_bootstrap_memory(self) -> None:
        """
        ساخت اولیه تاریخچه حافظه (Bootstrapping) بدون کندی استارتاپ:
        اگر حافظه فعال اما خالی باشد و گفتگوهای قدیمی همگام‌نشده وجود داشته باشند،
        به‌صورت خودکار در پس‌زمینه پردازش می‌شوند.
        """
        if self.window._is_updating:
            return
        try:
            if not (hasattr(storage, "get_memory_enabled") and storage.get_memory_enabled()):
                return
            if hasattr(storage, "get_user_memory") and storage.get_user_memory():
                return
            if hasattr(storage, "get_all_unsynced_chats") and not storage.get_all_unsynced_chats():
                return

            if self._memory_sync_worker is None:
                self.init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(sync_all=True, force=False)
        except Exception:
            traceback.print_exc()

    def on_memory_sync_requested(self, chat_id: str) -> None:
        """اتصال تریگرهای تعویض چت، گفتگوی جدید و حد نصاب ۶ پیام به صف ایمن ورکر حافظه."""
        if self.window._is_updating or not chat_id:
            return
        try:
            if hasattr(storage, "get_memory_enabled") and not storage.get_memory_enabled():
                return
            if self._memory_sync_worker is None:
                self.init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(chat_id=chat_id, sync_all=False, force=False)
        except Exception:
            traceback.print_exc()

    def on_memory_enabled_changed(self, enabled: bool) -> None:
        """هماهنگی سوییچ سراسری حافظه میان‌چتی در SettingsDrawer با دکمه اختصاصی درون ChatPanel."""
        is_enabled = bool(enabled)
        if hasattr(self.window.chat_panel, "set_global_memory_available"):
            self.window.chat_panel.set_global_memory_available(is_enabled)

        if is_enabled:
            QTimer.singleShot(500, self.maybe_bootstrap_memory)

        if is_enabled:
            self.window.show_toast("حافظه بلندمدت میان‌چتی در برنامه فعال شد")
        else:
            self.window.show_toast("حافظه بلندمدت میان‌چتی در کل برنامه غیرفعال شد")

    def on_memory_manual_sync_requested(self) -> None:
        """همگام‌سازی دستی کل گفتگوهای همگام‌نشده از طریق پنل تنظیمات."""
        if self.window._is_updating:
            return
        try:
            self._memory_manual_sync_pending = True
            if self._memory_sync_worker is None:
                self.init_memory_sync_worker()
            if self._memory_sync_worker is not None:
                self._memory_sync_worker.enqueue_task(sync_all=True, force=True)
        except Exception:
            self._memory_manual_sync_pending = False
            traceback.print_exc()

    def on_memory_manual_saved(self, _edited_text: str) -> None:
        self.window.show_toast("✅ ویرایش دستی حافظه میان‌چتی ذخیره شد")

    def on_memory_cleared(self) -> None:
        self.window.show_toast("🗑️ حافظه میان‌چتی به‌طور کامل پاک‌سازی شد")

    def sync_skill_profile_state(self) -> None:
        """همگام‌سازی وضعیت اولیه دکمه ارسال نتایج آزمون در ChatPanel با دیتابیس SQLite."""
        try:
            has_profile = (
                storage.has_skill_profile()
                if hasattr(storage, "has_skill_profile")
                else bool(storage.get_skill_profile())
            )
            enabled = (
                storage.get_use_skill_profile_in_chat(require_profile=True)
                if hasattr(storage, "get_use_skill_profile_in_chat")
                else has_profile
            )
            if hasattr(self.window.chat_panel, "refresh_skill_profile_state"):
                self.window.chat_panel.refresh_skill_profile_state(has_profile, enabled)
        except Exception:
            traceback.print_exc()

    def sync_memory_state(self) -> None:
        """همگام‌سازی وضعیت اولیه تنظیم سراسری حافظه میان‌چتی در ChatPanel و SettingsDrawer."""
        try:
            global_enabled = storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
            if hasattr(self.window.chat_panel, "set_global_memory_available"):
                self.window.chat_panel.set_global_memory_available(global_enabled)
            if hasattr(self.window.settings_drawer, "refresh_memory_display"):
                self.window.settings_drawer.refresh_memory_display(force=False)
        except Exception:
            traceback.print_exc()

    def on_skill_profile_updated(self, profile_data: dict) -> None:
        """به‌روزرسانی فوری دکمه ارسال نتایج آزمون و نمایش اعلان تایید پس از تکمیل آزمون."""
        if hasattr(self.window.chat_panel, "refresh_skill_profile_state"):
            self.window.chat_panel.refresh_skill_profile_state(True)

        lvl = profile_data.get("overall_level", "")
        score = profile_data.get("overall_score", "")
        self.window.show_toast(f"پروفایل مهارتی شما ({lvl} - امتیاز {score}) ذخیره و فعال شد!")

    def on_chat_skill_profile_toggled(self, enabled: bool) -> None:
        """ذخیره ماندگار انتخاب کاربر برای ارسال یا عدم ارسال نتایج آزمون به مدل."""
        if hasattr(storage, "set_use_skill_profile_in_chat"):
            storage.set_use_skill_profile_in_chat(enabled)
        else:
            storage.set_setting("use_skill_profile_in_chat", "1" if enabled else "0")

        if enabled:
            self.window.show_toast("ارسال نتایج آزمون به مدل روشن شد (پاسخ‌ها متناسب با سطح شما شخصی‌سازی می‌شوند)")
        else:
            self.window.show_toast("ارسال نتایج آزمون به مدل خاموش شد")

    def on_chat_memory_toggled(self, enabled: bool) -> None:
        """ذخیره ماندگار وضعیت اختصاصی استفاده از حافظه میان‌چتی (`use_memory`) برای گفتگوی فعال."""
        is_enabled = bool(enabled)
        try:
            current_chat = getattr(self.window.chat_panel, "current_chat", None)
            if isinstance(current_chat, dict) and current_chat.get("id"):
                current_chat_id = str(current_chat["id"])
                current_chat["use_memory"] = 1 if is_enabled else 0
                if hasattr(storage, "set_chat_memory_enabled"):
                    storage.set_chat_memory_enabled(current_chat_id, is_enabled)
        except Exception:
            traceback.print_exc()

        if is_enabled:
            self.window.show_toast("حافظه میان‌چتی برای این گفتگو روشن شد")
        else:
            self.window.show_toast("حافظه میان‌چتی برای این گفتگو خاموش شد")

    def get_effective_include_memory(self) -> bool:
        """محاسبه وضعیت نهایی و موثر تزریق حافظه میان‌چتی (ترکیب تنظیم سراسری و دکمه چت فعال)."""
        global_memory_enabled = (
            storage.get_memory_enabled() if hasattr(storage, "get_memory_enabled") else True
        )
        chat_memory_enabled = (
            self.window.chat_panel.is_chat_memory_enabled()
            if hasattr(self.window.chat_panel, "is_chat_memory_enabled")
            else True
        )
        return bool(global_memory_enabled and chat_memory_enabled)

    # ---------------------------------------------------------------
    # ویرایش درون‌خطی پیام کاربر و بازتولید پاسخ (Edit & Resend)
    # ---------------------------------------------------------------

    def on_edit_message_requested(self, message_id: int, new_text: str) -> None:
        """
        مدیریت درخواست ویرایش پیام کاربر و بازتولید پاسخ هوش مصنوعی (Edit & Resend):
        ۱. کنترل‌های ایمنی اولیه (عدم اجرا هنگام استریم فعال یا آپدیت، اعتبارسنجی chat_id و message_id).
        ۲. سیاست تایید هوشمند برای پیام‌های میانی (`user_turns_after > 0`).
        ۳. به‌روزرسانی اتمیک متن پیام و کوتاه‌سازی پیام‌های بعدی در SQLite.
        ۴. راه‌اندازی فوری نمای چت و خط لوله کامل تولید پاسخ (با حفظ حافظه، پروفایل، افزونه‌ها و پیوست‌ها).
        ۵. همگام‌سازی سایدبار با حفظ قطعی گفتگوی فعال، وضعیت پین و عنوان.
        """
        chat_panel = self.window.chat_panel

        if self.window._is_updating:
            chat_panel.cancel_active_edit()
            return

        chat_id = self.window.current_chat_id
        if not chat_id:
            chat_panel.cancel_active_edit()
            return

        if self.is_generating(chat_id):
            chat_panel.cancel_active_edit()
            self.window.show_toast("⚠️ در حین تولید پاسخ هوش مصنوعی امکان ویرایش پیام وجود ندارد.")
            return

        try:
            msg_id = int(message_id)
        except (TypeError, ValueError):
            chat_panel.cancel_active_edit()
            return

        if msg_id <= 0:
            chat_panel.cancel_active_edit()
            return

        cleaned_text = str(new_text or "").strip()

        target_msg = None
        try:
            chat_messages = (
                storage.get_chat_messages(chat_id)
                if hasattr(storage, "get_chat_messages")
                else (storage.get_chat_by_id(chat_id) or {}).get("messages", [])
            )
            for m in chat_messages:
                if not isinstance(m, dict):
                    continue
                raw_mid = m.get("id")
                try:
                    parsed_mid = int(raw_mid) if (raw_mid is not None and not isinstance(raw_mid, bool)) else 0
                except (TypeError, ValueError):
                    parsed_mid = 0
                if parsed_mid == msg_id:
                    target_msg = m
                    break

            # مسیر جایگزین: اگر چت فعال در حافظه شناسه‌ها را دارد اما هنوز در دیتابیس همگام نشده است
            if target_msg is None and isinstance(getattr(chat_panel, "current_chat", None), dict):
                mem_msgs = chat_panel.current_chat.get("messages", [])
                for idx_m, m in enumerate(mem_msgs):
                    if not isinstance(m, dict):
                        continue
                    raw_mid = m.get("id")
                    try:
                        parsed_mid = int(raw_mid) if (raw_mid is not None and not isinstance(raw_mid, bool)) else 0
                    except (TypeError, ValueError):
                        parsed_mid = 0
                    if parsed_mid == msg_id:
                        target_msg = m
                        storage.update_chat(chat_panel.current_chat)
                        break
                    if target_msg is None and (idx_m + 1) == msg_id and str(m.get("role", "")).lower() == "user":
                        m["id"] = msg_id
                        target_msg = m
                        storage.update_chat(chat_panel.current_chat)
                        break
        except Exception:
            traceback.print_exc()
            target_msg = None

        if target_msg is None:
            chat_panel.cancel_active_edit()
            self.window.show_toast("⚠️ پیام مورد نظر یافت نشد.")
            return

        has_attachments = bool(target_msg.get("attachments")) or (
            "<attached_file" in str(target_msg.get("content", "") or "").lower()
        )
        if not cleaned_text and not has_attachments:
            chat_panel.cancel_active_edit()
            return

        # سیاست تایید هوشمند فقط برای پیام‌های میانی
        try:
            trailing = (
                storage.get_trailing_messages_info(chat_id, msg_id)
                if hasattr(storage, "get_trailing_messages_info")
                else {"total_after": 0, "user_turns_after": 0}
            )
            user_turns_after = int(trailing.get("user_turns_after", 0) or 0)
        except Exception:
            user_turns_after = 0

        if user_turns_after > 0:
            confirm_box = QMessageBox(self.window)
            confirm_box.setWindowTitle("ویرایش پیام")
            confirm_box.setIcon(QMessageBox.Icon.Question)
            confirm_box.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            confirm_box.setText(
                "با ویرایش این پیام، پاسخ و پیام‌های بعدی این گفتگو حذف شده و پاسخ جدید تولید می‌شود. آیا ادامه می‌دهید؟"
            )
            btn_yes = confirm_box.addButton("بله، ویرایش و ارسال", QMessageBox.ButtonRole.YesRole)
            btn_no = confirm_box.addButton("خیر", QMessageBox.ButtonRole.NoRole)
            confirm_box.setDefaultButton(btn_no)
            confirm_box.exec()

            if confirm_box.clickedButton() != btn_yes:
                chat_panel.cancel_active_edit()
                return

        try:
            storage.update_user_message_and_truncate(chat_id, msg_id, cleaned_text)
        except Exception as exc:
            traceback.print_exc()
            chat_panel.cancel_active_edit()
            self.window.show_toast(f"⚠️ خطا در ذخیره ویرایش پیام: {exc}")
            return

        updated_chat = storage.get_chat_by_id(chat_id)
        if not updated_chat:
            chat_panel.cancel_active_edit()
            return

        if hasattr(chat_panel, "start_response_after_edit"):
            chat_panel.start_response_after_edit(updated_chat)
        else:
            chat_panel.set_chat(updated_chat)

        self.window.sidebar_controller.refresh_chats(select_chat_id=chat_id)

    # ---------------------------------------------------------------
    # مدیریت متمرکز توقف و جمع‌آوری تردهای پس‌زمینه (آپدیت و خروج برنامه)
    # ---------------------------------------------------------------

    def collect_and_cancel_workers(self) -> List[QThread]:
        """لغو تمام تردهای فعال گفتگو و حافظه و برگرداندن فهرست یکتای آن‌ها برای انتظار خروج."""
        workers: List[QThread] = []
        chat_panel = getattr(self.window, "chat_panel", None)

        if chat_panel is not None:
            for job in list(getattr(chat_panel, "_bg_jobs", [])):
                if job is not None:
                    if hasattr(job, "cancel"):
                        job.cancel()
                    workers.append(job)

            for orphan in list(getattr(chat_panel, "_orphaned_threads", [])):
                if orphan is not None:
                    if hasattr(orphan, "cancel"):
                        orphan.cancel()
                    workers.append(orphan)

            for st in list(getattr(chat_panel, "_chat_states", {}).values()):
                if isinstance(st, dict):
                    st["is_processing"] = False
                    w = st.get("worker")
                    if w is not None:
                        if hasattr(w, "cancel"):
                            w.cancel()
                        workers.append(w)

        if self._memory_sync_worker is not None:
            self._memory_sync_worker.cancel()
            workers.append(self._memory_sync_worker)

        unique_workers: List[QThread] = []
        seen_ids = set()
        for w in workers:
            wid = id(w)
            if wid not in seen_ids:
                seen_ids.add(wid)
                unique_workers.append(w)
        return unique_workers

    def shutdown(self, wait_ms: int = 1500) -> None:
        """
        توقف ایمن و منتظر ماندن کنترل‌شده برای خروج تردهای چت و حافظه هنگام بستن برنامه
        جهت جلوگیری قطعی از هشدار `QThread: Destroyed while thread '' is still running`.
        """
        workers = self.collect_and_cancel_workers()
        per_thread_wait = max(250, min(wait_ms, 1500))
        for w in workers:
            try:
                if hasattr(w, "isRunning") and w.isRunning():
                    w.wait(per_thread_wait)
                    if w.isRunning():
                        # در صورت گیر کردن سوکت شبکه در سطح سیستم‌عامل، جداسازی والد مانع کرش C++ می‌شود
                        w.setParent(None)
            except RuntimeError:
                pass


__all__ = ["ChatController"]