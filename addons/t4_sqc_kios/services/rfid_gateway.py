import logging
from urllib.parse import urljoin

import requests

from odoo.exceptions import UserError


_logger = logging.getLogger(__name__)


class SqcRfidGatewayService:
    """Small Odoo-side client for the UHF RFID Hardware Gateway.

    The browser never talks directly to /dev/hidraw or the C library. Odoo
    asks the FastAPI gateway for one real EPC, then feeds that EPC into the
    existing KCS RFID business flow.

    There are two possible gateway backends, and they do not expose the
    same API:

    - `t4_sqc_terminal/app` (real hardware, default port 8090) exposes a
      one-shot `POST /scan` endpoint that returns `{"epc": "...", ...}`.
    - `t4_sqc_terminal/virtual_device` (Mock Simulator, default port 8091,
      used for dev/test without real hardware) does NOT implement `/scan`.
      It only has /status, /mode, /buzzer, /inventory, /read/{bank},
      /write/{bank}, /webmin/*, and the /ws/tags websocket. To get one EPC
      from it we must switch to `answer` mode and call `GET /read/epc`,
      whose response uses the key `hex`, not `epc`.

    `scan()` below tries the fast path first and transparently falls back
    to the second flow, so it works against either backend without the
    kiosk device having to know which one it is talking to.
    """

    DEFAULT_URL = 'http://127.0.0.1:8090'
    DEFAULT_TIMEOUT = 8

    @classmethod
    def gateway_url(cls, env, kiosk):
        value = (getattr(kiosk, 'rfid_gateway_url', False) or '').strip()
        if not value:
            value = env['ir.config_parameter'].sudo().get_param(
                't4_sqc_kios.rfid_gateway_url',
                cls.DEFAULT_URL,
            )
        return value.rstrip('/')

    @classmethod
    def _request(cls, method, base_url, path, timeout, **kwargs):
        url = urljoin(base_url + '/', path)
        try:
            return requests.request(
                method, url, timeout=timeout,
                headers={'Accept': 'application/json'}, **kwargs
            )
        except requests.RequestException as exc:
            _logger.exception('RFID gateway connection failed (%s %s): %s', method, url, exc)
            raise UserError(
                'Không kết nối được RFID Gateway tại %s. '
                'Hãy kiểm tra Gateway (real hardware app trên port 8090 hoặc '
                'Virtual Device trên port 8091) đang chạy và URL cấu hình '
                '(rfid_gateway_url) trỏ đúng cổng.' % base_url
            )

    @classmethod
    def _json(cls, response):
        try:
            return response.json()
        except ValueError:
            return {}

    @classmethod
    def _raise_for_status(cls, response, payload):
        detail = payload.get('detail') or payload.get('error') or (
            'RFID Gateway trả về HTTP %s.' % response.status_code
        )
        raise UserError(str(detail))

    @classmethod
    def _scan_via_one_shot(cls, base_url, timeout_seconds):
        """Fast path: real hardware gateway's `POST /scan`."""
        response = cls._request(
            'POST', base_url, 'scan', timeout_seconds + 5,
            params={'timeout_ms': timeout_seconds * 1000},
        )
        if response.status_code == 404:
            return None  # Not supported by this gateway (e.g. Virtual Device).
        payload = cls._json(response)
        if response.status_code != 200:
            cls._raise_for_status(response, payload)
        epc = str(payload.get('epc') or '').strip().upper()
        if not epc:
            raise UserError('RFID Gateway không trả về EPC của thẻ.')
        return {
            'epc': epc,
            'antenna': payload.get('antenna'),
            'rssi_raw': payload.get('rssi_raw'),
            'at': payload.get('at'),
        }

    @classmethod
    def _scan_via_read_epc(cls, base_url, timeout_seconds):
        """Fallback for gateways without `/scan` (e.g. Virtual Device mock).

        Ensures `answer` mode (one read per request) then reads the EPC
        memory bank once. Response uses key `hex`, e.g.
        {"bank": "epc", "hex": "E280...", "bytes": 12, "reader_status": "0x01"}.
        """
        mode_response = cls._request('POST', base_url, 'mode/answer', timeout_seconds + 5)
        if mode_response.status_code not in (200, 404):
            payload = cls._json(mode_response)
            cls._raise_for_status(mode_response, payload)

        response = cls._request('GET', base_url, 'read/epc', timeout_seconds + 5)
        payload = cls._json(response)
        if response.status_code == 409:
            # Continuous inventory is running on this gateway; stop it and retry once.
            cls._request('POST', base_url, 'inventory/stop', timeout_seconds + 5)
            response = cls._request('GET', base_url, 'read/epc', timeout_seconds + 5)
            payload = cls._json(response)
        if response.status_code != 200:
            cls._raise_for_status(response, payload)

        epc = str(payload.get('hex') or payload.get('epc') or '').strip().upper()
        if not epc:
            raise UserError('RFID Gateway không trả về dữ liệu EPC (bank=epc).')
        return {
            'epc': epc,
            'antenna': None,
            'rssi_raw': None,
            'at': None,
        }

    @classmethod
    def scan(cls, env, kiosk, timeout_seconds=None):
        base_url = cls.gateway_url(env, kiosk)
        timeout_seconds = int(timeout_seconds or cls.DEFAULT_TIMEOUT)
        timeout_seconds = max(1, min(timeout_seconds, 30))

        result = cls._scan_via_one_shot(base_url, timeout_seconds)
        if result is None:
            result = cls._scan_via_read_epc(base_url, timeout_seconds)

        _logger.info(
            'RFID Gateway scan: kiosk=%s epc=%s antenna=%s rssi=%s',
            kiosk.device_uid,
            result['epc'],
            result.get('antenna'),
            result.get('rssi_raw'),
        )
        return result
