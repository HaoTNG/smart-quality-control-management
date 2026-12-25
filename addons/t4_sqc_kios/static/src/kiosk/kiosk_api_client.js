(function () {
    'use strict';

    /**
     * Transport boundary for the kiosk UI.
     *
     * The default transport intentionally remains the existing local adapter.
     * Backend API migration is enabled per operation only after the t4_sqc
     * contract for that operation is compatible with the kiosk DTO.
     */
    window.SqcKioskApiClient = function (root) {
        const deviceUid = root?.dataset.deviceUid || '';
        const mode = root?.dataset.apiMode || 'backend';
        const backendBaseUrl = (root?.dataset.backendApiUrl || '').replace(/\/$/, '');

        const backendRoutes = {
            context: `/sqc-kiosk/context/${encodeURIComponent(deviceUid)}`,
            login: `/login/${encodeURIComponent(deviceUid)}`,
            logout: `/logout/${encodeURIComponent(deviceUid)}`,
            inspectionStart: `/inspection/start/${encodeURIComponent(deviceUid)}`,
            inspectionFinish: `/inspection/finish/${encodeURIComponent(deviceUid)}`,
        };

        const localUrl = (path, query = '') => `/api/kcs-kiosk${path}/${encodeURIComponent(deviceUid)}${query}`;

        function url(path, query = '', operation = '') {
            if (mode === 'backend' && backendRoutes[operation]) {
                return `${backendBaseUrl}${backendRoutes[operation]}${query}`;
            }
            return localUrl(path, query);
        }

        function headers(operation = '') {
            const result = {'Content-Type': 'application/json'};
            const token = window.sessionStorage.getItem('sqc_kiosk_employee_token');
            if (mode === 'backend' && token && ['logout', 'inspectionStart', 'inspectionFinish'].includes(operation)) {
                result.Authorization = `Bearer ${token}`;
            }
            return result;
        }

        async function parse(response) {
            const rawText = await response.text();
            let payload = {};
            try {
                payload = rawText ? JSON.parse(rawText) : {};
            } catch (_) {
                payload = {};
            }
            return {response, payload};
        }

        async function post(path, body = {}, operation = '') {
            operation = operation || (path.endsWith('/login') ? 'login'
                : path.endsWith('/logout') ? 'logout'
                : path.endsWith('/inspection/start') ? 'inspectionStart'
                : path.endsWith('/inspection/finish') ? 'inspectionFinish'
                : path.endsWith('/rfid') && body.rfid && !body.confirm_short_duration ? 'inspectionStart'
                : '');
            const requestBody = operation === 'inspectionStart' && body.rfid && !body.epc
                ? {...body, epc: body.rfid}
                : body;
            const {response, payload} = await parse(await fetch(
                mode === 'backend' && backendRoutes[operation]
                    ? url(path, '', operation)
                    : `/api/kcs-kiosk${path}`,
                {
                    method: 'POST',
                    credentials: 'include',
                    headers: headers(operation),
                    body: JSON.stringify(requestBody),
                },
            ));
            if (payload.employee_token) {
                window.sessionStorage.setItem('sqc_kiosk_employee_token', payload.employee_token);
            }
            if (operation === 'logout' && response.ok) clearEmployeeToken();
            return {response, payload};
        }

        async function get(path, query = '', operation = '') {
            operation = operation || (path.endsWith('/context') ? 'context' : '');
            return parse(await fetch(
                mode === 'backend' && backendRoutes[operation]
                    ? url(path, query, operation)
                    : `/api/kcs-kiosk${path}${query}`,
                {
                credentials: 'include',
                headers: headers(operation),
                },
            ));
        }

        function clearEmployeeToken() {
            window.sessionStorage.removeItem('sqc_kiosk_employee_token');
        }

        return {mode, deviceUid, backendBaseUrl, url, post, get, clearEmployeeToken};
    };
}());
