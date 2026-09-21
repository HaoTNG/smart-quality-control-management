(function () {
    'use strict';

    function initKiosk() {
        const root = document.querySelector('#sqc_kiosk_root');
        if (!root) return;

        const deviceUid = root.dataset.deviceUid;
        const state = {
            employee: null,
            context: null,
            inspection: null,
            locked: true,
            busy: false,
            activeCheckId: null,
            selectedCheckIds: new Set(),
        };

        const esc = (value) => String(value ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');

        const post = async (url, body = {}) => {
            const response = await fetch(url, {
                method: 'POST',
                credentials: 'same-origin',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(body),
            });
            const payload = await response.json().catch(() => ({}));
            if (!response.ok || payload.error) {
                throw new Error(payload.error || 'Không thể thực hiện yêu cầu.');
            }
            return payload;
        };

        const get = async (url) => {
            const response = await fetch(url, {credentials: 'same-origin'});
            const payload = await response.json().catch(() => ({}));
            if (!response.ok || payload.error) {
                throw new Error(payload.error || 'Không thể tải dữ liệu.');
            }
            return payload;
        };

        const api = (path) => `/api/kcs-kiosk${path}`;

        function shell(body, actions = '') {
            root.innerHTML = `
                <main class="sqc-kiosk-app">
                    <header class="sqc-kiosk-header">
                        <div class="sqc-kiosk-brand">
                            <span class="sqc-kiosk-eyebrow">SQC KCS</span>
                            <strong>${esc(state.employee?.name || '')}</strong>
                        </div>
                        <div class="sqc-kiosk-header-actions">${actions}</div>
                    </header>
                    ${body}
                </main>`;
        }

        function headerActions() {
            return `<button id="logout" class="sqc-kiosk-outline">Đăng xuất</button>`;
        }

        function bindLogout() {
            document.querySelector('#logout')?.addEventListener('click', async () => {
                try {
                    await post(api(`/logout/${encodeURIComponent(deviceUid)}`));
                } finally {
                    state.employee = null;
                    state.context = null;
                    state.inspection = null;
                    state.locked = true;
                    state.activeCheckId = null;
                    state.selectedCheckIds.clear();
                    renderLogin();
                }
            });
        }

        function dateText(value) {
            if (!value) return '-';
            return String(value).replace('T', ' ').replace('Z', '');
        }

        function renderSetup() {
            const context = state.context || {};
            const kiosk = context.kiosk || {};
            shell(`
                <section class="sqc-kiosk-card sqc-kiosk-login-card">
                    <h2>THIẾT LẬP KIOSK</h2>
                    <p class="sqc-kiosk-muted">Thiết bị này chưa được kết nối với Backend.</p>
                    <label>URL Backend</label>
                    <input id="backend_url" value="${esc(location.origin)}"/>
                    <label>Mã xác thực</label>
                    <input id="auth_code" type="password"/>
                    <label>UUID</label>
                    <div class="sqc-kiosk-readonly">${esc(kiosk.uuid || deviceUid)}</div>
                    <button id="connect_btn" class="sqc-kiosk-primary sqc-kiosk-big-button">KẾT NỐI</button>
                    <div id="setup_msg" class="sqc-kiosk-message"></div>
                </section>`);
            document.querySelector('#connect_btn').onclick = async () => {
                const message = document.querySelector('#setup_msg');
                try {
                    message.textContent = 'Đang kết nối...';
                    await post(api(`/setup/${encodeURIComponent(deviceUid)}`), {
                        backend_url: document.querySelector('#backend_url').value,
                        auth_code: document.querySelector('#auth_code').value,
                    });
                    await loadContext();
                    renderLogin();
                } catch (error) {
                    message.textContent = error.message;
                }
            };
        }

        function renderLogin() {
            shell(`
                <section class="sqc-kiosk-card sqc-kiosk-login-card">
                    <div class="sqc-kiosk-login-title">NHÂN VIÊN KCS LOGIN</div>
                    <label>Mã nhân viên</label>
                    <input id="employee_code" autocomplete="username" autofocus placeholder="Mã nhân viên"/>
                    <label>Mật khẩu</label>
                    <input id="password" type="password" autocomplete="current-password" placeholder="Mật khẩu"/>
                    <button id="login" class="sqc-kiosk-primary sqc-kiosk-big-button">ĐĂNG NHẬP</button>
                    <div id="login_msg" class="sqc-kiosk-message"></div>
                </section>`);
            const submit = async () => {
                const message = document.querySelector('#login_msg');
                try {
                    message.textContent = 'Đang đăng nhập...';
                    const payload = await post(api(`/login/${encodeURIComponent(deviceUid)}`), {
                        code: document.querySelector('#employee_code').value.trim(),
                        password: document.querySelector('#password').value,
                    });
                    state.employee = payload.employee;
                    state.context = payload.context;
                    state.inspection = null;
                    state.locked = true;
                    state.activeCheckId = null;
                    state.selectedCheckIds.clear();
                    renderInspectionScreen();
                } catch (error) {
                    message.textContent = error.message;
                }
            };
            document.querySelector('#login').onclick = submit;
            document.querySelector('#password').onkeydown = (event) => {
                if (event.key === 'Enter') submit();
            };
        }

        function currentChecks() {
            const inspection = state.inspection;
            if (!inspection) return [];
            const phase = (inspection.phases || []).find(
                (item) => item.id === inspection.current_phase_id
            );
            return phase?.checks || [];
        }

        function groupedChecks(checks) {
            const groups = new Map();
            checks.forEach((check) => {
                const key = check.category?.id || check.category_id || 'other';
                if (!groups.has(key)) {
                    groups.set(key, {
                        name: check.category?.name || check.category || 'LỖI KHÁC',
                        checks: [],
                    });
                }
                groups.get(key).checks.push(check);
            });
            return [...groups.values()];
        }

        function documentImageUrl() {
            return state.context?.document?.image_url ||
                state.context?.documents?.[0]?.image_url || '';
        }

        function markerData() {
            return currentChecks().flatMap((check) => {
                if (check.result !== 'fail') return [];
                const points = Array.isArray(check.location_points) ? check.location_points : [];
                return points.map((point, index) => ({
                    checkId: check.id,
                    defectName: check.defect?.name || 'Lỗi',
                    x: Number(point.x),
                    y: Number(point.y),
                    index,
                })).filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
            });
        }

        function markerHtml(marker) {
            return `<button class="sqc-canvas-marker" style="left:${marker.x}%;top:${marker.y}%;"
                title="${esc(marker.defectName)}" data-marker-check-id="${esc(marker.checkId)}">×</button>`;
        }

        function renderProductCanvas() {
            const imageUrl = documentImageUrl();
            const markers = markerData();
            if (!imageUrl) {
                return `<div class="sqc-product-canvas no-image">
                    <div class="sqc-product-image-empty">
                        <strong>Chưa có hình ảnh sản phẩm</strong>
                        <span>Hãy mở Tài liệu KCS và thêm Hình ảnh sản phẩm.</span>
                    </div>
                </div>`;
            }
            return `<div id="product_canvas" class="sqc-product-canvas">
                <img id="product_image" src="${esc(imageUrl)}" alt="Hình ảnh sản phẩm KCS" draggable="false"/>
                <div class="sqc-canvas-markers">${markers.map(markerHtml).join('')}</div>
                <div class="sqc-canvas-hint">Chọn một lỗi bên trái, sau đó bấm vào vị trí lỗi trên áo</div>
            </div>`;
        }

        function renderInspectionScreen(message = '') {
            const locked = state.locked || !state.inspection;
            const checks = currentChecks();
            const groups = groupedChecks(checks);
            const product = state.context?.product || {};
            const plan = state.context?.plan || {};
            const phase = state.inspection
                ? (state.inspection.phases || []).find((item) => item.id === state.inspection.current_phase_id)
                : null;
            const statusText = locked ? 'Kiểm tra đường chỉ' : (phase?.phase?.name || 'Kiểm tra đường chỉ');
            const selectedCheck = checks.find((check) => Number(check.id) === Number(state.activeCheckId));

            shell(`
                <section class="sqc-kiosk-workspace ${locked ? 'is-locked' : 'is-unlocked'}">
                    <div class="sqc-kiosk-workspace-top">
                        <div class="sqc-kiosk-process-title">
                            <span>${esc(statusText)}</span>
                            ${!locked ? `<strong>${esc(product.variant_name || product.template_name || '')}</strong>` : ''}
                        </div>
                        <div class="sqc-kiosk-rfid-box">
                            <input id="rfid_input" autocomplete="off" placeholder="TEST-RFID-001"/>
                            <button id="rfid_button" class="sqc-kiosk-primary">
                                ${locked ? 'QUÉT RFID' : 'QUÉT RFID LẦN 2 / LƯU'}
                            </button>
                        </div>
                    </div>

                    ${!locked ? `
                    <div class="sqc-kiosk-inspection-meta">
                        <span>Sản phẩm: <b>${esc(product.variant_name || product.template_name || '-')}</b></span>
                        <span>RFID: <b>${esc(state.inspection.serial_number || '-')}</b></span>
                        <span>Bắt đầu: <b>${esc(dateText(state.inspection.date_start))}</b></span>
                        <span>Kế hoạch: <b>${esc(plan.name || '-')}</b></span>
                    </div>` : ''}

                    <div class="sqc-kiosk-inspection-layout">
                        <section class="sqc-kiosk-checklist-panel">
                            <div class="sqc-kiosk-panel-heading">
                                <div class="sqc-kiosk-panel-title">DANH SÁCH LỖI</div>
                                <span>Tick lỗi nếu phát hiện</span>
                            </div>
                            ${groups.length ? groups.map((group) => `
                                <div class="sqc-kiosk-category">
                                    <div class="sqc-kiosk-category-title">${esc(group.name)}</div>
                                    ${group.checks.map((check) => {
                                        const checked = check.result === 'fail' || state.selectedCheckIds.has(Number(check.id));
                                        const active = Number(state.activeCheckId) === Number(check.id);
                                        return `
                                            <div class="sqc-kiosk-check-row ${checked ? 'is-checked' : ''} ${active ? 'is-active' : ''} ${locked ? 'disabled' : ''}"
                                                 data-check-row="${esc(check.id || '')}">
                                                <input type="checkbox"
                                                       data-check-id="${esc(check.id || '')}"
                                                       ${checked ? 'checked' : ''}
                                                       ${locked ? 'disabled' : ''}/>
                                                <button type="button" class="sqc-kiosk-check-label" data-select-check="${esc(check.id || '')}">
                                                    <b>${esc(check.defect?.name || check.name || 'Lỗi')}</b>
                                                </button>
                                            </div>`;
                                    }).join('')}
                                </div>`).join('') : '<p class="sqc-kiosk-muted">Quy trình KCS chưa có tick box.</p>'}
                            <div class="sqc-kiosk-active-defect">
                                ${selectedCheck ? `Đang đánh dấu: <b>${esc(selectedCheck.defect?.name || 'Lỗi')}</b>` : 'Chọn lỗi ở bên trái để bắt đầu đánh dấu vị trí.'}
                            </div>
                        </section>

                        <aside class="sqc-kiosk-shirt-panel">
                            <div class="sqc-kiosk-panel-heading">
                                <div class="sqc-kiosk-panel-title">VỊ TRÍ KIỂM TRA</div>
                                <span>Nhấn vào vị trí trên áo để đánh dấu lỗi</span>
                            </div>
                            ${renderProductCanvas()}
                        </aside>
                    </div>

                    <div class="sqc-kiosk-workspace-footer">
                        <div id="kiosk_message" class="sqc-kiosk-message">${esc(message)}</div>
                        <button id="finish_button" class="sqc-kiosk-primary sqc-kiosk-big-button" ${locked ? 'disabled' : ''}>HOÀN TẤT CÔNG ĐOẠN</button>
                    </div>
                </section>`, headerActions());

            bindLogout();
            bindChecks();
            bindCanvas();
            document.querySelector('#rfid_button').onclick = () => handleRfid();
            document.querySelector('#rfid_input').onkeydown = (event) => {
                if (event.key === 'Enter') handleRfid();
            };
            document.querySelector('#finish_button').onclick = () => finishPhase();
        }

        function checkById(id) {
            return currentChecks().find((check) => Number(check.id) === Number(id));
        }

        function bindChecks() {
            document.querySelectorAll('[data-select-check]').forEach((button) => {
                button.addEventListener('click', () => {
                    if (state.locked) return;
                    state.activeCheckId = Number(button.dataset.selectCheck);
                    renderInspectionScreen();
                });
            });

            document.querySelectorAll('[data-check-id]').forEach((checkbox) => {
                checkbox.addEventListener('change', async () => {
                    if (state.locked || !state.inspection || state.busy) return;
                    const checkId = Number(checkbox.dataset.checkId);
                    const check = checkById(checkId);
                    if (!check) return;

                    if (checkbox.checked) {
                        state.selectedCheckIds.add(checkId);
                        state.activeCheckId = checkId;
                        renderInspectionScreen('Đã chọn lỗi. Bây giờ hãy bấm các vị trí lỗi trên hình chiếc áo.');
                        return;
                    }

                    state.selectedCheckIds.delete(checkId);
                    const message = document.querySelector('#kiosk_message');
                    try {
                        await answerCheck(checkId, false, [], message);
                        if (Number(state.activeCheckId) === checkId) state.activeCheckId = null;
                        await refreshInspection(true);
                    } catch (error) {
                        message.textContent = error.message;
                    }
                });
            });
        }

        function bindCanvas() {
            const canvas = document.querySelector('#product_canvas');
            const image = document.querySelector('#product_image');
            if (!canvas || !image || state.locked) return;

            canvas.addEventListener('click', async (event) => {
                if (event.target.closest('.sqc-canvas-marker')) return;
                const activeId = Number(state.activeCheckId);
                if (!activeId || !state.selectedCheckIds.has(activeId)) {
                    const message = document.querySelector('#kiosk_message');
                    message.textContent = 'Hãy tick và chọn một lỗi trước khi bấm lên hình chiếc áo.';
                    return;
                }
                const check = checkById(activeId);
                if (!check) return;

                const rect = image.getBoundingClientRect();
                const x = ((event.clientX - rect.left) / rect.width) * 100;
                const y = ((event.clientY - rect.top) / rect.height) * 100;
                if (x < 0 || x > 100 || y < 0 || y > 100) return;

                state.selectedCheckIds.add(activeId);
                const points = Array.isArray(check.location_points) ? [...check.location_points] : [];
                points.push({x: Number(x.toFixed(4)), y: Number(y.toFixed(4))});
                const message = document.querySelector('#kiosk_message');
                try {
                    await answerCheck(activeId, true, points, message);
                    await refreshInspection(true);
                } catch (error) {
                    message.textContent = error.message;
                }
            });
        }

        async function answerCheck(checkId, hasDefect, locationPoints, message) {
            if (state.busy) return;
            try {
                state.busy = true;
                message.textContent = hasDefect ? 'Đang lưu vị trí lỗi...' : 'Đang bỏ ghi nhận lỗi...';
                await post(api(`/check/${checkId}`), {
                    kiosk_uuid: deviceUid,
                    has_defect: hasDefect,
                    quantity: locationPoints.length,
                    location: hasDefect
                        ? locationPoints.map((p) => `(${p.x}%, ${p.y}%)`).join(', ')
                        : '',
                    note: '',
                    image: null,
                    location_points: locationPoints,
                });
            } finally {
                state.busy = false;
            }
        }

        async function refreshInspection(render = true) {
            const payload = await get(api(`/state/${encodeURIComponent(deviceUid)}`));
            state.employee = payload.employee;
            state.inspection = payload.inspection;
            state.locked = !!payload.locked;
            if (render) renderInspectionScreen();
        }

        async function handleRfid() {
            if (state.busy) return;
            const input = document.querySelector('#rfid_input');
            const message = document.querySelector('#kiosk_message');
            const rfid = input?.value.trim();
            if (!rfid) {
                if (message) message.textContent = 'Hãy nhập RFID giả lập, ví dụ TEST-RFID-001.';
                input?.focus();
                return;
            }
            try {
                state.busy = true;
                if (message) message.textContent = 'Đang quét RFID...';
                const payload = await post(api(`/rfid/${encodeURIComponent(deviceUid)}`), {rfid});
                if (payload.mode === 'start') {
                    state.inspection = payload.inspection;
                    state.locked = false;
                    state.activeCheckId = null;
                    renderInspectionScreen(payload.message);
                } else if (payload.mode === 'repair') {
                    state.inspection = payload.inspection;
                    state.locked = false;
                    renderRepair(payload.task, payload.message);
                } else if (payload.mode === 'saved') {
                    renderSaved(payload.result, payload.message);
                }
            } catch (error) {
                if (message) message.textContent = error.message;
            } finally {
                state.busy = false;
            }
        }

        function selectedChecksWithoutPoints() {
            return currentChecks().filter((check) =>
                state.selectedCheckIds.has(Number(check.id)) && check.result === 'pending'
            );
        }

        async function finishPhase() {
            if (state.locked || !state.inspection || state.busy) return;
            const pendingSelected = selectedChecksWithoutPoints();
            if (pendingSelected.length) {
                const message = document.querySelector('#kiosk_message');
                message.textContent = `Lỗi "${pendingSelected[0].defect?.name || 'đã chọn'}" chưa có vị trí trên áo. Hãy bấm lên hình hoặc bỏ tick.`;
                return;
            }
            const message = document.querySelector('#kiosk_message');
            try {
                state.busy = true;
                message.textContent = 'Đang hoàn tất công đoạn...';
                const payload = await post(api(`/finish/${state.inspection.id}`), {
                    kiosk_uuid: deviceUid,
                });
                state.inspection = payload.inspection;
                await refreshInspection(true);
                const current = state.inspection?.phases?.find(
                    (item) => item.id === state.inspection.current_phase_id
                );
                if (current?.state === 'repair') renderRepair(null, payload.message);
            } catch (error) {
                try { await refreshInspection(true); } catch (refreshError) { /* keep original */ }
                const msg = document.querySelector('#kiosk_message');
                if (msg) msg.textContent = error.message;
            } finally {
                state.busy = false;
            }
        }

        function renderRepair(task, message) {
            const phase = state.inspection?.phases?.find(
                (item) => item.id === state.inspection.current_phase_id
            );
            const failed = phase?.checks?.filter((check) => check.result === 'fail') || [];
            shell(`
                <section class="sqc-kiosk-card sqc-kiosk-repair-screen">
                    <div class="sqc-kiosk-status-label">CHỜ REPAIR</div>
                    <h2>${esc(phase?.phase?.name || 'Công đoạn KCS')}</h2>
                    <p>${esc(message || 'Công đoạn có lỗi cần sửa chữa.')}</p>
                    <div class="sqc-kiosk-category">
                        <div class="sqc-kiosk-category-title">LỖI CẦN SỬA</div>
                        ${failed.length ? failed.map((check) => `
                            <div class="sqc-kiosk-check-row">
                                <span><b>${esc(check.defect?.name || 'Lỗi')}</b><small>${esc(check.location || 'Chưa có vị trí')}</small></span>
                            </div>`).join('') : '<p class="sqc-kiosk-muted">Không có lỗi FAIL.</p>'}
                    </div>
                    <label>Ghi chú Repair</label>
                    <textarea id="repair_note" rows="4" placeholder="Ghi nhận xử lý sửa chữa..."></textarea>
                    <div id="repair_message" class="sqc-kiosk-message"></div>
                    <button id="repair_done" class="sqc-kiosk-primary sqc-kiosk-big-button">ĐÃ SỬA XONG / RE-KCS</button>
                </section>`, headerActions());
            bindLogout();
            document.querySelector('#repair_done').onclick = async () => {
                const msg = document.querySelector('#repair_message');
                try {
                    state.busy = true;
                    msg.textContent = 'Đang chuyển sang Re-KCS...';
                    const payload = await post(api(`/repair/${state.inspection.id}/complete`), {
                        kiosk_uuid: deviceUid,
                        note: document.querySelector('#repair_note').value.trim(),
                    });
                    state.inspection = payload.inspection;
                    state.locked = false;
                    state.activeCheckId = null;
                    state.selectedCheckIds.clear();
                    await refreshInspection(true);
                } catch (error) {
                    msg.textContent = error.message;
                } finally {
                    state.busy = false;
                }
            };
        }

        function renderSaved(result, message) {
            shell(`
                <section class="sqc-kiosk-saved-screen">
                    <div class="sqc-kiosk-saved-badge">ĐÃ LƯU KCS</div>
                    <h2>${esc(result?.name || '')}</h2>
                    <p>${esc(message || 'Đã lưu record KCS thành công.')}</p>
                    <div class="sqc-kiosk-saved-info">
                        <span>RFID: <b>${esc(result?.serial_number || '')}</b></span>
                        <span>Kết quả: <b>${esc(result?.overall_result || '')}</b></span>
                        <span>Số lỗi: <b>${esc(result?.defect_count || 0)}</b></span>
                    </div>
                    <button id="continue_kcs" class="sqc-kiosk-primary sqc-kiosk-big-button">TIẾP TỤC KCS</button>
                </section>`, headerActions());
            bindLogout();
            document.querySelector('#continue_kcs').onclick = async () => {
                state.inspection = null;
                state.locked = true;
                state.activeCheckId = null;
                state.selectedCheckIds.clear();
                await loadContext();
                renderInspectionScreen('Sẵn sàng cho sản phẩm tiếp theo.');
            };
        }

        async function loadContext() {
            const payload = await get(api(`/context/${encodeURIComponent(deviceUid)}`));
            if (!payload.authenticated) {
                state.context = payload;
                return payload;
            }
            state.employee = payload.employee;
            state.context = payload.context;
            state.locked = payload.locked !== false;
            return payload;
        }

        async function start() {
            try {
                if (!deviceUid) throw new Error('Không tìm thấy UUID Kiosk trên trang.');
                root.innerHTML = '<div class="sqc-kiosk-loading">Đang tải màn hình KCS...</div>';
                const payload = await loadContext();
                if (payload.setup_state && payload.setup_state !== 'connected') return renderSetup();
                if (payload.pairing_state === 'disabled') throw new Error('Kiosk đang bị vô hiệu hóa.');
                if (!payload.authenticated) return renderLogin();
                if (payload.locked === false) {
                    await refreshInspection(false);
                } else {
                    state.inspection = null;
                    state.locked = true;
                }
                renderInspectionScreen();
            } catch (error) {
                root.innerHTML = `<section class="sqc-kiosk-error"><h2>Không thể tải KCS</h2><p>${esc(error.message)}</p><button id="reload" class="sqc-kiosk-primary">Thử lại</button></section>`;
                document.querySelector('#reload').onclick = () => window.location.reload();
            }
        }

        start();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKiosk, {once: true});
    } else {
        initKiosk();
    }
}());
