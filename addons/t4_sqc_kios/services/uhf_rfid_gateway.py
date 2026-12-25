"""Client REST cho UHF RFID Virtual Device Hardware Gateway.

Gateway là một service FastAPI độc lập (thật hoặc mock). Kiosk gọi REST qua
controller của module (server-side) để tránh CORS và không lộ endpoint nội bộ;
riêng WebSocket ``/ws/tags`` được trình duyệt mở trực tiếp tới gateway.

Chỉ các thao tác kiosk cần khi quét thẻ được hỗ trợ ở đây. Ghi EPC/User,
webmin connect và đổi công suất không mở qua route public của kiosk.
"""
import json
import logging
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class UHFReaderGateway:
    TIMEOUT = 5

    @classmethod
    def base_url(cls, kiosk):
        """URL gateway của thiết bị, rỗng nếu chưa cấu hình."""
        return (kiosk.rfid_gateway_url or '').strip().rstrip('/')

    @classmethod
    def ws_url(cls, kiosk):
        url = cls.base_url(kiosk)
        if url.startswith('https://'):
            return 'wss://' + url[len('https://'):] + '/ws/tags'
        if url.startswith('http://'):
            return 'ws://' + url[len('http://'):] + '/ws/tags'
        return ''

    @classmethod
    def client_config(cls, kiosk):
        """Cấu hình gửi xuống trình duyệt trong context kiosk."""
        return {
            'rfid_gateway_enabled': bool(cls.base_url(kiosk)),
            'rfid_gateway_ws_url': cls.ws_url(kiosk),
        }

    @classmethod
    def _request(cls, kiosk, path, method='GET', payload=None):
        base = cls.base_url(kiosk)
        if not base:
            raise UserError('Chưa cấu hình URL RFID Gateway cho Kiosk.')
        url = base + '/' + path.lstrip('/')
        data = None
        headers = {'Accept': 'application/json'}
        if payload is not None:
            data = json.dumps(payload).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = Request(url, data=data, headers=headers, method=method.upper())
        try:
            with urlopen(req, timeout=cls.TIMEOUT) as response:
                text = (response.read() or b'{}').decode('utf-8', errors='replace')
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
            raise UserError('Không kết nối được RFID Gateway tại %s.' % base)

    @classmethod
    def status(cls, kiosk):
        return cls._request(kiosk, '/api/status')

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
        if bank not in ('tid', 'epc', 'user'):
            raise UserError('Memory Bank không hợp lệ.')
        payload = {'words': int(words or 6)}
        if word_pointer is not None:
            payload['word_pointer'] = int(word_pointer)
        return cls._request(kiosk, '/api/read/%s' % bank, 'POST', payload)

    @classmethod
    def normalize_tag(cls, payload):
        """Lấy EPC/TID/serial từ các dạng JSON gateway/mock thường trả về."""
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
