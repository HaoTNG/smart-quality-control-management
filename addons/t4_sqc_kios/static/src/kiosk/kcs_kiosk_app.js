(function () {
    'use strict';

    const HEARTBEAT_INTERVAL_MS = 15 * 1000;

    function initKiosk() {
        const root = document.querySelector('#sqc_kiosk_root');
        if (!root) return;

        const state = {
            employee: null,
            context: null,
            inspection: null,
            locked: true,
            busy: false,
            activeCheckId: null,
            previousResult: null,
            lastScannedRfid: '',
            historyOpen: false,
            historyAnimate: false,
            history: {loading: false, results: [], error: ''},
            // Bộ đếm giây KCS: {elapsed (giây tại lúc đồng bộ), syncedAt (performance.now()), minSeconds}
            timer: null,
        };

        const apiClient = window.SqcKioskApiClient
            ? window.SqcKioskApiClient(root)
            : null;

        const esc = (value) => String(value ?? '')
            .replace(/&/g, '&amp;')
            .replace(/</g, '&lt;')
            .replace(/>/g, '&gt;')
            .replace(/"/g, '&quot;')
            .replace(/'/g, '&#039;');

        // Phiên bị backend thu hồi (hết hạn / bị thay / bị buộc đăng xuất):
        // quay về màn hình đăng nhập và không bao giờ resolve, để caller
        // không tiếp tục render/ghi thông báo lên màn hình đã bị thay.
        const handleSessionExpired = (payload) => {
            resetToLogin(payload.error || 'Phiên đăng nhập đã hết hạn. Vui lòng đăng nhập lại.');
            return new Promise(() => {});
        };

        const post = async (url, body = {}) => {
            const operation = url.endsWith('/login') ? 'login'
                : url.endsWith('/logout') ? 'logout'
                : url.endsWith('/inspection/start') ? 'inspectionStart'
                : url.endsWith('/inspection/finish') ? 'inspectionFinish'
                : '';
            const result = apiClient && url.startsWith('/api/kcs-kiosk')
                ? await apiClient.post(url.slice('/api/kcs-kiosk'.length), body, operation)
                : {response: await fetch(url, {
                    method: 'POST',
                    credentials: 'same-origin',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify(body),
                })};
            const response = result.response;
            let payload = result.payload;
            if (!payload) {
                const rawText = await response.text();
                try { payload = rawText ? JSON.parse(rawText) : {}; } catch (_) { payload = {}; }
            }
            if (payload.code === 'device_unavailable') {
                window.location.assign('/sqc-kiosk');
                return new Promise(() => {});
            }
            if (payload.code === 'terminal_required') {
                window.location.assign('/sqc-kiosk/connect');
                return new Promise(() => {});
            }
            if (payload.code === 'session_expired') return handleSessionExpired(payload);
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
            const result = apiClient && url.startsWith('/api/kcs-kiosk')
                ? await apiClient.get(url.slice('/api/kcs-kiosk'.length))
                : {response: await fetch(url, {credentials: 'same-origin'})};
            const response = result.response;
            const payload = result.payload || await response.json().catch(() => ({}));
            if (payload.code === 'device_unavailable') {
                window.location.assign('/sqc-kiosk');
                return new Promise(() => {});
            }
            if (payload.code === 'terminal_required') {
                window.location.assign('/sqc-kiosk/connect');
                return new Promise(() => {});
            }
            if (payload.code === 'session_expired') return handleSessionExpired(payload);
            if (!response.ok || payload.error) {
                throw new Error(payload.error || 'Không thể tải dữ liệu.');
            }
            return payload;
        };

        // Backend vẫn kiểm cookie terminal phải thuộc đúng UUID này.
        const deviceUid = root.dataset.deviceUid || '';
        const api = (path, query = '') => `/api/kcs-kiosk${path}/${encodeURIComponent(deviceUid)}${query}`;
        // Nhớ tên + UUID máy (không phải bí mật): mất cookie terminal thì trang
        // /sqc-kiosk/connect tự điền tên máy vào form "Gửi yêu cầu cấp lại".
        try {
            window.localStorage.setItem('sqc_kiosk_device', JSON.stringify({
                uid: deviceUid, name: root.dataset.deviceName || '',
            }));
        } catch (_error) { /* localStorage bị chặn: người dùng tự nhập tên máy */ }

        // ------------------------------------------------------------
        // Chống "double touch" trên màn hình cảm ứng.
        // Nguyên nhân: sau khi ngón tay rời màn hình (touchend), một số
        // trình duyệt/driver màn hình cảm ứng vẫn tự phát sinh thêm một
        // sự kiện "click" tương thích chuột (~ngay sau đó) để giữ tương
        // thích với các trang không xử lý touch. Nếu ta xử lý click đó
        // như một lượt bấm mới, một lần chạm sẽ bị tính thành 2 lần
        // (thêm 2 dấu X, tick rồi tự untick lại...). Cách xử lý:
        //   1) Xử lý ngay ở touchend + preventDefault() để chặn click
        //      "ma" phát sinh theo sau.
        //   2) Phòng hờ trường hợp trình duyệt vẫn phát sinh click đó,
        //      dùng một mốc thời gian để bỏ qua bất kỳ lượt bấm nào đến
        //      quá gần lượt vừa xử lý (ví dụ < 400ms) trên cùng phần tử.
        function tapPoint(event) {
            const touch = event.changedTouches && event.changedTouches[0];
            return touch
                ? {clientX: touch.clientX, clientY: touch.clientY}
                : {clientX: event.clientX, clientY: event.clientY};
        }

        function addTapListener(el, handler) {
            const GUARD_MS = 400;
            let lastHandledAt = 0;
            const run = (event) => {
                const now = Date.now();
                if (now - lastHandledAt < GUARD_MS) return;
                lastHandledAt = now;
                handler(event, tapPoint(event));
            };
            el.addEventListener('touchend', (event) => {
                event.preventDefault();
                run(event);
            }, {passive: false});
            el.addEventListener('click', run);
        }

        function shell(body, actions = '') {
            // Header chỉ hiển thị mã SKU (không còn tên/variant sản phẩm).
            const sku = state.employee ? (state.context?.product?.sku || '') : '';
            root.innerHTML = `
                <main class="sqc-kiosk-app">
                    <header class="sqc-kiosk-header">
                        <div class="sqc-kiosk-brand">
                            <span class="sqc-kiosk-eyebrow">SQC KCS</span>
                        </div>
                        <div class="sqc-kiosk-header-right">
                            ${sku ? `<div class="sqc-kiosk-sku" title="Mã SKU sản phẩm"><span>SKU</span><b>${esc(sku)}</b></div>` : ''}
                            <div class="sqc-kiosk-header-actions">${actions}</div>
                        </div>
                    </header>
                    ${body}
                </main>`;
        }

        const HISTORY_ICON = `
            <svg viewBox="0 0 24 24" width="30" height="30" fill="none" stroke="currentColor"
                 stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                <path d="M3 12a9 9 0 1 0 3-6.7"/>
                <path d="M3 4v5h5"/>
                <path d="M12 7v5l3 2"/>
            </svg>`;

        function headerActions() {
            const canViewHistory = !!(state.inspection && !state.locked);
            const attrs = canViewHistory
                ? 'title="Lịch sử KCS"'
                : 'disabled title="Quét RFID sản phẩm để xem lịch sử KCS"';
            return `
                <button id="history_btn" type="button" aria-label="Lịch sử KCS"
                        class="sqc-kiosk-icon-btn ${state.historyOpen ? 'is-active' : ''}" ${attrs}>${HISTORY_ICON}</button>
                ${userMenuHtml()}`;
        }

        // Vòng tròn avatar (ảnh nhân viên trong module Employees của Odoo) ở góc
        // phải ngoài cùng. Bấm vào để mở dropdown, trong đó có nút Đăng xuất.
        function userMenuHtml() {
            const employee = state.employee;
            if (!employee) return '';
            const initial = String(employee.name || '?').trim().charAt(0).toUpperCase() || '?';
            const face = employee.avatar
                ? `<img src="${esc(employee.avatar)}" alt="" draggable="false"/>`
                : `<span>${esc(initial)}</span>`;
            return `
                <div class="sqc-kiosk-user">
                    <button id="user_menu_btn" type="button" class="sqc-kiosk-avatar-btn"
                            aria-haspopup="menu" aria-expanded="false"
                            aria-label="Tài khoản" title="${esc(employee.name || '')}">${face}</button>
                    <div id="user_menu_dropdown" class="sqc-kiosk-user-dropdown" role="menu" hidden>
                        <div class="sqc-kiosk-user-name">${esc(employee.name || '')}</div>
                        <button id="logout" type="button" role="menuitem" class="sqc-kiosk-user-logout">Đăng xuất</button>
                    </div>
                </div>`;
        }

        function setUserMenu(open) {
            const button = document.querySelector('#user_menu_btn');
            const dropdown = document.querySelector('#user_menu_dropdown');
            if (!button || !dropdown) return;
            dropdown.hidden = !open;
            button.setAttribute('aria-expanded', open ? 'true' : 'false');
        }

        function bindUserMenu() {
            document.querySelector('#user_menu_btn')?.addEventListener('click', (event) => {
                event.stopPropagation();
                const dropdown = document.querySelector('#user_menu_dropdown');
                setUserMenu(!!dropdown?.hidden);
            });
        }

        // ------------------------------------------------------------
        // Bộ đếm giây KCS (từ lúc quét RFID lần 1). Mốc thời gian lấy từ
        // server (elapsed_seconds) nên không lệch nếu đồng hồ tablet sai;
        // sau đó tự chạy bằng performance.now().
        function formatDuration(totalSeconds) {
            const total = Math.max(0, Math.floor(totalSeconds));
            const pad = (n) => String(n).padStart(2, '0');
            return `${pad(Math.floor(total / 3600))}:${pad(Math.floor((total % 3600) / 60))}:${pad(total % 60)}`;
        }

        function syncKcsTimer(inspection) {
            if (!inspection || inspection.elapsed_seconds === undefined) {
                state.timer = null;
                return;
            }
            const minSeconds = Number(inspection.min_seconds ?? state.context?.kcs_min_seconds ?? 30) || 0;
            state.timer = {
                elapsed: Number(inspection.elapsed_seconds) || 0,
                syncedAt: performance.now(),
                minSeconds,
            };
        }

        function clearKcsTimer() {
            state.timer = null;
        }

        function kcsTimerHtml() {
            return `
                <div id="kcs_timer" class="sqc-kiosk-kcs-timer is-waiting" title="Thời gian KCS tính từ lúc quét RFID lần 1">
                    <span class="sqc-kiosk-kcs-timer-label">Thời gian</span>
                    <b id="kcs_timer_value">00:00:00</b>
                    <span id="kcs_timer_hint" class="sqc-kiosk-kcs-timer-hint"></span>
                </div>`;
        }

        function updateKcsTimer() {
            const box = document.querySelector('#kcs_timer');
            if (!box || !state.timer) return;
            const {elapsed, syncedAt, minSeconds} = state.timer;
            const seconds = elapsed + (performance.now() - syncedAt) / 1000;
            const reached = seconds >= minSeconds;
            box.classList.toggle('is-reached', reached);
            box.classList.toggle('is-waiting', !reached);
            const value = box.querySelector('#kcs_timer_value');
            const hint = box.querySelector('#kcs_timer_hint');
            if (value) value.textContent = formatDuration(seconds);
            if (hint) {
                hint.textContent = reached
                    ? 'Đã đủ thời gian tối thiểu'
                    : `Còn ${Math.ceil(minSeconds - seconds)}s (tối thiểu ${minSeconds}s)`;
            }
        }

        function resetHistory() {
            state.historyOpen = false;
            state.historyAnimate = false;
            state.history = {loading: false, results: [], error: ''};
        }

        function bindHistoryButton() {
            document.querySelector('#history_btn')?.addEventListener('click', () => {
                if (!state.inspection || state.locked) return;
                if (state.historyOpen) closeHistory(); else openHistory();
            });
            document.querySelector('#history_exit')?.addEventListener('click', closeHistory);
        }

        function closeHistory() {
            resetHistory();
            renderInspectionScreen(document.querySelector('#kiosk_message')?.textContent || '');
        }

        // Bấm biểu tượng đồng hồ: lịch sử "xả xuống" ở khung bên trái (thay cho
        // danh sách lỗi), hình áo bên phải giữ nguyên.
        async function openHistory() {
            const serial = state.inspection?.serial_number || '';
            state.historyOpen = true;
            state.historyAnimate = true;
            state.history = {loading: true, results: [], error: ''};
            renderInspectionScreen(document.querySelector('#kiosk_message')?.textContent || '');
            try {
                const payload = await get(api('/history', `?q=${encodeURIComponent(serial)}`));
                // Server trả mới -> cũ; hiển thị KCS Lần 1 (cũ nhất) -> Lần N (mới nhất).
                const results = [...(payload.results || [])].reverse();
                state.history = {loading: false, results, error: ''};
            } catch (error) {
                state.history = {loading: false, results: [], error: error.message};
            }
            if (state.historyOpen) {
                state.historyAnimate = false;
                renderInspectionScreen(document.querySelector('#kiosk_message')?.textContent || '');
            }
        }

        // Gộp các lỗi cùng tên và cộng số lượng: "Chỉ thừa: 4".
        function historyDefectRows(item) {
            const counts = new Map();
            (item.defects || [])
                .filter((defect) => defect.is_defect !== false)
                .forEach((defect) => {
                    const name = defect.name || 'Lỗi';
                    counts.set(name, (counts.get(name) || 0) + (Number(defect.quantity) || 1));
                });
            return [...counts.entries()];
        }

        function renderHistoryPanel() {
            const {loading, results, error} = state.history;
            let body;
            if (loading) {
                body = '<div class="sqc-kiosk-muted sqc-kiosk-history-empty">Đang tải...</div>';
            } else if (error) {
                body = `<div class="sqc-kiosk-muted sqc-kiosk-history-empty">${esc(error)}</div>`;
            } else if (!results.length) {
                body = '<div class="sqc-kiosk-muted sqc-kiosk-history-empty">Chưa có lịch sử KCS cho sản phẩm này.</div>';
            } else {
                body = results.map((item, index) => {
                    const rows = historyDefectRows(item);
                    return `
                        <article class="sqc-kiosk-history-card ${['fail', 'unrepairable'].includes(item.overall_result) ? 'is-fail' : 'is-pass'}">
                            <div class="sqc-kiosk-history-card-top">
                                <span class="sqc-kiosk-history-pill">KCS Lần ${index + 1}</span>
                                <span class="sqc-kiosk-history-time">${esc(dateText(item.inspect_time))}</span>
                            </div>
                            <div class="sqc-kiosk-history-lines">
                                ${rows.length
                                    ? rows.map(([name, qty]) => `<div>${esc(name)}: <b>${esc(qty)}</b></div>`).join('')
                                    : '<div class="sqc-kiosk-muted">Không ghi nhận lỗi</div>'}
                            </div>
                        </article>`;
                }).join('');
            }
            return `
                <section class="sqc-kiosk-checklist-panel sqc-kiosk-history-panel ${state.historyAnimate ? 'is-opening' : ''}">
                    <div class="sqc-kiosk-panel-heading">
                        <div class="sqc-kiosk-panel-title">LỊCH SỬ LỖI</div>
                        <button id="history_exit" type="button" class="sqc-kiosk-history-exit">Thoát</button>
                    </div>
                    <div class="sqc-kiosk-checklist-body sqc-kiosk-history-cards">${body}</div>
                </section>`;
        }

        function resetToLogin(message = '') {
            document.querySelector('#sqc_kiosk_modal')?.remove();
            state.employee = null;
            state.context = null;
            state.inspection = null;
            state.locked = true;
            state.busy = false;
            state.activeCheckId = null;
            state.previousResult = null;
            state.lastScannedRfid = '';
            clearKcsTimer();
            resetHistory();
            renderLogin(message);
        }

        function bindLogout() {
            document.querySelector('#logout')?.addEventListener('click', async () => {
                try {
                    await post(api('/logout'));
                } finally {
                    resetToLogin();
                }
            });
        }

        function dateText(value) {
            if (!value) return '-';
            return String(value).replace('T', ' ').replace('Z', '');
        }

        function renderPending() {
            shell(`
                <section class="sqc-kiosk-error">
                    <h2>Đang chờ quản trị viên cấu hình</h2>
                    <p>Thiết bị đã đăng ký nhưng chưa được cấu hình Nhà xưởng/Chuyền/Kế hoạch KCS.</p>
                    <button id="reload" class="sqc-kiosk-primary">Tải lại</button>
                </section>`);
            document.querySelector('#reload').onclick = () => window.location.reload();
        }

        function renderLogin(notice = '') {
            shell(`
                <section class="sqc-kiosk-card sqc-kiosk-login-card">
                    <div class="sqc-kiosk-login-title">NHÂN VIÊN KCS LOGIN</div>
                    <label>Mã nhân viên</label>
                    <input id="employee_code" autocomplete="username" autofocus inputmode="numeric" maxlength="10" placeholder="Mã nhân viên"/>
                    <label>Mật khẩu</label>
                    <input id="password" type="password" autocomplete="current-password" inputmode="numeric" maxlength="6" placeholder="PIN 6 số"/>
                    <button id="login" class="sqc-kiosk-primary sqc-kiosk-big-button">ĐĂNG NHẬP</button>
                    <div id="login_msg" class="sqc-kiosk-message">${esc(notice)}</div>
                </section>`);
            const submit = async () => {
                const message = document.querySelector('#login_msg');
                try {
                    message.textContent = 'Đang đăng nhập...';
                    const payload = await post(api('/login'), {
                        code: document.querySelector('#employee_code').value.trim(),
                        password: document.querySelector('#password').value.trim(),
                    });
                    state.employee = payload.employee;
                    state.context = payload.context;
                    state.inspection = null;
                    state.locked = true;
                    state.activeCheckId = null;
                    state.previousResult = null;
                    clearKcsTimer();
                    resetHistory();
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

        // Route ảnh ưu tiên tài liệu của inspection đang chạy (có thể là tài
        // liệu riêng của variant đã quét), nên thêm id inspection vào URL để
        // trình duyệt không trả nhầm ảnh cache của tài liệu theo kế hoạch.
        function documentImageUrls() {
            const doc = state.context?.document || state.context?.documents?.[0] || {};
            const suffix = state.inspection ? `&inspection=${state.inspection.id}` : '';
            const withSuffix = (url) => (url ? `${url}${suffix}` : '');
            return {
                front: withSuffix(doc.image_url_front || doc.image_url || ''),
                back: withSuffix(doc.image_url_back || ''),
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

        // Modal chọn lỗi khi nhân viên bấm lên áo TRƯỚC khi tick chọn lỗi bên
        // trái. Cho phép làm theo thứ tự bất kỳ: chọn lỗi rồi bấm vị trí (như
        // cũ), HOẶC bấm vị trí trước rồi chọn lỗi ở đây — dấu X vẫn luôn được
        // gắn với đúng 1 lỗi cụ thể để màn Repair biết chính xác cần sửa gì.
        function showCheckPickerModal(checks) {
            return new Promise((resolve) => {
                document.querySelector('#sqc_kiosk_modal')?.remove();
                const groups = groupedChecks(checks);
                document.body.insertAdjacentHTML('beforeend', `
                    <div id="sqc_kiosk_modal" class="sqc-kiosk-modal-backdrop">
                        <div class="sqc-kiosk-modal sqc-kiosk-picker-modal" role="dialog" aria-modal="true">
                            <div class="sqc-kiosk-modal-title">CHỌN LỖI CHO VỊ TRÍ NÀY</div>
                            <div class="sqc-kiosk-modal-message">Bạn vừa bấm một vị trí trên áo. Hãy chọn lỗi tương ứng với vị trí đó.</div>
                            <div class="sqc-kiosk-picker-list">
                                ${groups.map((group) => `
                                    <div class="sqc-kiosk-picker-group">
                                        <div class="sqc-kiosk-picker-group-title">${esc(group.name)}</div>
                                        ${group.checks.map((check) => `
                                            <button type="button" class="sqc-kiosk-picker-item" data-picker-check-id="${esc(check.id || '')}">
                                                ${esc(check.defect?.name || check.name || 'Lỗi')}
                                            </button>`).join('')}
                                    </div>`).join('')}
                            </div>
                            <div class="sqc-kiosk-modal-actions">
                                <button id="sqc_picker_cancel" class="sqc-kiosk-modal-secondary">Huỷ</button>
                            </div>
                        </div>
                    </div>`);
                const modal = document.querySelector('#sqc_kiosk_modal');
                const finish = (value) => { modal?.remove(); resolve(value); };
                modal.querySelectorAll('[data-picker-check-id]').forEach((button) => {
                    button.addEventListener('click', () => finish(Number(button.dataset.pickerCheckId)));
                });
                document.querySelector('#sqc_picker_cancel').onclick = () => finish(null);
                modal.addEventListener('click', (event) => {
                    if (event.target === modal) finish(null);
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

        // Hiển thị TẤT CẢ vị trí của tất cả lỗi đã được ghi nhận.
        // activeCheckId chỉ quyết định lỗi nào sẽ nhận vị trí mới; nó KHÔNG
        // được dùng để ẩn marker của các lỗi khác.
        //
        // Mỗi marker vẫn giữ checkId + index, nên khi bấm vào marker ta có thể
        // xác định chính xác vị trí đó thuộc lỗi nào và xoá đúng vị trí đó mà
        // không ảnh hưởng đến các lỗi/marker còn lại.
        function markerData() {
            return currentChecks().flatMap((check) => checkPoints(check).map((point) => ({
                checkId: check.id,
                defectName: check.defect?.name || check.name || 'Lỗi',
                x: point.x,
                y: point.y,
                index: point.index,
                side: point.side,
            })));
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
            const statusText = 'Kiểm tra KCS';
            const selectedCheck = checks.find((check) => Number(check.id) === Number(state.activeCheckId));
            const previous = state.previousResult;
            const previousDefects = previous?.defects || [];

            shell(`
                <section class="sqc-kiosk-workspace ${locked ? 'is-locked' : 'is-unlocked'}">
                    <div class="sqc-kiosk-workspace-top">
                        <div class="sqc-kiosk-process-title">
                            <span>${esc(statusText)}</span>
                        </div>
                        ${locked ? '' : kcsTimerHtml()}
                        <div class="sqc-kiosk-rfid-box">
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
                        ${state.historyOpen && !locked ? renderHistoryPanel() : `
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
                                                <div class="sqc-kiosk-check-row ${(failed || active) ? 'is-checked' : ''} ${active ? 'is-active' : ''} ${saved ? 'is-saved' : ''} ${locked ? 'disabled' : ''}"
                                                     data-check-row="${esc(check.id || '')}">
                                                    <input type="checkbox"
                                                           tabindex="-1"
                                                           data-check-id="${esc(check.id || '')}"
                                                           ${(failed || active) ? 'checked' : ''}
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
                                        : 'Chọn một lỗi bên trái, hoặc bấm thẳng lên áo rồi chọn lỗi sau.'}
                                </div>
                            </div>
                        </section>`}

                        <aside class="sqc-kiosk-shirt-panel">
                            <div class="sqc-kiosk-panel-heading">
                                <div class="sqc-kiosk-panel-title">VỊ TRÍ KIỂM TRA</div>
                                <span>${selectedCheck
                                    ? `Bấm lên áo để đánh dấu: <b>${esc(selectedCheck.defect?.name || 'Lỗi')}</b>`
                                    : 'Bấm lên áo để đánh dấu vị trí lỗi (chọn lỗi trước hoặc sau đều được)'}</span>
                            </div>
                            ${renderProductCanvas()}
                        </aside>
                    </div>

                    <div class="sqc-kiosk-workspace-footer">
                        <div id="kiosk_message" class="sqc-kiosk-message">${esc(message)}</div>
                    </div>
                </section>`, headerActions());

            state.historyAnimate = false;
            bindLogout();
            bindUserMenu();
            bindHistoryButton();
            bindChecks();
            bindCanvas();
            const rfidButton = document.querySelector('#rfid_button');
            rfidButton.onclick = () => handleRfid();
            updateKcsTimer();
        }

        function checkById(id) {
            return currentChecks().find((check) => Number(check.id) === Number(id));
        }

        // Bấm 1 lần vào dòng lỗi (bất kỳ chỗ nào trên dòng, kể cả ô vuông) sẽ:
        // - Nếu lỗi này đang TẮT: bật lên NGAY (ô vuông tích luôn) và bắt đầu
        //   ghi nhận vị trí trên áo — không cần bấm thêm lần 2.
        // - Nếu lỗi này đang BẬT (đã tích/đang active): bấm lại để TẮT — coi
        //   như xác nhận lỗi đã hết, xoá các vị trí đã đánh dấu.
        // Bấm 1 lần vào dòng lỗi:
        // - Nếu dòng này CHƯA active (kể cả đã tích hay chưa tích): chuyển
        //   sang chọn dòng này để xem/tiếp tục đánh dấu — KHÔNG xoá gì cả,
        //   dù dòng đó đã có sẵn vị trí từ trước.
        // - Nếu dòng này ĐANG active (đang được chọn): bấm lại để TẮT hẳn —
        //   coi như xác nhận lỗi đã hết, xoá các vị trí đã đánh dấu.
        function toggleCheckRow(checkId) {
            const check = checkById(checkId);
            if (!check || state.locked) return;
            const isActive = Number(state.activeCheckId) === Number(checkId);
            if (isActive) {
                deactivateCheck(checkId);
            } else {
                activateCheck(checkId);
            }
        }

        // Chọn một lỗi để ghi nhận vị trí. Lỗi đang chọn trước đó vẫn giữ
        // nguyên trạng thái và các dấu X trên canvas; chỉ đổi lỗi nhận vị trí
        // mới thành activeCheckId.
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

        // Bỏ tích một lỗi = xác nhận lỗi này đã hết / không còn ghi nhận vị trí.
        async function deactivateCheck(checkId) {
            if (state.busy || !state.inspection) return;
            const check = checkById(checkId);
            if (!check) return;
            const message = document.querySelector('#kiosk_message');
            try {
                await answerCheck(checkId, false, [], message);
                if (Number(state.activeCheckId) === Number(checkId)) state.activeCheckId = null;
                await refreshInspection(true);
            } catch (error) {
                message.textContent = error.message;
            }
        }

        function bindChecks() {
            document.querySelectorAll('[data-check-row]').forEach((row) => {
                addTapListener(row, () => {
                    toggleCheckRow(row.dataset.checkRow);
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

            addTapListener(canvas, async (event, point) => {
                const marker = event.target.closest('.sqc-canvas-marker');
                const message = document.querySelector('#kiosk_message');

                if (marker) {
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

                const frame = event.target.closest('.sqc-canvas-frame');
                const image = frame?.querySelector('.product_image_side');
                if (!frame || !image) return;
                const rect = image.getBoundingClientRect();
                const x = ((point.clientX - rect.left) / rect.width) * 100;
                const y = ((point.clientY - rect.top) / rect.height) * 100;
                if (x < 0 || x > 100 || y < 0 || y > 100) return;
                const side = frame.dataset.canvasSide === 'back' ? 'back' : 'front';

                let activeId = Number(state.activeCheckId);
                if (!activeId) {
                    // Bấm lên áo trước khi chọn lỗi bên trái: cho làm luôn,
                    // rồi hỏi ngay lỗi tương ứng với vị trí vừa bấm — không
                    // bắt buộc phải chọn lỗi trước mới cho bấm vị trí.
                    const checks = currentChecks();
                    if (!checks.length) {
                        message.textContent = 'Quy trình KCS chưa có tick box.';
                        return;
                    }
                    const pickedId = await showCheckPickerModal(checks);
                    if (!pickedId) return;
                    activeId = pickedId;
                    state.activeCheckId = pickedId;
                }
                const check = checkById(activeId);
                if (!check) return;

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
                await post(`/api/kcs-kiosk/check/${checkId}`, {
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
            const payload = await get(api('/state'));
            state.employee = {...(state.employee || {}), ...(payload.employee || {})};
            state.inspection = payload.inspection;
            state.locked = !!payload.locked;
            syncKcsTimer(payload.inspection);
            if (render) renderInspectionScreen();
        }

        // Odoo hỏi RFID Gateway vật lý (FastAPI) lấy một EPC. Gateway không
        // khả dụng (vd. đang test không có phần cứng) thì cho nhập mã thủ công.
        async function readRfid(message) {
            try {
                const scan = await post(api('/rfid/scan'), {timeout_seconds: 8});
                const rfid = String(scan.epc || scan.rfid || '').trim().toUpperCase();
                if (!rfid) throw new Error('Đầu đọc RFID không trả về EPC.');
                return rfid;
            } catch (scanError) {
                if (message) message.textContent = '';
                return showKioskModal({
                    title: 'QUÉT RFID SẢN PHẨM',
                    message: `${scanError.message}\n\nBạn có muốn nhập mã RFID thủ công không?`,
                    input: true,
                    okText: 'Xác nhận',
                    cancelText: 'Hủy',
                    placeholder: 'Mã RFID sản phẩm',
                });
            }
        }

        async function handleRfid() {
            if (state.busy) return;

            const message = document.querySelector('#kiosk_message');
            try {
                state.busy = true;
                if (message) message.textContent = 'Đang chờ đầu đọc RFID...';

                const rfid = await readRfid(message);
                if (!rfid) {
                    if (message) message.textContent = '';
                    return;
                }

                state.lastScannedRfid = rfid;
                if (message) message.textContent = `Đã đọc RFID: ${rfid}. Đang tải thông tin sản phẩm...`;

                const payload = await post(api('/rfid'), {rfid});

                if (payload.mode === 'start') {
                    state.inspection = payload.inspection;
                    syncKcsTimer(payload.inspection);
                    state.previousResult = payload.previous_result || null;

                    // RFID -> stock.lot -> product is the source of truth.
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
                    resetHistory();
                    renderInspectionScreen(payload.message);
                } else if (payload.mode === 'confirm_duration') {
                    const seconds = Number(payload.duration_seconds || 0);
                    const min = Number(payload.min_seconds || 30);
                    const confirmed = await showKioskModal({
                        title: 'CẢNH BÁO THỜI GIAN KCS',
                        message: `Bạn chỉ mới KCS sản phẩm này trong vòng ${seconds} giây. Thời gian tối thiểu là ${min} giây.\n\nBạn có chắc chắn muốn xác nhận và lưu kết quả không?`,
                        confirm: true,
                        okText: 'Xác nhận lưu',
                        cancelText: 'Tiếp tục KCS',
                    });
                    if (confirmed) {
                        if (message) message.textContent = 'Đang xác nhận kết quả KCS...';
                        const saved = await post(api('/rfid'), {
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
            }
        }

        async function returnToReadyScreen(message = '', result = null) {
            state.inspection = null;
            state.locked = true;
            state.activeCheckId = null;
            state.previousResult = null;
            state.lastScannedRfid = '';
            clearKcsTimer();
            resetHistory();
            await loadContext();
            renderInspectionScreen(result
                ? `${message || 'Đã lưu KCS thành công.'} Sẵn sàng quét sản phẩm tiếp theo.`
                : message);
        }

        async function loadContext() {
            const payload = await get(api('/context'));
            if (!payload.authenticated) {
                state.context = payload;
                return payload;
            }
            state.employee = {...(state.employee || {}), ...(payload.employee || {})};
            state.context = payload.context;
            state.locked = payload.locked !== false;
            if (state.context && !state.context.kcs_min_seconds) state.context.kcs_min_seconds = 30;
            return payload;
        }

        async function start() {
            try {
                root.innerHTML = '<div class="sqc-kiosk-loading">Đang tải màn hình KCS...</div>';
                if (!deviceUid) throw new Error('Không tìm thấy UUID Kiosk trên trang.');
                const payload = await loadContext();
                if (payload.available === false) {
                    window.location.assign('/sqc-kiosk');
                    return;
                }
                if (payload.pairing_state === 'disabled') throw new Error('Kiosk đang bị vô hiệu hóa.');
                if (payload.pairing_state && payload.pairing_state !== 'ready') return renderPending();
                if (!payload.authenticated) return renderLogin();
                if (payload.locked === false) {
                    await refreshInspection(false);
                } else {
                    state.inspection = null;
                    state.locked = true;
                    state.previousResult = null;
                    clearKcsTimer();
                }
                renderInspectionScreen();
            } catch (error) {
                root.innerHTML = `<section class="sqc-kiosk-error"><h2>Không thể tải KCS</h2><p>${esc(error.message)}</p><button id="reload" class="sqc-kiosk-primary">Thử lại</button></section>`;
                document.querySelector('#reload').onclick = () => window.location.reload();
            }
        }

        window.addEventListener('resize', fitCanvas);
        // Đóng dropdown avatar khi bấm ra ngoài hoặc nhấn Esc.
        document.addEventListener('click', (event) => {
            if (!event.target.closest('.sqc-kiosk-user')) setUserMenu(false);
        });
        document.addEventListener('touchend', (event) => {
            if (!event.target.closest('.sqc-kiosk-user')) setUserMenu(false);
        }, {passive: true});
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape') setUserMenu(false);
        });
        // Bộ đếm giây KCS chạy mỗi 250ms, chỉ cập nhật chữ (không render lại cả màn hình).
        setInterval(updateKcsTimer, 250);
        // Kiểm tra trạng thái thiết bị định kỳ để khóa màn hình nhanh khi quản lý
        // chuyển terminal khỏi trạng thái Đang sử dụng.
        const sendHeartbeat = () => fetch(api('/heartbeat'), {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            credentials: 'same-origin',
            body: '{}',
        }).then(async (response) => {
            const payload = await response.json().catch(() => ({}));
            if (response.status === 401) {
                window.location.assign('/sqc-kiosk/connect');
            } else if (payload.available === false) {
                window.location.assign('/sqc-kiosk');
            }
        }).catch(() => {});
        sendHeartbeat();
        setInterval(sendHeartbeat, HEARTBEAT_INTERVAL_MS);
        // Máy thức dậy / tab hiện lại / có mạng lại: kiểm tra ngay để chặn tức
        // thì nếu trong lúc đó máy bị chuyển Bảo trì / Hỏng / Vô hiệu hóa.
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'visible') sendHeartbeat();
        });
        window.addEventListener('focus', sendHeartbeat);
        window.addEventListener('online', sendHeartbeat);
        window.addEventListener('pageshow', (event) => {
            if (event.persisted) window.location.reload();
        });
        start();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', initKiosk, {once: true});
    } else {
        initKiosk();
    }
}());