(function () {
    'use strict';

    const escapeHtml = (value) => String(value ?? '')
        .replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;').replaceAll("'", '&#039;');
    const text = (value, fallback = 'Chưa có') => escapeHtml(value || fallback);

    function render(root, context, panel) {
        const kiosk = context.kiosk || {};
        const plan = context.plan;
        const document = context.document;
        const panels = { overview: 'Tổng quan KCS', plan: 'Kế hoạch KCS', document: 'Tài liệu KCS', checklist: 'Tiêu chí kiểm tra', results: 'Kết quả gần đây' };
        const nav = Object.entries(panels).map(([key, label]) => `<button class="${panel === key ? 'active' : ''}" data-panel="${key}">${label}</button>`).join('');
        let content;
        if (panel === 'overview') {
            content = `<div class="sqc-kiosk-grid"><article class="sqc-kiosk-card sqc-kiosk-card-clickable" data-panel="plan"><span class="sqc-kiosk-card-label">PLAN</span><strong>${text(plan && plan.name, 'Chưa có plan')}</strong><span>${text(plan && plan.state_label, 'Đang chờ cấu hình')}</span></article><article class="sqc-kiosk-card sqc-kiosk-card-clickable" data-panel="document"><span class="sqc-kiosk-card-label">TÀI LIỆU</span><strong>${text(document && document.name, 'Chưa có tài liệu')}</strong><span>${document ? `${document.line_count || 0} tiêu chí` : '0 tiêu chí'}</span></article><article class="sqc-kiosk-card"><span class="sqc-kiosk-card-label">SẢN PHẨM</span><strong>${text(kiosk.product_name || kiosk.product_tmpl_name)}</strong><span>${text(kiosk.line_label)}</span></article></div>`;
        } else if (panel === 'plan') {
            content = plan ? `<article class="sqc-kiosk-detail-card"><h3>${text(plan.name)}</h3><dl><dt>Sản phẩm</dt><dd>${text(plan.product_name || plan.product_tmpl_name)}</dd><dt>Tài liệu</dt><dd>${text(plan.document_name)}</dd><dt>Thời gian</dt><dd>${text(plan.date_start)} – ${text(plan.date_end, 'Không giới hạn')}</dd><dt>Trạng thái</dt><dd>${text(plan.state_label)}</dd></dl></article>` : '<p class="sqc-kiosk-empty">Không có kế hoạch KCS phù hợp với kiosk này.</p>';
        } else if (panel === 'document') {
            content = document ? `<article class="sqc-kiosk-detail-card"><h3>${text(document.name)}</h3><p>${text(document.product_name || document.product_tmpl_name)}</p><button class="btn btn-primary" data-panel="checklist">Xem tiêu chí kiểm tra</button></article>` : '<p class="sqc-kiosk-empty">Plan hiện tại chưa có tài liệu KCS.</p>';
        } else if (panel === 'checklist') {
            const lines = document && document.lines || [];
            content = lines.length ? `<div class="sqc-kiosk-checklist">${lines.map(line => `<article class="sqc-kiosk-check-card"><div class="sqc-kiosk-check-title"><strong>${text(line.defect && line.defect.name)}</strong><span>${text(line.severity && line.severity.name)}</span></div><div class="sqc-kiosk-check-meta"><span>${text(line.category && line.category.name)}</span><span>${text(line.location, 'Chưa xác định vị trí')}</span></div>${line.instruction_text ? `<p>${text(line.instruction_text)}</p>` : ''}</article>`).join('')}</div>` : '<p class="sqc-kiosk-empty">Chưa có checklist để hiển thị.</p>';
        } else {
            const results = context.recent_results || [];
            content = results.length ? `<div class="sqc-kiosk-results">${results.map(result => `<article class="sqc-kiosk-result-row"><strong>${text(result.serial_number || result.name)}</strong><span>${text(result.overall_result, 'Chưa xác định')}</span><span>${text(result.inspect_time)}</span><span>${text(result.inspector)}</span></article>`).join('')}</div>` : '<p class="sqc-kiosk-empty">Chưa có kết quả gần đây.</p>';
        }
        root.innerHTML = `<main class="sqc-kiosk-app"><header class="sqc-kiosk-header"><div><div class="sqc-kiosk-eyebrow">KCS KIOSK</div><h1>${text(kiosk.name)}</h1><span>${text(kiosk.product_name || kiosk.product_tmpl_name)}</span></div><div class="sqc-kiosk-meta"><strong>${text(kiosk.line_label)}</strong><span>${text(kiosk.factory_label)}</span><span>${text(context.operator && context.operator.name)}</span></div></header><nav class="sqc-kiosk-nav" aria-label="KCS navigation">${nav}</nav><section class="sqc-kiosk-content"><div class="sqc-kiosk-section-heading"><h2>${panels[panel]}</h2>${context.status === 'no_active_plan' ? '<span class="badge text-bg-warning">Chưa có plan active</span>' : ''}</div>${content}</section></main>`;
        root.querySelectorAll('[data-panel]').forEach(element => element.addEventListener('click', () => render(root, context, element.dataset.panel)));
    }

    async function mountKiosk() {
        const root = document.querySelector('#sqc_kiosk_root');
        if (!root) return;
        try {
            const response = await fetch(`/api/kcs-kiosk/context/${encodeURIComponent(root.dataset.slug)}`, { credentials: 'same-origin' });
            const payload = await response.json();
            if (!response.ok || payload.error) throw new Error(payload.error || 'Không thể tải dữ liệu KCS.');
            render(root, payload, 'overview');
        } catch (error) {
            root.innerHTML = `<main class="sqc-kiosk-app"><section class="sqc-kiosk-error"><h2>Không thể tải KCS</h2><p>${escapeHtml(error.message)}</p><button class="btn btn-primary" onclick="location.reload()">Thử lại</button></section></main>`;
        }
    }

    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mountKiosk);
    else mountKiosk();
}());
