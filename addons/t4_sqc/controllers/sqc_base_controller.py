import base64
import binascii
import functools

from odoo import _
from odoo.exceptions import AccessError, UserError
from odoo.http import request

SQC_USER_GROUP = 't4_sqc.group_t4_sqc_user'


def sqc_api(func):
    """
    Decorator dùng cho các endpoint KCS (đặt DƯỚI ``@http.route``).

    - Chỉ cho phép user thuộc nhóm SQC User.
    - Chạy trong savepoint: lỗi nghiệp vụ thì rollback toàn bộ thay đổi.
    - Trả JSON thống nhất:
        thành công -> {'ok': True, ...payload}
        thất bại   -> {'ok': False, 'error': '<thông báo>'}
    """
    @functools.wraps(func)
    def wrapper(self, *args, **kwargs):
        try:
            if not request.env.user.has_group(SQC_USER_GROUP):
                raise AccessError(_('Bạn không có quyền sử dụng chức năng KCS.'))
            with request.env.cr.savepoint():
                payload = func(self, *args, **kwargs) or {}
        except UserError as exc:  # gồm ValidationError, AccessError, MissingError
            return {'ok': False, 'error': exc.args[0] if exc.args else str(exc)}
        return {'ok': True, **payload}

    return wrapper


class SqcApiMixin:
    """Hàm dùng chung cho các controller KCS."""

    @staticmethod
    def _get_record(model, record_id, label):
        record = request.env[model].browse(int(record_id)).exists()
        if not record:
            raise UserError(_('Không tìm thấy %s.') % label)
        return record

    def _get_inspection(self, inspection_id):
        return self._get_record(
            't4.sqc.inspection', inspection_id, _('lượt kiểm tra KCS')
        )

    def _get_phase_line(self, phase_line_id):
        return self._get_record(
            't4.sqc.inspection.phase', phase_line_id, _('công đoạn')
        )

    def _get_check(self, check_id):
        return self._get_record(
            't4.sqc.inspection.check', check_id, _('dòng kiểm tra')
        )

    @staticmethod
    def _clean_image(image):
        """
        Chuẩn hóa ảnh gửi lên: nhận base64 hoặc data URL
        (``data:image/png;base64,...``), trả về base64 thuần.
        Kiểm tra định dạng và dung lượng theo ``t4_sqc.max_image_size_mb``.
        """
        if not image:
            return None
        if not isinstance(image, str):
            raise UserError(_('Dữ liệu hình ảnh không hợp lệ.'))

        if image.startswith('data:'):
            header, _sep, image = image.partition(',')
            if not header.startswith('data:image/'):
                raise UserError(_('Tệp đính kèm phải là hình ảnh.'))
        image = image.strip()

        try:
            raw = base64.b64decode(image, validate=True)
        except (binascii.Error, ValueError):
            raise UserError(_('Dữ liệu hình ảnh không hợp lệ.'))

        max_mb = request.env['t4.sqc.config'].get_int('max_image_size_mb')
        if len(raw) > max_mb * 1024 * 1024:
            raise UserError(_('Hình ảnh vượt quá %s MB.') % max_mb)
        return image

    @staticmethod
    def _outcome(phase):
        """Kết quả sau khi hoàn tất kiểm tra một công đoạn."""
        if phase.state == 'repair':
            return 'repair'
        if phase.inspection_id.state == 'done':
            return 'inspection_done'
        return 'phase_done'
