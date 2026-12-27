# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


def _validate_line_discount(line, qty, price_unit, discount, discount_amount, display_type):
    if display_type in ('line_section', 'line_subsection', 'line_note'):
        return
    disc_amt = float(discount_amount or 0.0)
    disc_pct = float(discount or 0.0)
    if disc_amt < 0.0:
        raise ValidationError(line.env._("Discount Amount cannot be negative."))
    if disc_pct < 0.0 or disc_pct > 100.0:
        raise ValidationError(line.env._("Discount percentage must be between 0% and 100%."))
    gross = round((qty or 0.0) * (price_unit or 0.0), 2)
    if disc_amt <= 0.0001:
        return
    if gross <= 0.0:
        raise ValidationError(line.env._(
            "Discount Amount (%.2f) cannot be applied when the line amount is zero or negative (%.2f)."
        ) % (disc_amt, gross))
    total_disc = round(gross * (disc_pct / 100.0) + disc_amt, 2)
    if total_disc > gross + 0.005:
        max_amt = max(0.0, round(gross - gross * (disc_pct / 100.0), 2))
        raise ValidationError(line.env._(
            "Total discount (%(total).2f) cannot exceed the line amount (%(gross).2f). "
            "Maximum Discount Amount allowed is %(max_amt).2f.",
            total=total_disc,
            gross=gross,
            max_amt=max_amt,
        ))


def _clamp_discount_amount_warning(line, qty, price_unit, discount, discount_amount):
    disc_amt = float(discount_amount or 0.0)
    disc_pct = float(discount or 0.0)
    gross = round((qty or 0.0) * (price_unit or 0.0), 2)
    if disc_amt < 0.0:
        return 0.0, {
            'warning': {
                'title': line.env._('Invalid Discount Amount'),
                'message': line.env._('Discount Amount cannot be negative. It has been reset to 0.00.'),
            }
        }
    if gross <= 0.0 and disc_amt > 0.0:
        return 0.0, {
            'warning': {
                'title': line.env._('Discount Exceeds Line Amount'),
                'message': line.env._('Discount Amount cannot be applied when line amount is zero or negative.'),
            }
        }
    if gross > 0.0:
        max_amt = max(0.0, round(gross - gross * (disc_pct / 100.0), 2))
        if disc_amt > max_amt + 0.005:
            return max_amt, {
                'warning': {
                    'title': line.env._('Discount Exceeds Line Amount'),
                    'message': line.env._(
                        'Total discount cannot exceed the line amount (%.2f). '
                        'Discount Amount has been adjusted to %.2f.'
                    ) % (gross, max_amt),
                }
            }
    return None, None


class AccountTax(models.Model):
    _inherit = 'account.tax'

    @api.model
    def _prepare_base_line_for_taxes_computation(self, record, **kwargs):
        base_line = super()._prepare_base_line_for_taxes_computation(record, **kwargs)
        discount_amount = self._get_base_line_field_value_from_record(record, 'discount_amount', kwargs, 0.0) or 0.0
        qty = base_line.get('quantity') or 0.0
        if discount_amount and qty:
            disc_pct = base_line.get('discount') or 0.0
            base_line['price_unit'] = base_line['price_unit'] * (1.0 - disc_pct / 100.0) - (discount_amount / qty)
            base_line['discount'] = 0.0
        return base_line


class SaleOrderLine(models.Model):
    _inherit = 'sale.order.line'

    discount_amount = fields.Monetary(
        string='Disc. Amt',
        currency_field='currency_id',
        default=0.0,
        help='Fixed discount amount applied on this line (in addition to Discount %). Cannot exceed the line amount.',
    )

    _discount_amount_non_negative = models.Constraint(
        'CHECK(discount_amount >= 0)',
        'Discount Amount cannot be negative.',
    )

    @api.depends('discount_amount')
    def _compute_amount(self):
        return super()._compute_amount()

    @api.onchange('discount_amount', 'discount', 'price_unit', 'product_uom_qty')
    def _onchange_discount_amount_limit(self):
        if self.display_type in ('line_section', 'line_subsection', 'line_note'):
            return
        new_val, warning = _clamp_discount_amount_warning(
            self, self.product_uom_qty, self.price_unit, self.discount, self.discount_amount
        )
        if new_val is not None:
            self.discount_amount = new_val
            return warning

    @api.constrains('discount_amount', 'discount', 'price_unit', 'product_uom_qty', 'display_type')
    def _check_discount_amount_limit(self):
        for line in self:
            _validate_line_discount(
                line,
                line.product_uom_qty,
                line.price_unit,
                line.discount,
                line.discount_amount,
                line.display_type,
            )

    def _prepare_invoice_line(self, **optional_values):
        res = super()._prepare_invoice_line(**optional_values)
        if self.discount_amount:
            inv_qty = res.get('quantity', self.product_uom_qty)
            if self.product_uom_qty and abs(inv_qty - self.product_uom_qty) > 1e-6:
                ratio = inv_qty / self.product_uom_qty
                inv_disc_amt = self.currency_id.round(self.discount_amount * ratio)
            else:
                inv_disc_amt = self.discount_amount
            res['discount_amount'] = inv_disc_amt
            res['extra_tax_data'] = {
                **(res.get('extra_tax_data') or {}),
                'discount_amount': round(float(inv_disc_amt), 2),
            }
        return res


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    @api.depends('order_line.discount_amount')
    def _compute_amounts(self):
        return super()._compute_amounts()

    @api.depends('order_line.discount_amount')
    def _compute_tax_totals(self):
        return super()._compute_tax_totals()


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    discount_amount = fields.Monetary(
        string='Disc. Amt',
        currency_field='currency_id',
        default=0.0,
        help='Fixed discount amount applied on this line (in addition to Discount %). Cannot exceed the line amount.',
    )

    _discount_amount_non_negative = models.Constraint(
        'CHECK(discount_amount >= 0)',
        'Discount Amount cannot be negative.',
    )

    @api.depends('discount_amount')
    def _compute_amount(self):
        return super()._compute_amount()

    @api.depends('discount', 'discount_amount', 'price_unit', 'product_qty')
    def _compute_price_unit_discounted(self):
        for line in self:
            unit_after_pct = line.price_unit * (1.0 - (line.discount or 0.0) / 100.0)
            if line.discount_amount and line.product_qty:
                line.price_unit_discounted = unit_after_pct - (line.discount_amount / line.product_qty)
            else:
                line.price_unit_discounted = unit_after_pct

    @api.onchange('discount_amount', 'discount', 'price_unit', 'product_qty')
    def _onchange_discount_amount_limit(self):
        if self.display_type in ('line_section', 'line_subsection', 'line_note'):
            return
        new_val, warning = _clamp_discount_amount_warning(
            self, self.product_qty, self.price_unit, self.discount, self.discount_amount
        )
        if new_val is not None:
            self.discount_amount = new_val
            return warning

    @api.constrains('discount_amount', 'discount', 'price_unit', 'product_qty', 'display_type')
    def _check_discount_amount_limit(self):
        for line in self:
            _validate_line_discount(
                line,
                line.product_qty,
                line.price_unit,
                line.discount,
                line.discount_amount,
                line.display_type,
            )

    def _prepare_account_move_line(self, move=False):
        res = super()._prepare_account_move_line(move=move)
        if self.discount_amount:
            bill_qty = res.get('quantity', self.product_qty)
            if self.product_qty and abs(bill_qty - self.product_qty) > 1e-6:
                ratio = bill_qty / self.product_qty
                bill_disc_amt = self.currency_id.round(self.discount_amount * ratio)
            else:
                bill_disc_amt = self.discount_amount
            res['discount_amount'] = bill_disc_amt
            res['extra_tax_data'] = {
                **(res.get('extra_tax_data') or {}),
                'discount_amount': round(float(bill_disc_amt), 2),
            }
        return res


class PurchaseOrder(models.Model):
    _inherit = 'purchase.order'

    @api.depends('order_line.discount_amount')
    def _amount_all(self):
        return super()._amount_all()

    @api.depends('order_line.discount_amount')
    def _compute_tax_totals(self):
        return super()._compute_tax_totals()


class AccountMoveLine(models.Model):
    _inherit = 'account.move.line'

    discount_amount = fields.Monetary(
        string='Disc. Amt',
        currency_field='currency_id',
        default=0.0,
        help='Fixed discount amount applied on this line (in addition to Discount %). Cannot exceed the line amount.',
    )

    _discount_amount_non_negative = models.Constraint(
        'CHECK(discount_amount >= 0)',
        'Discount Amount cannot be negative.',
    )

    @api.depends('discount_amount')
    def _compute_totals(self):
        return super()._compute_totals()

    @api.onchange('discount_amount', 'discount', 'price_unit', 'quantity')
    def _onchange_discount_amount_limit(self):
        if self.display_type != 'product' or (self.move_id and not self.move_id.is_invoice(include_receipts=True)):
            return
        new_val, warning = _clamp_discount_amount_warning(
            self, self.quantity, self.price_unit, self.discount, self.discount_amount
        )
        if new_val is not None:
            self.discount_amount = new_val
        # Mirror discount_amount into extra_tax_data so Odoo 20 _sync_tax_lines detects changes
        self.extra_tax_data = {
            **(self.extra_tax_data or {}),
            'discount_amount': round(float(self.discount_amount or 0.0), 2),
        }
        return warning

    @api.constrains('discount_amount', 'discount', 'price_unit', 'quantity', 'display_type')
    def _check_discount_amount_limit(self):
        for line in self:
            if line.display_type != 'product':
                continue
            if line.move_id and not line.move_id.is_invoice(include_receipts=True):
                continue
            _validate_line_discount(
                line,
                line.quantity,
                line.price_unit,
                line.discount,
                line.discount_amount,
                line.display_type,
            )

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('discount_amount') and vals.get('display_type', 'product') == 'product':
                vals['extra_tax_data'] = {
                    **(vals.get('extra_tax_data') or {}),
                    'discount_amount': round(float(vals.get('discount_amount') or 0.0), 2),
                }
        return super().create(vals_list)

    def write(self, vals):
        if 'discount_amount' in vals and 'extra_tax_data' not in vals:
            disc_amt = round(float(vals.get('discount_amount') or 0.0), 2)
            # Only mirror on invoice product lines; update per-line to preserve existing extra_tax_data keys
            invoice_lines = self.filtered(
                lambda l: l.display_type == 'product' and l.move_id and l.move_id.is_invoice(include_receipts=True)
            )
            other_lines = self - invoice_lines
            res = True
            if other_lines:
                res = super(AccountMoveLine, other_lines).write(vals) and res
            for line in invoice_lines:
                line_vals = dict(vals, extra_tax_data={
                    **(line.extra_tax_data or {}),
                    'discount_amount': disc_amt,
                })
                res = super(AccountMoveLine, line).write(line_vals) and res
            return res
        return super().write(vals)
