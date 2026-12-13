import base64
from odoo import fields, models
from odoo.tools.misc import file_open


class AccountMove(models.Model):
    _inherit = 'account.move'

    supplier_vendor_id = fields.Char(
        string='Supplier / Vendor ID',
        help='Supplier / Vendor Identifier displayed on printed documents.',
    )
    lpo_reference = fields.Char(
        string='LPO Reference / No.',
        help='LPO Reference Number.',
    )
    lpo_received_date = fields.Date(
        string='LPO Received on',
        help='Date when the LPO was received.',
    )
    work_completed_date = fields.Date(
        string='Work Completed on',
        help='Date of work completion.',
    )

    def _get_maxwell_quote_reference(self):
        self.ensure_one()
        orders = self.env['sale.order']
        if 'sale_line_ids' in self.env['account.move.line']._fields:
            orders = self.invoice_line_ids.mapped('sale_line_ids.order_id')
        if not orders and 'project_id' in self._fields and self.project_id:
            if 'sale_order_id' in self.project_id._fields and self.project_id.sale_order_id:
                orders = self.project_id.sale_order_id
        if orders:
            return ', '.join(orders.mapped('name'))
        return self.invoice_origin or ''

    def _get_name_invoice_report(self):
        self.ensure_one()
        return 'maxwell_custom.report_invoice_document_maxwell'

    def _get_maxwell_banner_data_uri(self, banner_type='header'):
        filename = 'maxwell_header.jpg' if banner_type == 'header' else 'maxwell_footer.jpg'
        with file_open(f'maxwell_custom/static/src/img/{filename}', 'rb') as f:
            b64_data = base64.b64encode(f.read()).decode('ascii')
        return f'data:image/jpeg;base64,{b64_data}'

    def _get_maxwell_amount_in_words(self):
        self.ensure_one()
        if self.currency_id:
            amount = self.amount_total
            if 'has_retention' in self._fields and self.has_retention and self.retention_amount:
                amount = max(0.0, (self.amount_total or 0.0) - (self.retention_amount or 0.0))
            return self.currency_id.amount_to_text(amount)
        return ''

