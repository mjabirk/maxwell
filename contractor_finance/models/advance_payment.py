# -*- coding: utf-8 -*-
from markupsafe import Markup
from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError
from odoo.tools import float_compare


class AccountMoveAdvanceExtension(models.Model):
    _inherit = 'account.move'

    is_advance_invoice = fields.Boolean(
        string='Is Advance',
        default=False,
        tracking=True,
        copy=False,
        help='Mark this customer invoice / credit note as an Advance Payment recorded against Unearned Revenue.',
    )
    allocate_advance = fields.Boolean(
        string='Allocate Advance',
        default=False,
        tracking=True,
        copy=False,
        help='Deduct and recover previously received Customer Advance against this invoice.',
    )
    total_advance_collected = fields.Monetary(
        string='Total Advance Collected',
        currency_field='currency_id',
        compute='_compute_remaining_advance_amount',
        help='Total customer advance collected (available pool before allocations) for this customer and project scope.',
    )
    remaining_advance_amount = fields.Monetary(
        string='Remaining Advance',
        currency_field='currency_id',
        compute='_compute_remaining_advance_amount',
        help='Unallocated advance balance currently available for this customer and project scope.',
    )
    advance_allocation_type = fields.Selection(
        [
            ('percent', 'Percentage'),
            ('amount', 'Fixed Amount'),
        ],
        string='Allocation Type',
        default='percent',
        tracking=True,
    )
    advance_allocation_percent = fields.Float(
        string='Advance %',
        default=0.0,
        tracking=True,
        help='Percentage of Total Advance Collected to allocate/recover on this invoice.',
    )
    advance_allocation_amount = fields.Monetary(
        string='Advance Allocated',
        currency_field='currency_id',
        compute='_compute_advance_allocation_amount',
        inverse='_inverse_advance_allocation_amount',
        store=True,
        tracking=True,
    )
    advance_recovery_move_id = fields.Many2one(
        'account.move',
        string='Advance Recovery Journal Entry',
        readonly=True,
        copy=False,
    )
    net_payable_after_deductions = fields.Monetary(
        string='Net Payable / Due',
        currency_field='currency_id',
        compute='_compute_net_payable_after_deductions',
        store=True,
        help='Total invoice payable after Retention Withholding (if any) and Advance Allocation.',
    )

    # -------------------------------------------------------------------------
    # Configuration & Account Resolution
    # -------------------------------------------------------------------------
    def _get_advance_payment_product_and_account(self):
        """Return (product, unearned_revenue_account) from Contractor ERP Settings."""
        self.ensure_one()
        company = self.company_id or self.env.company
        product = company.advance_payment_product_id
        if not product:
            raise UserError(_(
                "No Customer Advance Payment Product is configured for company '%s'.\n"
                "Please configure it under Contractor ERP -> Configuration -> Settings -> Customer Advance Payments & Recovery."
            ) % company.name)

        prod_c = product.with_company(company)
        unearned_acc = (
            prod_c.property_account_income_id
            or prod_c.categ_id.property_account_income_categ_id
        )
        if not unearned_acc:
            raise UserError(_(
                "Advance Payment Product '%s' does not have an Income / Unearned Revenue account configured "
                "(neither on the product nor on its product category)."
            ) % product.display_name)
        if unearned_acc.account_type in ('asset_receivable', 'liability_payable'):
            raise UserError(_(
                "Advance Payment Product account '%s' cannot be a Receivable or Payable account. "
                "Please configure an Unearned Revenue / Liability account on '%s'."
            ) % (unearned_acc.display_name, product.display_name))
        return product, unearned_acc

    # -------------------------------------------------------------------------
    # Mutual Exclusivity Constraints & Auto-Line Population
    # -------------------------------------------------------------------------
    @api.constrains(
        'is_advance_invoice',
        'allocate_advance',
        'has_retention',
        'is_retention_release_move',
        'move_type',
    )
    def _check_advance_mutual_exclusivity(self):
        for move in self:
            if move.is_advance_invoice and move.move_type not in ('out_invoice', 'out_refund'):
                raise ValidationError(_("'Is Advance' is only supported on Customer Invoices and Customer Credit Notes."))
            if move.allocate_advance and move.move_type not in ('out_invoice', 'out_refund'):
                raise ValidationError(_("'Allocate Advance' is only supported on Customer Invoices and Customer Credit Notes."))
            if move.is_advance_invoice and move.allocate_advance:
                raise ValidationError(_("An invoice cannot be both an Advance Invoice ('Is Advance') and Allocate Advance at the same time."))
            if move.is_advance_invoice and move.has_retention:
                raise ValidationError(_("Retention Withholding cannot be enabled on an Advance Invoice."))
            if move.is_advance_invoice and move.is_retention_release_move:
                raise ValidationError(_("A Retention Release Claim cannot be marked as an Advance Invoice."))
            if move.allocate_advance and move.is_retention_release_move:
                raise ValidationError(_("Advance Allocation cannot be enabled on a Retention Release Claim."))

    def _prepare_advance_invoice_line_vals(self, product, unearned_acc):
        self.ensure_one()
        vals = {
            'display_type': 'product',
            'product_id': product.id,
            'quantity': 1.0,
            'price_unit': product.lst_price or 0.0,
            'account_id': unearned_acc.id,
        }
        if 'project_id' in self._fields and self.project_id:
            vals['project_id'] = self.project_id.id
        return vals

    def _ensure_advance_invoice_line_in_memory(self):
        self.ensure_one()
        product, unearned_acc = self._get_advance_payment_product_and_account()
        matching = self.invoice_line_ids.filtered(lambda l: l.product_id == product)
        if matching:
            matching[0].account_id = unearned_acc
        else:
            vals = self._prepare_advance_invoice_line_vals(product, unearned_acc)
            vals['move_id'] = self.id
            new_line = self.env['account.move.line'].new(vals)
            new_line.account_id = unearned_acc
            self.invoice_line_ids += new_line

    def _ensure_persisted_advance_line(self):
        for move in self:
            if move.state == 'draft' and move.is_advance_invoice and move.move_type == 'out_invoice':
                product, unearned_acc = move._get_advance_payment_product_and_account()
                matching = move.invoice_line_ids.filtered(lambda l: l.product_id == product)
                if matching:
                    to_fix = matching.filtered(lambda l: l.account_id != unearned_acc)
                    if to_fix:
                        to_fix.with_context(skip_advance_auto_line=True).write({'account_id': unearned_acc.id})
                else:
                    move.with_context(skip_advance_auto_line=True).write({
                        'invoice_line_ids': [(0, 0, move._prepare_advance_invoice_line_vals(product, unearned_acc))],
                    })

    def onchange(self, values, field_names, fields_spec):
        if 'is_advance_invoice' in field_names:
            values = {key: val for key, val in values.items() if key != 'line_ids'}
            fields_spec = {key: val for key, val in fields_spec.items() if key != 'line_ids'}
        return super().onchange(values, field_names, fields_spec)

    @api.onchange('is_advance_invoice')
    def _onchange_is_advance_invoice(self):
        for move in self:
            if not move.is_advance_invoice:
                continue
            if move.move_type not in ('out_invoice', 'out_refund'):
                move.is_advance_invoice = False
                raise UserError(_("'Is Advance' is only available on Customer Invoices and Credit Notes."))
            move.allocate_advance = False
            if 'has_retention' in move._fields:
                move.has_retention = False
            if move.state == 'draft' and move.move_type == 'out_invoice':
                move._ensure_advance_invoice_line_in_memory()

    @api.onchange('allocate_advance')
    def _onchange_allocate_advance(self):
        for move in self:
            if move.allocate_advance:
                move.is_advance_invoice = False

    @api.onchange('has_retention')
    def _onchange_retention_clear_advance_flag(self):
        for move in self:
            if move.has_retention:
                move.is_advance_invoice = False

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if (
                vals.get('move_type') == 'out_refund'
                and vals.get('reversed_entry_id')
                and 'is_advance_invoice' not in vals
            ):
                orig = self.env['account.move'].browse(vals['reversed_entry_id'])
                if orig.is_advance_invoice:
                    vals['is_advance_invoice'] = True
        moves = super().create(vals_list)
        if not self.env.context.get('skip_advance_auto_line'):
            moves._ensure_persisted_advance_line()
        for move, vals in zip(moves, vals_list):
            if (
                move.allocate_advance
                and move.advance_allocation_type == 'amount'
                and 'advance_allocation_amount' in vals
                and 'advance_allocation_percent' not in vals
            ):
                move._inverse_advance_allocation_amount()
        return moves

    def write(self, vals):
        res = super().write(vals)
        if not self.env.context.get('skip_advance_auto_line') and (
            vals.get('is_advance_invoice') or 'project_id' in vals
        ):
            self._ensure_persisted_advance_line()
        return res

    # -------------------------------------------------------------------------
    # Available Balance, Allocation & Net Payable Computations
    # -------------------------------------------------------------------------
    def _get_advance_scope_domain(self, exclude_move_ids=None):
        """Build domain matching company, currency, commercial partner, and project scope."""
        self.ensure_one()
        partner = self.commercial_partner_id or self.partner_id.commercial_partner_id
        if not (self.company_id and self.currency_id and partner):
            return None
        exclude_ids = set(exclude_move_ids or [])
        current_id = self._origin.id if self._origin else (self.id if isinstance(self.id, int) else False)
        if current_id:
            exclude_ids.add(current_id)

        domain = [
            ('company_id', '=', self.company_id.id),
            ('currency_id', '=', self.currency_id.id),
            ('commercial_partner_id', '=', partner.id),
            ('state', '=', 'posted'),
        ]
        if 'project_id' in self._fields:
            if self.project_id:
                domain.append(('project_id', '=', self.project_id.id))
            else:
                domain.append(('project_id', '=', False))
        if exclude_ids:
            domain.append(('id', 'not in', list(exclude_ids)))
        return domain

    def _get_advance_invoice_paid_untaxed_amount(self, adv_inv):
        """Return actually paid portion of an advance invoice (excluding credit notes)."""
        round_amt = adv_inv.currency_id.round if adv_inv.currency_id else (lambda val: round(val, 2))
        paid_total = 0.0
        rec_lines = adv_inv.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')
        for rline in rec_lines:
            for partial in rline.matched_credit_ids:
                credit_move = partial.credit_move_id.move_id
                if credit_move and credit_move.move_type == 'out_refund':
                    continue
                paid_total += partial.debit_amount_currency or 0.0
        paid_total = round_amt(paid_total)
        if adv_inv.amount_total and adv_inv.amount_tax:
            ratio = (adv_inv.amount_untaxed or 0.0) / adv_inv.amount_total
            paid_untaxed = round_amt(paid_total * ratio)
        else:
            paid_untaxed = paid_total
        return min(max(0.0, paid_untaxed), max(0.0, adv_inv.amount_untaxed or 0.0))

    def _get_total_advance_collected(self, exclude_move_ids=None):
        """Return total customer advance collected (net of advance credit notes) in the invoice's scope."""
        self.ensure_one()
        round_amt = self.currency_id.round if self.currency_id else (lambda val: round(val, 2))
        scope_domain = self._get_advance_scope_domain(exclude_move_ids=exclude_move_ids)
        if not scope_domain:
            return 0.0

        adv_invoices = self.sudo().search(scope_domain + [
            ('move_type', '=', 'out_invoice'),
            ('is_advance_invoice', '=', True),
        ])
        adv_credit_notes = self.sudo().search(scope_domain + [
            ('move_type', '=', 'out_refund'),
            '|',
            ('is_advance_invoice', '=', True),
            ('reversed_entry_id.is_advance_invoice', '=', True),
        ])

        gross_adv_posted = sum(inv.amount_untaxed or 0.0 for inv in adv_invoices)
        adv_cn_total = sum(abs(cn.amount_untaxed or 0.0) for cn in adv_credit_notes)
        net_posted_advance = max(0.0, round_amt(gross_adv_posted - adv_cn_total))

        if self.company_id.advance_only_paid:
            total_paid = sum(self._get_advance_invoice_paid_untaxed_amount(inv) for inv in adv_invoices)
            return min(round_amt(total_paid), net_posted_advance)
        return net_posted_advance

    def _get_remaining_advance_amount(self, exclude_move_ids=None, allow_negative=False):
        """Compute remaining unallocated advance balance in the current invoice's scope."""
        self.ensure_one()
        round_amt = self.currency_id.round if self.currency_id else (lambda val: round(val, 2))
        scope_domain = self._get_advance_scope_domain(exclude_move_ids=exclude_move_ids)
        if not scope_domain:
            return 0.0

        available_pool = self._get_total_advance_collected(exclude_move_ids=exclude_move_ids)

        alloc_invoices = self.sudo().search(scope_domain + [
            ('move_type', '=', 'out_invoice'),
            ('allocate_advance', '=', True),
        ])
        alloc_reversals_domain = scope_domain + [
            ('move_type', '=', 'out_refund'),
            ('allocate_advance', '=', True),
        ]
        current_id = self._origin.id if self._origin else (self.id if isinstance(self.id, int) else False)
        if current_id:
            alloc_reversals_domain.append(('reversed_entry_id', '!=', current_id))
        alloc_reversals = self.sudo().search(alloc_reversals_domain)
        net_allocated = round_amt(
            sum(inv.advance_allocation_amount or 0.0 for inv in alloc_invoices)
            - sum(abs(cn.advance_allocation_amount or 0.0) for cn in alloc_reversals)
        )
        balance = round_amt(available_pool - net_allocated)
        return balance if allow_negative else max(0.0, balance)

    @api.depends(
        'partner_id',
        'commercial_partner_id',
        'company_id',
        'currency_id',
        'project_id',
        'allocate_advance',
        'move_type',
        'state',
    )
    def _compute_remaining_advance_amount(self):
        for move in self:
            if move.move_type in ('out_invoice', 'out_refund') and not move.is_advance_invoice:
                move.total_advance_collected = move._get_total_advance_collected()
                move.remaining_advance_amount = move._get_remaining_advance_amount()
            else:
                move.total_advance_collected = 0.0
                move.remaining_advance_amount = 0.0

    @api.depends(
        'allocate_advance',
        'advance_allocation_type',
        'advance_allocation_percent',
        'partner_id',
        'commercial_partner_id',
        'company_id',
        'currency_id',
        'project_id',
        'is_advance_invoice',
        'move_type',
    )
    def _compute_advance_allocation_amount(self):
        for move in self:
            if move.state == 'posted':
                continue
            round_amt = move.currency_id.round if move.currency_id else (lambda val: round(val, 2))
            if (
                not move.allocate_advance
                or move.is_advance_invoice
                or move.move_type not in ('out_invoice', 'out_refund')
            ):
                move.advance_allocation_amount = 0.0
            elif move.advance_allocation_type == 'percent':
                base = move._get_total_advance_collected()
                move.advance_allocation_amount = round_amt((base * (move.advance_allocation_percent or 0.0)) / 100.0)
            # When advance_allocation_type == 'amount', preserve the manually entered value.

    def _inverse_advance_allocation_amount(self):
        for move in self:
            if move.allocate_advance and move.advance_allocation_type == 'amount' and not move.is_advance_invoice:
                base = move._get_total_advance_collected()
                if base > 0.0:
                    move.advance_allocation_percent = round(((move.advance_allocation_amount or 0.0) / base) * 100.0, 4)
                else:
                    move.advance_allocation_percent = 0.0

    @api.onchange('advance_allocation_amount', 'advance_allocation_type', 'partner_id', 'project_id', 'currency_id')
    def _onchange_advance_allocation_amount(self):
        for move in self:
            if move.allocate_advance and move.advance_allocation_type == 'amount' and not move.is_advance_invoice:
                move._inverse_advance_allocation_amount()

    @api.depends(
        'amount_total',
        'has_retention',
        'retention_amount',
        'is_retention_release_move',
        'allocate_advance',
        'advance_allocation_amount',
        'is_advance_invoice',
    )
    def _compute_net_payable_after_deductions(self):
        for move in self:
            round_amt = move.currency_id.round if move.currency_id else (lambda val: round(val, 2))
            ret_amt = (
                move.retention_amount or 0.0
                if ('has_retention' in move._fields and move.has_retention and not move.is_retention_release_move)
                else 0.0
            )
            adv_amt = (
                move.advance_allocation_amount or 0.0
                if (move.allocate_advance and not move.is_advance_invoice)
                else 0.0
            )
            move.net_payable_after_deductions = round_amt(max(0.0, (move.amount_total or 0.0) - ret_amt - adv_amt))

    # -------------------------------------------------------------------------
    # Posting, Accounting Journal Entry & Reconciliation
    # -------------------------------------------------------------------------
    def _validate_advance_before_post(self):
        for move in self:
            if move.move_type == 'out_invoice' and move.is_advance_invoice:
                move._get_advance_payment_product_and_account()
                continue

            if move.move_type == 'out_invoice' and move.allocate_advance:
                move._get_advance_payment_product_and_account()
                rounding = move.currency_id.rounding if move.currency_id else 0.01
                round_amt = move.currency_id.round if move.currency_id else (lambda val: round(val, 2))
                alloc_amt = round_amt(move.advance_allocation_amount or 0.0)

                if float_compare(alloc_amt, 0.0, precision_rounding=rounding) <= 0:
                    raise UserError(_(
                        "Advance Allocated on invoice '%s' must be greater than zero when 'Allocate Advance' is enabled."
                    ) % (move.name or move.display_name))

                available = move._get_remaining_advance_amount()
                if float_compare(alloc_amt, available, precision_rounding=rounding) > 0:
                    raise UserError(_(
                        "Advance Allocated (%(alloc).2f) on invoice '%(inv)s' exceeds the available Remaining Advance balance (%(avail).2f)."
                    ) % {
                        'alloc': alloc_amt,
                        'inv': move.name or move.display_name,
                        'avail': available,
                    })

                ret_amt = (
                    move.retention_amount or 0.0
                    if ('has_retention' in move._fields and move.has_retention and not move.is_retention_release_move)
                    else 0.0
                )
                max_invoice_payable = round_amt(max(0.0, (move.amount_total or 0.0) - ret_amt))
                if float_compare(alloc_amt, max_invoice_payable, precision_rounding=rounding) > 0:
                    raise UserError(_(
                        "Advance Allocated (%(alloc).2f) on invoice '%(inv)s' cannot exceed the payable invoice balance after retention (%(max_pay).2f)."
                    ) % {
                        'alloc': alloc_amt,
                        'inv': move.name or move.display_name,
                        'max_pay': max_invoice_payable,
                    })

    def _create_and_post_advance_journal_entry(self, amount, is_reversal=False, label=None):
        """Create and post a balanced General Journal entry for Advance Recovery or Credit Note Reversal."""
        self.ensure_one()
        _product, unearned_acc = self._get_advance_payment_product_and_account()
        commercial_partner = self.commercial_partner_id or self.partner_id.commercial_partner_id
        trade_acc = (
            self.line_ids.filtered(lambda l: l.account_id.account_type == 'asset_receivable')[:1].account_id
            or commercial_partner.property_account_receivable_id
        )
        if not trade_acc:
            raise UserError(_("No Receivable account found for customer '%s'.") % self.partner_id.display_name)
        if unearned_acc == trade_acc:
            raise UserError(_("Advance Unearned Revenue account (%s) must be separate from Trade Receivable (%s).") % (
                unearned_acc.display_name, trade_acc.display_name,
            ))

        journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_("No General Journal found for company '%s' to post advance recovery.") % self.company_id.name)

        company_currency = self.company_id.currency_id
        move_date = self.invoice_date or self.date or fields.Date.context_today(self)
        if self.currency_id and self.currency_id != company_currency:
            company_amt = self.currency_id._convert(amount, company_currency, self.company_id, move_date)
        else:
            company_amt = amount

        line_curr_id = self.currency_id.id if self.currency_id else company_currency.id
        project_id = self.project_id.id if ('project_id' in self._fields and self.project_id) else False
        pid = commercial_partner.id
        ref_prefix = "Advance Recovery Reversal" if is_reversal else "Advance Recovery"

        if is_reversal:
            debit_acc, credit_acc = trade_acc, unearned_acc
            debit_name = label or f"Credit Note Advance Reversal: {self.name}"
            credit_name = label or f"Restore Unearned Revenue: {self.name}"
        else:
            debit_acc, credit_acc = unearned_acc, trade_acc
            debit_name = label or f"Advance Payment Recovery: {self.name}"
            credit_name = label or f"Trade Receivable Advance Offset: {self.name}"

        line_common = {
            'currency_id': line_curr_id,
            'partner_id': pid,
        }
        if project_id:
            line_common['project_id'] = project_id

        move_lines = [
            (0, 0, {
                **line_common,
                'name': debit_name,
                'account_id': debit_acc.id,
                'debit': company_amt,
                'credit': 0.0,
                'amount_currency': amount,
            }),
            (0, 0, {
                **line_common,
                'name': credit_name,
                'account_id': credit_acc.id,
                'debit': 0.0,
                'credit': company_amt,
                'amount_currency': -amount,
            }),
        ]

        je_vals = {
            'journal_id': journal.id,
            'company_id': self.company_id.id,
            'date': move_date,
            'ref': f"{ref_prefix}: {self.name}",
            'move_type': 'entry',
            'line_ids': move_lines,
        }
        if project_id:
            je_vals['project_id'] = project_id
        elif 'is_legacy_import' in self._fields and self.is_legacy_import:
            je_vals['is_legacy_import'] = True

        recovery_je = self.env['account.move'].with_company(self.company_id).sudo().create(je_vals)
        recovery_je.action_post()

        self.env['contractor.retention.register']._reconcile_account_lines(
            self, recovery_je, trade_acc, self.partner_id
        )
        return recovery_je

    def _post_advance_reversal_for_credit_note(self, orig_invoice):
        """Proportionally reverse advance recovery when a credit note is posted against an invoice with advance allocation."""
        self.ensure_one()
        if not (orig_invoice and orig_invoice.allocate_advance and orig_invoice.advance_allocation_amount > 0):
            return

        round_amt = self.currency_id.round if self.currency_id else (lambda val: round(val, 2))
        prior_reversals = self.sudo().search([
            ('move_type', '=', 'out_refund'),
            ('state', '=', 'posted'),
            ('reversed_entry_id', '=', orig_invoice.id),
            ('allocate_advance', '=', True),
            ('id', '!=', self.id),
        ])
        already_reversed = sum(abs(r.advance_allocation_amount or 0.0) for r in prior_reversals)
        max_reversible = max(0.0, round_amt((orig_invoice.advance_allocation_amount or 0.0) - already_reversed))
        if max_reversible <= 0.0:
            return

        if self.allocate_advance and self.advance_allocation_amount > 0:
            rev_amt = min(round_amt(self.advance_allocation_amount), max_reversible)
        else:
            orig_base = abs(orig_invoice.amount_untaxed or 0.0)
            ratio = min(1.0, abs(self.amount_untaxed or 0.0) / orig_base) if orig_base > 0 else 1.0
            rev_amt = min(round_amt((orig_invoice.advance_allocation_amount or 0.0) * ratio), max_reversible)

        if rev_amt <= 0.0:
            return

        rev_je = self._create_and_post_advance_journal_entry(
            rev_amt,
            is_reversal=True,
            label=f"Advance Reversal ({self.name} <- {orig_invoice.name})",
        )
        self.write({
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': rev_amt,
            'advance_recovery_move_id': rev_je.id,
        })
        self.message_post(
            body=Markup(_("<strong>Advance Recovery Reversed:</strong> Restored %s %.2f to customer advance pool via %s.")) % (
                self.currency_id.symbol or '', rev_amt, rev_je.name,
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_post(self):
        self._validate_advance_before_post()
        res = super().action_post()
        for move in self:
            if move.move_type == 'out_refund' and move.reversed_entry_id and not move.advance_recovery_move_id:
                orig = move.reversed_entry_id
                if orig.allocate_advance and orig.advance_allocation_amount > 0:
                    move._post_advance_reversal_for_credit_note(orig)
                continue

            if (
                move.move_type == 'out_invoice'
                and move.allocate_advance
                and not move.is_advance_invoice
                and move.advance_allocation_amount > 0
                and not move.advance_recovery_move_id
            ):
                recovery_je = move._create_and_post_advance_journal_entry(
                    move.advance_allocation_amount,
                    is_reversal=False,
                )
                move.advance_recovery_move_id = recovery_je.id
                move.message_post(
                    body=Markup(_("<strong>Advance Payment Allocated:</strong> Deducted %s %.2f via %s.")) % (
                        move.currency_id.symbol or '', move.advance_allocation_amount, recovery_je.name,
                    ),
                    message_type='notification',
                    subtype_xmlid='mail.mt_note',
                )
        return res

    # -------------------------------------------------------------------------
    # Reset to Draft & Cancellation Guards / Reversal
    # -------------------------------------------------------------------------
    def _check_and_cleanup_advance_on_reset_or_cancel(self):
        for move in self:
            if move.is_advance_invoice and move.move_type == 'out_invoice' and move.state == 'posted':
                rounding = move.currency_id.rounding if move.currency_id else 0.01
                remaining_without = move._get_remaining_advance_amount(
                    exclude_move_ids=self.ids,
                    allow_negative=True,
                )
                if float_compare(remaining_without, 0.0, precision_rounding=rounding) < 0:
                    raise UserError(_(
                        "Cannot reset or cancel Advance Invoice '%s' because %.2f of its advance balance has already been "
                        "allocated on posted customer invoices. Reset or issue credit notes for those invoices first."
                    ) % (move.name or move.display_name, abs(remaining_without)))

            rec_je = move.advance_recovery_move_id
            if rec_je and rec_je.state == 'posted':
                rec_je.sudo().line_ids.remove_move_reconcile()
                rec_je.sudo()._reverse_moves([{
                    'date': fields.Date.context_today(move),
                    'ref': f"Advance Recovery Reversal ({move.name})",
                }], cancel=True)
            if rec_je:
                move.advance_recovery_move_id = False

    def button_draft(self):
        self._check_and_cleanup_advance_on_reset_or_cancel()
        return super().button_draft()

    def button_cancel(self):
        self._check_and_cleanup_advance_on_reset_or_cancel()
        return super().button_cancel()

    def action_view_advance_recovery_move(self):
        self.ensure_one()
        if not self.advance_recovery_move_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.advance_recovery_move_id.display_name,
            'res_model': 'account.move',
            'res_id': self.advance_recovery_move_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }
