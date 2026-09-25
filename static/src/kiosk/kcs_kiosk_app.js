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
            previousResult: null,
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
            const rawText = await response.text();
            let payload = {};
            try {
                payload = rawText ? JSON.parse(rawText) : {};
            } catch (_) {
                payload = {};
            }
            if (!response.ok || payload.error) {
                const serverMessage = payload.error || payload.message;
                throw new Error(
                    serverMessage ||
                    (response.status ? `Máy chủ trả về HTTP ${response.status}.` : 'Không thể thực hiện yêu cầu.')
                );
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

        // UHF RFID Gateway integration.
        // REST is proxied through Odoo; WebSocket is opened directly from the
        // browser so the kiosk can receive real-time tag events from /ws/tags.
        state.rfidReader = {
            ws: null,
            waiters: [],
            connecting: null,
            inventory: false,
        };

        const hardwareApi = (path) => api(`/rfid-hardware${path}`);

        async function hardwarePost(path, body = {}) {
            return post(hardwareApi(path), body);
        }

        function gatewayWsUrl() {
            return state.context?.hardware?.rfid_gateway_ws_url || '';
        }

        function extractTag(payload) {
            if (typeof payload === 'string') return payload.trim();
            if (!payload || typeof payload !== 'object') return '';
            for (const key of ['epc', 'EPC', 'tag_epc', 'tagEpc', 'serial_number', 'serial', 'tid', 'TID', 'id']) {
                const value = payload[key];
                if (typeof value === 'string' && value.trim()) return value.trim();
            }
            for (const key of ['tag', 'data', 'item']) {
                const nested = payload[key];
                if (nested && typeof nested === 'object') {
                    const tag = extractTag(nested);
                    if (tag) return tag;
                }
            }
            return '';
        }

        async function connectRfidGateway() {
            const url = gatewayWsUrl();
            if (!url) return false;
            if (state.rfidReader.ws?.readyState === WebSocket.OPEN) return true;
            if (state.rfidReader.connecting) return state.rfidReader.connecting;

            state.rfidReader.connecting = new Promise((resolve) => {
                let settled = false;
                const finish = (value) => {
                    if (settled) return;
                    settled = true;
                    state.rfidReader.connecting = null;
                    resolve(value);
                };
                try {
                    const ws = new WebSocket(url);
                    state.rfidReader.ws = ws;
                    ws.onopen = () => finish(true);
                    ws.onerror = () => finish(false);
                    ws.onclose = () => {
                        if (state.rfidReader.ws === ws) state.rfidReader.ws = null;
                    };
                    ws.onmessage = (event) => {
                        let payload = event.data;
                        try { payload = JSON.parse(event.data); } catch (_) { /* plain text */ }
                        const tag = extractTag(payload);
                        if (!tag) return;
                        const waiters = state.rfidReader.waiters.splice(0);
                        waiters.forEach((resolve) => resolve(tag));
                    };
                } catch (_) {
                    finish(false);
                }
                window.setTimeout(() => finish(false), 2500);
            });
            return state.rfidReader.connecting;
        }

        async function stopRfidInventory() {
            if (!state.rfidReader.inventory) return;
            state.rfidReader.inventory = false;
            try { await hardwarePost(`/inventory/${encodeURIComponent(deviceUid)}/stop`); } catch (_) {}
            try { await hardwarePost(`/mode/${encodeURIComponent(deviceUid)}/answer`); } catch (_) {}
        }

        async function startRfidInventory() {
            await hardwarePost(`/mode/${encodeURIComponent(deviceUid)}/active`);
            await hardwarePost(`/inventory/${encodeURIComponent(deviceUid)}/start`);
            state.rfidReader.inventory = true;
        }

        async function readRfidFromHardware() {
            const connected = await connectRfidGateway();
            if (connected) {
                const tagPromise = new Promise((resolve, reject) => {
                    const timer = window.setTimeout(() => {
                        const index = state.rfidReader.waiters.indexOf(resolve);
                        if (index >= 0) state.rfidReader.waiters.splice(index, 1);
                        reject(new Error('Không nhận được thẻ RFID từ đầu đọc trong thời gian chờ.'));
                    }, 6000);
                    state.rfidReader.waiters.push((tag) => {
                        window.clearTimeout(timer);
                        resolve(tag);
                    });
                });
                try {
                    await startRfidInventory();
                    const tag = await tagPromise;
                    try { await hardwarePost(`/buzzer/${encodeURIComponent(deviceUid)}/on`); } catch (_) {}
                    window.setTimeout(() => hardwarePost(`/buzzer/${encodeURIComponent(deviceUid)}/off`).catch(() => {}), 180);
                    return tag;
                } finally {
                    await stopRfidInventory();
                }
            }

            // Fallback for environments where the browser cannot open ws://:
            // use the Gateway's direct EPC memory-read endpoint.
            const payload = await hardwarePost(`/read/${encodeURIComponent(deviceUid)}/epc`, {
                words: 27,
            });
            const tag = extractTag(payload.tag) || extractTag(payload.result);
            if (!tag) throw new Error('RFID Gateway không trả về EPC hợp lệ.');
            return tag;
        }

        async function closeRfidGateway() {
            await stopRfidInventory();
            const ws = state.rfidReader.ws;
            state.rfidReader.waiters.splice(0).forEach((resolve) => resolve(''));
            state.rfidReader.ws = null;
            try { ws?.close(); } catch (_) {}
        }

        function shell(body, actions = '') {
            const sku = state.context?.product?.sku || '';
            root.innerHTML = `
                <main class="sqc-kiosk-app">
                    <header class="sqc-kiosk-header">
                        <div class="sqc-kiosk-brand">
                            <span class="sqc-kiosk-eyebrow">SQC KCS</span>
                            <strong>${esc(state.employee?.name || '')}</strong>
                            ${sku ? `<span class="sqc-kiosk-sku-badge">SKU:&nbsp;<b>${esc(sku)}</b></span>` : ''}
                        </div>
                        <div class="sqc-kiosk-header-actions">${actions}</div>
                    </header>
                    ${body}
                </main>`;
        }

        function headerActions() {
            const canViewHistory = !!(state.inspection && !state.locked);
            const historyAttrs = canViewHistory
                ? ''
                : 'disabled title="Quét RFID sản phẩm để xem lịch sử KCS"';
            return `
                <button id="history_btn" class="sqc-kiosk-outline" ${historyAttrs}>LỊCH SỬ KCS</button>
                <button id="logout" class="sqc-kiosk-outline">Đăng xuất</button>`;
        }

        function bindHistoryButton() {
            document.querySelector('#history_btn')?.addEventListener('click', () => {
                if (!state.inspection || state.locked) return;
                showHistoryModal();
            });
        }

        async function showHistoryModal() {
            const product = state.context?.product || {};
            const serial = state.inspection?.serial_number || '';
            document.querySelector('#sqc_kiosk_modal')?.remove();
            document.body.insertAdjacentHTML('beforeend', `
                <div id="sqc_kiosk_modal" class="sqc-kiosk-modal-backdrop">
                    <div class="sqc-kiosk-modal sqc-kiosk-history-modal" role="dialog" aria-modal="true">
                        <div class="sqc-kiosk-modal-title">LỊCH SỬ KCS</div>
                        <div class="sqc-kiosk-history-subtitle">
                            <span>${esc(product.variant_name || product.template_name || '')}</span>
                            ${product.sku ? `<span>SKU:&nbsp;<b>${esc(product.sku)}</b></span>` : ''}
                            ${serial ? `<span>Mã RFID:&nbsp;<b>${esc(serial)}</b></span>` : ''}
                        </div>
                        <div id="history_list" class="sqc-kiosk-history-list">
                            <div class="sqc-kiosk-muted sqc-kiosk-history-empty">Đang tải...</div>
                        </div>
                        <div class="sqc-kiosk-modal-actions">
                            <button id="history_close" class="sqc-kiosk-modal-primary">Đóng</button>
                        </div>
                    </div>
                </div>`);
            const modal = document.querySelector('#sqc_kiosk_modal');
            const close = () => modal?.remove();
            document.querySelector('#history_close').onclick = close;
            modal.addEventListener('click', (event) => {
                if (event.target === modal) close();
            });
            document.addEventListener('keydown', function onKey(event) {
                if (event.key === 'Escape') { close(); document.removeEventListener('keydown', onKey); }
            });
            try {
                const payload = await get(api(`/history/${encodeURIComponent(deviceUid)}?q=${encodeURIComponent(serial)}`));
                renderHistoryList(payload.results || []);
            } catch (error) {
                const list = document.querySelector('#history_list');
                if (list) list.innerHTML = `<div class="sqc-kiosk-muted sqc-kiosk-history-empty">${esc(error.message)}</div>`;
            }
        }

        function renderHistoryList(results) {
            const list = document.querySelector('#history_list');
            if (!list) return;
            if (!results.length) {
                list.innerHTML = '<div class="sqc-kiosk-muted sqc-kiosk-history-empty">Chưa có lịch sử KCS cho sản phẩm này.</div>';
                return;
            }
            list.innerHTML = results.map((item) => `
                <div class="sqc-kiosk-history-row ${item.overall_result === 'fail' ? 'is-fail' : 'is-pass'}">
                    <div class="sqc-kiosk-history-row-top">
                        <b>${esc(item.inspect_time || '-')}</b>
                        <span class="sqc-kiosk-history-tag">${item.overall_result === 'fail' ? 'FAIL' : 'PASS'}</span>
                    </div>
                    <div class="sqc-kiosk-history-row-mid">Người kiểm:&nbsp;${esc(item.inspector || '-')} &middot; ${esc(item.defect_count)}&nbsp;lỗi</div>
                    ${item.defects?.length ? `<div class="sqc-kiosk-history-row-defects">${item.defects.map((d) => `<span>${esc(d.name)}</span>`).join('')}</div>` : ''}
                </div>`).join('');
        }

        function bindLogout() {
            document.querySelector('#logout')?.addEventListener('click', async () => {
                try {
                    await closeRfidGateway();
                    await post(api(`/logout/${encodeURIComponent(deviceUid)}`));
                } finally {
                    state.employee = null;
                    state.context = null;
                    state.inspection = null;
                    state.locked = true;
                    state.activeCheckId = null;
                    state.previousResult = null;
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

        function documentImageUrls() {
            const document = state.context?.document || state.context?.documents?.[0] || {};
            return {
                front: document.image_url_front || document.image_url || '',
                back: document.image_url_back || '',
            };
        }

        function showKioskModal({title = 'Thông báo', message = '', input = false, confirm = false, okText = 'OK', cancelText = 'Hủy', placeholder = ''} = {}) {
            return new Promise((resolve) => {
                document.querySelector('#sqc_kiosk_modal')?.remove();
                const inputHtml = input
                    ? `<input id="sqc_modal_input" class="sqc-kiosk-modal-input" autocomplete="off" placeholder="${esc(placeholder)}"/>`
                    : '';
                const cancelHtml = (confirm || input)
                    ? `<button id="sqc_modal_cancel" class="sqc-kiosk-modal-secondary">${esc(cancelText)}</button>`
                    : '';
                document.body.insertAdjacentHTML('beforeend', `
                    <div id="sqc_kiosk_modal" class="sqc-kiosk-modal-backdrop">
                        <div class="sqc-kiosk-modal" role="dialog" aria-modal="true">
                            <div class="sqc-kiosk-modal-title">${esc(title)}</div>
                            <div class="sqc-kiosk-modal-message">${esc(message).replace(/\n/g, '<br/>')}</div>
                            ${inputHtml}
                            <div class="sqc-kiosk-modal-actions">
                                ${cancelHtml}
                                <button id="sqc_modal_ok" class="sqc-kiosk-modal-primary">${esc(okText)}</button>
                            </div>
                        </div>
                    </div>`);
                const modal = document.querySelector('#sqc_kiosk_modal');
                const inputEl = document.querySelector('#sqc_modal_input');
                const finish = (value) => { modal?.remove(); resolve(value); };
                document.querySelector('#sqc_modal_ok').onclick = () => finish(input ? (inputEl?.value || '').trim() : true);
                document.querySelector('#sqc_modal_cancel')?.addEventListener('click', () => finish(false));
                modal.addEventListener('click', (event) => {
                    if (event.target === modal && (confirm || input)) finish(false);
                });
                inputEl?.focus();
                inputEl?.addEventListener('keydown', (event) => {
                    if (event.key === 'Enter') finish((inputEl.value || '').trim());
                    if (event.key === 'Escape') finish(false);
                });
            });
        }

        function checkPoints(check) {
            if (!check || check.result !== 'fail') return [];
            const points = Array.isArray(check.location_points) ? check.location_points : [];
            return points
                .map((point, index) => ({index, x: Number(point.x), y: Number(point.y), side: point.side === 'back' ? 'back' : 'front'}))
                .filter((point) => Number.isFinite(point.x) && Number.isFinite(point.y));
        }

        // Chỉ hiện dấu X của lỗi đang được chọn. Vị trí của các lỗi khác vẫn được
        // lưu trên hệ thống, chỉ ẩn khỏi canvas cho đến khi chọn lại lỗi đó.
        function markerData() {
            const active = currentChecks().find((check) => Number(check.id) === Number(state.activeCheckId));
            return checkPoints(active).map((point) => ({
                checkId: active.id,
                defectName: active.defect?.name || 'Lỗi',
                x: point.x,
                y: point.y,
                index: point.index,
                side: point.side,
            }));
        }

        function markerHtml(marker) {
            return `<button class="sqc-canvas-marker" style="left:${marker.x}%;top:${marker.y}%;"
                title="${esc(marker.defectName)}" data-marker-check-id="${esc(marker.checkId)}" data-marker-index="${esc(marker.index)}" data-marker-side="${esc(marker.side)}">×</button>`;
        }

        function renderProductCanvas() {
            if (state.locked || !state.inspection) {
                return `<div class="sqc-product-canvas no-image">
                    <div class="sqc-product-image-empty">
                        <strong>Chưa quét RFID sản phẩm</strong>
                        <span>Quét RFID để tải hình ảnh sản phẩm và bắt đầu KCS.</span>
                    </div>
                </div>`;
            }

            const urls = documentImageUrls();
            const markers = markerData();
            if (!urls.front && !urls.back) {
                return `<div class="sqc-product-canvas no-image">
                    <div class="sqc-product-image-empty">
                        <strong>Chưa có hình ảnh sản phẩm</strong>
                        <span>Hãy mở Tài liệu KCS và thêm hình mặt trước/mặt sau.</span>
                    </div>
                </div>`;
            }

            const sideCanvas = (side, label, url) => {
                if (!url) return '';
                const sideMarkers = markers.filter((marker) => marker.side === side);
                return `<div class="sqc-canvas-side">
                    <div class="sqc-canvas-frame" data-canvas-side="${side}">
                        <img class="product_image_side" data-image-side="${side}" src="${esc(url)}" alt="${label}" draggable="false"/>
                        <div class="sqc-canvas-markers">${sideMarkers.map(markerHtml).join('')}</div>
                    </div>
                </div>`;
            };

            return `<div id="product_canvas" class="sqc-product-canvas">
                <div class="sqc-canvas-gallery">
                    ${sideCanvas('front', 'MẶT TRƯỚC', urls.front)}
                    ${sideCanvas('back', 'MẶT SAU', urls.back)}
                </div>
            </div>`;
        }

        function renderInspectionScreen(message = '') {
            const locked = state.locked || !state.inspection;
            const checks = currentChecks();
            const groups = groupedChecks(checks);
            const product = state.context?.product || {};
            const statusText = 'Kiểm tra KCS';
            const selectedCheck = checks.find((check) => Number(check.id) === Number(state.activeCheckId));
            const previous = state.previousResult;
            const previousDefects = previous?.defects || [];

            shell(`
                <section class="sqc-kiosk-workspace ${locked ? 'is-locked' : 'is-unlocked'}">
                    <div class="sqc-kiosk-workspace-top">
                        <div class="sqc-kiosk-process-title">
                            <span>${esc(statusText)}</span>
                            ${!locked ? `<strong>${esc(product.variant_name || product.template_name || '')}</strong>` : ''}
                        </div>
                        <div class="sqc-kiosk-rfid-box">
                            <input id="rfid_input" class="sqc-kiosk-rfid-hidden" autocomplete="off" aria-label="RFID" />
                            <button id="rfid_button" class="sqc-kiosk-primary sqc-kiosk-scan-button">
                                ${locked ? 'QUÉT RFID SẢN PHẨM' : 'QUÉT RFID LẦN 2 / LƯU KẾT QUẢ'}
                            </button>
                        </div>
                    </div>

                    ${!locked && previous ? `
                    <div class="sqc-kiosk-history-banner ${previousDefects.length ? 'has-defects' : 'is-clean'}">
                        <div>
                            <b>KẾT QUẢ KCS TRƯỚC</b>
                            <span>${previousDefects.length
                                ? `Sản phẩm này đã từng có ${previousDefects.length} lỗi. Các lỗi đang tick là lỗi cần kiểm tra lại; bỏ tick khi xác nhận đã sửa.`
                                : 'Đợt KCS trước không ghi nhận lỗi.'}</span>
                        </div>
                        ${previousDefects.length ? `<div class="sqc-kiosk-history-defects">${previousDefects.map((item) => `<span>${esc(item.name)}</span>`).join('')}</div>` : ''}
                    </div>` : ''}

                    <div class="sqc-kiosk-inspection-layout">
                        <section class="sqc-kiosk-checklist-panel">
                            <div class="sqc-kiosk-panel-heading">
                                <div class="sqc-kiosk-panel-title">DANH SÁCH LỖI</div>
                                <span>${selectedCheck ? `Đang chọn: <b>${esc(selectedCheck.defect?.name || 'Lỗi')}</b>` : 'Tick lỗi cần đánh dấu trên áo'}</span>
                            </div>
                            <div class="sqc-kiosk-checklist-body">
                                ${groups.length ? groups.map((group) => `
                                    <div class="sqc-kiosk-category">
                                        <div class="sqc-kiosk-category-title">${esc(group.name)}</div>
                                        ${group.checks.map((check) => {
                                            const active = Number(state.activeCheckId) === Number(check.id);
                                            const failed = check.result === 'fail';
                                            const saved = checkPoints(check).length;
                                            return `
                                                <div class="sqc-kiosk-check-row ${failed ? 'is-checked' : ''} ${active ? 'is-active' : ''} ${saved ? 'is-saved' : ''} ${locked ? 'disabled' : ''}"
                                                     data-check-row="${esc(check.id || '')}">
                                                    <input type="checkbox"
                                                           data-check-id="${esc(check.id || '')}"
                                                           ${failed ? 'checked' : ''}
                                                           ${locked ? 'disabled' : ''}/>
                                                    <button type="button" class="sqc-kiosk-check-label" data-select-check="${esc(check.id || '')}">
                                                        <b>${esc(check.defect?.name || check.name || 'Lỗi')}</b>
                                                    </button>
                                                    ${saved ? `<span class="sqc-kiosk-check-badge">${saved}&nbsp;vị trí</span>` : ''}
                                                </div>`;
                                        }).join('')}
                                    </div>`).join('') : '<p class="sqc-kiosk-muted">Quy trình KCS chưa có tick box.</p>'}
                                <div class="sqc-kiosk-active-defect">
                                    ${selectedCheck
                                        ? `Đang đánh dấu:&nbsp;<b>${esc(selectedCheck.defect?.name || 'Lỗi')}</b>&nbsp;(${checkPoints(selectedCheck).length}&nbsp;vị trí)`
                                        : 'Chọn một lỗi ở bên trái để bắt đầu đánh dấu vị trí.'}
                                </div>
                            </div>
                        </section>

                        <aside class="sqc-kiosk-shirt-panel">
                            <div class="sqc-kiosk-panel-heading">
                                <div class="sqc-kiosk-panel-title">VỊ TRÍ KIỂM TRA</div>
                                <span>${selectedCheck
                                    ? `Bấm lên áo để đánh dấu: <b>${esc(selectedCheck.defect?.name || 'Lỗi')}</b>`
                                    : 'Chọn một lỗi bên trái để bắt đầu đánh dấu'}</span>
                            </div>
                            ${renderProductCanvas()}
                        </aside>
                    </div>

                    <div class="sqc-kiosk-workspace-footer">
                        <div id="kiosk_message" class="sqc-kiosk-message">${esc(message)}</div>
                    </div>
                </section>`, headerActions());

            bindLogout();
            bindHistoryButton();
            bindChecks();
            bindCanvas();
            const rfidInput = document.querySelector('#rfid_input');
            const rfidButton = document.querySelector('#rfid_button');
            rfidButton.onclick = () => handleRfid();
            rfidInput.onkeydown = (event) => {
                if (event.key === 'Enter') handleRfid();
            };
            // RFID reader thuong gui du lieu nhu ban phim. Input duoc an khoi UI nhung van nhan du lieu.
            rfidInput.focus();
        }

        function checkById(id) {
            return currentChecks().find((check) => Number(check.id) === Number(id));
        }

        // Chọn một lỗi để ghi nhận vị trí. Lỗi đang chọn trước đó tự bỏ tick và
        // dấu X của nó ẩn khỏi canvas, nhưng vị trí đã bấm vẫn được lưu.
        function activateCheck(checkId) {
            const check = checkById(checkId);
            if (!check || state.locked) return;
            if (Number(state.activeCheckId) === Number(checkId)) return;
            state.activeCheckId = Number(checkId);
            const count = checkPoints(check).length;
            const name = check.defect?.name || 'Lỗi';
            renderInspectionScreen(count
                ? 'Đang ghi nhận vị trí "' + name + '" (đã có ' + count + ' vị trí). Bấm lên hình áo để thêm.'
                : 'Đã chọn lỗi "' + name + '". Bây giờ hãy bấm các vị trí lỗi trên hình chiếc áo.');
        }

        function bindChecks() {
            document.querySelectorAll('[data-check-row]').forEach((row) => {
                row.addEventListener('click', (event) => {
                    if (event.target.closest('[data-check-id]')) return;
                    activateCheck(row.dataset.checkRow);
                });
            });

            document.querySelectorAll('[data-check-id]').forEach((checkbox) => {
                checkbox.addEventListener('change', async () => {
                    if (state.locked || !state.inspection || state.busy) return;
                    const checkId = Number(checkbox.dataset.checkId);
                    const check = checkById(checkId);
                    if (!check) return;
                    const message = document.querySelector('#kiosk_message');
                    try {
                        if (checkbox.checked) {
                            activateCheck(checkId);
                            return;
                        }
                        // Bo tick = xac nhan loi nay da duoc sua / khong con loi.
                        await answerCheck(checkId, false, [], message);
                        if (Number(state.activeCheckId) === checkId) state.activeCheckId = null;
                        await refreshInspection(true);
                    } catch (error) {
                        checkbox.checked = check.result === 'fail';
                        message.textContent = error.message;
                    }
                });
            });
        }

        function bindCanvas() {
            const canvas = document.querySelector('#product_canvas');
            if (!canvas) return;
            // Canvas hiện có 2 ảnh (mặt trước/mặt sau), mỗi ảnh mang class
            // "product_image_side" thay vì id="product_image" cũ. Phải lặp
            // qua tất cả để gắn load/error, nếu không fitCanvas() sẽ không
            // bao giờ chạy và khung ảnh sẽ đứng yên ở visibility:hidden.
            const images = canvas.querySelectorAll('.product_image_side');
            images.forEach((image) => {
                image.addEventListener('error', () => {
                    const frame = image.closest('.sqc-canvas-frame');
                    if (frame) {
                        frame.innerHTML = '<div class="sqc-product-image-empty"><strong>Không tải được hình ảnh sản phẩm</strong><span>Vui lòng tải lại trang hoặc liên hệ quản trị viên.</span></div>';
                    }
                });
                image.addEventListener('load', fitCanvas);
                if (image.complete && image.naturalWidth) fitCanvas();
            });
            if (state.locked) return;

            canvas.addEventListener('click', async (event) => {
                const marker = event.target.closest('.sqc-canvas-marker');
                const message = document.querySelector('#kiosk_message');

                if (marker) {
                    event.preventDefault();
                    const checkId = Number(marker.dataset.markerCheckId);
                    const pointIndex = Number(marker.dataset.markerIndex);
                    const check = checkById(checkId);
                    if (!check || !Array.isArray(check.location_points)) return;
                    const points = check.location_points.filter((_, index) => index !== pointIndex);
                    try {
                        await answerCheck(checkId, points.length > 0, points, message);
                        if (!points.length && Number(state.activeCheckId) === checkId) state.activeCheckId = null;
                        await refreshInspection(true);
                    } catch (error) {
                        message.textContent = error.message;
                    }
                    return;
                }

                const activeId = Number(state.activeCheckId);
                if (!activeId) {
                    message.textContent = 'Hãy chọn một lỗi ở bên trái trước khi bấm lên hình chiếc áo.';
                    return;
                }
                const check = checkById(activeId);
                if (!check) return;

                const frame = event.target.closest('.sqc-canvas-frame');
                const image = frame?.querySelector('.product_image_side');
                if (!frame || !image) return;
                const rect = image.getBoundingClientRect();
                const x = ((event.clientX - rect.left) / rect.width) * 100;
                const y = ((event.clientY - rect.top) / rect.height) * 100;
                if (x < 0 || x > 100 || y < 0 || y > 100) return;
                const side = frame.dataset.canvasSide === 'back' ? 'back' : 'front';

                const points = Array.isArray(check.location_points) ? [...check.location_points] : [];
                points.push({x: Number(x.toFixed(4)), y: Number(y.toFixed(4)), side});
                try {
                    await answerCheck(activeId, true, points, message);
                    await refreshInspection(true);
                } catch (error) {
                    message.textContent = error.message;
                }
            });
        }

        // Ảnh sản phẩm luôn được phóng to vừa khít vùng canvas bên phải (cả chiều
        // rộng lẫn chiều cao), giữ NGUYÊN tỷ lệ gốc. Khung ôm sát ảnh nên dấu X
        // (toạ độ %) luôn khớp với ảnh.
        function fitCanvas() {
            const canvas = document.querySelector('#product_canvas');
            if (!canvas) return;
            const sides = canvas.querySelectorAll('.sqc-canvas-side');
            const availableW = Math.max(0, canvas.clientWidth - 12);
            // Không còn tiêu đề "MẶT TRƯỚC/MẶT SAU" nên chỉ cần trừ phần
            // padding của canvas (giống availableW), không cần chừa chỗ
            // cho dòng chữ (trước đây trừ 42px cho title + margin).
            const availableH = Math.max(0, canvas.clientHeight - 12);
            if (!availableW || !availableH) return;
            const gap = sides.length > 1 ? 16 : 0;
            const sideW = sides.length > 1 ? Math.max(0, (availableW - gap) / 2) : availableW;
            sides.forEach((side) => {
                const frame = side.querySelector('.sqc-canvas-frame');
                const image = side.querySelector('.product_image_side');
                if (!frame || !image || !image.naturalWidth || !image.naturalHeight) return;
                const scale = Math.min(sideW / image.naturalWidth, availableH / image.naturalHeight);
                frame.style.width = `${Math.max(1, Math.floor(image.naturalWidth * scale))}px`;
                frame.style.height = `${Math.max(1, Math.floor(image.naturalHeight * scale))}px`;
                frame.classList.add('is-fitted');
                side.style.width = `${sideW}px`;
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
            let rfid = input?.value.trim();

            try {
                state.busy = true;
                if (message) message.textContent = rfid ? 'Đang xử lý mã RFID...' : 'Đang quét RFID từ đầu đọc...';
                if (!rfid) {
                    try {
                        rfid = await readRfidFromHardware();
                    } catch (hardwareError) {
                        // Gateway không khả dụng -> giữ chế độ mô phỏng thủ công.
                        rfid = await showKioskModal({
                            title: 'QUÉT RFID SẢN PHẨM',
                            message: `${hardwareError.message}\n\nBạn có muốn nhập mã RFID để mô phỏng không?`,
                            input: true,
                            okText: 'Xác nhận',
                            cancelText: 'Hủy',
                            placeholder: 'Mã RFID sản phẩm',
                        });
                        if (!rfid) return;
                    }
                }
                if (message) message.textContent = `Đã nhận RFID: ${rfid}. Đang xử lý...`;
                const payload = await post(api(`/rfid/${encodeURIComponent(deviceUid)}`), {
                    rfid,
                });
                if (payload.mode === 'start') {
                    state.inspection = payload.inspection;
                    state.previousResult = payload.previous_result || null;
                    // RFID -> stock.lot -> product is the source of truth.
                    // Do not keep showing the kiosk-plan fallback variant.
                    if (payload.inspection?.product) {
                        state.context = state.context || {};
                        const currentTemplateId = state.context.product?.template_id || false;
                        state.context.product = {
                            template_id: currentTemplateId,
                            template_name: state.context.product?.template_name || payload.inspection.product.name,
                            variant_id: payload.inspection.product.id,
                            variant_name: payload.inspection.product.name,
                            sku: payload.inspection.product.sku || state.context.product?.sku || '',
                        };
                    }
                    state.locked = false;
                    state.activeCheckId = null;
                    if (input) input.value = '';
                    renderInspectionScreen(payload.message);
                } else if (payload.mode === 'confirm_duration') {
                    const seconds = Number(payload.duration_seconds || 0);
                    const min = Number(payload.min_seconds || 30);
                    const confirmed = await showKioskModal({
                        title: 'CẢNH BÁO THỜI GIAN KCS',
                        message: `Bạn chỉ mới KCS sản phẩm này trong vòng ${seconds} giây. Thời gian tối thiểu là ${min} giây.\n\nBạn có chắc chắn muốn xác nhận và lưu kết quả không?`,
                        okText: 'Xác nhận lưu',
                        cancelText: 'Tiếp tục KCS',
                    });
                    if (confirmed) {
                        if (message) message.textContent = 'Đang xác nhận kết quả KCS...';
                        const saved = await post(api(`/rfid/${encodeURIComponent(deviceUid)}`), {
                            rfid,
                            confirm_short_duration: true,
                        });
                        if (saved.mode === 'saved') {
                            await returnToReadyScreen(saved.message, saved.result);
                        }
                    } else if (message) {
                        message.textContent = 'Đã hủy xác nhận. Vui lòng tiếp tục kiểm tra rồi quét RFID lần 2 khi hoàn tất.';
                    }
                } else if (payload.mode === 'saved') {
                    await returnToReadyScreen(payload.message, payload.result);
                }
            } catch (error) {
                if (message) message.textContent = error.message;
            } finally {
                state.busy = false;
                if (input) {
                    input.value = '';
                    input.focus();
                }
            }
        }

        async function returnToReadyScreen(message = '', result = null) {
            state.inspection = null;
            state.locked = true;
            state.activeCheckId = null;
            state.previousResult = null;
            await loadContext();
            renderInspectionScreen(result
                ? `${message || 'Đã lưu KCS thành công.'} Sẵn sàng quét sản phẩm tiếp theo.`
                : message);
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
            if (state.context && !state.context.kcs_min_seconds) state.context.kcs_min_seconds = 30;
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
                connectRfidGateway();
                if (payload.locked === false) {
                    await refreshInspection(false);
                } else {
                    state.inspection = null;
                    state.locked = true;
                    state.previousResult = null;
                }
                renderInspectionScreen();
            } catch (error) {
                root.innerHTML = `<section class="sqc-kiosk-error"><h2>Không thể tải KCS</h2><p>${esc(error.message)}</p><button id="reload" class="sqc-kiosk-primary">Thử lại</button></section>`;
                document.querySelector('#reload').onclick = () => window.location.reload();
            }
        }

        window.addEventListener('resize', fitCanvas);
        start();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKiosk, {once: true});
    } else {
        initKiosk();
    }
}());