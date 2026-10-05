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

    function init() {
        bindEnrollmentForm();
        bindReload();
    }

    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init, {once: true});
    } else {
        init();
    }
}());