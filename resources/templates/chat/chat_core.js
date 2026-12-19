/* ========================================================================= */
/* هسته سمت وب چت: وضعیت سراسری، marked/hljs، بلوک کد، initChat، اسکرول و تم */
/* ========================================================================= */

let allMessages = [];
let renderIndex = 0;
const BATCH_SIZE = 10;
let scrollContainer = document.getElementById('scroll-container');
let chatContent = document.getElementById('chat-content');
let floatingTooltip = document.getElementById('ccr-floating-tooltip');
let isLoading = false;
window._ccrChartInstances = {};

// مخزن امن نگهداری متن خام اصلی و وضعیت پیوست پیام‌های کاربر (بدون خواندن از innerText)
window.__ccrUserMessages = new Map();
let activeEditMsgId = null;

// آیکون‌های برداری کپی کد (تزریق‌شده از پایتون از طریق window.__CCR_ICONS__) و آیکون تیک تایید
const CCR_COPY_ICON_SVG = (window.__CCR_ICONS__ && window.__CCR_ICONS__.copy) ? window.__CCR_ICONS__.copy : '';
const CCR_CHECK_ICON_SVG = (window.__CCR_ICONS__ && window.__CCR_ICONS__.check) ? window.__CCR_ICONS__.check : '';

const CCR_CODE_LANG_MAP = {
    py: 'Python',
    python: 'Python',
    python3: 'Python',
    js: 'JavaScript',
    javascript: 'JavaScript',
    mjs: 'JavaScript',
    cjs: 'JavaScript',
    ts: 'TypeScript',
    typescript: 'TypeScript',
    jsx: 'JSX',
    tsx: 'TSX',
    cpp: 'C++',
    'c++': 'C++',
    cc: 'C++',
    cxx: 'C++',
    hpp: 'C++',
    c: 'C',
    h: 'C',
    cs: 'C#',
    csharp: 'C#',
    'c#': 'C#',
    java: 'Java',
    rs: 'Rust',
    rust: 'Rust',
    go: 'Go',
    golang: 'Go',
    sh: 'Bash',
    bash: 'Bash',
    shell: 'Bash',
    zsh: 'Bash',
    ps1: 'PowerShell',
    powershell: 'PowerShell',
    pwsh: 'PowerShell',
    bat: 'Batch',
    cmd: 'Batch',
    html: 'HTML',
    htm: 'HTML',
    xml: 'XML',
    svg: 'SVG',
    css: 'CSS',
    scss: 'SCSS',
    sass: 'SASS',
    less: 'LESS',
    json: 'JSON',
    jsonc: 'JSON',
    yaml: 'YAML',
    yml: 'YAML',
    toml: 'TOML',
    ini: 'INI',
    sql: 'SQL',
    sqlite: 'SQL',
    postgresql: 'SQL',
    postgres: 'SQL',
    mysql: 'SQL',
    md: 'Markdown',
    markdown: 'Markdown',
    php: 'PHP',
    rb: 'Ruby',
    ruby: 'Ruby',
    kt: 'Kotlin',
    kotlin: 'Kotlin',
    swift: 'Swift',
    dart: 'Dart',
    dockerfile: 'Dockerfile',
    docker: 'Dockerfile',
    diff: 'Diff',
    plaintext: 'Text',
    text: 'Text',
    txt: 'Text'
};

function ccrEscapeHtml(str) {
    return String(str ?? '')
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
}

function ccrFormatCodeLangLabel(rawLang) {
    const firstToken = String(rawLang || '').trim().split(/\s+/)[0] || '';
    const cleaned = firstToken.replace(/^language-|^lang-/i, '').trim();
    if (!cleaned) return 'Code';
    const lower = cleaned.toLowerCase();
    if (Object.prototype.hasOwnProperty.call(CCR_CODE_LANG_MAP, lower)) {
        return CCR_CODE_LANG_MAP[lower];
    }
    const safeToken = cleaned.replace(/[^a-zA-Z0-9_+#.-]/g, '').slice(0, 24);
    if (!safeToken) return 'Code';
    return safeToken.charAt(0).toUpperCase() + safeToken.slice(1);
}

function ccrExtractCodeLangFromElement(codeEl) {
    if (!codeEl) return '';
    const cls = String(codeEl.className || '');
    const match = cls.match(/(?:^|\s)(?:language-|lang-)([^\s]+)/i);
    if (match && match[1]) {
        return match[1];
    }
    const dataLang = codeEl.getAttribute('data-lang') || codeEl.getAttribute('data-language');
    if (dataLang) return dataLang;
    if (codeEl.result && codeEl.result.language) {
        return codeEl.result.language;
    }
    return '';
}

function buildCcrCodeBlockHtml(codeHtml, rawLang) {
    const langToken = String(rawLang || '').trim().split(/\s+/)[0].replace(/[^a-zA-Z0-9_+#.-]/g, '');
    const displayLang = ccrEscapeHtml(ccrFormatCodeLangLabel(langToken));
    const langClass = langToken ? ` language-${ccrEscapeHtml(langToken.toLowerCase())}` : '';
    return (
        `<div class="ccr-code-block" dir="ltr">` +
            `<div class="ccr-code-header">` +
                `<button type="button" class="ccr-copy-code-btn" dir="rtl" title="کپی کد" aria-label="کپی کد">` +
                    `<span class="ccr-copy-icon">${CCR_COPY_ICON_SVG}</span>` +
                    `<span class="ccr-copy-label">کپی کد</span>` +
                `</button>` +
                `<span class="ccr-code-lang">${displayLang}</span>` +
            `</div>` +
            `<pre class="ccr-code-pre"><code class="hljs${langClass}">${codeHtml}</code></pre>` +
        `</div>`
    );
}

// پیکربندی دفاعی renderer.code در صورت وجود marked.js (پشتیبانی هم‌زمان از امضای جدید و کلاسیک)
if (typeof marked !== 'undefined') {
    try {
        const ccrRenderer = typeof marked.Renderer === 'function' ? new marked.Renderer() : {};
        ccrRenderer.code = function(codeOrToken, infostring) {
            const isTokenObj = (codeOrToken !== null && typeof codeOrToken === 'object');
            const rawCode = isTokenObj ? String(codeOrToken.text ?? '') : String(codeOrToken ?? '');
            const rawLang = isTokenObj ? String(codeOrToken.lang ?? '') : String(infostring ?? '');
            const langToken = rawLang.trim().split(/\s+/)[0] || '';
            let renderedCode = ccrEscapeHtml(rawCode);
            if (typeof hljs !== 'undefined') {
                try {
                    if (langToken && typeof hljs.getLanguage === 'function' && hljs.getLanguage(langToken)) {
                        renderedCode = hljs.highlight(rawCode, { language: langToken, ignoreIllegals: true }).value;
                    }
                } catch (_) {
                    renderedCode = ccrEscapeHtml(rawCode);
                }
            }
            return buildCcrCodeBlockHtml(renderedCode, langToken);
        };
        if (typeof marked.use === 'function') {
            marked.use({ renderer: ccrRenderer });
        } else if (typeof marked.setOptions === 'function') {
            marked.setOptions({ renderer: ccrRenderer });
        }
    } catch (_) {}
}

function highlightAll() {
    if (typeof hljs !== 'undefined') {
        document.querySelectorAll('pre code').forEach((block) => {
            if (block.dataset && block.dataset.highlighted === 'yes') return;
            hljs.highlightElement(block);
        });
    }
}

// تابع تکرارپذیر (Idempotent) برای پیچیدن بلوک‌های <pre><code> در هدر .ccr-code-block بدون ایجاد هدر تکراری
window.enhanceCodeBlocks = function(rootEl) {
    const scope = rootEl || chatContent;
    if (!scope || typeof scope.querySelectorAll !== 'function') return;

    scope.querySelectorAll('pre').forEach((preEl) => {
        if (preEl.closest('.ccr-code-block')) return;
        if (preEl.closest('.tree-canvas-container') || preEl.closest('.user-inline-edit-card')) return;

        const codeEl = preEl.querySelector('code');
        if (!codeEl) return;

        const rawLang = ccrExtractCodeLangFromElement(codeEl);
        const displayLang = ccrFormatCodeLangLabel(rawLang);

        const wrapper = document.createElement('div');
        wrapper.className = 'ccr-code-block';
        wrapper.setAttribute('dir', 'ltr');

        const header = document.createElement('div');
        header.className = 'ccr-code-header';

        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'ccr-copy-code-btn';
        copyBtn.setAttribute('dir', 'rtl');
        copyBtn.setAttribute('title', 'کپی کد');
        copyBtn.setAttribute('aria-label', 'کپی کد');

        const iconSpan = document.createElement('span');
        iconSpan.className = 'ccr-copy-icon';
        iconSpan.innerHTML = CCR_COPY_ICON_SVG;

        const labelSpan = document.createElement('span');
        labelSpan.className = 'ccr-copy-label';
        labelSpan.textContent = 'کپی کد';

        copyBtn.appendChild(iconSpan);
        copyBtn.appendChild(labelSpan);

        const langSpan = document.createElement('span');
        langSpan.className = 'ccr-code-lang';
        langSpan.textContent = displayLang;

        header.appendChild(copyBtn);
        header.appendChild(langSpan);

        preEl.classList.add('ccr-code-pre');
        if (preEl.parentNode) {
            preEl.parentNode.insertBefore(wrapper, preEl);
        }
        wrapper.appendChild(header);
        wrapper.appendChild(preEl);
    });
};

// =================================================================
// مدیریت وضعیت تولید (is-generating) و مخزن امن متن خام پیام‌های کاربر
// =================================================================

window.setGeneratingState = function(isGenerating) {
    const active = Boolean(isGenerating);
    document.body.classList.toggle('is-generating', active);
    if (active && typeof window.cancelActiveUserEdit === 'function') {
        window.cancelActiveUserEdit();
    }
};

window.setUserMessagesStore = function(entries) {
    window.__ccrUserMessages = new Map();
    if (!entries) return;

    if (Array.isArray(entries)) {
        entries.forEach(item => {
            if (!item) return;
            const idNum = Number(item.id ?? item.message_id);
            if (!Number.isFinite(idNum) || idNum <= 0) return;
            window.__ccrUserMessages.set(idNum, {
                rawText: String(item.rawText ?? item.raw_text ?? ''),
                hasAttachment: Boolean(item.hasAttachment ?? item.has_attachment ?? false)
            });
        });
    } else if (typeof entries === 'object') {
        Object.keys(entries).forEach(key => {
            const idNum = Number(key);
            const item = entries[key];
            if (!Number.isFinite(idNum) || idNum <= 0 || !item) return;
            window.__ccrUserMessages.set(idNum, {
                rawText: String(item.rawText ?? item.raw_text ?? ''),
                hasAttachment: Boolean(item.hasAttachment ?? item.has_attachment ?? false)
            });
        });
    }
};

window.registerUserMessageMeta = function(msgId, rawText, hasAttachment) {
    const idNum = Number(msgId);
    if (!Number.isFinite(idNum) || idNum <= 0) return;
    window.__ccrUserMessages.set(idNum, {
        rawText: String(rawText ?? ''),
        hasAttachment: Boolean(hasAttachment)
    });
};

// =================================================================
// رندر تاریخچه گفتگو، بارگذاری تنبل پیام‌های قدیمی و هدر Sticky بلوک کد
// =================================================================

function initChat(messagesHtmlArray, userMessagesMeta) {
    if (typeof window.cancelActiveUserEdit === 'function') {
        window.cancelActiveUserEdit();
    }
    if (userMessagesMeta !== undefined) {
        window.setUserMessagesStore(userMessagesMeta);
    }

    allMessages = messagesHtmlArray;
    renderIndex = Math.max(0, allMessages.length - BATCH_SIZE);

    chatContent.innerHTML = allMessages.slice(renderIndex).join('');
    if (typeof upgradeRegenButtons === 'function') upgradeRegenButtons();
    if (typeof upgradeMarkdownExportButtons === 'function') upgradeMarkdownExportButtons();
    if (typeof upgradeUserEditButtons === 'function') upgradeUserEditButtons();
    highlightAll();
    window.enhanceCodeBlocks(chatContent);
    window.renderAllAnalyticalCharts();

    setTimeout(() => {
        scrollContainer.scrollTop = scrollContainer.scrollHeight;
        updateStickyCodeHeaders();
    }, 50);
}

function loadOlderMessages() {
    if (renderIndex <= 0 || isLoading) return;

    isLoading = true;
    let indicator = document.getElementById('loading-indicator');
    indicator.style.display = 'block';

    setTimeout(() => {
        let oldScrollHeight = scrollContainer.scrollHeight;
        let newRenderIndex = Math.max(0, renderIndex - BATCH_SIZE);
        let htmlToPrepend = allMessages.slice(newRenderIndex, renderIndex).join('');
        renderIndex = newRenderIndex;

        chatContent.insertAdjacentHTML('afterbegin', htmlToPrepend);
        if (typeof upgradeRegenButtons === 'function') upgradeRegenButtons();
        if (typeof upgradeMarkdownExportButtons === 'function') upgradeMarkdownExportButtons();
        if (typeof upgradeUserEditButtons === 'function') upgradeUserEditButtons();
        highlightAll();
        window.enhanceCodeBlocks(chatContent);
        window.renderAllAnalyticalCharts();

        let newScrollHeight = scrollContainer.scrollHeight;
        scrollContainer.scrollTop = newScrollHeight - oldScrollHeight;

        indicator.style.display = 'none';
        isLoading = false;
    }, 300);
}

function updateStickyCodeHeaders() {
    if (!scrollContainer) return;
    const containerTop = scrollContainer.getBoundingClientRect().top;
    document.querySelectorAll('.ccr-code-block').forEach((block) => {
        const header = block.querySelector('.ccr-code-header');
        if (!header) return;
        const blockRect = block.getBoundingClientRect();
        const isStuck = (
            blockRect.top < containerTop + 1 &&
            blockRect.bottom > containerTop + header.offsetHeight
        );
        header.classList.toggle('is-stuck', isStuck);
    });
}

scrollContainer.addEventListener('scroll', function() {
    if (typeof closeAllRegenMenus === 'function') closeAllRegenMenus();
    updateStickyCodeHeaders();
    if (this.scrollTop === 0) {
        loadOlderMessages();
    }
});

// =================================================================
// مدیریت پنجره کوچک اطلاعاتی شناور (Tooltip) برای درخت فایل و میله‌ها
// =================================================================

document.addEventListener('mouseover', function(e) {
    let target = e.target.closest('[data-tooltip]');
    if (target && floatingTooltip) {
        let text = target.getAttribute('data-tooltip');
        if (text) {
            floatingTooltip.textContent = text;
            floatingTooltip.classList.add('visible');
        }
    }
});

document.addEventListener('mousemove', function(e) {
    if (floatingTooltip && floatingTooltip.classList.contains('visible')) {
        let x = Math.min(window.innerWidth - 320, Math.max(12, e.clientX + 14));
        let y = Math.min(window.innerHeight - 60, Math.max(12, e.clientY + 14));
        floatingTooltip.style.left = x + 'px';
        floatingTooltip.style.top = y + 'px';
    }
});

document.addEventListener('mouseout', function(e) {
    let target = e.target.closest('[data-tooltip]');
    if (target && floatingTooltip) {
        floatingTooltip.classList.remove('visible');
    }
});

// =================================================================
// افزودن پویا و زنده کارت‌های مستندات (Sub-Agent)
// =================================================================

function appendDocsToMessage(idx, docs) {
    let loadingEl = document.getElementById(`subagent-loading-${idx}`);
    if (loadingEl) loadingEl.remove();

    if (!docs || docs.length === 0) return;
    let contentDiv = document.querySelector(`.ai-msg-container[data-idx="${idx}"] .ai-msg-content`);
    if (!contentDiv) return;

    if (contentDiv.querySelector('.docs-container')) return;

    let docsHtml = `<div class="docs-container" id="docs-container-${idx}">
        <div class="docs-header">📚 مستندات پیشنهادی برای مطالعه بیشتر:</div>`;

    docs.forEach(doc => {
        if (doc.error) return;
        docsHtml += `
            <a href="${doc.href}" class="doc-card">
                <div class="doc-title">${doc.title}</div>
                <div class="doc-body">${doc.body}</div>
                <div class="doc-link">${doc.href}</div>
            </a>
        `;
    });
    docsHtml += `</div>`;

    contentDiv.insertAdjacentHTML('beforeend', docsHtml);

    setTimeout(() => {
        scrollContainer.scrollTop = scrollContainer.scrollHeight;
    }, 50);
}

// =================================================================
// رندر و همگام‌سازی تم نمودارهای تحلیلی Chart.js (بنچمارک و رادار)
// =================================================================

function _getThemeTokensForChart() {
    let rootStyles = getComputedStyle(document.documentElement);
    return {
        fontFamily: (rootStyles.getPropertyValue('--chat-font') || 'Tahoma').trim().replace(/['"]/g, ''),
        textColor: (rootStyles.getPropertyValue('--text-color') || '#f1f1f1').trim(),
        mutedColor: (rootStyles.getPropertyValue('--muted-color') || '#9a9aa5').trim(),
        accentColor: (rootStyles.getPropertyValue('--accent-color') || '#e5383b').trim(),
        accentRgb: (rootStyles.getPropertyValue('--accent-rgb') || '229, 56, 59').trim(),
        mutedRgb: (rootStyles.getPropertyValue('--muted-rgb') || '154, 154, 165').trim(),
        gridColor: (rootStyles.getPropertyValue('--chart-grid') || 'rgba(255,255,255,0.08)').trim()
    };
}

window.renderAllAnalyticalCharts = function(forceRebuild = false) {
    if (typeof Chart === 'undefined') {
        document.querySelectorAll('.chart-canvas-wrap').forEach(w => { w.style.display = 'none'; });
        return;
    }

    let tokens = _getThemeTokensForChart();
    document.querySelectorAll('canvas.ccr-chart-canvas').forEach(canvas => {
        let chartId = canvas.id;
        if (window._ccrChartInstances[chartId]) {
            if (!forceRebuild) return;
            try { window._ccrChartInstances[chartId].destroy(); } catch (e) {}
            delete window._ccrChartInstances[chartId];
        }

        let chartType = canvas.getAttribute('data-chart-type');
        let rawCfg = canvas.getAttribute('data-chart-config');
        if (!rawCfg) return;

        let cfg = {};
        try { cfg = JSON.parse(rawCfg); } catch (e) { return; }

        let ctx = canvas.getContext('2d');
        if (chartType === 'benchmark') {
            let items = cfg.items || [];
            let metric = cfg.metric || 'ms';
            let labels = items.map(it => it.label);
            let values = items.map(it => it.value);
            let notes = items.map(it => it.note || '');

            let grad = ctx.createLinearGradient(0, 0, 420, 0);
            grad.addColorStop(0, `rgba(${tokens.accentRgb}, 0.45)`);
            grad.addColorStop(1, `rgba(${tokens.accentRgb}, 0.95)`);

            window._ccrChartInstances[chartId] = new Chart(ctx, {
                type: 'bar',
                data: {
                    labels: labels,
                    datasets: [{
                        label: metric,
                        data: values,
                        backgroundColor: grad,
                        borderColor: tokens.accentColor,
                        borderWidth: 1,
                        borderRadius: 6,
                        barThickness: 20
                    }]
                },
                options: {
                    indexAxis: 'y',
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: { display: false },
                        tooltip: {
                            backgroundColor: 'rgba(18, 18, 24, 0.95)',
                            titleColor: '#ffffff',
                            bodyColor: '#e2e8f0',
                            borderColor: `rgba(${tokens.accentRgb}, 0.45)`,
                            borderWidth: 1,
                            padding: 10,
                            callbacks: {
                                label: function(context) {
                                    let idx = context.dataIndex;
                                    let base = `${context.parsed.x} ${metric}`;
                                    return notes[idx] ? `${base} — ${notes[idx]}` : base;
                                }
                            }
                        }
                    },
                    scales: {
                        x: {
                            grid: { color: tokens.gridColor },
                            ticks: { color: tokens.mutedColor, font: { family: tokens.fontFamily, size: 11 } }
                        },
                        y: {
                            grid: { display: false },
                            ticks: { color: tokens.textColor, font: { family: 'Consolas, ' + tokens.fontFamily, size: 12, weight: 'bold' } }
                        }
                    }
                }
            });

            let parentCard = canvas.closest('.benchmark-card');
            if (parentCard) {
                let fallbackBars = parentCard.querySelector('.benchmark-bars-list');
                if (fallbackBars) fallbackBars.classList.add('chart-js-active');
            }
        } else if (chartType === 'radar') {
            let labels = cfg.labels || [];
            let datasets = (cfg.datasets || []).map((ds, idx) => {
                let isRec = (idx === 0 || ds.role === 'recommended');
                return {
                    label: ds.label,
                    data: ds.data,
                    backgroundColor: isRec ? `rgba(${tokens.accentRgb}, 0.24)` : `rgba(${tokens.mutedRgb}, 0.16)`,
                    borderColor: isRec ? tokens.accentColor : `rgba(${tokens.mutedRgb}, 0.75)`,
                    pointBackgroundColor: isRec ? tokens.accentColor : tokens.mutedColor,
                    pointBorderColor: '#ffffff',
                    pointHoverRadius: 5,
                    borderWidth: 2
                };
            });

            window._ccrChartInstances[chartId] = new Chart(ctx, {
                type: 'radar',
                data: { labels: labels, datasets: datasets },
                options: {
                    responsive: true,
                    maintainAspectRatio: false,
                    plugins: {
                        legend: {
                            position: 'top',
                            labels: { color: tokens.textColor, font: { family: tokens.fontFamily, size: 12 } }
                        },
                        tooltip: {
                            backgroundColor: 'rgba(18, 18, 24, 0.95)',
                            titleColor: '#ffffff',
                            bodyColor: '#e2e8f0',
                            borderColor: `rgba(${tokens.accentRgb}, 0.45)`,
                            borderWidth: 1
                        }
                    },
                    scales: {
                        r: {
                            min: 0,
                            max: 100,
                            angleLines: { color: tokens.gridColor },
                            grid: { color: tokens.gridColor },
                            pointLabels: {
                                color: tokens.textColor,
                                font: { family: tokens.fontFamily, size: 12, weight: 'bold' }
                            },
                            ticks: { display: false, stepSize: 20 }
                        }
                    }
                }
            });
        }
    });
};

window.refreshAllChartsTheme = function() {
    window.renderAllAnalyticalCharts(true);
};