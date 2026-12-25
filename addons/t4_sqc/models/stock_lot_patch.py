import datetime
from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class StockLotPatch(models.Model):
    _name = 'stock.lot.patch'
    _description = 'Lô hàng KCS (Stock Lot Patch)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_from desc, id desc'

    name = fields.Char(
        string='Mã lô hàng',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New'),
        tracking=True,
    )
    title = fields.Char(
        string='Tên / Mô tả lô hàng',
        tracking=True,
    )
    date_from = fields.Datetime(
        string='Từ ngày / giờ',
        required=True,
        default=fields.Datetime.now,
        tracking=True,
        help='Thời điểm bắt đầu tạo hoặc KCS các sản phẩm thuộc lô hàng này.',
    )
    date_to = fields.Datetime(
        string='Đến ngày / giờ',
        required=True,
        default=lambda self: fields.Datetime.now() + datetime.timedelta(days=1),
        tracking=True,
        help='Thời điểm kết thúc tạo hoặc KCS các sản phẩm thuộc lô hàng này.',
    )
    product_tmpl_id = fields.Many2one(
        'product.template',
        string='Sản phẩm (Mẫu)',
        tracking=True,
        help='Nếu chỉ định, lô hàng chỉ thu thập các sê-ri thuộc sản phẩm này.',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Biến thể sản phẩm',
        domain="[('product_tmpl_id', '=', product_tmpl_id)] if product_tmpl_id else []",
        tracking=True,
        help='Nếu chỉ định, lô hàng chỉ thu thập các sê-ri thuộc biến thể này.',
    )
    company_id = fields.Many2one(
        'res.company',
        string='Công ty',
        default=lambda self: self.env.company,
        required=True,
    )
    state = fields.Selection(
        [
            ('draft', 'Dự thảo'),
            ('in_progress', 'Đang thu thập / KCS'),
            ('done', 'Đã chốt lô'),
            ('cancel', 'Đã hủy'),
        ],
        string='Trạng thái',
        default='draft',
        required=True,
        tracking=True,
    )
    lot_ids = fields.One2many(
        'stock.lot',
        'patch_id',
        string='Danh sách Sê-ri / Lot',
    )
    note = fields.Html(
        string='Ghi chú',
    )

    # Thống kê kết quả KCS trong lô
    lot_count = fields.Integer(
        string='Tổng số sản phẩm',
        compute='_compute_statistics',
        store=True,
        tracking=True,
    )
    pass_count = fields.Integer(
        string='Đạt (PASS)',
        compute='_compute_statistics',
        store=True,
    )
    ng_count = fields.Integer(
        string='Lỗi (NG)',
        compute='_compute_statistics',
        store=True,
    )
    rework_count = fields.Integer(
        string='Đã sửa (ReWorked)',
        compute='_compute_statistics',
        store=True,
    )
    scrap_count = fields.Integer(
        string='Phế phẩm (Scrap)',
        compute='_compute_statistics',
        store=True,
    )
    none_count = fields.Integer(
        string='Chưa KCS',
        compute='_compute_statistics',
        store=True,
    )
    pass_rate = fields.Float(
        string='Tỷ lệ đạt (%)',
        compute='_compute_statistics',
        store=True,
        digits=(5, 2),
    )

    @api.onchange('product_tmpl_id')
    def _onchange_product_tmpl_id(self):
        if self.product_tmpl_id and self.product_id and self.product_id.product_tmpl_id != self.product_tmpl_id:
            self.product_id = False

    @api.depends('lot_ids', 'lot_ids.sqc_status')
    def _compute_statistics(self):
        for patch in self:
            lots = patch.lot_ids
            total = len(lots)
            p_count = len(lots.filtered(lambda l: l.sqc_status == 'pass'))
            n_count = len(lots.filtered(lambda l: l.sqc_status == 'fail'))
            r_count = len(lots.filtered(lambda l: l.sqc_status == 'repaired'))
            s_count = len(lots.filtered(lambda l: l.sqc_status == 'unrepairable'))
            no_count = len(lots.filtered(lambda l: l.sqc_status in ('none', False, 'in_progress')))

            patch.lot_count = total
            patch.pass_count = p_count
            patch.ng_count = n_count
            patch.rework_count = r_count
            patch.scrap_count = s_count
            patch.none_count = no_count
            patch.pass_rate = round((p_count / total * 100.0), 2) if total else 0.0

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for patch in self:
            if patch.date_from and patch.date_to and patch.date_from > patch.date_to:
                raise ValidationError(_('Thời gian "Từ ngày" không thể lớn hơn "Đến ngày".'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if not vals.get('name') or vals.get('name') == _('New'):
                vals['name'] = self.env['ir.sequence'].next_by_code('stock.lot.patch') or _('New')
        return super().create(vals_list)

    def action_confirm(self):
        """Bắt đầu thu thập sản phẩm vào lô."""
        for patch in self:
            patch.write({'state': 'in_progress'})
            patch.action_fetch_lots()
        return True

    def action_done(self):
        """Chốt lô hàng."""
        for patch in self:
            patch.action_fetch_lots()
            patch.write({'state': 'done'})
        return True

    def action_draft(self):
        """Đặt lại dự thảo."""
        self.write({'state': 'draft'})
        return True

    def action_cancel(self):
        """Hủy lô hàng."""
        self.write({'state': 'cancel'})
        return True

    def action_fetch_lots(self):
        """
        Thu thập tất cả các stock.lot được tạo hoặc KCS trong khoảng thời gian từ date_from đến date_to.
        """
        for patch in self:
            if not patch.date_from or not patch.date_to:
                continue

            lot_ids = set()

            # 1. Tìm các kết quả KCS trong khoảng thời gian
            domain_kcs = [
                ('inspect_time', '>=', patch.date_from),
                ('inspect_time', '<=', patch.date_to),
            ]
            if patch.product_id:
                domain_kcs.append(('product_id', '=', patch.product_id.id))
            elif patch.product_tmpl_id:
                domain_kcs.append(('product_tmpl_id', '=', patch.product_tmpl_id.id))

            results = self.env['t4.sqc.result'].sudo().search(domain_kcs)
            for res in results:
                if res.lot_id:
                    lot_ids.add(res.lot_id.id)
                elif res.serial_number:
                    lot = self.env['stock.lot'].sudo().search([
                        ('name', '=', res.serial_number.strip()),
                    ], limit=1)
                    if lot:
                        lot_ids.add(lot.id)

            # 2. Tìm các stock.lot được tạo trong khoảng thời gian
            domain_lot = [
                ('create_date', '>=', patch.date_from),
                ('create_date', '<=', patch.date_to),
            ]
            if patch.product_id:
                domain_lot.append(('product_id', '=', patch.product_id.id))
            elif patch.product_tmpl_id:
                domain_lot.append(('product_id.product_tmpl_id', '=', patch.product_tmpl_id.id))

            lots_created = self.env['stock.lot'].sudo().search(domain_lot)
            lot_ids.update(lots_created.ids)

            if lot_ids:
                target_lots = self.env['stock.lot'].sudo().browse(list(lot_ids))
                target_lots.write({'patch_id': patch.id})

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Đã cập nhật lô hàng!'),
                'message': _('Đã thu thập %s sản phẩm / sê-ri vào lô hàng.') % len(lot_ids),
                'type': 'success',
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'reload'},
            },
        }

    def action_view_lots(self):
        """Mở danh sách các sản phẩm / sê-ri trong lô hàng."""
        self.ensure_one()
        return {
            'name': _('Sản phẩm / Sê-ri trong lô: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 'stock.lot',
            'view_mode': 'list,form',
            'domain': [('patch_id', '=', self.id)],
            'context': {
                'default_patch_id': self.id,
                'default_product_id': self.product_id.id if self.product_id else False,
            },
        }

    def action_view_sqc_results(self):
        """Mở danh sách các lượt KCS của các sản phẩm trong lô này."""
        self.ensure_one()
        lot_names = [n.strip() for n in self.lot_ids.mapped('name') if n]
        lot_ids = self.lot_ids.ids
        domain = ['|', ('lot_id', 'in', lot_ids), ('serial_number', 'in', lot_names)]
        return {
            'name': _('Kết quả KCS trong lô: %s') % self.name,
            'type': 'ir.actions.act_window',
            'res_model': 't4.sqc.result',
            'view_mode': 'list,form',
            'domain': domain,
        }

    @api.model
    def find_matching_patch(self, date_time=None, product=None):
        """
        Tìm lô hàng stock.lot.patch đang in_progress bao trùm thời gian date_time
        (dùng khi tự động gán lúc KCS hoặc lúc tạo stock.lot).
        """
        if not date_time:
            date_time = fields.Datetime.now()
        domain = [
            ('state', '=', 'in_progress'),
            ('date_from', '<=', date_time),
            ('date_to', '>=', date_time),
        ]
        if product:
            domain += [
                '|',
                ('product_id', '=', False),
                ('product_id', '=', product.id),
                '|',
                ('product_tmpl_id', '=', False),
                ('product_tmpl_id', '=', product.product_tmpl_id.id),
            ]
        return self.search(domain, order='date_from desc, id desc', limit=1)


class StockLot(models.Model):
    _inherit = 'stock.lot'

    patch_id = fields.Many2one(
        'stock.lot.patch',
        string='Lô hàng',
        index=True,
        tracking=True,
        copy=False,
        ondelete='set null',
        help='Lô hàng (stock.lot.patch) chứa sê-ri / sản phẩm này.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        Patch = self.env['stock.lot.patch'].sudo()
        now = fields.Datetime.now()
        for vals in vals_list:
            if not vals.get('patch_id'):
                prod_id = vals.get('product_id')
                product = self.env['product.product'].browse(prod_id) if prod_id else False
                matching = Patch.find_matching_patch(date_time=now, product=product)
                if matching:
                    vals['patch_id'] = matching.id
        return super().create(vals_list)


class T4SqcResult(models.Model):
    _inherit = 't4.sqc.result'

    def _sync_lot_patch(self):
        """Tự động liên kết stock.lot với stock.lot.patch phù hợp theo thời gian KCS."""
        Patch = self.env['stock.lot.patch'].sudo()
        Lot = self.env['stock.lot'].sudo()
        for res in self:
            lot = res.lot_id
            if not lot and res.serial_number:
                lot = Lot.search([('name', '=', res.serial_number.strip())], limit=1)
            if lot and not lot.patch_id:
                matching = Patch.find_matching_patch(
                    date_time=res.inspect_time or fields.Datetime.now(),
                    product=res.product_id,
                )
                if matching:
                    lot.write({'patch_id': matching.id})

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._sync_lot_patch()
        return records

    def write(self, vals):
        res = super().write(vals)
        if any(k in vals for k in ('inspect_time', 'overall_result', 'lot_id', 'serial_number')):
            self._sync_lot_patch()
        return res
