/* ========================================================================= */
/* مدیریت تعاملات کاربر: کپی کد، منوی بازتولید، دانلود MD، ویرایش پیام،      */
/* چک‌لیست پروژه، فرم‌های تعاملی، چیپ‌های پیشنهادی و درخت معماری             */
/* ========================================================================= */

function triggerPythonAction(actionType, msgIdx, payloadObj) {
    let encodedPayload = encodeURIComponent(JSON.stringify(payloadObj));
    window.location.href = `http://app.action/${actionType}/${msgIdx}/${encodedPayload}`;
}

// =================================================================
// راهبرد کپی ترکیبی بلوک کد (پل QWebChannel + Fallback جاوااسکریپت)
// =================================================================

async function copyCodeText(text, fallbackAction = 'copy_code') {
    const payload = String(text ?? '');

    // ۱. اولویت اول: پل ارتباطی پایتون (QWebChannel) برای کپی ۱۰۰٪ مطمئن در کلیپ‌بورد سیستم
    const activeBridge = window.ccrBridge || window.bridge;
    if (activeBridge && typeof activeBridge.copyCode === 'function') {
        try {
            activeBridge.copyCode(payload);
            return true;
        } catch (_) {}
    }

    // ۲. پشتیبان اول: navigator.clipboard.writeText
    if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
        try {
            await navigator.clipboard.writeText(payload);
            return true;
        } catch (_) {}
    }

    // ۳. پشتیبان دوم: textarea موقت خارج از دید + document.execCommand('copy')
    try {
        const ta = document.createElement('textarea');
        ta.value = payload;
        ta.setAttribute('readonly', '');
        ta.style.position = 'fixed';
        ta.style.opacity = '0';
        ta.style.pointerEvents = 'none';
        ta.style.left = '-9999px';
        ta.style.top = '0';
        document.body.appendChild(ta);
        ta.focus();
        ta.select();
        const ok = document.execCommand('copy');
        document.body.removeChild(ta);
        if (ok) return true;
    } catch (_) {}

    // ۴. پشتیبان نهایی در صورت محدودیت مرورگر پیش از اتصال QWebChannel
    try {
        if (payload.length <= 32000 && typeof triggerPythonAction === 'function') {
            triggerPythonAction(fallbackAction || 'copy_code', 0, { text: payload });
            return true;
        }
    } catch (_) {}

    return false;
}

function _showCodeCopiedFeedback(btnEl) {
    if (!btnEl) return;
    if (btnEl._copyResetTimer) {
        clearTimeout(btnEl._copyResetTimer);
        btnEl._copyResetTimer = null;
    }

    const iconSpan = btnEl.querySelector('.ccr-copy-icon');
    const labelSpan = btnEl.querySelector('.ccr-copy-label');

    btnEl.classList.add('is-copied');
    if (iconSpan) iconSpan.innerHTML = CCR_CHECK_ICON_SVG;
    if (labelSpan) labelSpan.textContent = 'کپی شد';

    btnEl._copyResetTimer = setTimeout(() => {
        btnEl.classList.remove('is-copied');
        const curIcon = btnEl.querySelector('.ccr-copy-icon');
        const curLabel = btnEl.querySelector('.ccr-copy-label');
        if (curIcon) curIcon.innerHTML = CCR_COPY_ICON_SVG;
        if (curLabel) curLabel.textContent = 'کپی کد';
        btnEl._copyResetTimer = null;
    }, 1800);
}

// Event Delegation واحد روی کل سند جهت مدیریت پایدار کلیک دکمه‌های «کپی کد» بدون onclick درون‌خطی
document.addEventListener('click', function(e) {
    const copyBtn = e.target.closest('.ccr-copy-code-btn');
    if (!copyBtn) return;

    e.preventDefault();
    e.stopPropagation();

    const block = copyBtn.closest('.ccr-code-block');
    const codeEl = block ? block.querySelector('.ccr-code-pre code, pre code') : null;
    if (!codeEl) return;

    let rawCode = codeEl.textContent || '';
    // حذف ایمن یک خط جدید اضافه انتهای رندر بدون دست زدن به تورفتگی‌ها
    if (rawCode.endsWith('\r\n')) {
        rawCode = rawCode.slice(0, -2);
    } else if (rawCode.endsWith('\n') || rawCode.endsWith('\r')) {
        rawCode = rawCode.slice(0, -1);
    }

    copyCodeText(rawCode).then((copied) => {
        if (copied) {
            _showCodeCopiedFeedback(copyBtn);
        }
    });
});

// =================================================================
// ساخت و مدیریت دکمه ترکیبی بازتولید ۵ حالته (Split Dropdown Button)
// =================================================================

function buildSplitRegenMarkup(msgIdx) {
    return `
        <div class="regen-split-group" data-msg-idx="${msgIdx}">
            <a href="http://app.action/regenerate?idx=${msgIdx}&mode=normal"
               class="regen-main-btn"
               onclick="onRegenOptionSelect(event, ${msgIdx}, 'normal')"
               title="پردازش مجدد استاندارد (Normal)">
                <div class="action-icon icon-regen"></div> پردازش مجدد
            </a>
            <button type="button"
                    class="regen-dropdown-toggle"
                    onclick="toggleRegenMenu(event, ${msgIdx})"
                    title="گزینه‌های پیشرفته بازتولید پاسخ">
                <svg class="regen-caret-svg" viewBox="0 0 24 24">
                    <polyline points="6 9 12 15 18 9"></polyline>
                </svg>
            </button>
            <div class="regen-popover" id="regen-popover-${msgIdx}">
                <div class="regen-popover-header">حالت بازتولید پاسخ را انتخاب کنید:</div>
                <a href="http://app.action/regenerate?idx=${msgIdx}&mode=longer"
                   class="regen-menu-item"
                   onclick="onRegenOptionSelect(event, ${msgIdx}, 'longer')">
                    <span class="regen-item-icon">
                        <svg viewBox="0 0 24 24">
                            <line x1="21" y1="10" x2="3" y2="10"></line>
                            <line x1="21" y1="6" x2="3" y2="6"></line>
                            <line x1="21" y1="14" x2="3" y2="14"></line>
                            <line x1="21" y1="18" x2="3" y2="18"></line>
                        </svg>
                    </span>
                    <span class="regen-item-text">
                        <span>طول بیشتر (مفصل‌تر)</span>
                        <span class="regen-item-sub">کالبدشکافی عمیق و بررسی Edge Caseها</span>
                    </span>
                </a>
                <a href="http://app.action/regenerate?idx=${msgIdx}&mode=shorter"
                   class="regen-menu-item"
                   onclick="onRegenOptionSelect(event, ${msgIdx}, 'shorter')">
                    <span class="regen-item-icon">
                        <svg viewBox="0 0 24 24">
                            <polyline points="4 14 10 14 10 20"></polyline>
                            <polyline points="20 10 14 10 14 4"></polyline>
                            <line x1="14" y1="10" x2="21" y2="3"></line>
                            <line x1="3" y1="21" x2="10" y2="14"></line>
                        </svg>
                    </span>
                    <span class="regen-item-text">
                        <span>طول کمتر (خلاصه و تیتروار)</span>
                        <span class="regen-item-sub">حذف حواشی و تمرکز بر نکات کلیدی</span>
                    </span>
                </a>
                <a href="http://app.action/regenerate?idx=${msgIdx}&mode=creative"
                   class="regen-menu-item"
                   onclick="onRegenOptionSelect(event, ${msgIdx}, 'creative')">
                    <span class="regen-item-icon">
                        <svg viewBox="0 0 24 24">
                            <path d="M12 2v4M12 18v4M4.93 4.93l2.83 2.83M16.24 16.24l2.83 2.83M2 12h4M18 12h4M4.93 19.07l2.83-2.83M16.24 7.76l2.83-2.83"></path>
                        </svg>
                    </span>
                    <span class="regen-item-text">
                        <span>خلاقیت بیشتر (نوآورانه)</span>
                        <span class="regen-item-sub">معماری‌ها و ایده‌های غیرکلیشه‌ای</span>
                    </span>
                </a>
                <a href="http://app.action/regenerate?idx=${msgIdx}&mode=focused"
                   class="regen-menu-item"
                   onclick="onRegenOptionSelect(event, ${msgIdx}, 'focused')">
                    <span class="regen-item-icon">
                        <svg viewBox="0 0 24 24">
                            <circle cx="12" cy="12" r="10"></circle>
                            <circle cx="12" cy="12" r="6"></circle>
                            <circle cx="12" cy="12" r="2"></circle>
                        </svg>
                    </span>
                    <span class="regen-item-text">
                        <span>خلاقیت کمتر (دقیق و استاندارد)</span>
                        <span class="regen-item-sub">پایبندی سخت‌گیرانه به Best Practices</span>
                    </span>
                </a>
            </div>
        </div>
    `;
}

function upgradeRegenButtons() {
    // تبدیل خودکار لینک‌های ساده regen به دکمه ترکیبی بازشو (اگر از قبل تبدیل نشده باشند)
    document.querySelectorAll('.ai-msg-container').forEach(container => {
        let idx = container.getAttribute('data-idx');
        if (idx === null || idx === undefined) return;
        let actionsDiv = container.querySelector('.actions');
        if (!actionsDiv || actionsDiv.querySelector('.regen-split-group')) return;

        let oldRegenLink = actionsDiv.querySelector(`a[href*="/regen/${idx}"], a[href*="regenerate"]`);
        if (oldRegenLink) {
            oldRegenLink.outerHTML = buildSplitRegenMarkup(idx);
        }
    });
}

function closeAllRegenMenus() {
    document.querySelectorAll('.regen-split-group.open').forEach(grp => {
        grp.classList.remove('open');
    });
}

function toggleRegenMenu(event, msgIdx) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    if (document.body.classList.contains('is-generating')) {
        closeAllRegenMenus();
        return;
    }

    let group = document.querySelector(`.regen-split-group[data-msg-idx="${msgIdx}"]`);
    if (!group) return;

    let wasOpen = group.classList.contains('open');
    closeAllRegenMenus();

    if (!wasOpen) {
        let popover = group.querySelector('.regen-popover');
        if (popover) {
            popover.classList.remove('drop-up');
            let rect = group.getBoundingClientRect();
            let spaceBelow = window.innerHeight - rect.bottom;
            let allAiMsgs = document.querySelectorAll('.ai-msg-container');
            let isLastAiMsg = (
                allAiMsgs.length > 0 &&
                allAiMsgs[allAiMsgs.length - 1].contains(group)
            );
            // باز شدن به سمت بالا برای آخرین پیام چت یا زمانی که فضای پایین کمتر از ۲۳۵ پیکسل است
            if (isLastAiMsg || spaceBelow < 235) {
                popover.classList.add('drop-up');
            }
        }
        group.classList.add('open');
    }
}

function onRegenOptionSelect(event, msgIdx, mode) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    closeAllRegenMenus();
    if (document.body.classList.contains('is-generating')) {
        return;
    }
    let selectedMode = mode || 'normal';
    window.location.href = `http://app.action/regenerate?idx=${msgIdx}&mode=${encodeURIComponent(selectedMode)}`;
}

// بستن منوی شناور هنگام کلیک در هر نقطه خارج از منو
document.addEventListener('click', function(e) {
    if (!e.target.closest('.regen-split-group')) {
        closeAllRegenMenus();
    }
});

// =================================================================
// مدیریت دکمه خروجی مارک‌داون غنی‌شده (دانلود MD)
// =================================================================

function buildMarkdownExportMarkup(msgIdx) {
    return `
        <a href="http://app.action/markdown/${msgIdx}"
           class="md-export-btn"
           title="ذخیره پیام به فرمت Markdown (.md)"
           onclick="onExportMarkdownClick(event, ${msgIdx})">
            <div class="action-icon icon-md"></div> دانلود MD
        </a>
    `;
}

function upgradeMarkdownExportButtons() {
    // افزودن خودکار دکمه «دانلود MD» دقیقاً میان «دانلود PDF» و «شاخه جدید» (در صورت نبود قبلی)
    document.querySelectorAll('.ai-msg-container').forEach(container => {
        let idx = container.getAttribute('data-idx');
        if (idx === null || idx === undefined) return;
        let actionsDiv = container.querySelector('.actions');
        if (!actionsDiv || actionsDiv.querySelector('.md-export-btn, a[href*="/markdown/"]')) return;

        let pdfLink = actionsDiv.querySelector(`a[href*="/pdf/${idx}"], a[href*="/pdf/"]`);
        if (pdfLink) {
            pdfLink.insertAdjacentHTML('afterend', buildMarkdownExportMarkup(idx));
        }
    });
}

function onExportMarkdownClick(event, msgIdx) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    if (document.body.classList.contains('is-generating')) {
        return;
    }
    const idxNum = Number(msgIdx);
    if (!Number.isFinite(idxNum) || idxNum < 0) {
        return;
    }
    if (window.ccrBridge && typeof window.ccrBridge.exportMarkdown === 'function') {
        window.ccrBridge.exportMarkdown(idxNum);
    } else {
        window.location.href = `http://app.action/markdown/${idxNum}`;
    }
}

// =================================================================
// مدیریت ویرایش درون‌خطی پیام‌های کاربر (Edit & Resend)
// =================================================================

function buildUserEditButtonMarkup(msgId) {
    const idNum = Number(msgId);
    return `
        <div class="user-msg-actions">
            <button type="button"
                    class="user-edit-btn"
                    title="ویرایش پیام"
                    aria-label="ویرایش پیام"
                    onclick="startUserMessageEdit(event, ${idNum})">
                <svg viewBox="0 0 24 24">
                    <path d="M12 20h9"></path>
                    <path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"></path>
                </svg>
            </button>
        </div>
    `;
}

function upgradeUserEditButtons() {
    document.querySelectorAll('.user-msg-container').forEach(container => {
        const rawId = container.getAttribute('data-msg-id');
        if (!rawId) return;
        const msgId = Number(rawId);
        if (!Number.isFinite(msgId) || msgId <= 0) return;
        if (container.querySelector('.user-edit-btn')) return;

        let row = container.querySelector('.user-msg-row');
        const bubble = container.querySelector('.user-msg-bubble');
        if (!bubble) return;

        if (!row) {
            row = document.createElement('div');
            row.className = 'user-msg-row';
            bubble.parentNode.insertBefore(row, bubble);
            row.appendChild(bubble);
        }
        row.insertAdjacentHTML('beforeend', buildUserEditButtonMarkup(msgId));
    });
}

function _autoResizeInlineEditTextarea(textareaEl) {
    if (!textareaEl) return;
    textareaEl.style.height = 'auto';
    const minH = 52;
    const maxH = 260;
    const scrollH = textareaEl.scrollHeight || minH;
    const targetH = Math.max(minH, Math.min(scrollH, maxH));
    textareaEl.style.height = targetH + 'px';
    textareaEl.style.overflowY = (scrollH > maxH) ? 'auto' : 'hidden';
}

window.cancelActiveUserEdit = function() {
    document.querySelectorAll('.user-inline-edit-card').forEach(card => card.remove());
    document.querySelectorAll('.user-msg-container.is-editing').forEach(c => c.classList.remove('is-editing'));
    activeEditMsgId = null;
};

window.restoreUserMessageEditState = function() {
    window.cancelActiveUserEdit();
};

function startUserMessageEdit(event, msgId) {
    if (event) {
        event.preventDefault();
        event.stopPropagation();
    }
    if (document.body.classList.contains('is-generating')) {
        return;
    }

    const idNum = Number(msgId);
    if (!Number.isFinite(idNum) || idNum <= 0) {
        return;
    }

    // قانون یک ویرایشگر فعال در هر لحظه
    window.cancelActiveUserEdit();

    const container = document.querySelector(`.user-msg-container[data-msg-id="${idNum}"]`);
    if (!container) return;

    const meta = window.__ccrUserMessages.get(idNum);
    if (!meta) return;

    const originalRawText = String(meta.rawText ?? '');
    const hasAttachment = Boolean(meta.hasAttachment);

    activeEditMsgId = idNum;
    container.classList.add('is-editing');

    // ساخت کارت ویرایش درون‌خطی با DOM API جهت حفظ ۱۰۰٪ کاراکترهای کد و Markdown
    const card = document.createElement('div');
    card.className = 'user-inline-edit-card';
    card.setAttribute('data-edit-msg-id', String(idNum));

    const textarea = document.createElement('textarea');
    textarea.className = 'inline-edit-textarea';
    textarea.setAttribute('dir', 'auto');
    textarea.setAttribute('rows', '2');
    textarea.setAttribute('placeholder', 'متن پیام خود را ویرایش کنید...');
    textarea.value = originalRawText;
    card.appendChild(textarea);

    if (hasAttachment) {
        const attChip = document.createElement('div');
        attChip.className = 'inline-edit-attachment-chip';
        attChip.textContent = '📎 فایل پیوست این پیام حفظ می‌شود';
        card.appendChild(attChip);
    }

    const footer = document.createElement('div');
    footer.className = 'inline-edit-footer';

    const hintEl = document.createElement('span');
    hintEl.className = 'inline-edit-hint';
    hintEl.textContent = 'Ctrl+Enter برای ارسال · Esc برای انصراف';

    const btnsWrap = document.createElement('div');
    btnsWrap.className = 'inline-edit-buttons';

    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'inline-edit-cancel-btn';
    cancelBtn.textContent = 'انصراف';

    const submitBtn = document.createElement('button');
    submitBtn.type = 'button';
    submitBtn.className = 'inline-edit-submit-btn';
    submitBtn.textContent = 'ذخیره و ارسال';

    btnsWrap.appendChild(cancelBtn);
    btnsWrap.appendChild(submitBtn);
    footer.appendChild(hintEl);
    footer.appendChild(btnsWrap);
    card.appendChild(footer);

    container.appendChild(card);

    const updateSubmitEnabled = () => {
        const trimmed = textarea.value.trim();
        submitBtn.disabled = (!trimmed && !hasAttachment);
    };

    const submitEdit = () => {
        if (card.classList.contains('is-submitting')) return;
        const newText = textarea.value.trim();
        if (!newText && !hasAttachment) {
            return;
        }
        // خروج آرام بدون درخواست تکراری به مدل در صورت نبود هیچ تغییری در متن
        if (newText === originalRawText.trim()) {
            window.cancelActiveUserEdit();
            return;
        }

        card.classList.add('is-submitting');
        textarea.disabled = true;
        cancelBtn.disabled = true;
        submitBtn.disabled = true;
        submitBtn.textContent = 'در حال ارسال...';

        if (window.ccrBridge && typeof window.ccrBridge.editMessage === 'function') {
            window.ccrBridge.editMessage(idNum, newText);
        } else {
            triggerPythonAction('edit_message', idNum, {
                message_id: idNum,
                new_text: newText
            });
        }
    };

    textarea.addEventListener('input', () => {
        _autoResizeInlineEditTextarea(textarea);
        updateSubmitEnabled();
    });

    textarea.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            window.cancelActiveUserEdit();
        } else if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
            e.preventDefault();
            e.stopPropagation();
            if (!submitBtn.disabled) {
                submitEdit();
            }
        }
    });

    cancelBtn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        window.cancelActiveUserEdit();
    });

    submitBtn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        submitEdit();
    });

    updateSubmitEnabled();
    _autoResizeInlineEditTextarea(textarea);

    requestAnimationFrame(() => {
        _autoResizeInlineEditTextarea(textarea);
        textarea.focus();
        const endPos = textarea.value.length;
        try {
            textarea.setSelectionRange(endPos, endPos);
        } catch (_) {}
        card.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    });
}

// =================================================================
// رویدادهای کامپوننت‌های Generative UI (چک‌لیست، فرم، چیپ‌ها، درخت و اسپویلر)
// =================================================================

function onChecklistToggle(msgIdx, taskId, checkboxEl) {
    let itemDiv = checkboxEl.closest('.gen-task-item');
    let isChecked = checkboxEl.checked;

    if (itemDiv) {
        if (isChecked) {
            itemDiv.classList.add('completed');
        } else {
            itemDiv.classList.remove('completed');
        }
    }

    let checklistContainer = checkboxEl.closest('.gen-checklist');
    if (checklistContainer) {
        let allBoxes = checklistContainer.querySelectorAll('input[type="checkbox"]');
        let checkedBoxes = checklistContainer.querySelectorAll('input[type="checkbox"]:checked');
        let total = allBoxes.length;
        let done = checkedBoxes.length;
        let percent = total > 0 ? Math.round((done / total) * 100) : 0;

        let fillBar = checklistContainer.querySelector('.progress-bar-fill, .gen-progress-bar-fill');
        if (fillBar) {
            requestAnimationFrame(() => {
                fillBar.style.width = percent + '%';
            });
        }

        let progText = checklistContainer.querySelector('.gen-progress-text');
        if (progText) {
            progText.textContent = `${done} / ${total} (${percent}%)`;
            progText.classList.add('pulse');
            setTimeout(() => progText.classList.remove('pulse'), 280);
        }
    }

    triggerPythonAction('toggle_task', msgIdx, {
        task_id: taskId,
        checked: isChecked
    });
}

function onTechPillToggle(pillEl) {
    let formCard = pillEl.closest('.gen-form-card');
    if (formCard && formCard.getAttribute('data-submitted') === 'true') return;
    pillEl.classList.toggle('selected');
}

function onInteractiveFormSubmit(msgIdx, formId, btnEl) {
    if (document.body.classList.contains('is-generating')) {
        return;
    }
    let formCard = btnEl ? btnEl.closest('.gen-form-card') : null;
    if (!formCard) return;
    if (formCard.getAttribute('data-submitted') === 'true') {
        return;
    }

    let selections = {};

    formCard.querySelectorAll('[data-field-name]').forEach(el => {
        let fieldName = el.getAttribute('data-field-name');
        selections[fieldName] = el.value;
        el.disabled = true;
    });

    formCard.querySelectorAll('[data-pill-group]').forEach(groupEl => {
        let groupName = groupEl.getAttribute('data-pill-group');
        let selectedPills = [];
        groupEl.querySelectorAll('.gen-option-pill.selected').forEach(pill => {
            selectedPills.push(pill.getAttribute('data-value') || pill.textContent.trim());
        });
        selections[groupName] = selectedPills;
    });

    formCard.setAttribute('data-submitted', 'true');
    btnEl.disabled = true;
    btnEl.textContent = '✅ انتخاب‌ها ثبت و ارسال شد';

    triggerPythonAction('submit_form', msgIdx, {
        form_id: formId,
        values: selections
    });
}

function onActionChipClick(msgIdx, chipLabel, chipPrompt) {
    if (document.body.classList.contains('is-generating')) {
        return;
    }
    triggerPythonAction('chip_click', msgIdx, {
        label: chipLabel,
        prompt: chipPrompt || chipLabel
    });
}

function toggleTreeFolder(rowEl) {
    let folderNode = rowEl.closest('.folder-node');
    if (folderNode) {
        folderNode.classList.toggle('collapsed');
        folderNode.classList.toggle('expanded');
    }
}

function copyArchitectureText(msgIdx, textToCopy, btnEl) {
    const _showArchCopiedFeedback = (button) => {
        if (!button) return;
        if (button._copyResetTimer) {
            clearTimeout(button._copyResetTimer);
            button._copyResetTimer = null;
        }
        if (typeof button._origText !== 'string') {
            button._origText = button.textContent || '📋 کپی ساختار';
        }
        button.textContent = '✓ کپی شد';
        button._copyResetTimer = setTimeout(() => {
            button.textContent = button._origText;
            button._copyResetTimer = null;
        }, 1600);
    };

    copyCodeText(textToCopy, 'copy_text').then((copied) => {
        if (copied) {
            _showArchCopiedFeedback(btnEl);
        }
    });
}

function toggleScorecardSpoiler(spoilerEl) {
    if (spoilerEl) {
        spoilerEl.classList.toggle('open');
    }
}