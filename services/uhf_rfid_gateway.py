"""Client REST cho UHF RFID Virtual Device Hardware Gateway.

Gateway là một service FastAPI độc lập (thật hoặc mock). Odoo kiosk gọi service
này ở server-side để tránh phụ thuộc CORS và để browser không phải biết endpoint
nội bộ của gateway. WebSocket streaming được browser mở trực tiếp tới gateway;
REST vẫn được proxy qua các controller của module.
"""
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class UHFReaderGateway:
    DEFAULT_URL = 'http://192.168.1.151:8091'
    TIMEOUT = 5

    @classmethod
    def base_url(cls, kiosk):
        url = (kiosk.rfid_gateway_url or cls.DEFAULT_URL).strip().rstrip('/')
        if not url:
            raise UserError('Chưa cấu hình URL RFID Gateway cho Kiosk.')
        return url

    @classmethod
    def ws_url(cls, kiosk):
        url = cls.base_url(kiosk)
        if url.startswith('https://'):
            return 'wss://' + url[len('https://'):] + '/ws/tags'
        return 'ws://' + url[len('http://'):] + '/ws/tags'

    @classmethod
    def _request(cls, kiosk, path, method='GET', payload=None, timeout=None):
        url = cls.base_url(kiosk) + '/' + path.lstrip('/')
        data = None
        headers = {'Accept': 'application/json'}
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urlopen(req, timeout=timeout or cls.TIMEOUT) as response:
                raw = response.read() or b'{}'
                text = raw.decode('utf-8', errors='replace')
                try:
                    return json.loads(text)
                except json.JSONDecodeError:
                    return {'raw': text}
        except HTTPError as exc:
            body = exc.read().decode('utf-8', errors='replace') if exc.fp else ''
            _logger.warning('RFID Gateway HTTP %s %s: %s', exc.code, url, body[:500])
            raise UserError('RFID Gateway trả HTTP %s: %s' % (exc.code, body[:300]))
        except (URLError, TimeoutError, OSError) as exc:
            _logger.warning('RFID Gateway unavailable %s: %s', url, exc)
            raise UserError('Không kết nối được RFID Gateway tại %s.' % cls.base_url(kiosk))

    @classmethod
    def status(cls, kiosk):
        return cls._request(kiosk, '/api/status', 'GET')

    @classmethod
    def set_mode(cls, kiosk, mode):
        if mode not in ('answer', 'active'):
            raise UserError('WorkMode RFID không hợp lệ. Chỉ dùng answer hoặc active.')
        return cls._request(kiosk, '/api/mode/%s' % mode, 'POST')

    @classmethod
    def set_buzzer(cls, kiosk, state):
        if state not in ('on', 'off'):
            raise UserError('Buzzer state không hợp lệ. Chỉ dùng on hoặc off.')
        return cls._request(kiosk, '/api/buzzer/%s' % state, 'POST')

    @classmethod
    def inventory(cls, kiosk, action):
        if action not in ('start', 'stop'):
            raise UserError('Inventory action không hợp lệ. Chỉ dùng start hoặc stop.')
        return cls._request(kiosk, '/api/inventory/%s' % action, 'POST')

    @classmethod
    def read_memory(cls, kiosk, bank, words=6, word_pointer=None):
        if bank not in ('tid', 'epc', 'user', 'reserved'):
            raise UserError('Memory Bank không hợp lệ.')
        payload = {'words': int(words or 6)}
        if word_pointer is not None:
            payload['word_pointer'] = int(word_pointer)
        return cls._request(kiosk, '/api/read/%s' % bank, 'POST', payload)

    @classmethod
    def write_memory(cls, kiosk, bank, hex_data, word_pointer=None, access_password='00000000'):
        if bank not in ('epc', 'user'):
            raise UserError('Gateway chỉ hỗ trợ ghi EPC hoặc User.')
        if not hex_data:
            raise UserError('hex_data là bắt buộc khi ghi RFID.')
        payload = {'hex_data': str(hex_data).strip(), 'access_password': access_password or '00000000'}
        if word_pointer is not None:
            payload['word_pointer'] = int(word_pointer)
        return cls._request(kiosk, '/api/write/%s' % bank, 'POST', payload)

    @classmethod
    def webmin_connect(cls, kiosk, whitelist):
        return cls._request(kiosk, '/api/webmin/connect', 'POST', {'whitelist': whitelist or []})

    @classmethod
    def set_power(cls, kiosk, dbm):
        dbm = int(dbm)
        if not 0 <= dbm <= 30:
            raise UserError('Công suất RFID phải nằm trong khoảng 0..30 dBm.')
        return cls._request(kiosk, '/api/webmin/power/%s' % dbm, 'POST')

    @classmethod
    def normalize_tag(cls, payload):
        """Lấy EPC/TID/serial từ các dạng JSON mock thường gặp."""
        if isinstance(payload, str):
            return payload.strip()
        if not isinstance(payload, dict):
            return ''
        for key in ('epc', 'EPC', 'tag_epc', 'tagEpc', 'serial_number', 'serial', 'tid', 'TID', 'id'):
            value = payload.get(key)
            if isinstance(value, str) and value.strip():
                return value.strip()
        for key in ('tag', 'data', 'item'):
            value = payload.get(key)
            if isinstance(value, dict):
                tag = cls.normalize_tag(value)
                if tag:
                    return tag
        return ''
