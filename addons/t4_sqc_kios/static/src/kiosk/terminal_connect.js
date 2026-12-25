(function () {
    'use strict';

    function bindEnrollmentForm() {
        const form = document.querySelector('#sqc_terminal_connect_form');
        if (!form || form.dataset.bound === '1') return;
        form.dataset.bound = '1';
        const message = document.querySelector('#sqc_terminal_connect_message');
        const button = form.querySelector('button');
        const input = form.elements.enrollment_code;
        input.addEventListener('input', () => {
            const caret = input.selectionStart;
            input.value = input.value.toUpperCase();
            input.setSelectionRange(caret, caret);
        });

        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            button.disabled = true;
            message.textContent = 'Đang kết nối terminal...';
            try {
                const response = await fetch('/api/sqc-kiosk/enroll', {
                    method: 'POST',
                    headers: {'Content-Type': 'application/json'},
                    body: JSON.stringify({
                        enrollment_code: form.elements.enrollment_code.value.trim(),
                        browser_info: navigator.userAgent,
                    }),
                });
                const payload = await response.json();
                if (!response.ok || payload.error) {
                    throw new Error(payload.error || 'Không thể kết nối terminal.');
                }
                window.location.assign(payload.redirect_url || '/sqc-kiosk');
            } catch (error) {
                message.textContent = error.message;
                button.disabled = false;
            }
        });
    }

    function bindReload() {
        const button = document.querySelector('#sqc_kiosk_reload');
        if (button) button.addEventListener('click', () => window.location.reload());
    }

    // Kiểm tra lại ngay khi máy thức dậy / tab hiện lại / có mạng trở lại, không
    // chờ tới lượt heartbeat kế tiếp (setInterval bị trình duyệt hoãn khi ngủ).
    function onWake(callback) {
        document.addEventListener('visibilitychange', () => {
            if (document.visibilityState === 'visible') callback();
        });
        window.addEventListener('focus', callback);
        window.addEventListener('online', callback);
        window.addEventListener('pageshow', (event) => {
            if (event.persisted) window.location.reload();
        });
    }

    // Màn hình chặn tiếp tục kiểm tra: tự mở lại khi máy được đưa vào sử dụng,
    // tự cập nhật khi đổi sang lý do chặn khác (vd Bảo trì -> Hỏng).
    function bindHeartbeat() {
        const root = document.querySelector('[data-sqc-heartbeat-uid]');
        if (!root || root.dataset.heartbeatBound === '1') return;
        root.dataset.heartbeatBound = '1';
        const url = '/api/kcs-kiosk/heartbeat/' + encodeURIComponent(root.dataset.sqcHeartbeatUid);
        const blockCode = root.dataset.sqcBlockCode || '';
        const checkStatus = () => fetch(url, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            credentials: 'same-origin',
            body: '{}',
        }).then(async (response) => {
            const payload = await response.json().catch(() => ({}));
            if (response.status === 401) {
                window.location.assign('/sqc-kiosk/connect');
            } else if (payload.available === true || (payload.block_code && payload.block_code !== blockCode)) {
                window.location.reload();
            }
        }).catch(() => {});
        checkStatus();
        setInterval(checkStatus, 15 * 1000);
        onWake(checkStatus);
    }

    // Máy cũ mất cookie: gửi yêu cầu cấp lại (tên máy), hiện mã xác nhận và hỏi
    // trạng thái 3 giây/lần; quản lý Duyệt -> backend set cookie terminal mới.
    const REPAIR_POLL_MS = 3000;

    async function postJson(url, body) {
        const response = await fetch(url, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            credentials: 'same-origin',
            body: JSON.stringify(body || {}),
        });
        const payload = await response.json();
        if (!response.ok || payload.error) {
            throw new Error(payload.error || 'Không thể kết nối máy chủ.');
        }
        return payload;
    }

    function rememberedDevice() {
        try {
            return JSON.parse(window.localStorage.getItem('sqc_kiosk_device') || 'null') || {};
        } catch (_error) {
            return {};
        }
    }

    function bindRepair() {
        const enrollSection = document.querySelector('#sqc_terminal_enroll_section');
        const section = document.querySelector('#sqc_terminal_repair_section');
        const form = document.querySelector('#sqc_terminal_repair_form');
        if (!enrollSection || !section || !form || form.dataset.bound === '1') return;
        form.dataset.bound = '1';
        const message = document.querySelector('#sqc_terminal_repair_message');
        const waiting = document.querySelector('#sqc_terminal_repair_waiting');
        const input = form.elements.device_name;
        const button = form.querySelector('button');
        const remembered = rememberedDevice();
        let pollTimer = null;

        const showRepair = (visible) => {
            section.hidden = !visible;
            enrollSection.hidden = visible;
        };
        const showWaiting = (payload) => {
            form.hidden = true;
            waiting.hidden = false;
            document.querySelector('#sqc_repair_waiting_device').textContent = payload.device_name || '';
            const code = payload.verify_code || '';
            document.querySelector('#sqc_repair_verify_code').textContent = `${code.slice(0, 3)} ${code.slice(3)}`;
        };
        const showForm = (text) => {
            clearTimeout(pollTimer);
            form.hidden = false;
            waiting.hidden = true;
            button.disabled = false;
            message.textContent = text || '';
        };
        const ENDED = {
            rejected: 'Quản trị viên đã từ chối yêu cầu.',
            expired: 'Yêu cầu đã hết hạn (30 phút). Gửi lại yêu cầu mới.',
            cancelled: 'Yêu cầu đã bị hủy hoặc thay bằng yêu cầu khác.',
        };
        const poll = async () => {
            try {
                const payload = await postJson('/api/sqc-kiosk/repair-request/status');
                if (payload.redirect_url) {
                    window.location.assign(payload.redirect_url);
                    return;
                }
                if (payload.state === 'pending' || payload.state === 'approved') {
                    showRepair(true);
                    showWaiting(payload);
                    message.textContent = '';
                } else if (payload.state === 'none') {
                    return;
                } else {
                    showForm(ENDED[payload.state] || '');
                    return;
                }
            } catch (_error) {
                message.textContent = 'Mất kết nối máy chủ, đang thử lại…';
            }
            pollTimer = setTimeout(poll, REPAIR_POLL_MS);
        };

        if (remembered.name) input.value = remembered.name;
        input.addEventListener('input', () => {
            const caret = input.selectionStart;
            input.value = input.value.toUpperCase();
            input.setSelectionRange(caret, caret);
        });
        document.querySelector('#sqc_repair_show').addEventListener('click', () => showRepair(true));
        document.querySelector('#sqc_repair_back').addEventListener('click', async () => {
            clearTimeout(pollTimer);
            if (!waiting.hidden) {
                await postJson('/api/sqc-kiosk/repair-request/cancel').catch(() => {});
            }
            showForm('');
            showRepair(false);
        });
        form.addEventListener('submit', async (event) => {
            event.preventDefault();
            button.disabled = true;
            message.textContent = 'Đang gửi yêu cầu...';
            const name = input.value.trim();
            try {
                const payload = await postJson('/api/sqc-kiosk/repair-request', {
                    device_name: name,
                    // UUID nhớ trong trình duyệt chỉ dùng khi tên không bị sửa.
                    device_uid: remembered.name && remembered.name.toUpperCase() === name.toUpperCase()
                        ? remembered.uid : '',
                    browser_info: navigator.userAgent,
                });
                if (payload.redirect_url) {
                    window.location.assign(payload.redirect_url);
                    return;
                }
                message.textContent = '';
                showWaiting(payload);
                clearTimeout(pollTimer);
                pollTimer = setTimeout(poll, REPAIR_POLL_MS);
            } catch (error) {
                showForm(error.message);
            }
        });
        // Tải lại trang khi đang chờ duyệt: tiếp tục chờ yêu cầu cũ.
        poll();
    }

    function init() {
        bindEnrollmentForm();
        bindReload();
        bindHeartbeat();
        bindRepair();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init, {once: true});
    } else {
        init();
    }
}());