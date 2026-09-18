(() => {
    'use strict';

    function initKiosk() {
        const root = document.querySelector('#sqc_kiosk_root');
        if (!root) {
            console.error('SQC Kiosk: không tìm thấy #sqc_kiosk_root');
            return;
        }

        const deviceUid = root.dataset.deviceUid;
    const state = {
        context: null,
        item: null,
        active: 'home',
        employee: null,
        repairEmployee: null,
        pendingResult: null,
    };

    const esc = (v) => String(v ?? '')
        .replaceAll('&', '&amp;').replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#039;');

    const post = async (url, data = {}) => {
        const body = new URLSearchParams();
        Object.entries(data).forEach(([k, v]) => {
            if (typeof v === 'object' && v !== null) v = JSON.stringify(v);
            body.append(k, v ?? '');
        });
        const r = await fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {'Content-Type': 'application/x-www-form-urlencoded'},
            body,
        });
        const payload = await r.json();
        if (!r.ok || payload.error) throw new Error(payload.error || 'Request failed');
        return payload;
    };

    const get = async (url) => {
        const r = await fetch(url, {credentials: 'same-origin'});
        const payload = await r.json();
        if (!r.ok || payload.error) throw new Error(payload.error || 'Request failed');
        return payload;
    };

    const api = (path) => `/api/kcs-kiosk${path}`;

    function shell(title, body, actions = '') {
        root.innerHTML = `
            <main class="sqc-kiosk-app">
                <header class="sqc-kiosk-header">
                    <div class="sqc-kiosk-brand">
                        <div class="sqc-kiosk-eyebrow">SQC KCS</div>
                        <h1>${esc(title)}</h1>
                    </div>
                    <div class="sqc-kiosk-header-actions">${actions}</div>
                </header>
                ${body}
            </main>`;
    }

    function dateText(value) {
        if (!value) return '-';
        return String(value).replace('T', ' ').replace(':00Z', '');
    }

    function renderSetup() {
        const k = state.context.kiosk;
        shell('SETUP KIOSK', `
            <section class="sqc-kiosk-card sqc-kiosk-login-card">
                <h2>THIẾT LẬP KIOSK</h2>
                <p class="sqc-kiosk-muted">Thiết bị này chưa được kết nối với Backend.</p>
                <label>URL Backend</label>
                <input id="backend_url" value="${esc(k.backend_url || location.origin)}" placeholder="http://localhost:8069"/>
                <label>Mã xác thực</label>
                <input id="auth_code" type="password" placeholder="Nhập mã xác thực"/>
                <label>UUID</label>
                <div class="sqc-kiosk-readonly">${esc(k.uuid)}</div>
                <button class="sqc-kiosk-primary sqc-kiosk-big-button" id="connect_btn">KẾT NỐI</button>
                <div id="setup_msg" class="sqc-kiosk-message"></div>
            </section>`);
        document.querySelector('#connect_btn').onclick = async () => {
            const msg = document.querySelector('#setup_msg');
            msg.textContent = 'Đang kết nối...';
            try {
                await post(api(`/setup/${encodeURIComponent(deviceUid)}`), {
                    backend_url: document.querySelector('#backend_url').value,
                    auth_code: document.querySelector('#auth_code').value,
                });
                state.context.kiosk.setup_state = 'connected';
                renderLogin();
            } catch (e) {
                msg.textContent = `Failed: ${e.message}`;
            }
        };
    }

    function renderLogin() {
        shell('NHÂN VIÊN KCS LOGIN', `
            <section class="sqc-kiosk-card sqc-kiosk-login-card">
                <div class="sqc-kiosk-login-title">NHÂN VIÊN KCS LOGIN</div>
                <label>Mã nhân viên</label>
                <input id="employee_code" autocomplete="username" autofocus placeholder="Mã nhân viên"/>
                <label>Mật khẩu</label>
                <input id="password" type="password" autocomplete="current-password" placeholder="Mật khẩu"/>
                <button class="sqc-kiosk-primary sqc-kiosk-big-button" id="login">ĐĂNG NHẬP</button>
                <button class="sqc-kiosk-scan-button" id="card_login" title="Quét thẻ nhân viên">▣</button>
                <div id="login_msg" class="sqc-kiosk-message"></div>
            </section>`);

        document.querySelector('#login').onclick = async () => {
            try {
                const p = await post(api(`/login/${encodeURIComponent(deviceUid)}`), {
                    employee_code: document.querySelector('#employee_code').value,
                    password: document.querySelector('#password').value,
                });
                state.employee = p.employee;
                await loadContext();
                state.active = 'home';
                renderHome();
            } catch (e) {
                document.querySelector('#login_msg').textContent = e.message;
            }
        };

        document.querySelector('#card_login').onclick = async () => {
            const code = prompt('Quét thẻ nhân viên hoặc nhập mã thẻ');
            if (!code) return;
            try {
                const p = await post(api(`/login-card/${encodeURIComponent(deviceUid)}`), {card_code: code});
                state.employee = p.employee;
                await loadContext();
                state.active = 'home';
                renderHome();
            } catch (e) {
                document.querySelector('#login_msg').textContent = e.message;
            }
        };
    }

    function commonHeaderActions() {
        return `
            <div class="sqc-kiosk-user-box">
                <span>${esc(state.employee?.name || '')}</span>
                <button id="logout" class="sqc-kiosk-outline">Đăng xuất</button>
            </div>`;
    }

    function bindLogout() {
        document.querySelector('#logout')?.addEventListener('click', async () => {
            await post(api(`/logout/${encodeURIComponent(deviceUid)}`));
            state.employee = null;
            state.item = null;
            state.context = null;
            state.active = 'home';
            state.repairEmployee = null;
            await loadContext();
            renderLogin();
        });
    }

    function renderHome() {
        const c = state.context;
        const k = c.kiosk;
        const plan = c.plan;
        shell('KCS001', `
            <section class="sqc-kiosk-device-card">
                <div class="sqc-kiosk-section-title">THIẾT BỊ</div>
                <div class="sqc-kiosk-info-grid">
                    <div><span>UUID</span><b>${esc(k.uuid)}</b></div>
                    <div><span>Vị trí</span><b>${esc(k.location || '-')}</b></div>
                    <div><span>Chuyền</span><b>${esc(c.device.line || '-')}</b></div>
                    <div><span>Nhà xưởng</span><b>${esc(c.device.factory || '-')}</b></div>
                </div>
            </section>

            <section class="sqc-kiosk-device-card">
                <div class="sqc-kiosk-section-title">KẾ HOẠCH KCS</div>
                <div class="sqc-kiosk-plan-box">
                    <b>${esc(plan?.name || 'Chưa có kế hoạch')}</b>
                    <span>${esc(dateText(plan?.date_start))} → ${esc(dateText(plan?.date_end))}</span>
                </div>
            </section>

            <section class="sqc-kiosk-device-card">
                <div class="sqc-kiosk-section-title">SẢN PHẨM</div>
                <div class="sqc-kiosk-product-box">${esc(k.product_name || k.product_tmpl_name || '-')}</div>
            </section>

            <section class="sqc-kiosk-home-actions">
                <button id="scan_product" class="sqc-kiosk-primary sqc-kiosk-big-button">QUÉT TAG TRÊN SẢN PHẨM</button>
                <button id="history_btn" class="sqc-kiosk-secondary sqc-kiosk-big-button">LỊCH SỬ KCS</button>
                <button id="repair_btn" class="sqc-kiosk-secondary sqc-kiosk-big-button">SỬA CHỮA</button>
            </section>`, commonHeaderActions());

        bindLogout();
        document.querySelector('#scan_product').onclick = () => renderScan();
        document.querySelector('#history_btn').onclick = () => renderHistory();
        document.querySelector('#repair_btn').onclick = () => renderRepairLogin();
    }

    function renderScan() {
        shell('QUÉT TAG TRÊN SẢN PHẨM', `
            <section class="sqc-kiosk-scan-screen">
                <div class="sqc-kiosk-rfid-icon">╱╱╱╱╱╱</div>
                <div class="sqc-kiosk-section-title">QUÉT TAG TRÊN SẢN PHẨM</div>
                <input id="rfid_tid" class="sqc-kiosk-rfid-input" autofocus placeholder="Đặt con trỏ và quét RFID TID"/>
                <button id="scan_btn" class="sqc-kiosk-primary sqc-kiosk-big-button">QUÉT</button>
                <button id="scan_back" class="sqc-kiosk-secondary">Quay lại</button>
                <div id="scan_msg" class="sqc-kiosk-message"></div>
            </section>`, commonHeaderActions());
        bindLogout();
        document.querySelector('#scan_btn').onclick = doScan;
        document.querySelector('#scan_back').onclick = renderHome;
        document.querySelector('#rfid_tid').onkeydown = e => {
            if (e.key === 'Enter') doScan();
        };
    }

    function groupedLines(lines) {
        const groups = new Map();
        lines.forEach(line => {
            const key = line.category?.id || `line-${line.id}`;
            if (!groups.has(key)) groups.set(key, {
                name: line.category?.name || 'LỖI KHÁC',
                lines: [],
            });
            groups.get(key).lines.push(line);
        });
        return [...groups.values()];
    }

    function renderInspection() {
        const c = state.context;
        const lines = c.document?.lines || [];
        const groups = groupedLines(lines);
        const status = state.item?.status === 'ready_re_kcs' ? 'KCS LẦN 2 - RE-KCS' : 'THỰC HIỆN KCS';
        shell(status, `
            <section class="sqc-kiosk-inspection-head">
                <div><span>Sản phẩm:</span><b>${esc(state.item.product_name)}</b></div>
                <div><span>Serial:</span><b>${esc(state.item.rfid_tid)}</b></div>
                <div><span>RFID TID:</span><b>${esc(state.item.rfid_tid)}</b></div>
                <div><span>Thời gian bắt đầu:</span><b id="inspection_start">${new Date().toLocaleTimeString('vi-VN', {hour: '2-digit', minute: '2-digit'})}</b></div>
            </section>

            <section class="sqc-kiosk-inspection-layout">
                <div class="sqc-kiosk-checklist-panel">
                    ${groups.length ? groups.map(group => `
                        <div class="sqc-kiosk-category">
                            <div class="sqc-kiosk-category-title">${esc(group.name)}</div>
                            ${group.lines.map(line => `
                                <label class="sqc-kiosk-check-row">
                                    <input type="checkbox" data-defect="${line.defect?.id || ''}" data-line-id="${line.id}"/>
                                    <span>${esc(line.defect?.name || 'Lỗi')}</span>
                                </label>
                                <div class="sqc-kiosk-defect-detail" data-detail="${line.defect?.id || ''}" hidden>
                                    <input data-location placeholder="Vị trí phát hiện" value="${esc(line.location || '')}"/>
                                    <input data-quantity type="number" min="1" value="1" placeholder="Số lượng"/>
                                    <textarea data-description placeholder="Mô tả lỗi"></textarea>
                                    <input data-image type="file" accept="image/*" capture="environment"/>
                                </div>`).join('')}
                        </div>`).join('') : '<p class="sqc-kiosk-muted">Kế hoạch chưa có checklist.</p>'}
                </div>

                <aside class="sqc-kiosk-evidence-panel">
                    <div class="sqc-kiosk-evidence-placeholder">ẢNH LỖI</div>
                    <p>+ Đính dấu X vị trí lỗi</p>
                </aside>
            </section>

            <section class="sqc-kiosk-inspection-footer">
                <button id="inspection_back" class="sqc-kiosk-secondary">Quay lại</button>
                <button id="inspection_done" class="sqc-kiosk-primary sqc-kiosk-big-button">HOÀN TẤT</button>
                <div id="submit_msg" class="sqc-kiosk-message"></div>
            </section>`, commonHeaderActions());

        bindLogout();
        document.querySelectorAll('[data-defect]').forEach(cb => cb.onchange = () => {
            const detail = document.querySelector(`[data-detail="${cb.dataset.defect}"]`);
            if (detail) detail.hidden = !cb.checked;
        });
        document.querySelector('#inspection_back').onclick = renderScan;
        document.querySelector('#inspection_done').onclick = () => confirmSubmit();
    }

    async function fileData(input) {
        if (!input?.files?.[0]) return '';
        return new Promise(resolve => {
            const reader = new FileReader();
            reader.onload = () => resolve(reader.result);
            reader.readAsDataURL(input.files[0]);
        });
    }

    async function collectDefects() {
        const rows = [...document.querySelectorAll('.sqc-kiosk-check-row')];
        const result = [];
        for (const row of rows) {
            const checkbox = row.querySelector('[data-defect]');
            if (!checkbox.checked) continue;
            const detail = document.querySelector(`[data-detail="${checkbox.dataset.defect}"]`);
            result.push({
                defect_id: Number(checkbox.dataset.defect),
                location: detail?.querySelector('[data-location]')?.value || '',
                quantity: Number(detail?.querySelector('[data-quantity]')?.value || 1),
                description: detail?.querySelector('[data-description]')?.value || '',
                image_data: await fileData(detail?.querySelector('[data-image]')),
            });
        }
        return result;
    }

    function showConfirmModal(onConfirm) {
        const modal = document.createElement('div');
        modal.className = 'sqc-kiosk-modal-backdrop';
        modal.innerHTML = `
            <div class="sqc-kiosk-modal">
                <h3>XÁC NHẬN HOÀN TẤT</h3>
                <p>Bạn có chắc chắn xác nhận hoàn tất không?</p>
                <div class="sqc-kiosk-modal-actions">
                    <button class="sqc-kiosk-secondary" data-cancel>Quay lại</button>
                    <button class="sqc-kiosk-primary" data-confirm>Xác nhận</button>
                </div>
            </div>`;
        document.body.appendChild(modal);
        modal.querySelector('[data-cancel]').onclick = () => modal.remove();
        modal.querySelector('[data-confirm]').onclick = async () => {
            modal.querySelector('[data-confirm]').disabled = true;
            try {
                await onConfirm();
                modal.remove();
            } catch (e) {
                modal.querySelector('.sqc-kiosk-modal p').textContent = e.message;
                modal.querySelector('[data-confirm]').disabled = false;
            }
        };
    }

    async function confirmSubmit() {
        showConfirmModal(async () => {
            const defects = await collectDefects();
            const result = defects.length ? 'fail' : 'pass';
            const p = await post(api(`/submit/${encodeURIComponent(deviceUid)}`), {
                tid: state.item.rfid_tid,
                overall_result: result,
                defects,
            });
            state.item = null;
            await loadContext();
            renderResult(p.result, result);
        });
    }

    function renderResult(result, outcome) {
        const label = outcome === 'fail' ? 'FAIL' : 'PASS';
        const message = outcome === 'fail'
            ? 'KCS FAIL. Sản phẩm đã được tạo Repair Task và chờ sửa chữa.'
            : 'KCS PASS. Sản phẩm hoàn tất kiểm tra.';
        shell(label, `
            <section class="sqc-kiosk-result-screen">
                <div class="sqc-kiosk-result-badge ${outcome === 'fail' ? 'fail' : 'pass'}">${label}</div>
                <h2>${esc(result?.name || '')}</h2>
                <p>${esc(message)}</p>
                <button id="result_back" class="sqc-kiosk-primary sqc-kiosk-big-button">QUAY VỀ QUÉT SẢN PHẨM</button>
            </section>`, commonHeaderActions());
        bindLogout();
        document.querySelector('#result_back').onclick = renderScan;
    }

    async function doScan() {
        const tid = document.querySelector('#rfid_tid')?.value.trim();
        const msg = document.querySelector('#scan_msg');
        if (!tid) return;
        try {
            const p = await post(api(`/scan/${encodeURIComponent(deviceUid)}`), {tid});
            state.item = p.item;
            state.context = p.context;
            renderInspection();
        } catch (e) {
            if (msg) msg.textContent = e.message;
        }
    }

    async function renderHistory() {
        shell('LỊCH SỬ KCS', `
            <section class="sqc-kiosk-history-screen">
                <div class="sqc-kiosk-history-toolbar">
                    <input id="history_q" placeholder="RFID / Product Item"/>
                    <button id="history_search" class="sqc-kiosk-primary">TÌM KIẾM</button>
                    <button id="history_back" class="sqc-kiosk-secondary">Quay lại</button>
                </div>
                <div id="history_list"></div>
            </section>`, commonHeaderActions());
        bindLogout();
        document.querySelector('#history_back').onclick = renderHome;
        const run = async () => {
            const q = document.querySelector('#history_q').value;
            const p = await get(api(`/history/${encodeURIComponent(deviceUid)}?q=${encodeURIComponent(q)}`));
            document.querySelector('#history_list').innerHTML = p.results.length
                ? p.results.map(r => `
                    <article class="sqc-kiosk-history-card">
                        <div><b>${esc(r.serial_number || r.name)}</b><span>${esc(r.name)}</span></div>
                        <div><b>${esc(r.overall_result)}</b><span>${esc(dateText(r.inspect_time))}</span></div>
                        <div><span>Nhân viên</span><b>${esc(r.inspector)}</b></div>
                        <div><span>Lỗi</span><b>${esc(r.defect_count)}</b></div>
                    </article>`).join('')
                : '<p class="sqc-kiosk-muted">Không có lịch sử.</p>';
        };
        document.querySelector('#history_search').onclick = () => run().catch(e => document.querySelector('#history_list').textContent = e.message);
        await run().catch(e => document.querySelector('#history_list').textContent = e.message);
    }

    function renderRepairLogin() {
        shell('NHÂN VIÊN REPAIR LOGIN', `
            <section class="sqc-kiosk-card sqc-kiosk-login-card">
                <div class="sqc-kiosk-login-title">NHÂN VIÊN REPAIR LOGIN</div>
                <label>Mã nhân viên</label>
                <input id="repair_code" autocomplete="username" autofocus/>
                <label>Mật khẩu</label>
                <input id="repair_password" type="password" autocomplete="current-password"/>
                <button id="repair_login" class="sqc-kiosk-primary sqc-kiosk-big-button">ĐĂNG NHẬP</button>
                <button id="repair_back" class="sqc-kiosk-secondary">Quay lại</button>
                <div id="repair_login_msg" class="sqc-kiosk-message"></div>
            </section>`);
        document.querySelector('#repair_back').onclick = renderHome;
        document.querySelector('#repair_login').onclick = async () => {
            try {
                const p = await post(api(`/repair/login/${encodeURIComponent(deviceUid)}`), {
                    employee_code: document.querySelector('#repair_code').value,
                    password: document.querySelector('#repair_password').value,
                });
                state.repairEmployee = p.employee;
                renderRepair();
            } catch (e) {
                document.querySelector('#repair_login_msg').textContent = e.message;
            }
        };
    }

    async function renderRepair() {
        shell('SỬA CHỮA SẢN PHẨM', `
            <section class="sqc-kiosk-repair-screen">
                <div id="repair_list">Đang tải danh sách lỗi...</div>
                <button id="repair_back" class="sqc-kiosk-secondary">Đăng xuất Repair</button>
            </section>`);
        document.querySelector('#repair_back').onclick = () => {
            state.repairEmployee = null;
            renderHome();
        };
        try {
            const p = await get(api(`/repair/tasks/${encodeURIComponent(deviceUid)}`));
            const list = document.querySelector('#repair_list');
            list.innerHTML = p.tasks.length ? p.tasks.map(task => `
                <article class="sqc-kiosk-repair-card">
                    <div class="sqc-kiosk-repair-head">
                        <div><b>${esc(task.name)}</b><span>Serial: ${esc(task.serial_number)}</span></div>
                        <span>KCS lần 1</span>
                    </div>
                    <div class="sqc-kiosk-repair-defects">
                        ${task.defects.map((d, index) => `
                            <div class="sqc-kiosk-repair-defect">
                                <b>Lỗi #${index + 1}</b>
                                <span>Mã lỗi: ${esc(d.code || '-')}</span>
                                <span>Lỗi: ${esc(d.name)}</span>
                                <span>Vị trí: ${esc(d.location || '-')}</span>
                                <span>${esc(d.note || '')}</span>
                            </div>`).join('')}
                    </div>
                    <button class="sqc-kiosk-primary repair-done" data-task-id="${task.id}">HOÀN TẤT</button>
                </article>`).join('') : '<p class="sqc-kiosk-muted">Không có Repair Task đang chờ.</p>';
            document.querySelectorAll('.repair-done').forEach(btn => btn.onclick = () => {
                showConfirmModal(async () => {
                    await post(api(`/repair/done/${encodeURIComponent(deviceUid)}/${btn.dataset.taskId}`));
                    await renderRepair();
                });
            });
        } catch (e) {
            document.querySelector('#repair_list').textContent = e.message;
        }
    }

    async function loadContext() {
        state.context = await get(api(`/context/${encodeURIComponent(deviceUid)}`));
        if (state.context.operator?.id) state.employee = state.context.operator;
    }

    async function start() {
        try {
            root.innerHTML = '<div class="sqc-kiosk-loading">Đang tải màn hình KCS...</div>';
            await loadContext();
            if (state.context.kiosk.setup_state !== 'connected') return renderSetup();
            if (!state.employee) return renderLogin();
            renderHome();
        } catch (e) {
            root.innerHTML = `<section class="sqc-kiosk-error"><h2>Không thể tải KCS</h2><p>${esc(e.message)}</p><button onclick="location.reload()">Thử lại</button></section>`;
        }
    }

        start();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKiosk);
    } else {
        initKiosk();
    }
})();
