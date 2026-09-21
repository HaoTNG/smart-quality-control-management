import hashlib
import hmac
import secrets
import uuid

from odoo import fields


class SqcKioskTerminalService:
    COOKIE_NAME = 'sqc_terminal_token'
    TOKEN_MAX_AGE = 60 * 60 * 24 * 365

    @staticmethod
    def hash_secret(value):
        return hashlib.sha256((value or '').encode('utf-8')).hexdigest()

    @classmethod
    def get_terminal(cls, env, token):
        if not token:
            return env['t4.sqc.kiosk.device']
        token_hash = cls.hash_secret(token)
        terminal = env['t4.sqc.kiosk.device'].sudo().search([
            ('active', '=', True),
            ('terminal_token_hash', '=', token_hash),
        ], limit=1)
        if terminal and not hmac.compare_digest(terminal.terminal_token_hash, token_hash):
            return env['t4.sqc.kiosk.device']
        return terminal

    @classmethod
    def register_from_enrollment(cls, env, enrollment_code, browser_info):
        env['t4.sqc.kiosk.enrollment.code'].sudo().consume_code(enrollment_code)
        device_uid = str(uuid.uuid4())
        token = secrets.token_urlsafe(32)
        now = fields.Datetime.now()
        terminal = env['t4.sqc.kiosk.device'].sudo().create({
            'name': f'Terminal {device_uid[:8]}',
            'device_uid': device_uid,
            'terminal_token_hash': cls.hash_secret(token),
            'pairing_state': 'unconfigured',
            'paired_at': now,
            'last_seen': now,
            'browser_info': (browser_info or '')[:2000],
        })
        return terminal, token

    @classmethod
    def touch(cls, terminal):
        terminal.sudo().write({'last_seen': fields.Datetime.now()})
