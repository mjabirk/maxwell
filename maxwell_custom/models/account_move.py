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

    def _get_maxwell_invoice_totals(self, include_payments=True):
        """Return retention, advance allocation, payment, and actual residual breakdown for PDF totals rendering."""
        self.ensure_one()
        round_amt = self.currency_id.round if self.currency_id else (lambda val: round(val, 2))
        has_ret = bool(
            'has_retention' in self._fields
            and self.has_retention
            and not getattr(self, 'is_retention_release_move', False)
            and (self.retention_amount or 0.0) > 0.005
        )
        ret_pct = (self.retention_pct or 0.0) if has_ret else 0.0
        ret_amt = round_amt(self.retention_amount or 0.0) if has_ret else 0.0

        has_adv = bool(
            'allocate_advance' in self._fields
            and self.allocate_advance
            and not getattr(self, 'is_advance_invoice', False)
            and self.move_type == 'out_invoice'
            and (self.advance_allocation_amount or 0.0) > 0.005
        )
        adv_type = getattr(self, 'advance_allocation_type', 'percent') if has_adv else 'percent'
        adv_pct = (self.advance_allocation_percent or 0.0) if has_adv else 0.0
        adv_amt = round_amt(self.advance_allocation_amount or 0.0) if has_adv else 0.0
        remaining_advance_after = 0.0
        if has_adv and hasattr(self, '_get_remaining_advance_amount'):
            total_avail = self._get_remaining_advance_amount()
            remaining_advance_after = round_amt(max(0.0, total_avail - adv_amt))

        gross_total = round_amt(self.amount_total or 0.0)
        net_due_after_ret = round_amt(max(0.0, gross_total - ret_amt))
        net_due = round_amt(max(0.0, gross_total - ret_amt - adv_amt))
        has_deductions = has_ret or has_adv
        residual = round_amt(self.amount_residual or 0.0) if self.state == 'posted' else net_due
        if include_payments and self.state == 'posted':
            paid_amt = round_amt(max(0.0, net_due - residual))
            has_payments = bool(paid_amt > 0.005)
            show_actual_residual = bool(has_payments or (has_deductions and abs(residual - net_due) > 0.005))
        else:
            paid_amt = 0.0
            has_payments = False
            show_actual_residual = False
            residual = net_due
        if include_payments and self.state == 'posted' and has_payments and residual > 0.005:
            words_amount = residual
            words_suffix = 'Balance Due'
        elif has_deductions:
            words_amount = net_due
            words_suffix = 'Net Payable'
        else:
            words_amount = gross_total
            words_suffix = ''
        return {
            'has_retention': has_ret,
            'retention_pct': ret_pct,
            'retention_amount': ret_amt,
            'has_advance': has_adv,
            'advance_allocation_type': adv_type,
            'advance_allocation_percent': adv_pct,
            'advance_allocation_amount': adv_amt,
            'remaining_advance_after': remaining_advance_after,
            'gross_total': gross_total,
            'net_payable_after_retention': net_due_after_ret,
            'net_payable': net_due,
            'amount_residual': residual,
            'paid_amount': paid_amt,
            'has_payments': has_payments,
            'show_actual_residual': show_actual_residual,
            'words_amount': words_amount,
            'words_suffix': words_suffix,
        }

    def _get_maxwell_amount_in_words(self, include_payments=True):
        self.ensure_one()
        if self.currency_id:
            totals = self._get_maxwell_invoice_totals(include_payments=include_payments)
            return self.currency_id.amount_to_text(totals['words_amount'])
        return ''

