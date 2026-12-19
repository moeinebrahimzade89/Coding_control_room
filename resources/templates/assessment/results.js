/* ========================================================================= */
/* اسکریپت رسم نمودار رادار ۵ بعدی و نمودار میله‌ای تجمیعی کارنامه آزمون     */
/* ========================================================================= */

(function() {
    const payload = window.__ASSESSMENT_DATA__ || {};
    const radarPayload = payload.radar || { labels: [], values: [] };
    const barsPayload = Array.isArray(payload.bars) ? payload.bars : [];

    if (typeof Chart === 'undefined') {
        const barBox = document.getElementById('assessmentBarChartBox');
        if (barBox) barBox.style.display = 'none';
        return;
    }

    const rootStyle = getComputedStyle(document.documentElement);
    const fontFamily = (rootStyle.getPropertyValue('--font-family') || 'Tahoma').trim();
    const textColor = (rootStyle.getPropertyValue('--text-color') || '#f1f1f1').trim();
    const mutedColor = (rootStyle.getPropertyValue('--muted-color') || '#9a9aa5').trim();
    const accentColor = (rootStyle.getPropertyValue('--accent-color') || '#e5383b').trim();
    const accentRgb = (rootStyle.getPropertyValue('--accent-rgb') || '229, 56, 59').trim();
    const gridColor = (rootStyle.getPropertyValue('--chart-grid') || 'rgba(255,255,255,0.08)').trim();

    // ۱. رسم نمودار رادار ۵ بعدی
    const radarEl = document.getElementById('assessmentRadarCanvas');
    if (radarEl) {
        new Chart(radarEl.getContext('2d'), {
            type: 'radar',
            data: {
                labels: radarPayload.labels,
                datasets: [{
                    label: 'امتیاز وزنی احرازشده',
                    data: radarPayload.values,
                    backgroundColor: `rgba(${accentRgb}, 0.24)`,
                    borderColor: accentColor,
                    pointBackgroundColor: accentColor,
                    pointBorderColor: '#ffffff',
                    pointHoverRadius: 5,
                    borderWidth: 2.2
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        backgroundColor: 'rgba(18, 18, 24, 0.95)',
                        titleColor: '#ffffff',
                        bodyColor: '#e2e8f0',
                        borderColor: `rgba(${accentRgb}, 0.45)`,
                        borderWidth: 1
                    }
                },
                scales: {
                    r: {
                        min: 0,
                        max: 100,
                        angleLines: { color: gridColor },
                        grid: { color: gridColor },
                        pointLabels: {
                            color: textColor,
                            font: { family: fontFamily, size: 11.5, weight: 'bold' }
                        },
                        ticks: { display: false, stepSize: 20 }
                    }
                }
            }
        });
    }

    // ۲. رسم نمودار میله‌ای افقی با تفکیک دسته‌های نوبت جاری از سوابق ادغام‌شده
    const barEl = document.getElementById('assessmentBarCanvas');
    if (barEl && barsPayload.length > 0) {
        const bCtx = barEl.getContext('2d');
        const barColors = barsPayload.map(item => {
            const base = item.tier_color || accentColor;
            return item.is_current_turn ? base : (base + '88');
        });

        new Chart(bCtx, {
            type: 'bar',
            data: {
                labels: barsPayload.map(item => item.name),
                datasets: [{
                    label: 'امتیاز وزنی (از ۱۰۰)',
                    data: barsPayload.map(item => item.score),
                    backgroundColor: barColors,
                    borderColor: barsPayload.map(item => item.tier_color || accentColor),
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
                        borderColor: `rgba(${accentRgb}, 0.45)`,
                        borderWidth: 1,
                        callbacks: {
                            label: function(ctx) {
                                const item = barsPayload[ctx.dataIndex];
                                const tag = item.is_current_turn ? 'نوبت جاری' : 'سابقه ذخیره‌شده';
                                return `[${tag}] امتیاز وزنی: ${ctx.parsed.x}/100 (سطح: ${item.claimed} | وضعیت: ${item.tier_recommendation})`;
                            }
                        }
                    }
                },
                scales: {
                    x: {
                        min: 0,
                        max: 100,
                        grid: { color: gridColor },
                        ticks: { color: mutedColor, font: { family: fontFamily, size: 11 } }
                    },
                    y: {
                        grid: { display: false },
                        ticks: { color: textColor, font: { family: 'Consolas, ' + fontFamily, size: 12, weight: 'bold' } }
                    }
                }
            }
        });
    } else if (barEl) {
        const barBox = document.getElementById('assessmentBarChartBox');
        if (barBox) barBox.style.display = 'none';
    }
})();