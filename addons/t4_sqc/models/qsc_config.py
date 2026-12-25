from odoo import api, models

PARAM_PREFIX = 't4_sqc.'

RECHECK_SCOPES = ('failed_only', 'all')

# Giá trị mặc định khi System Parameter bị xóa / để trống / sai định dạng.
DEFAULTS = {
    # Recheck kiểm lại những lỗi nào sau Repair: 'failed_only' | 'all'
    'recheck_scope': 'failed_only',
    # Bắt buộc nhập khi KCS đánh FAIL một lỗi
    'fail_require_image': False,
    'fail_require_location': False,
    'fail_require_note': False,
    # Dung lượng tối đa của ảnh lỗi upload qua API (MB)
    'max_image_size_mb': 5,
}

_TRUE_VALUES = ('1', 'true', 'yes', 'y', 'on')
_FALSE_VALUES = ('0', 'false', 'no', 'n', 'off')


class T4SqcConfig(models.AbstractModel):
    """Đọc các System Parameter ``t4_sqc.*`` (Settings > Technical > System Parameters)."""

    _name = 't4.sqc.config'
    _description = 'SQC System Parameters'

    @api.model
    def _get_raw(self, key):
        return self.env['ir.config_parameter'].sudo().get_param(PARAM_PREFIX + key)

    @api.model
    def get_str(self, key):
        value = self._get_raw(key)
        value = str(value).strip() if value else ''
        if not value:
            return DEFAULTS.get(key)
        if key == 'recheck_scope' and value not in RECHECK_SCOPES:
            return DEFAULTS[key]
        return value

    @api.model
    def get_bool(self, key):
        value = self._get_raw(key)
        value = str(value).strip().lower() if value else ''
        if value in _TRUE_VALUES:
            return True
        if value in _FALSE_VALUES:
            return False
        return DEFAULTS.get(key, False)

    @api.model
    def get_int(self, key):
        value = self._get_raw(key)
        try:
            number = int(str(value).strip())
        except (TypeError, ValueError):
            return DEFAULTS.get(key, 0)
        return number if number > 0 else DEFAULTS.get(key, 0)

    @api.model
    def get_all(self):
        """Toàn bộ cấu hình đã chuẩn hóa, dùng cho frontend/kiosk."""
        return {
            'recheck_scope': self.get_str('recheck_scope'),
            'fail_require_image': self.get_bool('fail_require_image'),
            'fail_require_location': self.get_bool('fail_require_location'),
            'fail_require_note': self.get_bool('fail_require_note'),
            'max_image_size_mb': self.get_int('max_image_size_mb'),
        }
