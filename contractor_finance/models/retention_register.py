# -*- coding: utf-8 -*-
import logging
from datetime import timedelta
from markupsafe import Markup
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class ContractorRetentionReleaseLine(models.Model):
    _name = 'contractor.retention.release.line'
    _description = 'Contractor Retention Release & Adjustment Line'
    _order = 'release_date desc, id desc'

    retention_id = fields.Many2one(
        'contractor.retention.register',
        string='Retention Dossier',
        required=True,
        ondelete='cascade',
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        related='retention_id.company_id',
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='retention_id.currency_id',
        readonly=True,
    )
    release_date = fields.Date(
        string='Posting Date',
        default=fields.Date.context_today,
        required=True,
    )
    release_type = fields.Selection([
        ('toc_partial', 'TOC Partial Release'),
        ('dlp_final', 'Final DLP Release'),
        ('backcharge', 'Defect Back-Charge Offset'),
        ('reversal', 'Credit Note / Draft Reversal'),
    ], string='Transaction Type', required=True, default='dlp_final')
    amount = fields.Monetary(
        string='Amount',
        currency_field='currency_id',
        required=True,
    )
    reference = fields.Char(string='Reference')
    notes = fields.Text(string='Notes / Justification')
    move_id = fields.Many2one(
        'account.move',
        string='Journal Entry',
        readonly=True,
        ondelete='restrict',
    )
    claim_invoice_id = fields.Many2one(
        'account.move',
        string='Release Claim Invoice / Bill',
        readonly=True,
        ondelete='restrict',
    )
    posted_by_id = fields.Many2one(
        'res.users',
        string='Posted By',
        default=lambda self: self.env.uid,
        readonly=True,
    )

    _positive_amount_check = models.Constraint(
        'CHECK(amount > 0)',
        'Retention release or adjustment amount must be strictly positive.',
    )

    def action_open_accounting_move(self):
        self.ensure_one()
        move = self.claim_invoice_id or self.move_id
        if not move:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': move.display_name,
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }


class ContractorRetentionRegister(models.Model):
    _name = 'contractor.retention.register'
    _description = 'Contractor Client & Subcontractor Retention Register'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.no.delete.mixin', 'contractor.reason.mixin']
    _order = 'dlp_expiry_date asc, id desc'

    name = fields.Char(
        string='Retention Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New Retention'),
        index=True,
    )
    retention_type = fields.Selection([
        ('client_receivable', 'Client Retention Receivable (AR)'),
        ('subcontractor_payable', 'Subcontractor Retention Payable (AP)'),
    ], string='Retention Classification', default='client_receivable', required=True, tracking=True)

    project_id = fields.Many2one(
        'project.project',
        string='Project Site',
        required=True,
        tracking=True,
        index=True,
    )
    partner_id = fields.Many2one(
        'res.partner',
        string='Contracting Party (Client / Subcontractor)',
        required=True,
        tracking=True,
        index=True,
    )
    invoice_id = fields.Many2one(
        'account.move',
        string='Source Invoice / Bill',
        tracking=True,
    )
    contract_amount = fields.Monetary(
        string='Certified Billing Base Amount',
        currency_field='currency_id',
        tracking=True,
    )
    retention_pct = fields.Float(
        string='Retention Percentage (%)',
        default=5.0,
        required=True,
        tracking=True,
    )
    retention_amount = fields.Monetary(
        string='Withheld Retention Amount',
        currency_field='currency_id',
        required=True,
        tracking=True,
    )
    released_amount = fields.Monetary(
        string='Released to Date',
        currency_field='currency_id',
        compute='_compute_release_balances',
        store=True,
    )
    backcharge_amount = fields.Monetary(
        string='Defect Back-Charges',
        currency_field='currency_id',
        compute='_compute_release_balances',
        store=True,
    )
    reversed_amount = fields.Monetary(
        string='Reversed / Cancelled',
        currency_field='currency_id',
        compute='_compute_release_balances',
        store=True,
    )
    remaining_amount = fields.Monetary(
        string='Remaining Balance Held',
        currency_field='currency_id',
        compute='_compute_release_balances',
        store=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        default=lambda self: self.env.company,
        required=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        related='company_id.currency_id',
        readonly=True,
    )
    retention_account_id = fields.Many2one(
        'account.account',
        string='Dedicated Retention GL Account',
        domain="[('company_ids', 'in', company_id)]",
    )

    # Defect Liability Period (DLP)
    dlp_start_date = fields.Date(
        string='DLP Commencement Date',
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    dlp_duration_days = fields.Integer(
        string='DLP Duration (Days)',
        default=365,
        required=True,
        tracking=True,
        help='Standard DLP is typically 365 or 400 calendar days following Taking Over Certificate (TOC).',
    )
    dlp_expiry_date = fields.Date(
        string='DLP Expiry Date',
        compute='_compute_dlp_expiry',
        store=True,
        tracking=True,
        index=True,
    )
    is_current_classification = fields.Boolean(
        string='Classified as Current (<= 12M)',
        compute='_compute_current_classification',
        store=True,
        help='Classifies retention as Current Asset/Liability if maturing within 12 months from report date, otherwise Non-Current.',
    )

    # Retention Bond / Bank Guarantee Alternative Tracking
    secured_by_bond = fields.Boolean(
        string='Secured by Retention Bond / BG',
        default=False,
        tracking=True,
        help='Enable when cash retention has been replaced or backed by an approved Bank Guarantee / Retention Bond.',
    )
    bond_reference = fields.Char(string='Bond / Bank Guarantee No.', tracking=True)
    bond_bank_name = fields.Char(string='Issuing Bank Name')
    bond_amount = fields.Monetary(string='Bond Coverage Amount', currency_field='currency_id')
    bond_expiry_date = fields.Date(string='Bond Expiry Date', tracking=True)

    maturity_alert_sent = fields.Boolean(string='30-Day Maturity Alert Sent', default=False, copy=False)
    bond_alert_sent = fields.Boolean(string='Bond Expiry Alert Sent', default=False, copy=False)

    # Snag List Rectification Hard-Stop Gate
    snags_rectified_confirmed = fields.Boolean(
        string='Snag List Rectification Certified by PM',
        default=False,
        tracking=True,
        copy=False,
    )
    snag_confirmation_date = fields.Datetime(
        string='PM Certification Date',
        readonly=True,
        copy=False,
    )
    snag_confirmed_by_id = fields.Many2one(
        'res.users',
        string='PM Certifying Snags',
        readonly=True,
        copy=False,
    )
    snag_notes = fields.Text(
        string='Snag Rectification & Final Handover Notes',
        copy=False,
    )
    snag_attachment_ids = fields.Many2many(
        'ir.attachment',
        'contractor_retention_snag_attachment_rel',
        'retention_id',
        'attachment_id',
        string='Snag Clearance & TOC Certificates',
    )

    state = fields.Selection([
        ('held', 'Held Under DLP'),
        ('dlp_expired_flagged', 'DLP Expired (Awaiting Snags)'),
        ('snag_cleared', 'Snags Rectified (Ready for Approval)'),
        ('approved_for_release', 'Approved for Release'),
        ('partially_released', 'Partially Released (TOC)'),
        ('released', 'Released / Settled'),
        ('cancelled', 'Cancelled / Reversed'),
    ], string='Status', default='held', required=True, tracking=True, copy=False, index=True)

    approver_id = fields.Many2one(
        'res.users',
        string='Release Approved By',
        readonly=True,
        copy=False,
    )
    approval_date = fields.Datetime(
        string='Approval Date',
        readonly=True,
        copy=False,
    )
    withholding_move_id = fields.Many2one(
        'account.move',
        string='Retention Withholding Journal Entry',
        readonly=True,
        copy=False,
    )
    release_move_id = fields.Many2one(
        'account.move',
        string='Latest Retention Release Entry',
        readonly=True,
        copy=False,
    )
    released_by_id = fields.Many2one(
        'res.users',
        string='Released By',
        readonly=True,
        copy=False,
    )
    release_date = fields.Datetime(
        string='Disbursement / Invoicing Date',
        readonly=True,
        copy=False,
    )
    release_line_ids = fields.One2many(
        'contractor.retention.release.line',
        'retention_id',
        string='Releases, Back-Charges & Adjustments',
    )

    @api.depends('retention_amount', 'release_line_ids.amount', 'release_line_ids.release_type')
    def _compute_release_balances(self):
        for rec in self:
            released = sum(rec.release_line_ids.filtered(
                lambda l: l.release_type in ('toc_partial', 'dlp_final')
            ).mapped('amount'))
            backcharge = sum(rec.release_line_ids.filtered(
                lambda l: l.release_type == 'backcharge'
            ).mapped('amount'))
            reversed_amt = sum(rec.release_line_ids.filtered(
                lambda l: l.release_type == 'reversal'
            ).mapped('amount'))
            rec.released_amount = round(released, 2)
            rec.backcharge_amount = round(backcharge, 2)
            rec.reversed_amount = round(reversed_amt, 2)
            rec.remaining_amount = max(0.0, round(
                (rec.retention_amount or 0.0) - released - backcharge - reversed_amt, 2
            ))

    @api.depends('dlp_start_date', 'dlp_duration_days')
    def _compute_dlp_expiry(self):
        for rec in self:
            if rec.dlp_start_date:
                rec.dlp_expiry_date = rec.dlp_start_date + timedelta(days=rec.dlp_duration_days)
            else:
                rec.dlp_expiry_date = False

    @api.depends('dlp_expiry_date')
    def _compute_current_classification(self):
        today = fields.Date.context_today(self)
        horizon = today + timedelta(days=365)
        for rec in self:
            if rec.dlp_expiry_date:
                rec.is_current_classification = rec.dlp_expiry_date <= horizon
            else:
                rec.is_current_classification = True

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New Retention')) == _('New Retention'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.retention.register') or _('New Retention')
        return super().create(vals_list)

    @api.model
    def _cron_check_dlp_expiry(self):
        """Daily check: refresh Current/Non-Current classification, flag expired DLPs, and alert approaching maturities/bonds."""
        today = fields.Date.context_today(self)
        horizon_12m = today + timedelta(days=365)
        alert_30d = today + timedelta(days=30)

        open_recs = self.search([('state', 'not in', ('released', 'cancelled'))])
        for rec in open_recs:
            expected_current = (rec.dlp_expiry_date <= horizon_12m) if rec.dlp_expiry_date else True
            if rec.is_current_classification != expected_current:
                rec.write({'is_current_classification': expected_current})

            if rec.dlp_expiry_date and today < rec.dlp_expiry_date <= alert_30d and not rec.maturity_alert_sent:
                rec.write({'maturity_alert_sent': True})
                rec.message_post(
                    body=Markup(_(
                        "<strong>DLP Maturity Alert (&lt;= 30 Days):</strong> Retention %s (%s %.2f) "
                        "reaches DLP expiry on %s. Initiate snag inspection."
                    )) % (rec.name, rec.currency_id.symbol or '', rec.remaining_amount, rec.dlp_expiry_date),
                    message_type='notification',
                    subtype_xmlid='mail.mt_note',
                )

            if rec.secured_by_bond and rec.bond_expiry_date and rec.bond_expiry_date <= alert_30d and not rec.bond_alert_sent:
                rec.write({'bond_alert_sent': True})
                rec.message_post(
                    body=Markup(_(
                        "<strong>Retention Bond Expiry Alert:</strong> Guarantee %s expires on %s. "
                        "Request extension or replace with cash retention."
                    )) % (rec.bond_reference or rec.name, rec.bond_expiry_date),
                    message_type='notification',
                    subtype_xmlid='mail.mt_note',
                )

        expired = self.search([
            ('state', '=', 'held'),
            ('dlp_expiry_date', '<=', today),
        ])
        for rec in expired:
            rec.write({'state': 'dlp_expired_flagged'})
            rec.message_post(
                body=Markup(_("<strong>DLP Expired:</strong> Defect Liability Period concluded on %s. Awaiting PM snag rectification clearance.")) % rec.dlp_expiry_date,
                message_type='notification',
                subtype_xmlid='mail.mt_note',
            )

    def action_confirm_snags_rectified(self):
        """Allows Project Manager to certify that snag list items are 100% completed."""
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_project_manager'):
            raise UserError(_("Access Denied: Only a Contractor Project Manager can certify snag list rectification."))

        if not self.snag_attachment_ids and not (self.snag_notes and len(self.snag_notes.strip()) >= 15):
            raise UserError(_("Please attach the signed Snag Clearance Certificate or document thorough rectification notes."))

        next_state = 'approved_for_release' if self.approver_id else 'snag_cleared'
        self.write({
            'snags_rectified_confirmed': True,
            'snag_confirmed_by_id': self.env.user.id,
            'snag_confirmation_date': fields.Datetime.now(),
            'state': next_state,
        })
        self.message_post(
            body=Markup(_("<strong>Snag List Cleared:</strong> Project Manager %s certified all snag items complete.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def _action_open_move(self, move):
        self.ensure_one()
        if not move:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': move.display_name,
            'res_model': 'account.move',
            'res_id': move.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_view_invoice(self):
        return self._action_open_move(self.invoice_id)

    def action_view_withholding_move(self):
        return self._action_open_move(self.withholding_move_id)

    def action_view_release_move(self):
        return self._action_open_move(self.release_move_id)

    def action_approve_retention_release(self):
        """Management authorization for retention release with strict snag gate."""
        self.ensure_one()
        if not self.snags_rectified_confirmed:
            raise UserError(_(
                "Snag Rectification Governance Hard-Stop:\n\n"
                "Retention release blocked. Project Manager snag rectification has not been certified for project '%s'.\n"
                "All outstanding defect items must be completed before release authorization."
            ) % self.project_id.name)

        threshold = self.company_id.po_md_approval_threshold or 50000.0
        requires_md = self.remaining_amount >= threshold
        required_group = 'contractor_core.group_contractor_md' if requires_md else 'contractor_core.group_contractor_manager'

        if not self.env.user.has_group(required_group):
            role_title = _("Managing Director") if requires_md else _("Contractor Manager")
            raise UserError(_("Access Denied: Only a %s can authorize retention release of %s %.2f.") % (
                role_title, self.currency_id.symbol or '', self.remaining_amount
            ))

        self.write({
            'state': 'approved_for_release',
            'approver_id': self.env.user.id,
            'approval_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Retention Release Approved:</strong> Authorized by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    @api.model
    def _reconcile_account_lines(self, move_a, move_b, account, partner):
        """Reconcile matching open lines across two posted moves for a reconcilable account and partner."""
        if not (move_a and move_b and account and account.reconcile and partner):
            return False
        commercial_partner = partner.commercial_partner_id
        lines = (move_a.line_ids | move_b.line_ids).filtered(
            lambda l: l.account_id == account
            and l.partner_id == commercial_partner
            and not l.reconciled
            and abs(l.amount_residual) > 0.0
        )
        if lines and any(l.debit > 0 for l in lines) and any(l.credit > 0 for l in lines):
            lines.reconcile()
            return True
        return False

    def _resolve_retention_accounts(self):
        """Return (trade_account, retention_account) ensuring a distinct retention GL account is configured."""
        self.ensure_one()
        trade_acc = (
            self.partner_id.property_account_receivable_id
            if self.retention_type == 'client_receivable'
            else self.partner_id.property_account_payable_id
        )
        default_ret_acc = (
            self.company_id.default_client_retention_account_id
            if self.retention_type == 'client_receivable'
            else self.company_id.default_subcontractor_retention_account_id
        )
        ret_acc = self.retention_account_id or default_ret_acc
        if not ret_acc:
            raise UserError(_(
                "Dedicated Retention GL Account is not configured for '%s'. "
                "Please set it on the Retention Record or under Settings -> Financial Controls -> Default GL Accounts."
            ) % self.name)
        if trade_acc and ret_acc == trade_acc:
            raise UserError(_(
                "Dedicated Retention GL Account (%s) cannot be the same as Trade Receivable/Payable (%s). "
                "Configure a dedicated Retention account so normal AR/AP ageing stays accurate."
            ) % (ret_acc.display_name, trade_acc.display_name))
        return trade_acc, ret_acc

    def _post_retention_release_tranche(
        self,
        amount,
        release_type='dlp_final',
        release_date=None,
        create_commercial_invoice=False,
        notes='',
    ):
        """Post a full or partial retention release (JE or commercial claim invoice/bill) and update ledger balances."""
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_senior_accountant')):
            raise AccessError(_("Access Denied: Only Senior Accountants or Managers can release retention entries."))
        if self.state in ('released', 'cancelled'):
            raise UserError(_("This retention dossier is already closed (%s).") % self.state)

        release_amt = round(float(amount or 0.0), 2)
        if release_amt <= 0.0:
            raise UserError(_("Release amount must be strictly positive."))
        if release_amt > (self.remaining_amount + 0.01):
            raise UserError(_(
                "Release amount (%.2f) exceeds remaining held retention (%.2f)."
            ) % (release_amt, self.remaining_amount))
        release_amt = min(release_amt, self.remaining_amount)

        if release_type == 'dlp_final':
            if not self.snags_rectified_confirmed:
                raise UserError(_(
                    "Final DLP release blocked: Project Manager snag rectification has not been certified for '%s'."
                ) % self.project_id.name)
            if self.state not in ('approved_for_release', 'partially_released') and not self.approver_id:
                raise UserError(_("Retention must be approved by management prior to final release."))
        elif release_type == 'toc_partial':
            threshold = self.company_id.po_md_approval_threshold or 50000.0
            requires_md = release_amt >= threshold
            required_group = 'contractor_core.group_contractor_md' if requires_md else 'contractor_core.group_contractor_manager'
            if not self.approver_id and not (self.env.su or self.env.user.has_group(required_group)):
                raise UserError(_("Partial TOC release requires Manager (or MD above threshold) authorization."))

        post_date = release_date or fields.Date.context_today(self)
        trade_acc, ret_acc = self._resolve_retention_accounts()
        if not trade_acc:
            raise UserError(_("Trade Receivable/Payable account is missing on partner '%s'.") % self.partner_id.name)

        type_label = _('TOC Partial Release') if release_type == 'toc_partial' else _('Final DLP Retention Release')
        claim_invoice = self.env['account.move']
        posted_move = self.env['account.move']

        if create_commercial_invoice:
            move_type = 'out_invoice' if self.retention_type == 'client_receivable' else 'in_invoice'
            inv_vals = {
                'move_type': move_type,
                'partner_id': self.partner_id.id,
                'company_id': self.company_id.id,
                'invoice_date': post_date,
                'ref': f"{type_label} - {self.name}",
                'invoice_origin': self.name,
                'project_id': self.project_id.id,
                'has_retention': False,
                'is_retention_release_move': True,
                'invoice_line_ids': [(0, 0, {
                    'display_type': 'product',
                    'name': f"{type_label}: {self.name} ({self.project_id.name})",
                    'account_id': ret_acc.id,
                    'quantity': 1.0,
                    'price_unit': release_amt,
                    'tax_ids': [(5, 0, 0)],
                    'project_id': self.project_id.id,
                })],
            }
            claim_invoice = self.env['account.move'].create(inv_vals)
            claim_invoice.action_post()
            posted_move = claim_invoice
        else:
            journal = self.env['account.journal'].search([
                ('type', '=', 'general'),
                ('company_id', '=', self.company_id.id),
            ], limit=1)
            if not journal:
                raise UserError(_("No General Journal found for company '%s'.") % self.company_id.name)

            move_lines = []
            if self.retention_type == 'client_receivable':
                move_lines.append((0, 0, {
                    'name': f"{type_label}: {self.name} - {self.project_id.name}",
                    'account_id': trade_acc.id,
                    'debit': release_amt,
                    'credit': 0.0,
                    'partner_id': self.partner_id.id,
                    'project_id': self.project_id.id,
                }))
                move_lines.append((0, 0, {
                    'name': f"Clear Retention Receivable: {self.name}",
                    'account_id': ret_acc.id,
                    'debit': 0.0,
                    'credit': release_amt,
                    'partner_id': self.partner_id.id,
                    'project_id': self.project_id.id,
                }))
            else:
                move_lines.append((0, 0, {
                    'name': f"Clear Subcontractor Retention: {self.name}",
                    'account_id': ret_acc.id,
                    'debit': release_amt,
                    'credit': 0.0,
                    'partner_id': self.partner_id.id,
                    'project_id': self.project_id.id,
                }))
                move_lines.append((0, 0, {
                    'name': f"{type_label}: {self.name}",
                    'account_id': trade_acc.id,
                    'debit': 0.0,
                    'credit': release_amt,
                    'partner_id': self.partner_id.id,
                    'project_id': self.project_id.id,
                }))

            posted_move = self.env['account.move'].create({
                'journal_id': journal.id,
                'company_id': self.company_id.id,
                'date': post_date,
                'ref': f"Retention Release {self.name}",
                'move_type': 'entry',
                'project_id': self.project_id.id,
                'line_ids': move_lines,
            })
            posted_move.action_post()

        self._reconcile_account_lines(self.withholding_move_id, posted_move, ret_acc, self.partner_id)

        self.env['contractor.retention.release.line'].create({
            'retention_id': self.id,
            'release_date': post_date,
            'release_type': release_type,
            'amount': release_amt,
            'reference': posted_move.name,
            'notes': notes,
            'move_id': posted_move.id,
            'claim_invoice_id': claim_invoice.id if claim_invoice else False,
            'posted_by_id': self.env.uid,
        })

        new_state = 'released' if self.remaining_amount <= 0.01 else 'partially_released'
        self.write({
            'state': new_state,
            'released_by_id': self.env.uid,
            'release_date': fields.Datetime.now(),
            'release_move_id': posted_move.id,
        })
        self.message_post(
            body=Markup(_("<strong>%s Posted:</strong> %s %.2f via %s (Remaining: %s %.2f).")) % (
                type_label, self.currency_id.symbol or '', release_amt,
                posted_move.name, self.currency_id.symbol or '', self.remaining_amount,
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return posted_move

    @api.model
    def _get_project_report_meta(self, project):
        if not project:
            return {'revised_contract_value': 0.0, 'toc_date': False, 'retention_pct': 0.0, 'retention_cap_pct': 0.0}
        return {
            'revised_contract_value': getattr(project, 'revised_contract_value', 0.0) or 0.0,
            'toc_date': getattr(project, 'toc_date', False),
            'retention_pct': getattr(project, 'retention_pct', 0.0) or 0.0,
            'retention_cap_pct': getattr(project, 'retention_cap_pct', 0.0) or 0.0,
        }

    def action_release_retention(self):
        """Posts accounting entry moving full remaining retention back to trade ledger."""
        self.ensure_one()
        self._post_retention_release_tranche(
            amount=self.remaining_amount,
            release_type='dlp_final',
            release_date=fields.Date.context_today(self),
            create_commercial_invoice=False,
        )
        return True

    def action_open_release_wizard(self):
        self.ensure_one()
        return {
            'name': _('Release / Claim Retention Tranche'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.retention.release.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_retention_id': self.id,
                'default_release_amount': round(self.remaining_amount / 2.0, 2) if self.state == 'held' else self.remaining_amount,
                'default_release_type': 'dlp_final' if self.snags_rectified_confirmed else 'toc_partial',
            },
        }

    def action_open_backcharge_wizard(self):
        self.ensure_one()
        if self.retention_type != 'subcontractor_payable':
            raise UserError(_("Defect back-charge deductions apply only to Subcontractor Retention Payables."))
        return {
            'name': _('Deduct Defect Back-Charge from Retention'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.retention.backcharge.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_retention_id': self.id,
                'default_backcharge_amount': self.remaining_amount,
                'default_offset_account_id': self.company_id.default_retention_backcharge_account_id.id,
            },
        }

    def action_print_retention_statement(self):
        self.ensure_one()
        return self.env.ref('contractor_finance.action_report_retention_statement').report_action(self)

    def write(self, vals):
        allowed_meta_fields = {
            'message_follower_ids', 'message_ids', 'activity_ids',
            'message_main_attachment_id', 'website_message_ids',
            'last_action_reason', 'last_action_by_id', 'last_action_date',
            'is_current_classification', 'maturity_alert_sent', 'bond_alert_sent',
        }
        if any(rec.state in ('released', 'cancelled') for rec in self) and not set(vals.keys()).issubset(allowed_meta_fields):
            raise UserError(_("Closed (Released or Cancelled) Retention Register records are locked and cannot be modified."))
        return super().write(vals)


class ContractorRetentionReleaseWizard(models.TransientModel):
    _name = 'contractor.retention.release.wizard'
    _description = 'Retention Partial or Final Release Wizard'

    retention_id = fields.Many2one('contractor.retention.register', string='Retention Dossier', required=True)
    currency_id = fields.Many2one('res.currency', related='retention_id.currency_id', readonly=True)
    remaining_amount = fields.Monetary(related='retention_id.remaining_amount', readonly=True)
    release_type = fields.Selection([
        ('toc_partial', 'TOC Partial Release (50% Practical Completion)'),
        ('dlp_final', 'Final DLP Release (Snags Cleared)'),
    ], string='Release Milestone', required=True, default='toc_partial')
    release_amount = fields.Monetary(string='Amount to Release', currency_field='currency_id', required=True)
    release_date = fields.Date(string='Release Date', default=fields.Date.context_today, required=True)
    create_commercial_invoice = fields.Boolean(
        string='Generate Release Claim Invoice / Vendor Bill',
        default=True,
        help='If checked, generates a formal Tax-Exempt Release Claim Invoice (or Subcontractor Bill) against the Retention GL account without double-counting P&L revenue/expense.',
    )
    notes = fields.Text(string='Release Remarks / TOC Ref')

    def action_confirm_release(self):
        self.ensure_one()
        self.retention_id._post_retention_release_tranche(
            amount=self.release_amount,
            release_type=self.release_type,
            release_date=self.release_date,
            create_commercial_invoice=self.create_commercial_invoice,
            notes=self.notes or '',
        )
        return {'type': 'ir.actions.act_window_close'}


class ContractorRetentionBackchargeWizard(models.TransientModel):
    _name = 'contractor.retention.backcharge.wizard'
    _description = 'Subcontractor Retention Defect Back-Charge Wizard'

    retention_id = fields.Many2one('contractor.retention.register', string='Retention Dossier', required=True)
    company_id = fields.Many2one('res.company', related='retention_id.company_id', readonly=True)
    currency_id = fields.Many2one('res.currency', related='retention_id.currency_id', readonly=True)
    remaining_amount = fields.Monetary(related='retention_id.remaining_amount', readonly=True)
    backcharge_amount = fields.Monetary(string='Back-Charge Amount', currency_field='currency_id', required=True)
    offset_account_id = fields.Many2one(
        'account.account',
        string='Rectification Offset / Income Account',
        required=True,
        domain="[('company_ids', 'in', company_id), ('account_type', 'in', ('income', 'income_other', 'expense', 'expense_direct_cost'))]",
    )
    date = fields.Date(string='Posting Date', default=fields.Date.context_today, required=True)
    reason = fields.Text(string='Defect Rectification Justification', required=True)

    def action_confirm_backcharge(self):
        self.ensure_one()
        ret = self.retention_id
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_manager')):
            raise AccessError(_("Access Denied: Only a Contractor Manager can authorize retention back-charge forfeitures."))
        if ret.retention_type != 'subcontractor_payable':
            raise UserError(_("Back-charges can only be deducted from Subcontractor Retention Payables."))
        if ret.state in ('released', 'cancelled'):
            raise UserError(_("Cannot post a back-charge on a closed retention record."))

        amt = round(float(self.backcharge_amount or 0.0), 2)
        if amt <= 0.0 or amt > (ret.remaining_amount + 0.01):
            raise UserError(_("Back-charge amount must be between 0.01 and %.2f.") % ret.remaining_amount)
        amt = min(amt, ret.remaining_amount)

        _trade_acc, ret_acc = ret._resolve_retention_accounts()
        journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', ret.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_("No General Journal found for company '%s'.") % ret.company_id.name)

        move = self.env['account.move'].create({
            'journal_id': journal.id,
            'company_id': ret.company_id.id,
            'date': self.date,
            'ref': f"Retention Back-Charge {ret.name}",
            'move_type': 'entry',
            'project_id': ret.project_id.id,
            'line_ids': [
                (0, 0, {
                    'name': f"Defect Back-Charge Deduction: {ret.name} ({ret.partner_id.name})",
                    'account_id': ret_acc.id,
                    'debit': amt,
                    'credit': 0.0,
                    'partner_id': ret.partner_id.id,
                    'project_id': ret.project_id.id,
                }),
                (0, 0, {
                    'name': f"Defect Rectification Offset: {self.reason}",
                    'account_id': self.offset_account_id.id,
                    'debit': 0.0,
                    'credit': amt,
                    'partner_id': ret.partner_id.id,
                    'project_id': ret.project_id.id,
                }),
            ],
        })
        move.action_post()
        ret._reconcile_account_lines(ret.withholding_move_id, move, ret_acc, ret.partner_id)

        self.env['contractor.retention.release.line'].create({
            'retention_id': ret.id,
            'release_date': self.date,
            'release_type': 'backcharge',
            'amount': amt,
            'reference': move.name,
            'notes': self.reason,
            'move_id': move.id,
            'posted_by_id': self.env.uid,
        })
        if ret.remaining_amount <= 0.01:
            ret.write({
                'state': 'released',
                'released_by_id': self.env.uid,
                'release_date': fields.Datetime.now(),
                'release_move_id': move.id,
            })
        else:
            ret.write({'state': 'partially_released'})

        ret.message_post(
            body=Markup(_("<strong>Defect Back-Charge Posted:</strong> %s %.2f deducted via %s. Reason: %s")) % (
                ret.currency_id.symbol or '', amt, move.name, self.reason,
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return {'type': 'ir.actions.act_window_close'}


# =========================================================================
# Integration with Invoices & Vendor Bills
# =========================================================================
class AccountMoveRetentionExtension(models.Model):
    _inherit = 'account.move'

    has_retention = fields.Boolean(
        string='Subject to Retention Withholding',
        default=False,
        tracking=True,
    )
    is_retention_release_move = fields.Boolean(
        string='Is Retention Release Claim',
        default=False,
        copy=False,
    )
    retention_pct = fields.Float(
        string='Retention Rate (%)',
        default=5.0,
        tracking=True,
    )
    retention_amount = fields.Monetary(
        string='Retention Amount Withheld',
        currency_field='currency_id',
        compute='_compute_retention_amount',
        store=True,
        readonly=False,
        tracking=True,
    )
    retention_cap_remaining = fields.Monetary(
        string='Remaining Retention Cap',
        currency_field='currency_id',
        compute='_compute_retention_cap_remaining',
    )
    net_payable_after_retention = fields.Monetary(
        string='Net Payable / Due After Retention',
        currency_field='currency_id',
        compute='_compute_net_payable_after_retention',
        store=True,
    )
    retention_account_id = fields.Many2one(
        'account.account',
        string='Dedicated Retention Account',
        domain="[('company_ids', 'in', company_id), ('reconcile', '=', True)]",
    )
    retention_register_id = fields.Many2one(
        'contractor.retention.register',
        string='Linked Retention Register Record',
        readonly=True,
        copy=False,
    )

    @api.onchange('has_retention', 'project_id', 'move_type', 'company_id')
    def _onchange_retention_defaults(self):
        for move in self:
            if not move.has_retention:
                continue
            proj = getattr(move, 'project_id', False)
            if proj and 'retention_pct' in proj._fields and proj.retention_pct:
                move.retention_pct = proj.retention_pct
            elif move.company_id and move.company_id.default_retention_pct:
                move.retention_pct = move.company_id.default_retention_pct
            if not move.retention_account_id and move.company_id:
                if move.move_type in ('out_invoice', 'out_refund'):
                    move.retention_account_id = move.company_id.default_client_retention_account_id
                elif move.move_type in ('in_invoice', 'in_refund'):
                    move.retention_account_id = move.company_id.default_subcontractor_retention_account_id

    @api.model
    def _get_project_remaining_retention_cap(self, move):
        proj = getattr(move, 'project_id', False)
        if (
            move.move_type == 'out_invoice'
            and proj
            and 'retention_cap_pct' in proj._fields
            and proj.retention_cap_pct > 0.0
            and getattr(proj, 'revised_contract_value', 0.0) > 0.0
        ):
            cap_limit = round((proj.revised_contract_value * proj.retention_cap_pct) / 100.0, 2)
            prior_dom = [
                ('project_id', '=', proj.id),
                ('retention_type', '=', 'client_receivable'),
                ('state', '!=', 'cancelled'),
            ]
            if move.retention_register_id:
                prior_dom.append(('id', '!=', move.retention_register_id.id))
            prior_rets = self.env['contractor.retention.register'].search(prior_dom)
            prior_held = sum((r.retention_amount or 0.0) - (r.reversed_amount or 0.0) for r in prior_rets)
            return True, max(0.0, round(cap_limit - prior_held, 2))
        return False, 0.0

    def _compute_retention_cap_remaining(self):
        for move in self:
            has_cap, cap_rem = self._get_project_remaining_retention_cap(move)
            move.retention_cap_remaining = cap_rem if (has_cap and move.has_retention and not move.is_retention_release_move) else 0.0

    @api.depends('has_retention', 'retention_pct', 'amount_untaxed', 'move_type', 'project_id', 'is_retention_release_move')
    def _compute_retention_amount(self):
        for move in self:
            if move.has_retention and move.amount_untaxed and not move.is_retention_release_move:
                raw_amt = round((move.amount_untaxed * (move.retention_pct or 0.0)) / 100.0, 2)
                has_cap, cap_rem = self._get_project_remaining_retention_cap(move)
                move.retention_amount = min(raw_amt, cap_rem) if has_cap else raw_amt
            else:
                move.retention_amount = 0.0

    @api.depends('has_retention', 'retention_amount', 'amount_total', 'is_retention_release_move')
    def _compute_net_payable_after_retention(self):
        for move in self:
            if move.has_retention and not move.is_retention_release_move:
                move.net_payable_after_retention = round(max(0.0, (move.amount_total or 0.0) - (move.retention_amount or 0.0)), 2)
            else:
                move.net_payable_after_retention = move.amount_total or 0.0

    def action_view_retention_register(self):
        self.ensure_one()
        if not self.retention_register_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.retention_register_id.display_name,
            'res_model': 'contractor.retention.register',
            'res_id': self.retention_register_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def _post_retention_reversal_for_credit_note(self, credit_move, orig_reg):
        """Proportionally reverse retention when a credit note / reversal is posted against a retention invoice/bill."""
        if not (orig_reg and orig_reg.state != 'cancelled' and orig_reg.remaining_amount > 0):
            return
        rev_amt = round((abs(credit_move.amount_untaxed) * (orig_reg.retention_pct or 0.0)) / 100.0, 2)
        rev_amt = min(rev_amt, orig_reg.remaining_amount)
        if rev_amt <= 0.0:
            return

        trade_acc, ret_acc = orig_reg._resolve_retention_accounts()
        journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', credit_move.company_id.id),
        ], limit=1)
        if not journal:
            raise UserError(_("No General Journal found for company '%s'.") % credit_move.company_id.name)

        r_type = orig_reg.retention_type
        pid = orig_reg.partner_id.id
        proj_id = orig_reg.project_id.id
        if r_type == 'client_receivable':
            lines = [
                (0, 0, {
                    'name': f"Credit Note Retention Reversal: {credit_move.name}",
                    'account_id': trade_acc.id,
                    'debit': rev_amt,
                    'credit': 0.0,
                    'partner_id': pid,
                    'project_id': proj_id,
                }),
                (0, 0, {
                    'name': f"Reverse Retention Withheld: {orig_reg.name}",
                    'account_id': ret_acc.id,
                    'debit': 0.0,
                    'credit': rev_amt,
                    'partner_id': pid,
                    'project_id': proj_id,
                }),
            ]
        else:
            lines = [
                (0, 0, {
                    'name': f"Reverse Subcontractor Retention: {orig_reg.name}",
                    'account_id': ret_acc.id,
                    'debit': rev_amt,
                    'credit': 0.0,
                    'partner_id': pid,
                    'project_id': proj_id,
                }),
                (0, 0, {
                    'name': f"Debit Note Retention Reversal: {credit_move.name}",
                    'account_id': trade_acc.id,
                    'debit': 0.0,
                    'credit': rev_amt,
                    'partner_id': pid,
                    'project_id': proj_id,
                }),
            ]

        rev_je = self.env['account.move'].create({
            'journal_id': journal.id,
            'company_id': credit_move.company_id.id,
            'date': credit_move.invoice_date or fields.Date.context_today(credit_move),
            'ref': f"Retention Reversal: {credit_move.name}",
            'move_type': 'entry',
            'project_id': proj_id,
            'line_ids': lines,
        })
        rev_je.action_post()

        Register = self.env['contractor.retention.register']
        Register._reconcile_account_lines(credit_move, rev_je, trade_acc, orig_reg.partner_id)
        Register._reconcile_account_lines(orig_reg.withholding_move_id, rev_je, ret_acc, orig_reg.partner_id)

        self.env['contractor.retention.release.line'].create({
            'retention_id': orig_reg.id,
            'release_date': credit_move.invoice_date or fields.Date.context_today(credit_move),
            'release_type': 'reversal',
            'amount': rev_amt,
            'reference': credit_move.name,
            'notes': f"Reversal via credit note {credit_move.name}",
            'move_id': rev_je.id,
            'posted_by_id': self.env.uid,
        })
        if orig_reg.remaining_amount <= 0.01 and orig_reg.released_amount == 0.0 and orig_reg.backcharge_amount == 0.0:
            orig_reg.write({'state': 'cancelled'})
        orig_reg.message_post(
            body=Markup(_("<strong>Credit Note Reversal:</strong> Reversed %s %.2f via %s (%s).")) % (
                orig_reg.currency_id.symbol or '', rev_amt, rev_je.name, credit_move.name,
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_post(self):
        res = super().action_post()
        Register = self.env['contractor.retention.register']
        for move in self:
            if move.move_type in ('out_refund', 'in_refund') and move.reversed_entry_id:
                orig_reg = move.reversed_entry_id.retention_register_id
                if orig_reg:
                    move._post_retention_reversal_for_credit_note(move, orig_reg)
                continue

            if (
                move.has_retention
                and not move.is_retention_release_move
                and move.retention_amount > 0
                and move.move_type in ('out_invoice', 'in_invoice')
                and not move.retention_register_id
            ):
                project = getattr(move, 'project_id', False)
                if not project:
                    raise UserError(_("Please assign a Project Site to invoice '%s' before posting retention.") % move.name)

                r_type = 'client_receivable' if move.move_type == 'out_invoice' else 'subcontractor_payable'
                trade_acc = (
                    move.partner_id.property_account_receivable_id
                    if r_type == 'client_receivable'
                    else move.partner_id.property_account_payable_id
                )
                default_ret_acc = (
                    move.company_id.default_client_retention_account_id
                    if r_type == 'client_receivable'
                    else move.company_id.default_subcontractor_retention_account_id
                )
                ret_acc = move.retention_account_id or default_ret_acc
                if not ret_acc:
                    raise UserError(_(
                        "Dedicated Retention GL Account is required to post '%s' with retention. "
                        "Configure it on the invoice or under Settings -> Default GL Accounts."
                    ) % move.name)
                if trade_acc and ret_acc == trade_acc:
                    raise UserError(_(
                        "Retention account (%s) must be separate from Trade Receivable/Payable (%s)."
                    ) % (ret_acc.display_name, trade_acc.display_name))
                if not ret_acc.reconcile:
                    raise UserError(_(
                        "Retention GL Account '%s' must have 'Allow Reconciliation' enabled."
                    ) % ret_acc.display_name)

                journal = self.env['account.journal'].search([
                    ('type', '=', 'general'),
                    ('company_id', '=', move.company_id.id),
                ], limit=1)
                if not journal:
                    raise UserError(_("No General Journal found for company '%s' to post retention split.") % move.company_id.name)

                dlp_start = getattr(project, 'toc_date', False) or move.invoice_date or fields.Date.context_today(move)
                dlp_days = getattr(project, 'dlp_duration_days', 0) or move.company_id.default_dlp_days or 365
                company_currency = move.company_id.currency_id
                move_date = move.invoice_date or move.date or fields.Date.context_today(move)
                if move.currency_id and move.currency_id != company_currency:
                    ret_company_amt = move.currency_id._convert(
                        move.retention_amount, company_currency, move.company_id, move_date
                    )
                    contract_company_amt = move.currency_id._convert(
                        move.amount_untaxed, company_currency, move.company_id, move_date
                    )
                else:
                    ret_company_amt = move.retention_amount
                    contract_company_amt = move.amount_untaxed

                reg = Register.create({
                    'retention_type': r_type,
                    'project_id': project.id,
                    'partner_id': move.partner_id.id,
                    'invoice_id': move.id,
                    'contract_amount': contract_company_amt,
                    'retention_pct': move.retention_pct or 5.0,
                    'retention_amount': ret_company_amt,
                    'retention_account_id': ret_acc.id,
                    'dlp_start_date': dlp_start,
                    'dlp_duration_days': dlp_days,
                })
                move.write({
                    'retention_register_id': reg.id,
                    'retention_account_id': ret_acc.id,
                })

                pid = move.partner_id.id
                line_curr_id = move.currency_id.id if move.currency_id else company_currency.id
                if r_type == 'client_receivable':
                    move_lines = [
                        (0, 0, {
                            'name': f"Retention Withheld ({move.retention_pct}%): {move.name}",
                            'account_id': ret_acc.id,
                            'debit': ret_company_amt,
                            'credit': 0.0,
                            'currency_id': line_curr_id,
                            'amount_currency': move.retention_amount,
                            'partner_id': pid,
                            'project_id': project.id,
                        }),
                        (0, 0, {
                            'name': f"Trade Receivable Retention Split: {move.name}",
                            'account_id': trade_acc.id,
                            'debit': 0.0,
                            'credit': ret_company_amt,
                            'currency_id': line_curr_id,
                            'amount_currency': -move.retention_amount,
                            'partner_id': pid,
                            'project_id': project.id,
                        }),
                    ]
                else:
                    move_lines = [
                        (0, 0, {
                            'name': f"Trade Payable Retention Split: {move.name}",
                            'account_id': trade_acc.id,
                            'debit': ret_company_amt,
                            'credit': 0.0,
                            'currency_id': line_curr_id,
                            'amount_currency': move.retention_amount,
                            'partner_id': pid,
                            'project_id': project.id,
                        }),
                        (0, 0, {
                            'name': f"Retention Withheld ({move.retention_pct}%): {move.name}",
                            'account_id': ret_acc.id,
                            'debit': 0.0,
                            'credit': ret_company_amt,
                            'currency_id': line_curr_id,
                            'amount_currency': -move.retention_amount,
                            'partner_id': pid,
                            'project_id': project.id,
                        }),
                    ]

                split_entry = self.env['account.move'].with_company(move.company_id).create({
                    'journal_id': journal.id,
                    'company_id': move.company_id.id,
                    'date': move.invoice_date or fields.Date.context_today(move),
                    'ref': f"Retention Split: {move.name}",
                    'move_type': 'entry',
                    'project_id': project.id,
                    'line_ids': move_lines,
                })
                split_entry.action_post()
                reg.withholding_move_id = split_entry.id

                # Auto-reconcile Trade AR/AP split line against source Invoice/Bill so amount_residual reflects Net Payable
                Register._reconcile_account_lines(move, split_entry, trade_acc, move.partner_id)
        return res

    def _cleanup_retention_on_reset_or_cancel(self):
        """Reverse retention split JE and cancel linked retention register when invoice/bill is reset to draft or cancelled."""
        for move in self:
            reg = move.retention_register_id
            if not reg or reg.state == 'cancelled':
                continue
            if reg.released_amount > 0.0 or reg.backcharge_amount > 0.0 or reg.reversed_amount > 0.0:
                raise UserError(_(
                    "Cannot reset or cancel '%s' because Retention Register '%s' already has posted releases, reversals, or back-charges."
                ) % (move.name, reg.name))

            split_moves = reg.withholding_move_id.filtered(lambda m: m.state == 'posted')
            if not split_moves:
                split_moves = self.env['account.move'].search([
                    ('move_type', '=', 'entry'),
                    ('state', '=', 'posted'),
                    ('company_id', '=', move.company_id.id),
                    ('ref', '=', f"Retention Split: {move.name}"),
                ])
            for split_je in split_moves:
                split_je.line_ids.remove_move_reconcile()
                rev_je = split_je._reverse_moves([{
                    'date': fields.Date.context_today(move),
                    'ref': f"Retention Split Reversal ({move.name})",
                }], cancel=True)
                if reg.remaining_amount > 0.0:
                    self.env['contractor.retention.release.line'].create({
                        'retention_id': reg.id,
                        'release_date': fields.Date.context_today(move),
                        'release_type': 'reversal',
                        'amount': reg.remaining_amount,
                        'reference': move.name,
                        'notes': f"Invoice/Bill {move.name} reset to draft or cancelled.",
                        'move_id': rev_je[:1].id if rev_je else False,
                        'posted_by_id': self.env.uid,
                    })
            reg.write({'state': 'cancelled'})
            move.retention_register_id = False

    def button_draft(self):
        self._cleanup_retention_on_reset_or_cancel()
        return super().button_draft()

    def button_cancel(self):
        self._cleanup_retention_on_reset_or_cancel()
        return super().button_cancel()
