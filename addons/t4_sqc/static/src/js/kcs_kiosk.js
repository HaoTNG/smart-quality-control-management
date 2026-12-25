(() => {
    'use strict';

    const root = document.getElementById('t4-sqc-kiosk-root');
    if (!root) {
        return;
    }

    const kioskUuid = root.dataset.kioskUuid;
    const state = {
        loggedIn: false,
        employee: null,
        context: null,
        inspection: null,
        selectedLocation: 'all',
        shirtSide: 'front',
        avatarOpen: false,
        busy: false,
        message: '',
        messageType: 'info',
    };

    // Đồng hồ realtime (giờ hệ thống) + timer đếm thời gian đang kiểm tra.
    let clockHandle = null;
    let inspectionStartedAt = null;

    const escapeHtml = (value) => String(value ?? '')
        .replaceAll('&', '&amp;')
        .replaceAll('<', '&lt;')
        .replaceAll('>', '&gt;')
        .replaceAll('"', '&quot;')
        .replaceAll("'", '&#039;');

    // -------------------------------------------------------------
    // Icon set (inline SVG, currentColor để ăn theo màu chữ/nút cha)
    // -------------------------------------------------------------
    const icons = {
        history: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                        stroke-linecap="round" stroke-linejoin="round">
            <path d="M3 3v5h5"/>
            <path d="M3.05 13A9 9 0 1 0 6 5.3L3 8"/>
            <path d="M12 7v5l3 3"/>
        </svg>`,
        user: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                    stroke-linecap="round" stroke-linejoin="round">
            <circle cx="12" cy="8" r="4"/>
            <path d="M4 20c0-3.6 3.6-6 8-6s8 2.4 8 6"/>
        </svg>`,
        check: `<svg viewBox="0 0 24 24" fill="none" stroke="#fff" stroke-width="3"
                     stroke-linecap="round" stroke-linejoin="round">
            <path d="M4 12.5l5 5L20 6.5"/>
        </svg>`,
        chevronRight: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4"
                             stroke-linecap="round" stroke-linejoin="round">
            <path d="M9 5l7 7-7 7"/>
        </svg>`,
        rfid: `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                    stroke-linecap="round" stroke-linejoin="round">
            <path d="M4.9 4.9a13 13 0 0 1 18.2 0"/>
            <path d="M7.8 7.8a9 9 0 0 1 12.4 0"/>
            <path d="M10.6 10.6a5 5 0 0 1 6.8 0"/>
            <circle cx="14" cy="17" r="1.6" fill="currentColor" stroke="none"/>
        </svg>`,
    };

    function logoMark() {
        // Badge tròn trừu tượng — không dùng logo/quốc kỳ có thật.
        return `
            <svg class="t4-sqc-logo-mark" viewBox="0 0 40 40" xmlns="http://www.w3.org/2000/svg">
                <circle cx="20" cy="20" r="20" fill="#16233F"/>
                <path d="M20 20 L20 0 A20 20 0 0 1 37.3 10 Z" fill="#F2A340"/>
                <path d="M20 20 L37.3 10 A20 20 0 0 1 37.3 30 Z" fill="#4B8BF5"/>
                <path d="M20 20 L37.3 30 A20 20 0 0 1 2.7 30 Z" fill="#E3E5EA"/>
                <path d="M20 20 L2.7 30 A20 20 0 0 1 2.7 10 Z" fill="#D64545"/>
                <path d="M20 20 L2.7 10 A20 20 0 0 1 20 0 Z" fill="#2E9E5B"/>
                <circle cx="20" cy="20" r="7" fill="#fff"/>
            </svg>
        `;
    }

    async function api(url, payload = {}) {
        const response = await fetch(url, {
            method: 'POST',
            credentials: 'same-origin',
            headers: {
                'Content-Type': 'application/json',
                'X-Requested-With': 'XMLHttpRequest',
            },
            body: JSON.stringify(payload),
        });

        let data = {};
        try {
            data = await response.json();
        } catch {
            throw new Error(`HTTP ${response.status}`);
        }

        if (!response.ok || !data.ok) {
            throw new Error(data.error || `HTTP ${response.status}`);
        }
        return data;
    }

    function setMessage(message, type = 'info') {
        state.message = message;
        state.messageType = type;
        const box = document.querySelector('.t4-sqc-kiosk-message');
        if (box) {
            box.className = `t4-sqc-kiosk-message ${type}`;
            box.textContent = message;
        }
    }

    function render() {
        if (!state.loggedIn) {
            stopClock();
            renderLogin();
            return;
        }
        renderKiosk();
    }

    // -------------------------------------------------------------
    // Đồng hồ header + timer "Thời gian" trong panel danh sách lỗi
    // -------------------------------------------------------------
    function ensureClock() {
        if (clockHandle) return;
        tickClock();
        clockHandle = setInterval(tickClock, 1000);
    }

    function stopClock() {
        if (clockHandle) {
            clearInterval(clockHandle);
            clockHandle = null;
        }
    }

    function tickClock() {
        const now = new Date();
        const timeEl = document.getElementById('kiosk-clock-time');
        if (timeEl) {
            timeEl.textContent = now.toLocaleTimeString('vi-VN', {hour: '2-digit', minute: '2-digit'});
        }
        const timerEl = document.getElementById('kiosk-timer');
        if (timerEl) {
            if (inspectionStartedAt) {
                const diff = Math.max(0, Math.floor((Date.now() - inspectionStartedAt) / 1000));
                const mm = String(Math.floor(diff / 60)).padStart(2, '0');
                const ss = String(diff % 60).padStart(2, '0');
                timerEl.textContent = `${mm}:${ss}`;
            } else {
                timerEl.textContent = '00:00';
            }
        }
    }

    function renderLogin() {
        root.innerHTML = `
            <div class="t4-sqc-login">
                <div class="t4-sqc-login-card">
                    <div class="t4-sqc-brand-row">
                        ${logoMark()}
                        <div class="t4-sqc-brand">SQC KCS</div>
                    </div>
                    <h1>Đăng nhập nhân viên KCS</h1>
                    <label>Mã nhân viên</label>
                    <input id="kiosk-code" type="text" autocomplete="username"
                           placeholder="Nhập mã nhân viên"/>
                    <label>Mật khẩu</label>
                    <input id="kiosk-password" type="password"
                           autocomplete="current-password"
                           placeholder="Nhập mật khẩu"/>
                    <button id="kiosk-login" class="primary">Đăng nhập</button>
                    <div class="t4-sqc-kiosk-message ${state.messageType}">
                        ${escapeHtml(state.message)}
                    </div>
                </div>
            </div>
        `;

        const login = async () => {
            if (state.busy) return;
            const code = document.getElementById('kiosk-code').value.trim();
            const password = document.getElementById('kiosk-password').value;
            state.busy = true;
            setMessage('Đang đăng nhập...', 'info');
            try {
                const data = await api(
                    `/api/kcs-kiosk/login/${encodeURIComponent(kioskUuid)}`,
                    {code, password}
                );
                state.loggedIn = true;
                state.employee = data.employee;
                state.context = data.context;
                state.inspection = null;
                inspectionStartedAt = null;
                state.message = data.message;
                state.messageType = 'info';
                render();
            } catch (error) {
                setMessage(error.message, 'error');
            } finally {
                state.busy = false;
            }
        };

        document.getElementById('kiosk-login').addEventListener('click', login);
        document.getElementById('kiosk-password').addEventListener('keydown', (ev) => {
            if (ev.key === 'Enter') login();
        });
    }

    // -------------------------------------------------------------
    // Header: logo + mã sản phẩm, pill S/N + ngày/giờ, icon lịch sử + avatar
    // -------------------------------------------------------------
    function headerTitle() {
        const product = state.context?.product;
        return product?.sku || product?.variant_name || state.context?.plan?.name || 'SQC KCS';
    }

    function headerSubtitle() {
        const plan = state.context?.plan;
        if (!plan) return '';
        return [plan.factory, plan.line].filter(Boolean).join(' · ');
    }

    function renderHeader() {
        const serial = state.inspection?.serial_number || '—';
        const today = new Date().toLocaleDateString('vi-VN');

        return `
            <header class="t4-sqc-kiosk-header">
                <div class="header-identity">
                    ${logoMark()}
                    <div>
                        <div class="t4-sqc-brand">${escapeHtml(headerTitle())}</div>
                        ${headerSubtitle() ? `<span class="brand-sub">${escapeHtml(headerSubtitle())}</span>` : ''}
                    </div>
                </div>

                <div class="header-meta">
                    <span>Số S/N: ${escapeHtml(serial)}</span>
                    <span class="sep">|</span>
                    <span>Ngày: ${escapeHtml(today)}</span>
                    <span class="time-chip" id="kiosk-clock-time">--:--</span>
                </div>

                <div class="header-actions">
                    <button id="kiosk-history" class="icon-btn" title="Lịch sử KCS">${icons.history}</button>
                    <button id="kiosk-avatar" class="icon-btn avatar-btn" title="Tài khoản">${icons.user}</button>
                    ${state.avatarOpen ? `
                        <div class="avatar-menu">
                            <div class="who-name">${escapeHtml(state.employee?.name || '')}</div>
                            <div class="who-code">${escapeHtml(state.employee?.code || '')}</div>
                            <button id="kiosk-logout" class="ghost">Đăng xuất</button>
                        </div>
                    ` : ''}
                </div>
            </header>
        `;
    }

    function renderKiosk() {
        const locked = !state.inspection;
        const current = state.inspection?.phases?.find(
            phase => phase.id === state.inspection.current_phase_id
        );
        const checks = current?.checks || [];
        const canFinalRfid = !!state.inspection && (
            state.inspection.state === 'done' || current?.state === 'repair'
        );

        root.innerHTML = `
            <div class="t4-sqc-kiosk-shell">
                ${renderHeader()}

                <div class="t4-sqc-kiosk-message ${state.messageType}">
                    ${escapeHtml(state.message)}
                </div>

                <main class="t4-sqc-kiosk-main ${locked ? 'is-locked' : ''}">
                    <section class="t4-sqc-check-panel">
                        <div class="panel-title">
                            <span>Danh sách lỗi</span>
                            <span class="panel-timer">Thời gian: <b id="kiosk-timer">00:00</b></span>
                        </div>
                        ${current ? `<div style="margin-bottom:4px;"><strong style="color:var(--muted);font-size:12.5px;">${escapeHtml(current.phase.name)}</strong></div>` : ''}

                        <div class="location-filter">
                            ${locationButton('all', 'Tất cả')}
                            ${locationButton('collar', 'Cổ áo')}
                            ${locationButton('body', 'Thân áo')}
                            ${locationButton('sleeve_left', 'Tay trái')}
                            ${locationButton('sleeve_right', 'Tay phải')}
                            ${locationButton('bottom', 'Gấu áo')}
                        </div>

                        <div class="check-list">
                            ${renderChecks(checks)}
                        </div>

                        <button id="finish-check"
                                class="finish-button primary"
                                ${locked || !current ? 'disabled' : ''}>
                            Hoàn tất
                        </button>
                    </section>

                    <section class="t4-sqc-shirt-panel">
                        <div class="shirt-scrub"></div>
                        <div class="shirt-side-tag">${state.shirtSide === 'front' ? 'Mặt trước' : 'Mặt sau'}</div>
                        ${renderShirt()}
                        <div class="shirt-help">
                            Bấm vào vị trí trên áo để lọc các lỗi liên quan.
                        </div>
                        <button id="shirt-nav" class="shirt-nav" title="Xem mặt còn lại">
                            ${icons.chevronRight}
                        </button>
                    </section>

                    ${locked ? renderLockOverlay() : ''}
                </main>

                ${!locked ? `
                    <div class="t4-sqc-rfid-finish">
                        <input id="rfid-input" value="${escapeHtml(state.inspection?.serial_number || 'TEST-RFID-001')}"
                               placeholder="Mã RFID giả lập"/>
                        <button id="rfid-finish" class="primary"
                                ${canFinalRfid ? '' : 'disabled'}>
                            ${canFinalRfid ? 'Quét RFID lần 2 / Lưu KCS' : 'Hoàn tất KCS trước'}
                        </button>
                    </div>
                ` : ''}
            </div>
        `;

        ensureClock();

        document.getElementById('kiosk-avatar')?.addEventListener('click', () => {
            state.avatarOpen = !state.avatarOpen;
            renderKiosk();
        });
        document.getElementById('kiosk-logout')?.addEventListener('click', logout);
        document.getElementById('kiosk-history')?.addEventListener('click', () => {
            // TODO: cần route backend riêng để trả lịch sử KCS của kiosk này.
            setMessage('Lịch sử KCS: tính năng sẽ bổ sung route backend riêng.', 'info');
        });

        document.querySelectorAll('[data-location]').forEach((button) => {
            button.addEventListener('click', () => {
                state.selectedLocation = button.dataset.location;
                renderKiosk();
            });
        });

        document.querySelectorAll('[data-shirt-location]').forEach((region) => {
            region.addEventListener('click', () => {
                state.selectedLocation = region.dataset.shirtLocation;
                renderKiosk();
            });
        });

        document.getElementById('shirt-nav')?.addEventListener('click', () => {
            state.shirtSide = state.shirtSide === 'front' ? 'back' : 'front';
            renderKiosk();
        });

        if (!locked) {
            document.getElementById('finish-check')?.addEventListener('click', finishCheck);
            document.querySelectorAll('[data-check-id]').forEach((input) => {
                input.addEventListener('change', (ev) => {
                    const check = state.inspection.phases
                        .flatMap(phase => phase.checks || [])
                        .find(item => String(item.id) === ev.target.dataset.checkId);
                    if (check) {
                        check.result = ev.target.checked ? 'fail' : 'pass';
                    }
                });
            });
            // Cả thẻ (không chỉ checkbox) đều bấm được, khớp UI mockup.
            document.querySelectorAll('.check-row').forEach((row) => {
                row.addEventListener('click', (ev) => {
                    if (ev.target.tagName === 'INPUT') return;
                    const input = row.querySelector('input[data-check-id]');
                    if (input) {
                        input.checked = !input.checked;
                        input.dispatchEvent(new Event('change'));
                        row.classList.toggle('has-defect', input.checked);
                        row.querySelector('.check-box svg').style.opacity = input.checked ? '1' : '0';
                    }
                });
            });
        }

        document.getElementById('rfid-start')?.addEventListener('click', scanRfid);
        document.getElementById('rfid-finish')?.addEventListener('click', scanRfid);
        document.getElementById('rfid-input')?.addEventListener('keydown', (ev) => {
            if (ev.key === 'Enter') scanRfid();
        });
    }

    function locationButton(code, label) {
        const active = state.selectedLocation === code ? 'active' : '';
        return `<button class="${active}" data-location="${code}">${label}</button>`;
    }

    function normalizeLocation(value) {
        const text = (value || '').toLowerCase();
        if (text.includes('cổ')) return 'collar';
        if (text.includes('tay trái') || text.includes('tay trai')) return 'sleeve_left';
        if (text.includes('tay phải') || text.includes('tay phai')) return 'sleeve_right';
        if (text.includes('tay')) return 'sleeve_left';
        if (text.includes('gấu') || text.includes('gau')) return 'bottom';
        if (text.includes('thân') || text.includes('than')) return 'body';
        return 'all';
    }

    function renderChecks(checks) {
        if (!checks.length) {
            return '<div class="empty-check">Không có lỗi nào được cấu hình cho công đoạn này.</div>';
        }

        const filtered = checks.filter((check) => {
            if (state.selectedLocation === 'all') return true;
            const loc = normalizeLocation(check.check_location);
            return loc === state.selectedLocation || loc === 'all';
        });

        if (!filtered.length) {
            return '<div class="empty-check">Không có lỗi thuộc vị trí đang chọn.</div>';
        }

        return filtered.map((check) => `
            <label class="check-row ${check.result === 'fail' ? 'has-defect' : ''}">
                <span class="check-content">
                    <strong>${escapeHtml(check.name)}</strong>
                    ${(check.category?.name || check.check_location) ? `
                        <small>${escapeHtml(check.category?.name || '')}${check.check_location ? ` · ${escapeHtml(check.check_location)}` : ''}</small>
                    ` : ''}
                    ${check.instruction ? `<em>${escapeHtml(check.instruction)}</em>` : ''}
                </span>
                <input type="checkbox"
                       data-check-id="${check.id}"
                       ${check.result === 'fail' ? 'checked' : ''}/>
                <span class="check-box">${icons.check}</span>
            </label>
        `).join('');
    }

    function renderShirt() {
        const backMode = state.shirtSide === 'back';
        const doc = state.context?.document || {};
        const hasPhoto = backMode ? doc.has_image_back : doc.has_image_front;

        // Ưu tiên ảnh thật của sản phẩm (Tài liệu KCS đã upload). Chỉ dùng
        // SVG minh hoạ khi Tài liệu KCS chưa có ảnh cho mặt đang xem.
        if (hasPhoto) {
            const side = backMode ? 'back' : 'front';
            const src = `/api/kcs-kiosk/document-image/${encodeURIComponent(kioskUuid)}?side=${side}&v=${doc.id || 0}`;
            return `
                <div class="shirt-wrap shirt-wrap-photo">
                    <img class="shirt-photo" src="${src}"
                         alt="Ảnh sản phẩm KCS — ${backMode ? 'mặt sau' : 'mặt trước'}"/>
                </div>
            `;
        }

        // Mặt sau chỉ khác ở vùng "collar" (không hiện nhãn cổ áo phía sau).
        return `
            <div class="shirt-wrap">
                <svg viewBox="0 0 420 500" class="shirt-svg"
                     aria-label="Áo KCS tương tác — ${backMode ? 'mặt sau' : 'mặt trước'}">
                    <path class="shirt-shape"
                        d="M150 52 L105 72 L38 128 L84 190 L122 163 L122 445
                           L298 445 L298 163 L336 190 L382 128 L315 72 L270 52
                           Q210 96 150 52 Z"/>
                    ${backMode ? '' : `
                    <path class="shirt-collar" data-shirt-location="collar"
                        d="M150 52 Q210 96 270 52 Q258 132 210 145 Q162 132 150 52 Z"/>
                    `}
                    <path class="shirt-region" data-shirt-location="body"
                        d="M125 150 L295 150 L295 430 L125 430 Z"/>
                    <path class="shirt-region" data-shirt-location="sleeve_left"
                        d="M105 75 L38 128 L84 190 L124 160 Z"/>
                    <path class="shirt-region" data-shirt-location="sleeve_right"
                        d="M315 75 L382 128 L336 190 L296 160 Z"/>
                    <path class="shirt-region" data-shirt-location="bottom"
                        d="M122 410 L298 410 L298 445 L122 445 Z"/>
                    <text x="210" y="245" text-anchor="middle" class="shirt-text">
                        ${backMode ? 'MẶT SAU' : 'ÁO KCS'}
                    </text>
                </svg>
            </div>
        `;
    }

    function renderLockOverlay() {
        return `
            <div class="t4-sqc-kiosk-lock">
                <div class="rfid-card">
                    <div class="rfid-icon">${icons.rfid}</div>
                    <h2>Quét RFID để bắt đầu</h2>
                    <p>Màn hình KCS đã tải nhưng đang khóa tương tác.</p>
                    <input id="rfid-input" value="TEST-RFID-001"
                           placeholder="Mã RFID giả lập"/>
                    <button id="rfid-start" class="primary">Quét RFID / Bắt đầu</button>
                    <small>Test: dùng cùng một mã RFID ở lần quét thứ hai.</small>
                </div>
            </div>
        `;
    }

    async function scanRfid() {
        if (state.busy) return;
        const input = document.getElementById('rfid-input');
        const rfid = input?.value.trim() || 'TEST-RFID-001';
        state.busy = true;
        setMessage('Đang xử lý RFID...', 'info');

        try {
            const data = await api(
                `/inspection/start/${encodeURIComponent(kioskUuid)}`,
                {epc: rfid, tid: ''}
            );

            if (data.mode === 'start') {
                state.inspection = data.inspection;
                state.selectedLocation = 'all';
                state.shirtSide = 'front';
                state.message = data.message;
                state.messageType = 'success';
                inspectionStartedAt = Date.now();
                renderKiosk();
                return;
            }

            state.inspection = data.inspection || null;
            state.message = data.message;
            state.messageType = 'success';
            alert(`Đã lưu record KCS #${data.result_id}`);
            state.inspection = null;
            state.selectedLocation = 'all';
            inspectionStartedAt = null;
            renderKiosk();
        } catch (error) {
            setMessage(error.message, 'error');
        } finally {
            state.busy = false;
        }
    }

    async function finishCheck() {
        if (state.busy || !state.inspection) return;

        const current = state.inspection.phases.find(
            phase => phase.id === state.inspection.current_phase_id
        );
        if (!current) {
            setMessage('Không còn công đoạn nào cần kiểm tra. Hãy quét RFID lần nữa để lưu.', 'success');
            return;
        }

        const visibleChecks = current.checks || [];
        state.busy = true;
        setMessage('Đang ghi nhận kết quả các tick box...', 'info');

        try {
            // Checkbox được chọn = có lỗi (FAIL), bỏ chọn = PASS.
            // Gửi toàn bộ check của Phase hiện tại để backend không còn trạng thái pending.
            for (const check of visibleChecks) {
                const hasDefect = check.result === 'fail';
                const location = check.check_location || '';
                await api(`/api/kcs-kiosk/check/${check.id}`, {
                    kiosk_uuid: kioskUuid,
                    has_defect: hasDefect,
                    quantity: hasDefect ? 1 : 0,
                    location: hasDefect ? location : '',
                    note: '',
                });
            }

            const data = await api(
                `/api/kcs-kiosk/finish/${state.inspection.id}`,
                {kiosk_uuid: kioskUuid}
            );
            state.inspection = data.inspection;
            state.message = data.message;
            state.messageType = 'success';
            renderKiosk();
        } catch (error) {
            setMessage(error.message, 'error');
        } finally {
            state.busy = false;
        }
    }

    async function logout() {
        try {
            await api(`/logout/${encodeURIComponent(kioskUuid)}`);
        } catch {
            // Không chặn logout ở UI nếu server đã mất session.
        }
        stopClock();
        inspectionStartedAt = null;
        state.loggedIn = false;
        state.employee = null;
        state.context = null;
        state.inspection = null;
        state.avatarOpen = false;
        state.message = '';
        render();
    }

    // Khởi động luôn ở màn hình login; không hiển thị Device/Plan/Product info.
    render();
})();
