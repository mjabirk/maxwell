# -*- coding: utf-8 -*-
from datetime import timedelta
from markupsafe import Markup
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError, ValidationError


class ContractorSiteAttendanceLinePayroll(models.Model):
    _inherit = 'contractor.site.attendance.line'

    temp_settlement_id = fields.Many2one(
        'contractor.temp.wage.settlement',
        string='Temporary Wage Settlement',
        copy=False,
        index=True,
        readonly=True,
    )


# =========================================================================
# 1. Track 1 — Permanent Monthly Payroll Run
# =========================================================================
class ContractorPayrollRun(models.Model):
    _name = 'contractor.payroll.run'
    _description = 'Permanent Staff Monthly Payroll Run'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.no.delete.mixin']
    _order = 'date_end desc, id desc'

    name = fields.Char(
        string='Payroll Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New Payroll'),
        index=True,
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
    date_start = fields.Date(
        string='Period Start Date',
        required=True,
        tracking=True,
    )
    date_end = fields.Date(
        string='Period End Date',
        required=True,
        tracking=True,
    )
    state = fields.Selection([
        ('draft', 'Draft Payroll'),
        ('hr_prepared', 'Prepared by HR Officer'),
        ('accountant_approved', 'Approved by Senior Accountant'),
        ('released', 'Released & Disbursed'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    prepared_by = fields.Many2one(
        'res.users',
        string='Prepared By',
        readonly=True,
        copy=False,
    )
    preparation_date = fields.Datetime(
        string='Preparation Date',
        readonly=True,
        copy=False,
    )
    accountant_id = fields.Many2one(
        'res.users',
        string='Audited By Senior Accountant',
        readonly=True,
        copy=False,
    )
    accountant_date = fields.Datetime(
        string='Accountant Approval Date',
        readonly=True,
        copy=False,
    )
    manager_id = fields.Many2one(
        'res.users',
        string='Payment Released By Manager',
        readonly=True,
        copy=False,
    )
    release_date = fields.Datetime(
        string='Release Date',
        readonly=True,
        copy=False,
    )
    account_move_id = fields.Many2one(
        'account.move',
        string='Payroll Accounting Journal Entry',
        readonly=True,
        copy=False,
    )

    line_ids = fields.One2many(
        'contractor.payroll.run.line',
        'payroll_id',
        string='Permanent Employee Salary Lines',
        copy=True,
    )
    total_basic = fields.Monetary(
        string='Total Basic Salaries',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_gross = fields.Monetary(
        string='Total Monthly Gross',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_unpaid_deductions = fields.Monetary(
        string='Total Unpaid Leave Deductions',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_ot_pay = fields.Monetary(
        string='Total Approved Overtime Pay',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_tool_deductions = fields.Monetary(
        string='Total Tool Deductions',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_net_payable = fields.Monetary(
        string='Grand Total Net Payroll Payable',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )

    @api.depends(
        'line_ids.basic_salary',
        'line_ids.monthly_gross',
        'line_ids.unpaid_leave_deduction',
        'line_ids.ot_earnings',
        'line_ids.tool_deductions',
        'line_ids.net_payable',
    )
    def _compute_totals(self):
        for run in self:
            run.total_basic = sum(run.line_ids.mapped('basic_salary'))
            run.total_gross = sum(run.line_ids.mapped('monthly_gross'))
            run.total_unpaid_deductions = sum(run.line_ids.mapped('unpaid_leave_deduction'))
            run.total_ot_pay = sum(run.line_ids.mapped('ot_earnings'))
            run.total_tool_deductions = sum(run.line_ids.mapped('tool_deductions'))
            run.total_net_payable = sum(run.line_ids.mapped('net_payable'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New Payroll')) == _('New Payroll'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.payroll.run') or _('New Payroll')
        return super().create(vals_list)

    def action_calculate_payroll(self):
        """Pulls all active permanent employees, computes unpaid leave deductions and site-approved OT."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Payroll calculations can only be recomputed in Draft state."))
        if self.date_start > self.date_end:
            raise UserError(_("Period Start Date cannot be after Period End Date."))

        permanent_staff = self.env['hr.employee'].search([
            ('workforce_category', '=', 'permanent'),
            ('company_id', '=', self.company_id.id),
            ('active', '=', True),
        ])

        days_in_period = (self.date_end - self.date_start).days + 1
        lines = []

        for emp in permanent_staff:
            gross = emp.monthly_total_salary or 0.0
            basic = emp.monthly_basic_salary or 0.0

            # 1. Unpaid Leave calculation from hr.leave
            unpaid_days = 0.0
            leaves = self.env['hr.leave'].search([
                ('employee_id', '=', emp.id),
                ('state', '=', 'validate'),
                ('date_from', '<=', self.date_end),
                ('date_to', '>=', self.date_start),
            ])
            for lv in leaves:
                if lv.work_entry_type_id.unpaid or 'unpaid' in lv.work_entry_type_id.name.lower():
                    lv_start = lv.request_date_from or fields.Date.to_date(lv.date_from)
                    lv_end = lv.request_date_to or fields.Date.to_date(lv.date_to)
                    if lv_start and lv_end and (lv_start < self.date_start or lv_end > self.date_end):
                        ov_start = max(lv_start, self.date_start)
                        ov_end = min(lv_end, self.date_end)
                        ov_days = max((ov_end - ov_start).days + 1, 0)
                        tot_span = max((lv_end - lv_start).days + 1, 1)
                        unpaid_days += min((lv.number_of_days or ov_days) * (ov_days / tot_span), ov_days)
                    else:
                        unpaid_days += lv.number_of_days

            unpaid_deduction = (gross / days_in_period * unpaid_days) if days_in_period > 0 else 0.0

            # 2. Approved Overtime from site attendance lines
            atn_lines = self.env['contractor.site.attendance.line'].search([
                ('employee_id', '=', emp.id),
                ('attendance_date', '>=', self.date_start),
                ('attendance_date', '<=', self.date_end),
                ('attendance_status', 'in', ['present', 'unscheduled_addition']),
                ('attendance_id.state', '=', 'pm_approved'),
                ('ot_approved', '=', True),
            ])
            ot_hours = sum(atn_lines.mapped('overtime_hours'))
            ot_pay = sum(atn_lines.mapped('ot_cost'))

            # 3. Tool deductions
            tool_ded = emp.pending_tool_deduction_amount or 0.0

            # 4. Employee advance / loan installment deductions
            other_ded = 0.0
            if 'contractor.employee.advance' in self.env:
                open_advances = self.env['contractor.employee.advance'].search([
                    ('employee_id', '=', emp.id),
                    ('state', '=', 'disbursed'),
                    ('outstanding_balance', '>', 0.0),
                ])
                for adv in open_advances:
                    inst = adv.monthly_installment or adv.outstanding_balance
                    other_ded += min(inst, adv.outstanding_balance)

            net = gross - unpaid_deduction + ot_pay - tool_ded - other_ded

            lines.append((0, 0, {
                'employee_id': emp.id,
                'basic_salary': basic,
                'monthly_gross': gross,
                'days_in_month': days_in_period,
                'unpaid_leave_days': unpaid_days,
                'unpaid_leave_deduction': unpaid_deduction,
                'approved_ot_hours': ot_hours,
                'ot_earnings': ot_pay,
                'tool_deductions': tool_ded,
                'other_deductions': other_ded,
                'net_payable': max(net, 0.0),
            }))

        self.line_ids.unlink()
        self.write({
            'line_ids': lines,
        })
        self._compute_totals()

    def action_hr_prepare(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Only Draft payroll runs can be prepared by HR."))
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_hr_officer')):
            raise AccessError(_("Access Denied: Only HR Officers or Managers can submit payroll runs."))
        if not self.line_ids:
            raise UserError(_("Please calculate payroll lines before submitting."))
        self.write({
            'state': 'hr_prepared',
            'prepared_by': self.env.user.id,
            'preparation_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Payroll Prepared by HR:</strong> Submitted for Senior Accountant verification.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_accountant_approve(self):
        self.ensure_one()
        if self.state != 'hr_prepared':
            raise UserError(_("Payroll run must be in HR Prepared state before Accountant approval."))
        if not (self.env.user.has_group('contractor_core.group_contractor_senior_accountant') or self.env.user.has_group('contractor_core.group_contractor_accountant')):
            raise UserError(_("Access Denied: Only a Senior Accountant or Accountant can approve payroll calculations."))
        self.write({
            'state': 'accountant_approved',
            'accountant_id': self.env.user.id,
            'accountant_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Payroll Audited & Approved:</strong> Certified by Senior Accountant %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def _check_reset_or_cancel_rights(self, action_label):
        allowed_groups = (
            'contractor_core.group_contractor_hr_officer',
            'contractor_core.group_contractor_accountant',
            'contractor_core.group_contractor_senior_accountant',
            'contractor_core.group_contractor_manager',
        )
        if not (self.env.su or any(self.env.user.has_group(g) for g in allowed_groups)):
            raise AccessError(_("Access Denied: You do not have permission to %s this payroll run.") % action_label)
        if self.state == 'released' or self.account_move_id:
            raise UserError(_("Released payroll runs with posted journal entries cannot be reset or cancelled."))

    def action_reset_to_draft(self):
        """Resets a non-released payroll run back to Draft for recalculation/amendment."""
        self.ensure_one()
        self._check_reset_or_cancel_rights('reset')
        if self.state not in ('hr_prepared', 'accountant_approved', 'cancelled'):
            raise UserError(_("Only prepared, accountant-approved, or cancelled payroll runs can be reset to Draft."))
        self.write({
            'state': 'draft',
            'prepared_by': False,
            'preparation_date': False,
            'accountant_id': False,
            'accountant_date': False,
        })
        self.message_post(
            body=Markup(_("<strong>Payroll Reset to Draft:</strong> Reopened by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_cancel(self):
        """Cancels a non-released payroll run."""
        self.ensure_one()
        self._check_reset_or_cancel_rights('cancel')
        if self.state not in ('draft', 'hr_prepared', 'accountant_approved'):
            raise UserError(_("Only non-released payroll runs can be cancelled."))
        self.write({'state': 'cancelled'})
        self.message_post(
            body=Markup(_("<strong>Payroll Run Cancelled:</strong> Cancelled by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_release_payroll(self):
        """Authorizes payment release, posts accounting entry, and clears employee tool deduction balances."""
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_manager'):
            raise UserError(_("Access Denied: Only a Contractor Manager can authorize payroll disbursement."))

        if self.state != 'accountant_approved':
            raise UserError(_("Payroll can only be released after Senior Accountant approval."))
        if self.account_move_id:
            raise UserError(_("A payroll journal entry (%s) has already been posted.") % self.account_move_id.name)
        if 'contractor.period.close' in self.env:
            self.env['contractor.period.close']._check_period_not_locked(self.date_end, self.company_id.id)

        # Create accounting entry (clear DCP labour accruals first to prevent double-counting)
        misc_journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not misc_journal:
            raise UserError(_("No General Journal found for company '%s'.") % self.company_id.name)

        salary_expense_acc = self.company_id.default_expense_account_id or self.env['account.account'].search([
            ('internal_group', '=', 'expense'),
            ('company_ids', 'in', self.company_id.ids),
        ], limit=1)
        if not salary_expense_acc:
            raise UserError(_("No Project/Salary Expense account configured for company '%s'.") % self.company_id.name)

        payable_acc = self.company_id.default_payroll_payable_account_id or self.env['account.account'].search([
            ('account_type', 'in', ['liability_current', 'liability_payable']),
            ('company_ids', 'in', self.company_id.ids),
        ], limit=1)
        if not payable_acc:
            raise UserError(_("No Payroll Payable account configured for company '%s'.") % self.company_id.name)

        if (self.total_net_payable or 0.0) <= 0.0:
            raise UserError(_("Total Net Payroll Payable must be strictly positive before release."))

        accrual_acc = getattr(self.company_id, 'default_cost_accrual_account_id', False)
        accrued_amt = 0.0
        if accrual_acc and 'contractor.site.attendance.line' in self.env:
            posted_att = self.env['contractor.site.attendance.line'].sudo().search([
                ('employee_id', 'in', self.line_ids.mapped('employee_id').ids),
                ('attendance_date', '>=', self.date_start),
                ('attendance_date', '<=', self.date_end),
                ('attendance_status', 'in', ['present', 'unscheduled_addition']),
                ('attendance_id.state', '=', 'pm_approved'),
                ('attendance_id.cost_posting_id.state', '=', 'posted'),
            ])
            accrued_amt = sum(posted_att.mapped('calculated_labour_cost'))

        move_lines = []
        clear_amt = min(accrued_amt, self.total_net_payable) if (accrual_acc and accrued_amt > 0.005) else 0.0
        unaccrued_amt = round(self.total_net_payable - clear_amt, 2)
        if clear_amt > 0.005:
            move_lines.append((0, 0, {
                'name': f"Payroll Run {self.name} - Clear Site Labour Accruals",
                'account_id': accrual_acc.id,
                'debit': clear_amt,
                'credit': 0.0,
            }))
        if unaccrued_amt > 0.005:
            move_lines.append((0, 0, {
                'name': f"Payroll Run {self.name} - Salaries & Unaccrued Variance",
                'account_id': salary_expense_acc.id,
                'debit': unaccrued_amt,
                'credit': 0.0,
            }))
        move_lines.append((0, 0, {
            'name': f"Payroll Run {self.name} - Net Payroll Payable",
            'account_id': payable_acc.id,
            'debit': 0.0,
            'credit': self.total_net_payable,
        }))

        move = self.env['account.move'].create({
            'journal_id': misc_journal.id,
            'date': self.date_end,
            'ref': f"Payroll {self.name}",
            'move_type': 'entry',
            'line_ids': move_lines,
        })
        move.action_post()

        # Clear recovered tool deduction & employee advance installments on employees
        for line in self.line_ids:
            if line.tool_deductions > 0:
                line.employee_id.pending_tool_deduction_amount = max(line.employee_id.pending_tool_deduction_amount - line.tool_deductions, 0.0)
                if 'contractor.tool.custody' in self.env and line.employee_id.pending_tool_deduction_amount <= 0.005:
                    pending_tools = self.env['contractor.tool.custody'].sudo().search([
                        ('deduction_status', '=', 'pending_recovery'),
                        ('assignment_history_ids.employee_id', '=', line.employee_id.id),
                    ])
                    if pending_tools:
                        pending_tools.write({'deduction_status': 'recovered'})
            if line.other_deductions > 0 and 'contractor.employee.advance' in self.env:
                remaining_to_apply = line.other_deductions
                advances = self.env['contractor.employee.advance'].sudo().search([
                    ('employee_id', '=', line.employee_id.id),
                    ('state', '=', 'disbursed'),
                    ('outstanding_balance', '>', 0.0),
                ], order='request_date asc, id asc')
                for adv in advances:
                    if remaining_to_apply <= 0.0:
                        break
                    applied = min(remaining_to_apply, adv.outstanding_balance)
                    new_recovered = (adv.recovered_amount or 0.0) + applied
                    adv_vals = {'recovered_amount': new_recovered}
                    if adv.advance_amount - new_recovered <= 0.005:
                        adv_vals['state'] = 'recovered'
                    adv.write(adv_vals)
                    remaining_to_apply -= applied

        self.write({
            'state': 'released',
            'manager_id': self.env.user.id,
            'release_date': fields.Datetime.now(),
            'account_move_id': move.id,
        })

        self.message_post(
            body=Markup(_("<strong>Payroll Released & Disbursed:</strong> Approved by %s. Journal Entry <a href='#' data-oe-model='account.move' data-oe-id='%s'>%s</a> created.")) % (
                self.env.user.name, move.id, move.name
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_view_account_move(self):
        self.ensure_one()
        if not self.account_move_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.account_move_id.display_name,
            'res_model': 'account.move',
            'res_id': self.account_move_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    @api.constrains('company_id', 'date_start', 'date_end', 'state')
    def _check_payroll_period_overlap(self):
        for rec in self:
            if rec.state == 'cancelled' or not rec.date_start or not rec.date_end:
                continue
            if rec.date_start > rec.date_end:
                raise ValidationError(_("Payroll Period Start Date cannot be after Period End Date."))
            overlap = self.sudo().search([
                ('id', '!=', rec.id),
                ('company_id', '=', rec.company_id.id),
                ('state', '!=', 'cancelled'),
                ('date_start', '<=', rec.date_end),
                ('date_end', '>=', rec.date_start),
            ], limit=1)
            if overlap:
                raise ValidationError(_(
                    "Payroll period (%s to %s) overlaps with existing payroll run '%s' (%s to %s) for company '%s'."
                ) % (rec.date_start, rec.date_end, overlap.name, overlap.date_start, overlap.date_end, rec.company_id.name))

    def write(self, vals):
        allowed_meta_fields = {
            'message_follower_ids', 'message_ids', 'activity_ids',
            'message_main_attachment_id', 'website_message_ids',
            'last_action_reason', 'last_action_by_id', 'last_action_date',
        }
        if any(rec.state == 'released' for rec in self) and not set(vals.keys()).issubset(allowed_meta_fields):
            raise UserError(_("Released Payroll Runs are locked and cannot be modified."))
        return super().write(vals)


class ContractorPayrollRunLine(models.Model):
    _name = 'contractor.payroll.run.line'
    _description = 'Permanent Staff Monthly Payroll Line'
    _order = 'employee_id, id'

    payroll_id = fields.Many2one(
        'contractor.payroll.run',
        string='Payroll Reference',
        required=True,
        ondelete='cascade',
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Permanent Employee',
        required=True,
    )
    basic_salary = fields.Monetary(
        string='Basic Salary',
        currency_field='currency_id',
    )
    monthly_gross = fields.Monetary(
        string='Monthly Gross',
        currency_field='currency_id',
    )
    days_in_month = fields.Integer(
        string='Period Days',
        default=30,
    )
    unpaid_leave_days = fields.Float(
        string='Unpaid Days',
        default=0.0,
    )
    unpaid_leave_deduction = fields.Monetary(
        string='Unpaid Deduction',
        currency_field='currency_id',
    )
    approved_ot_hours = fields.Float(
        string='Approved OT Hours',
        default=0.0,
    )
    ot_earnings = fields.Monetary(
        string='Overtime Pay',
        currency_field='currency_id',
    )
    tool_deductions = fields.Monetary(
        string='Tool Deductions',
        currency_field='currency_id',
    )
    other_deductions = fields.Monetary(
        string='Other Deductions',
        currency_field='currency_id',
        default=0.0,
    )
    net_payable = fields.Monetary(
        string='Net Payable',
        currency_field='currency_id',
        required=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='payroll_id.currency_id',
        readonly=True,
    )

    @api.onchange('monthly_gross', 'unpaid_leave_days', 'days_in_month')
    def _onchange_unpaid_leave_fields(self):
        for line in self:
            days = line.days_in_month or 30
            if days > 0 and (line.unpaid_leave_days or 0.0) > 0:
                line.unpaid_leave_deduction = round((line.monthly_gross or 0.0) / days * line.unpaid_leave_days, 2)
            elif not line.unpaid_leave_days:
                line.unpaid_leave_deduction = 0.0
            line._recompute_net_payable_values()

    @api.onchange('unpaid_leave_deduction', 'ot_earnings', 'tool_deductions', 'other_deductions')
    def _onchange_earnings_deductions(self):
        for line in self:
            line._recompute_net_payable_values()

    def _recompute_net_payable_values(self):
        self.ensure_one()
        gross = self.monthly_gross or 0.0
        net = gross - (self.unpaid_leave_deduction or 0.0) + (self.ot_earnings or 0.0) - (self.tool_deductions or 0.0) - (self.other_deductions or 0.0)
        self.net_payable = max(round(net, 2), 0.0)

    def write(self, vals):
        if any(line.payroll_id.state == 'released' for line in self):
            raise UserError(_("Lines of a released Payroll Run cannot be modified."))
        res = super().write(vals)
        recompute_triggers = {'monthly_gross', 'unpaid_leave_days', 'days_in_month', 'unpaid_leave_deduction', 'ot_earnings', 'tool_deductions', 'other_deductions'}
        if (recompute_triggers & set(vals.keys())) and 'net_payable' not in vals:
            for line in self:
                if line.monthly_gross or line.ot_earnings or line.unpaid_leave_deduction or line.tool_deductions or line.other_deductions:
                    super(ContractorPayrollRunLine, line).write({
                        'net_payable': max(round(
                            (line.monthly_gross or 0.0)
                            - (line.unpaid_leave_deduction or 0.0)
                            + (line.ot_earnings or 0.0)
                            - (line.tool_deductions or 0.0)
                            - (line.other_deductions or 0.0),
                            2,
                        ), 0.0)
                    })
        return res

    def unlink(self):
        if any(line.payroll_id.state == 'released' for line in self):
            raise UserError(_("Lines of a released Payroll Run cannot be deleted."))
        return super().unlink()


# =========================================================================
# 2. Track 2 — Temporary Worker Daily Wage Settlement
# =========================================================================
class ContractorTempWageSettlement(models.Model):
    _name = 'contractor.temp.wage.settlement'
    _description = 'Temporary Worker Daily Wage Settlement'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.no.delete.mixin']
    _order = 'date_end desc, id desc'

    name = fields.Char(
        string='Settlement Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New TWS'),
        index=True,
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
    project_id = fields.Many2one(
        'project.project',
        string='Project Site (Optional)',
        required=False,
        tracking=True,
        help='Select a single project site, or leave blank to compute and disburse temporary worker wages across all projects in one bulk settlement.',
    )
    date_start = fields.Date(
        string='Period Start Date',
        required=True,
        tracking=True,
    )
    date_end = fields.Date(
        string='Period End Date',
        required=True,
        tracking=True,
    )
    state = fields.Selection([
        ('draft', 'Draft Settlement'),
        ('hr_prepared', 'Prepared by HR / Site Engineer'),
        ('accountant_approved', 'Approved by Senior Accountant'),
        ('released', 'Paid & Settled'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    prepared_by = fields.Many2one(
        'res.users',
        string='Prepared By',
        readonly=True,
        copy=False,
    )
    accountant_id = fields.Many2one(
        'res.users',
        string='Accountant Approver',
        readonly=True,
        copy=False,
    )
    manager_id = fields.Many2one(
        'res.users',
        string='Manager Approver',
        readonly=True,
        copy=False,
    )
    account_move_id = fields.Many2one(
        'account.move',
        string='Settlement Journal Entry',
        readonly=True,
        copy=False,
    )

    line_ids = fields.One2many(
        'contractor.temp.wage.settlement.line',
        'settlement_id',
        string='Temporary Worker Wage Lines',
        copy=True,
    )
    total_workers = fields.Integer(
        string='Operatives Settled',
        compute='_compute_totals',
        store=True,
    )
    total_days_worked = fields.Float(
        string='Total Shifts Worked',
        compute='_compute_totals',
        store=True,
    )
    total_regular_hours = fields.Float(
        string='Total Regular Hours',
        compute='_compute_totals',
        store=True,
    )
    total_ot_hours = fields.Float(
        string='Total OT Hours',
        compute='_compute_totals',
        store=True,
    )
    total_wage_payable = fields.Monetary(
        string='Total Daily Wages Payable',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )

    @api.depends('line_ids.total_payable', 'line_ids.regular_hours', 'line_ids.ot_hours', 'line_ids.days_worked')
    def _compute_totals(self):
        for rec in self:
            rec.total_workers = len(rec.line_ids)
            rec.total_days_worked = sum(rec.line_ids.mapped('days_worked'))
            rec.total_regular_hours = sum(rec.line_ids.mapped('regular_hours'))
            rec.total_ot_hours = sum(rec.line_ids.mapped('ot_hours'))
            rec.total_wage_payable = sum(rec.line_ids.mapped('total_payable'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New TWS')) == _('New TWS'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.temp.wage.settlement') or _('New TWS')
        return super().create(vals_list)

    def action_compute_settlement(self):
        """Pulls approved, unsettled attendance lines for temporary workers (single-site or all sites) and computes wage pay."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Temporary wage lines can only be recomputed in Draft state."))
        domain = [
            ('attendance_date', '>=', self.date_start),
            ('attendance_date', '<=', self.date_end),
            ('worker_category', '=', 'temporary'),
            ('attendance_status', 'in', ['present', 'unscheduled_addition']),
            ('attendance_id.state', '=', 'pm_approved'),
            ('attendance_id.company_id', '=', self.company_id.id),
            '|', ('temp_settlement_id', '=', False), ('temp_settlement_id', '=', self.id),
        ]
        if self.project_id:
            domain.append(('project_id', '=', self.project_id.id))

        temp_lines = self.env['contractor.site.attendance.line'].search(domain)

        # Group by (employee, project) using real Odoo recordsets (fixes list.mapped crash)
        grouped = {}
        for line in temp_lines:
            key = (line.employee_id, line.project_id)
            if key not in grouped:
                grouped[key] = self.env['contractor.site.attendance.line']
            grouped[key] |= line

        lines = []
        for (emp, proj), atn_records in grouped.items():
            days = len(atn_records)
            reg_hrs = sum(atn_records.mapped('regular_hours'))
            ot_hrs = sum(atn_records.mapped('overtime_hours'))
            reg_pay = sum(atn_records.mapped('regular_cost'))
            ot_pay = sum(atn_records.mapped('ot_cost'))
            tot_pay = reg_pay + ot_pay

            lines.append((0, 0, {
                'employee_id': emp.id,
                'project_id': proj.id if proj else False,
                'days_worked': days,
                'regular_hours': reg_hrs,
                'ot_hours': ot_hrs,
                'daily_wage': emp.daily_wage,
                'effective_hourly_rate': emp.effective_hourly_rate,
                'regular_pay': reg_pay,
                'ot_pay': ot_pay,
                'total_payable': tot_pay,
            }))

        self.line_ids.unlink()
        self.write({
            'line_ids': lines,
        })
        self._compute_totals()

    @api.constrains('company_id', 'project_id', 'date_start', 'date_end', 'state')
    def _check_tws_period_overlap(self):
        for rec in self:
            if rec.state == 'cancelled' or not rec.date_start or not rec.date_end:
                continue
            if rec.date_start > rec.date_end:
                raise ValidationError(_("Settlement Period Start Date cannot be after Period End Date."))
            domain = [
                ('id', '!=', rec.id),
                ('company_id', '=', rec.company_id.id),
                ('state', '!=', 'cancelled'),
                ('date_start', '<=', rec.date_end),
                ('date_end', '>=', rec.date_start),
            ]
            if rec.project_id:
                domain.extend(['|', ('project_id', '=', rec.project_id.id), ('project_id', '=', False)])
            overlap = self.sudo().search(domain, limit=1)
            if overlap:
                raise ValidationError(_(
                    "Temporary wage settlement period (%s to %s) overlaps with existing settlement '%s' (%s to %s)."
                ) % (rec.date_start, rec.date_end, overlap.name, overlap.date_start, overlap.date_end))

    def action_hr_prepare(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Only Draft wage settlements can be prepared and submitted."))
        allowed_groups = (
            'contractor_core.group_contractor_site_engineer',
            'contractor_core.group_contractor_project_manager',
            'contractor_core.group_contractor_hr_officer',
            'contractor_core.group_contractor_manager',
        )
        if not (self.env.su or any(self.env.user.has_group(g) for g in allowed_groups)):
            raise AccessError(_("Access Denied: Only Site Engineers, Project Managers, HR Officers, or Managers can submit wage settlements."))
        if not self.line_ids:
            raise UserError(_("Please compute wage lines before proceeding."))
        self.write({
            'state': 'hr_prepared',
            'prepared_by': self.env.user.id,
        })

    def action_accountant_approve(self):
        self.ensure_one()
        if self.state != 'hr_prepared':
            raise UserError(_("Temporary wage settlement must be in Prepared state before Accountant approval."))
        if not (self.env.user.has_group('contractor_core.group_contractor_senior_accountant') or self.env.user.has_group('contractor_core.group_contractor_accountant')):
            raise UserError(_("Access Denied: Only Accountants can verify wage settlements."))
        self.write({
            'state': 'accountant_approved',
            'accountant_id': self.env.user.id,
        })

    def _check_reset_or_cancel_rights(self, action_label):
        allowed_groups = (
            'contractor_core.group_contractor_hr_officer',
            'contractor_core.group_contractor_accountant',
            'contractor_core.group_contractor_senior_accountant',
            'contractor_core.group_contractor_manager',
        )
        if not (self.env.su or any(self.env.user.has_group(g) for g in allowed_groups)):
            raise AccessError(_("Access Denied: You do not have permission to %s this wage settlement.") % action_label)
        if self.state == 'released' or self.account_move_id:
            raise UserError(_("Released wage settlements with posted journal entries cannot be reset or cancelled."))

    def action_reset_to_draft(self):
        """Resets a non-released temporary wage settlement back to Draft."""
        self.ensure_one()
        self._check_reset_or_cancel_rights('reset')
        if self.state not in ('hr_prepared', 'accountant_approved', 'cancelled'):
            raise UserError(_("Only prepared, accountant-approved, or cancelled settlements can be reset to Draft."))
        if 'contractor.site.attendance.line' in self.env:
            self.env['contractor.site.attendance.line'].sudo().search([
                ('temp_settlement_id', '=', self.id)
            ]).with_context(bypass_state_lock=True).write({'temp_settlement_id': False})
        self.write({
            'state': 'draft',
            'prepared_by': False,
            'accountant_id': False,
        })
        self.message_post(
            body=Markup(_("<strong>Settlement Reset to Draft:</strong> Reopened by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_cancel(self):
        """Cancels a non-released temporary wage settlement."""
        self.ensure_one()
        self._check_reset_or_cancel_rights('cancel')
        if self.state not in ('draft', 'hr_prepared', 'accountant_approved'):
            raise UserError(_("Only non-released settlements can be cancelled."))
        if 'contractor.site.attendance.line' in self.env:
            self.env['contractor.site.attendance.line'].sudo().search([
                ('temp_settlement_id', '=', self.id)
            ]).with_context(bypass_state_lock=True).write({'temp_settlement_id': False})
        self.write({'state': 'cancelled'})
        self.message_post(
            body=Markup(_("<strong>Settlement Cancelled:</strong> Cancelled by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_release_settlement(self):
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_manager'):
            raise UserError(_("Access Denied: Only a Contractor Manager can disburse wage settlements."))

        if self.state != 'accountant_approved':
            raise UserError(_("Temporary wage settlements can only be disbursed after Accountant approval."))
        if self.account_move_id:
            raise UserError(_("A settlement journal entry (%s) has already been posted.") % self.account_move_id.name)
        if 'contractor.period.close' in self.env:
            self.env['contractor.period.close']._check_period_not_locked(self.date_end, self.company_id.id)
        if (self.total_wage_payable or 0.0) <= 0.0:
            raise UserError(_("Total Temporary Wage Payable must be strictly positive before release."))

        misc_journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not misc_journal:
            raise UserError(_("No General Journal found for company '%s'.") % self.company_id.name)

        wage_exp = self.company_id.default_expense_account_id or self.env['account.account'].search([
            ('internal_group', '=', 'expense'),
            ('company_ids', 'in', self.company_id.ids),
        ], limit=1)
        if not wage_exp:
            raise UserError(_("No Expense account configured for company '%s'.") % self.company_id.name)

        cash_or_payable = self.company_id.default_payroll_payable_account_id or self.env['account.account'].search([
            ('account_type', 'in', ['liability_current', 'liability_payable']),
            ('company_ids', 'in', self.company_id.ids),
        ], limit=1)
        if not cash_or_payable:
            raise UserError(_("No Payroll Payable account configured for company '%s'.") % self.company_id.name)

        # Match approved attendance lines for these temporary workers and prevent double settlement
        matched_att = self.env['contractor.site.attendance.line']
        if 'contractor.site.attendance.line' in self.env and self.line_ids:
            att_domain = [
                ('employee_id', 'in', self.line_ids.mapped('employee_id').ids),
                ('attendance_date', '>=', self.date_start),
                ('attendance_date', '<=', self.date_end),
                ('worker_category', '=', 'temporary'),
                ('attendance_status', 'in', ['present', 'unscheduled_addition']),
                ('attendance_id.state', '=', 'pm_approved'),
                ('attendance_id.company_id', '=', self.company_id.id),
            ]
            line_projs = self.line_ids.mapped('project_id').ids or ([self.project_id.id] if self.project_id else [])
            if line_projs:
                att_domain.append(('project_id', 'in', line_projs))
            matched_att = self.env['contractor.site.attendance.line'].sudo().search(att_domain)
            already_settled = matched_att.filtered(
                lambda a: a.temp_settlement_id and a.temp_settlement_id.id != self.id and a.temp_settlement_id.state == 'released'
            )
            if already_settled:
                raise UserError(_(
                    "Duplicate Settlement Hard-Stop: One or more site attendance shifts were already settled in '%s'."
                ) % already_settled[0].temp_settlement_id.name)

        # Check tool clearance for released workers BEFORE creating/posting any JE
        for line in self.line_ids:
            if line.is_released_worker and line.employee_id.assigned_tool_count > 0:
                raise UserError(_(
                    "Tool Custody Clearance Hard-Stop:\n\n"
                    "Cannot release temporary worker '%s' because %d tool(s) remain assigned in field custody.\n"
                    "All tools must be returned or assessed for deduction before worker release."
                ) % (line.employee_id.name, line.employee_id.assigned_tool_count))

        # Clear DCP accruals first to eliminate P&L double-entry; book only unaccrued variance to expense
        accrual_acc = getattr(self.company_id, 'default_cost_accrual_account_id', False)
        posted_att = matched_att.filtered(
            lambda a: a.attendance_id.cost_posting_id and a.attendance_id.cost_posting_id.state == 'posted'
        )
        accrued_amt = sum(posted_att.mapped('calculated_labour_cost'))
        total_net = round(self.total_wage_payable or 0.0, 2)
        clear_amt = round(min(accrued_amt, total_net), 2) if (accrual_acc and accrued_amt > 0.005) else 0.0
        unaccrued_amt = round(total_net - clear_amt, 2)

        move_lines = []
        if clear_amt > 0.005:
            move_lines.append((0, 0, {
                'name': f"Temporary Wages {self.name} - Clear Site Labour Accruals",
                'account_id': accrual_acc.id,
                'debit': clear_amt,
                'credit': 0.0,
            }))
        if unaccrued_amt > 0.005:
            # Allocate unaccrued portion per project when multiple projects exist on lines
            proj_totals = {}
            for l in self.line_ids:
                p = l.project_id or self.project_id
                proj_totals[p] = proj_totals.get(p, 0.0) + (l.total_payable or 0.0)
            total_pos = sum(v for v in proj_totals.values() if v > 0) or total_net
            proj_items = [item for item in proj_totals.items() if item[1] > 0]
            if not proj_items:
                proj_items = [(self.project_id, unaccrued_amt)]
            exp_shares = []
            allocated = 0.0
            for idx, (proj, amt) in enumerate(proj_items):
                share_amt = round(unaccrued_amt - allocated, 2) if idx == len(proj_items) - 1 else round(unaccrued_amt * (amt / total_pos), 2)
                allocated += share_amt
                if share_amt > 0.005:
                    exp_shares.append([proj, share_amt])
            if not exp_shares:
                exp_shares = [[self.project_id, unaccrued_amt]]
            else:
                diff = round(unaccrued_amt - sum(s[1] for s in exp_shares), 2)
                if diff:
                    exp_shares[-1][1] = round(exp_shares[-1][1] + diff, 2)
            for proj, share_amt in exp_shares:
                exp_line = {
                    'name': f"Temporary Wages: {self.name} ({proj.name if proj else 'Multi-Project'})",
                    'account_id': wage_exp.id,
                    'debit': share_amt,
                    'credit': 0.0,
                }
                if proj:
                    exp_line['project_id'] = proj.id
                    if proj.account_id:
                        exp_line['analytic_distribution'] = {str(proj.account_id.id): 100.0}
                move_lines.append((0, 0, exp_line))

        move_lines.append((0, 0, {
            'name': f"Temporary Wages Payable: {self.name}",
            'account_id': cash_or_payable.id,
            'debit': 0.0,
            'credit': total_net,
        }))

        scope_label = self.project_id.name if self.project_id else _('Multi-Project')
        move = self.env['account.move'].create({
            'journal_id': misc_journal.id,
            'date': self.date_end,
            'ref': f"TWS {self.name} - {scope_label}",
            'move_type': 'entry',
            'line_ids': move_lines,
        })
        move.action_post()
        if matched_att:
            matched_att.sudo().with_context(bypass_state_lock=True).write({'temp_settlement_id': self.id})

        # Deactivate released workers & ERP users
        for line in self.line_ids:
            if line.is_released_worker:
                if line.employee_id.user_id:
                    line.employee_id.user_id.sudo().write({'active': False})
                line.employee_id.sudo().with_context(skip_tool_clearance_check=True).write({'active': False})

        self.write({
            'state': 'released',
            'manager_id': self.env.user.id,
            'account_move_id': move.id,
        })

        self.message_post(
            body=Markup(_("<strong>Temporary Wages Disbursed:</strong> Paid %s %.2f. Journal Entry %s created.")) % (
                self.currency_id.symbol or '', self.total_wage_payable, move.name
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_view_account_move(self):
        self.ensure_one()
        if not self.account_move_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.account_move_id.display_name,
            'res_model': 'account.move',
            'res_id': self.account_move_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def write(self, vals):
        allowed_meta_fields = {
            'message_follower_ids', 'message_ids', 'activity_ids',
            'message_main_attachment_id', 'website_message_ids',
            'last_action_reason', 'last_action_by_id', 'last_action_date',
        }
        if any(rec.state == 'released' for rec in self) and not set(vals.keys()).issubset(allowed_meta_fields):
            raise UserError(_("Released Temporary Wage Settlements are locked and cannot be modified."))
        return super().write(vals)


class ContractorTempWageSettlementLine(models.Model):
    _name = 'contractor.temp.wage.settlement.line'
    _description = 'Temporary Worker Wage Settlement Line'
    _order = 'employee_id, id'

    settlement_id = fields.Many2one(
        'contractor.temp.wage.settlement',
        string='Settlement Reference',
        required=True,
        ondelete='cascade',
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Temporary Operative',
        required=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string='Project',
        store=True,
    )
    days_worked = fields.Integer(
        string='Shifts Logged',
    )
    regular_hours = fields.Float(
        string='Regular Hours',
    )
    ot_hours = fields.Float(
        string='OT Hours',
    )
    daily_wage = fields.Monetary(
        string='Daily Wage',
        currency_field='currency_id',
    )
    effective_hourly_rate = fields.Monetary(
        string='Hourly Rate',
        currency_field='currency_id',
    )
    regular_pay = fields.Monetary(
        string='Regular Pay',
        currency_field='currency_id',
    )
    ot_pay = fields.Monetary(
        string='OT Pay',
        currency_field='currency_id',
    )
    total_payable = fields.Monetary(
        string='Total Wage Payable',
        currency_field='currency_id',
        required=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='settlement_id.currency_id',
        readonly=True,
    )
    is_released_worker = fields.Boolean(
        string='Worker Released on Last Day',
        default=False,
        help='Tick if this temporary worker was discharged from the project at the end of this settlement cycle.',
    )
    release_reason = fields.Selection([
        ('project_completed', 'Project Stage / Milestone Completed'),
        ('no_longer_required', 'Manpower No Longer Required'),
        ('performance', 'Performance / Disciplinary'),
        ('other', 'Other Site Requirement'),
    ], string='Release Reason')
    release_date = fields.Date(
        string='Release Date',
    )

    @api.onchange('regular_pay', 'ot_pay')
    def _onchange_pay_components(self):
        for line in self:
            line.total_payable = round((line.regular_pay or 0.0) + (line.ot_pay or 0.0), 2)

    def write(self, vals):
        if any(line.settlement_id.state == 'released' for line in self):
            raise UserError(_("Lines of a released Temporary Wage Settlement cannot be modified."))
        res = super().write(vals)
        if ({'regular_pay', 'ot_pay'} & set(vals.keys())) and 'total_payable' not in vals:
            for line in self:
                if line.regular_pay or line.ot_pay:
                    super(ContractorTempWageSettlementLine, line).write({
                        'total_payable': round((line.regular_pay or 0.0) + (line.ot_pay or 0.0), 2)
                    })
        return res

    def unlink(self):
        if any(line.settlement_id.state == 'released' for line in self):
            raise UserError(_("Lines of a released Temporary Wage Settlement cannot be deleted."))
        return super().unlink()

    def action_release_worker(self):
        """Action on the line to discharge worker and settle final wage up to last working day."""
        self.ensure_one()
        self.write({
            'is_released_worker': True,
            'release_date': self.settlement_id.date_end,
            'release_reason': 'project_completed',
        })


# =========================================================================
# 3. Track 3 — Manpower Supply Agency Reconciliation
# =========================================================================
class ContractorAgencyReconciliation(models.Model):
    _name = 'contractor.agency.reconciliation'
    _description = 'Manpower Agency Invoice Reconciliation & Audit'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.state.lock.mixin', 'contractor.no.delete.mixin']
    _order = 'date_end desc, id desc'

    def _get_state_lock_extra_allowed_fields(self, record):
        if record.state == 'discrepancy_flagged':
            return ('resolution_notes',)
        return ()

    name = fields.Char(
        string='Reconciliation Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New MAR'),
        index=True,
    )
    agency_id = fields.Many2one(
        'res.partner',
        string='Manpower Supply Agency',
        required=True,
        domain="[('is_company', '=', True)]",
        tracking=True,
    )
    agreement_id = fields.Many2one(
        'contractor.agency.agreement',
        string='Service SLA Agreement',
        domain="[('agency_id', '=', agency_id)]",
        tracking=True,
    )
    vendor_bill_id = fields.Many2one(
        'account.move',
        string='Agency Vendor Bill',
        domain="[('partner_id', '=', agency_id), ('move_type', '=', 'in_invoice')]",
        tracking=True,
    )
    date_start = fields.Date(
        string='Billing Period Start Date',
        required=True,
        tracking=True,
    )
    date_end = fields.Date(
        string='Billing Period End Date',
        required=True,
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
    state = fields.Selection([
        ('draft', 'Draft Reconciliation'),
        ('matched', 'Verified & Matched'),
        ('discrepancy_flagged', 'Discrepancy Flagged (Payment Blocked)'),
        ('resolved', 'Resolved with Agency'),
        ('declined', 'Declined'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    line_ids = fields.One2many(
        'contractor.agency.reconciliation.line',
        'reconciliation_id',
        string='Operative Hours Comparison',
        copy=True,
    )
    erp_total_hours = fields.Float(
        string='Total ERP Approved Hours',
        compute='_compute_reconciliation_totals',
        store=True,
    )
    erp_total_provisional_cost = fields.Monetary(
        string='Total ERP Provisional Cost',
        currency_field='currency_id',
        compute='_compute_reconciliation_totals',
        store=True,
    )
    agency_invoiced_hours = fields.Float(
        string='Agency Invoiced Total Hours',
        tracking=True,
    )
    agency_invoiced_amount = fields.Monetary(
        string='Agency Invoiced Total Amount',
        currency_field='currency_id',
        tracking=True,
    )
    variance_hours = fields.Float(
        string='Variance Hours (Agency - ERP)',
        compute='_compute_reconciliation_totals',
        store=True,
    )
    variance_amount = fields.Monetary(
        string='Variance Amount',
        currency_field='currency_id',
        compute='_compute_reconciliation_totals',
        store=True,
    )
    has_variance = fields.Boolean(
        string='Discrepancy Detected',
        compute='_compute_reconciliation_totals',
        store=True,
    )
    resolution_notes = fields.Text(
        string='Discrepancy Resolution & Credit Notes',
        tracking=True,
    )
    resolved_by = fields.Many2one(
        'res.users',
        string='Resolved By',
        readonly=True,
        copy=False,
    )
    resolution_date = fields.Datetime(
        string='Resolution Date',
        readonly=True,
        copy=False,
    )

    @api.depends('line_ids.erp_hours', 'line_ids.erp_cost', 'agency_invoiced_hours', 'agency_invoiced_amount')
    def _compute_reconciliation_totals(self):
        for rec in self:
            tot_h = sum(rec.line_ids.mapped('erp_hours'))
            tot_c = sum(rec.line_ids.mapped('erp_cost'))
            rec.erp_total_hours = tot_h
            rec.erp_total_provisional_cost = tot_c
            v_hrs = (rec.agency_invoiced_hours or 0.0) - tot_h
            v_amt = (rec.agency_invoiced_amount or 0.0) - tot_c
            rec.variance_hours = v_hrs
            rec.variance_amount = v_amt
            has_line_disc = any(
                abs((l.agency_invoiced_hours or 0.0) - (l.erp_hours or 0.0)) > 0.5
                or abs((l.agency_invoiced_amount or 0.0) - (l.erp_cost or 0.0)) > 1.0
                for l in rec.line_ids
            )
            rec.has_variance = (abs(v_hrs) > 0.5 or abs(v_amt) > 1.0 or has_line_disc)

    @api.onchange('vendor_bill_id')
    def _onchange_vendor_bill(self):
        if self.vendor_bill_id:
            self.agency_invoiced_amount = self.vendor_bill_id.amount_total

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New MAR')) == _('New MAR'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.agency.reconciliation') or _('New MAR')
        return super().create(vals_list)

    def action_pull_and_reconcile(self):
        """Pulls ERP site hours for workers of this agency and verifies against invoiced billing."""
        self.ensure_one()
        self._ensure_state(('draft', 'discrepancy_flagged'), _("pull and reconcile ERP hours"))
        atn_lines = self.env['contractor.site.attendance.line'].search([
            ('employee_id.agency_partner_id', '=', self.agency_id.id),
            ('attendance_date', '>=', self.date_start),
            ('attendance_date', '<=', self.date_end),
            ('attendance_status', 'in', ['present', 'unscheduled_addition']),
            ('attendance_id.state', '=', 'pm_approved'),
        ])

        # Group by employee
        grouped = {}
        for l in atn_lines:
            grouped.setdefault(l.employee_id, []).append(l)

        lines = []
        for emp, records in grouped.items():
            tot_reg = sum(r.regular_hours for r in records)
            tot_ot = sum(r.overtime_hours for r in records)
            tot_cost = sum(r.calculated_labour_cost for r in records)

            lines.append((0, 0, {
                'employee_id': emp.id,
                'erp_regular_hours': tot_reg,
                'erp_ot_hours': tot_ot,
                'erp_hours': tot_reg + tot_ot,
                'erp_cost': tot_cost,
                'agency_invoiced_hours': tot_reg + tot_ot,
                'agency_invoiced_amount': tot_cost,
            }))

        self.line_ids.with_context(bypass_state_lock=True).unlink()
        self.with_context(bypass_state_lock=True).write({
            'line_ids': lines,
        })
        self.with_context(bypass_state_lock=True)._compute_reconciliation_totals()

        if self.has_variance:
            self.with_context(bypass_state_lock=True).write({'state': 'discrepancy_flagged'})
            self.message_post(
                body=Markup(_("<div class='alert alert-danger'><strong>Discrepancy Flagged:</strong> Agency invoiced amounts/hours mismatch ERP site records by %s %.2f. Vendor bill approval is blocked until resolved.</div>")) % (
                    self.currency_id.symbol or '', self.variance_amount
                ),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
            )
        else:
            self.with_context(bypass_state_lock=True).write({'state': 'matched'})
            self.message_post(
                body=Markup(_("<strong>Reconciliation Verified:</strong> Agency hours and amounts match ERP site records precisely.")),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
            )

    def action_resolve_discrepancy(self):
        self.ensure_one()
        self._ensure_state(('draft', 'discrepancy_flagged'), _("resolve agency billing discrepancy"))
        if not (self.env.user.has_group('contractor_core.group_contractor_manager') or self.env.user.has_group('contractor_core.group_contractor_senior_accountant')):
            raise UserError(_("Access Denied: Only a Contractor Manager or Senior Accountant can resolve agency billing discrepancies."))

        clean_notes = (self.resolution_notes or '').strip()
        if len(clean_notes) < 15:
            raise UserError(_("Please document the resolution agreement with the agency (credit note issued, hours revised) in 'Resolution Notes' (minimum 15 characters)."))

        self.with_context(bypass_state_lock=True).write({
            'state': 'resolved',
            'resolved_by': self.env.user.id,
            'resolution_date': fields.Datetime.now(),
        })

        self.message_post(
            body=Markup(_("<strong>Discrepancy Formally Resolved:</strong> Authorized by %s.<br/>Resolution Details: %s")) % (
                self.env.user.name, self.resolution_notes
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_view_vendor_bill(self):
        self.ensure_one()
        if not self.vendor_bill_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.vendor_bill_id.display_name,
            'res_model': 'account.move',
            'res_id': self.vendor_bill_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_create_vendor_bill(self):
        """Creates a draft Agency Vendor Bill from a verified/resolved Agency Reconciliation."""
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_accountant') or self.env.user.has_group('contractor_core.group_contractor_hr_officer')):
            raise AccessError(_("Access Denied: Only Accountants, HR Officers, or Managers can generate Agency Vendor Bills."))
        if self.state not in ('matched', 'resolved'):
            raise UserError(_("Agency Reconciliation must be 'Verified & Matched' or 'Resolved with Agency' before generating a Vendor Bill."))
        if self.vendor_bill_id:
            return self.action_view_vendor_bill()
        bill_amount = self.agency_invoiced_amount or self.erp_total_provisional_cost or 0.0
        if bill_amount <= 0.0:
            raise UserError(_("Agency billable amount must be greater than zero."))

        purchase_journal = self.env['account.journal'].search([
            ('type', '=', 'purchase'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        if not purchase_journal:
            raise UserError(_("No Purchase Journal found for company '%s'.") % self.company_id.name)

        exp_acc = (
            self.company_id.default_labour_expense_account_id
            or self.company_id.default_expense_account_id
            or self.env['account.account'].search([
                ('internal_group', '=', 'expense'),
                ('company_ids', 'in', self.company_id.ids),
            ], limit=1)
        )
        if not exp_acc:
            raise UserError(_("Please configure a default Labour or Expense account on company '%s'.") % self.company_id.name)

        att_lines = self.env['contractor.site.attendance.line'].search([
            ('attendance_date', '>=', self.date_start),
            ('attendance_date', '<=', self.date_end),
            ('attendance_id.state', '=', 'pm_approved'),
            ('employee_id', 'in', self.line_ids.mapped('employee_id').ids),
        ]) if self.line_ids else self.env['contractor.site.attendance.line']

        inv_lines_cmds = []
        primary_proj = False
        has_cost_head = 'cost_head' in self.env['account.move.line']._fields
        proj_costs = {}
        for al in att_lines:
            p = al.attendance_id.project_id
            if p:
                proj_costs[p] = proj_costs.get(p, 0.0) + (al.calculated_labour_cost or 0.0)
        if proj_costs:
            tot_cost = sum(v for v in proj_costs.values() if v > 0) or bill_amount
            items = [(p, c) for p, c in proj_costs.items() if c > 0] or [(next(iter(proj_costs)), bill_amount)]
            primary_proj = items[0][0]
            allocated = 0.0
            for idx, (proj, cost_val) in enumerate(items):
                share = round(bill_amount - allocated, 2) if idx == len(items) - 1 else round(bill_amount * (cost_val / tot_cost), 2)
                allocated += share
                if share <= 0.005:
                    continue
                lvals = {
                    'name': f"Manpower Supply Billing: {self.name} - {proj.name} ({self.date_start} to {self.date_end})",
                    'account_id': exp_acc.id,
                    'quantity': 1.0,
                    'price_unit': share,
                    'project_id': proj.id,
                }
                if proj.account_id:
                    lvals['analytic_distribution'] = {str(proj.account_id.id): 100.0}
                if has_cost_head:
                    lvals['cost_head'] = 'labour'
                inv_lines_cmds.append((0, 0, lvals))

        if not inv_lines_cmds:
            proj = att_lines[:1].attendance_id.project_id if att_lines else self.env['project.project'].search([('company_id', '=', self.company_id.id)], limit=1)
            primary_proj = proj
            lvals = {
                'name': f"Manpower Supply Billing: {self.name} ({self.date_start} to {self.date_end})",
                'account_id': exp_acc.id,
                'quantity': 1.0,
                'price_unit': bill_amount,
            }
            if proj:
                lvals['project_id'] = proj.id
                if proj.account_id:
                    lvals['analytic_distribution'] = {str(proj.account_id.id): 100.0}
            if has_cost_head:
                lvals['cost_head'] = 'labour'
            inv_lines_cmds.append((0, 0, lvals))

        bill_vals = {
            'move_type': 'in_invoice',
            'journal_id': purchase_journal.id,
            'partner_id': self.agency_id.id,
            'company_id': self.company_id.id,
            'invoice_date': self.date_end or fields.Date.context_today(self),
            'ref': self.name,
            'invoice_line_ids': inv_lines_cmds,
        }
        if primary_proj:
            bill_vals['project_id'] = primary_proj.id
        bill = self.env['account.move'].create(bill_vals)
        self.with_context(bypass_state_lock=True).write({'vendor_bill_id': bill.id})
        self.message_post(
            body=Markup(_("<strong>Agency Vendor Bill Created:</strong> Draft bill <a href='#' data-oe-model='account.move' data-oe-id='%s'>%s</a> linked.")) % (bill.id, bill.display_name),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return self.action_view_vendor_bill()


class ContractorAgencyReconciliationLine(models.Model):
    _name = 'contractor.agency.reconciliation.line'
    _description = 'Agency Operative Reconciliation Line'
    _inherit = ['contractor.line.state.lock.mixin']
    _order = 'employee_id, id'
    _line_parent_field = 'reconciliation_id'
    _line_editable_states = ('draft', 'discrepancy_flagged')

    reconciliation_id = fields.Many2one(
        'contractor.agency.reconciliation',
        string='Reconciliation Reference',
        required=True,
        ondelete='cascade',
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Agency Operative',
        required=True,
    )
    erp_regular_hours = fields.Float(
        string='ERP Regular Hours',
    )
    erp_ot_hours = fields.Float(
        string='ERP OT Hours',
    )
    erp_hours = fields.Float(
        string='Total ERP Hours',
    )
    erp_cost = fields.Monetary(
        string='ERP Provisional Cost',
        currency_field='currency_id',
    )
    agency_invoiced_hours = fields.Float(
        string='Invoiced Hours',
    )
    agency_invoiced_amount = fields.Monetary(
        string='Invoiced Amount',
        currency_field='currency_id',
    )
    variance_hours = fields.Float(
        string='Hours Variance',
        compute='_compute_line_variance',
    )
    variance_amount = fields.Monetary(
        string='Amount Variance',
        currency_field='currency_id',
        compute='_compute_line_variance',
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='reconciliation_id.currency_id',
        readonly=True,
    )

    @api.depends('erp_hours', 'agency_invoiced_hours', 'erp_cost', 'agency_invoiced_amount')
    def _compute_line_variance(self):
        for line in self:
            line.variance_hours = (line.agency_invoiced_hours or 0.0) - (line.erp_hours or 0.0)
            line.variance_amount = (line.agency_invoiced_amount or 0.0) - (line.erp_cost or 0.0)


# =========================================================================
# 4. Account Move Hard-Stop for Unresolved Agency Invoices
# =========================================================================
class AccountMoveAgencyReconciliation(models.Model):
    _inherit = 'account.move'

    def action_post(self):
        for move in self:
            if move.is_invoice(include_receipts=True) and move.move_type == 'in_invoice':
                # Check if there is an agency reconciliation linked or if partner is an agency
                recons = self.env['contractor.agency.reconciliation'].search([
                    ('vendor_bill_id', '=', move.id),
                    ('state', 'in', ('draft', 'discrepancy_flagged', 'declined')),
                ])
                if recons:
                    rec = recons[0]
                    raise UserError(_(
                        "Manpower Agency Invoice Hard-Stop:\n\n"
                        "Vendor Bill '%s' cannot be posted or released for payment.\n\n"
                        "An unresolved discrepancy exists in Manpower Agency Reconciliation '%s'.\n"
                        "ERP Site Hours: %.2f hrs (Provisional Cost: %s %.2f)\n"
                        "Agency Invoiced: %.2f hrs (Amount: %s %.2f)\n\n"
                        "Posting is blocked until the discrepancy is formally resolved with documented credit notes."
                    ) % (
                        move.name or 'Draft Bill', rec.name,
                        rec.erp_total_hours, move.currency_id.symbol or '', rec.erp_total_provisional_cost,
                        rec.agency_invoiced_hours, move.currency_id.symbol or '', rec.agency_invoiced_amount
                    ))
        return super().action_post()

