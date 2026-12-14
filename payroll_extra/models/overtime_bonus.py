# -*- coding: utf-8 -*-
import logging
import pytz
from datetime import datetime, time
from odoo import api, fields, models, _
from odoo.exceptions import AccessError, UserError, ValidationError

_logger = logging.getLogger(__name__)


class OvertimeBonusType(models.Model):
    _name = 'overtime.bonus.type'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'analytic.mixin']
    _description = "Overtime Bonus Types"

    name = fields.Char(string='Name')
    rate = fields.Float(string="Rate")
    ratio = fields.Float(string="Ratio", default=1.0)
    type = fields.Selection([
        ('manual', 'Manual'),
        ('wage', 'Wage'),
        ('fixed', 'Fixed'),
        ('deduction', 'Deduction'),
    ], string='Incentive Type', required=True)


class OvertimeBonus(models.Model):
    _name = 'overtime.bonus'
    _description = "Overtime Bonus"
    _inherit = ['mail.thread', 'mail.activity.mixin', 'analytic.mixin']
    _order = "date_from desc, id desc"

    name = fields.Char(string='Description', tracking=True, required=True)
    date_from = fields.Datetime(string='Date', default=fields.Datetime.now, tracking=True, required=True)
    company_id = fields.Many2one('res.company', string='Company', default=lambda self: self.env.company, required=True)
    type = fields.Selection([
        ('overtime', 'Overtime'),
        ('bonus', 'Bonus'),
        ('productivity', 'Productivity'),
        ('deduction', 'Deduction'),
    ], 'Type Category', compute='_compute_type', store=True, default='overtime', readonly=False)
    company_currency_id = fields.Many2one('res.currency', string="Report Company Currency",
                                          related='company_id.currency_id', readonly=True, tracking=True)
    duration = fields.Float(string="Duration", tracking=True)
    amount = fields.Float(string="Quantity / Amount", tracking=True)
    employee_id = fields.Many2one('hr.employee', string='Employee', tracking=True, required=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected')
    ], string='State', required=True, default='draft', readonly=True, tracking=True)
    department_id = fields.Many2one('hr.department', string="Department", related='employee_id.department_id',
                                    store=True)
    job_id = fields.Many2one('hr.job', string="Job", related='employee_id.job_id', store=True)
    ot_amount = fields.Float(string="OT Amount", compute='_compute_amount', store=True)
    ratio = fields.Float(string="Ratio", related='type_id.ratio', readonly=True, store=True)
    type_id = fields.Many2one('overtime.bonus.type', string='Type', required=True)
    notes = fields.Text(string="Notes", readonly=False)

    creation_type = fields.Selection([
        ('manual', 'Manual'),
        ('auto', 'Automatic')
    ], string='Creation Type', default='manual', required=True, tracking=True)

    @staticmethod
    def _resolve_category_from_type_id(bonus_type):
        if not bonus_type:
            return 'overtime'
        mapping = {
            'fixed': 'productivity',
            'wage': 'overtime',
            'manual': 'bonus',
            'deduction': 'deduction',
        }
        return mapping.get(bonus_type.type, 'overtime')

    @api.depends('type_id', 'type_id.type')
    def _compute_type(self):
        for rec in self:
            rec.type = self._resolve_category_from_type_id(rec.type_id)

    @api.model_create_multi
    def create(self, vals_list):
        type_ids = {v['type_id'] for v in vals_list if v.get('type_id') and not v.get('type')}
        type_map = {}
        if type_ids:
            for bt in self.env['overtime.bonus.type'].browse(list(type_ids)):
                type_map[bt.id] = self._resolve_category_from_type_id(bt)
        for vals in vals_list:
            if not vals.get('type') and vals.get('type_id') in type_map:
                vals['type'] = type_map[vals['type_id']]
        return super().create(vals_list)

    @api.onchange('type_id')
    def _onchange_type_id(self):
        if self.type_id:
            self.type = self._resolve_category_from_type_id(self.type_id)

    @api.depends('employee_id', 'employee_id.version_id.wage', 'amount', 'duration', 'type', 'type_id', 'type_id.rate', 'type_id.ratio')
    def _compute_amount(self):
        DAYS_PER_MONTH = 365.0 / 12
        WORKING_TIME = 8
        for rec in self:
            employee_sudo = rec.sudo().employee_id
            version_sudo = (employee_sudo.version_id or employee_sudo.current_version_id) if employee_sudo else False
            ratio = rec.type_id.ratio if rec.type_id else 1.0

            if rec.type == 'overtime' and version_sudo:
                rec.ot_amount = (version_sudo.wage / DAYS_PER_MONTH / WORKING_TIME * rec.duration) * ratio
            elif rec.type == 'bonus':
                rec.ot_amount = rec.amount * ratio
            elif rec.type == 'productivity':
                rec.ot_amount = (rec.amount * rec.type_id.rate) * ratio
            elif rec.type == 'deduction':
                rec.ot_amount = -1.0 * rec.amount * ratio
            else:
                rec.ot_amount = 0.0

    @api.constrains('date_from', 'employee_id', 'creation_type', 'state', 'type')
    def _check_ot_bonus(self):
        if self.env.context.get('skip_daily_check'):
            return

        for ot_bonus in self.filtered(lambda c: c.state != 'rejected' and c.creation_type == 'manual'):
            if not ot_bonus.date_from:
                continue
            cal_tz = getattr(ot_bonus.employee_id.resource_calendar_id, 'tz', False) if ot_bonus.employee_id.resource_calendar_id else False
            tz_name = self.env.context.get('tz') or self.env.user.tz or cal_tz or 'UTC'
            context_tz = pytz.timezone(tz_name)
            dt_val = ot_bonus.date_from
            if dt_val.tzinfo is None:
                dt_utc = pytz.utc.localize(dt_val)
            else:
                dt_utc = dt_val.astimezone(pytz.utc)
            tz_date_from = dt_utc.astimezone(context_tz)
            day_start_utc = tz_date_from.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(pytz.utc).replace(tzinfo=None)
            day_end_utc = tz_date_from.replace(hour=23, minute=59, second=59, microsecond=999999).astimezone(pytz.utc).replace(tzinfo=None)

            domain = [
                ('id', '!=', ot_bonus.id),
                ('employee_id', '=', ot_bonus.employee_id.id),
                ('creation_type', '=', 'manual'),
                ('type', '=', ot_bonus.type),
                ('state', '!=', 'rejected'),
                ('date_from', '>=', day_start_utc),
                ('date_from', '<=', day_end_utc),
            ]
            if self.search_count(domain):
                raise ValidationError(
                    _(
                        'An employee is limited to only one manual entry of the same benefit type per day.\n\nEmployee: %(employee_name)s',
                        employee_name=ot_bonus.employee_id.name
                    )
                )

    @api.onchange('type')
    def check_val(self):
        for res in self:
            res.amount = res.duration = 0

    def unlink(self):
        for rec in self:
            if rec.state not in ['draft']:
                raise UserError(_('Only draft records can be deleted.'))
        return super(OvertimeBonus, self).unlink()

    def _check_benefit_manager(self):
        if not (self.env.su or self.env.user.has_group('payroll_extra.group_benefit_manager')):
            raise AccessError(_("Access Denied: Only Benefit Managers can approve, reject, or reset overtime/bonus entries."))

    def button_approve(self):
        self._check_benefit_manager()
        notification = {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('There are no records to approve.'),
                'type': 'warning',
                'sticky': False
            },
        }
        filtered_recs = self.filtered(lambda s: s.state in ['draft'])
        if not filtered_recs:
            return notification
        for record in filtered_recs:
            record.write({'state': 'approved'})

    def button_reject(self):
        self._check_benefit_manager()
        draft_recs = self.filtered(lambda r: r.state == 'draft')
        if draft_recs:
            draft_recs.write({'state': 'rejected'})

    def set_to_draft(self):
        self._check_benefit_manager()
        self.write({'state': 'draft'})

    def action_open_wizard(self):
        self.ensure_one()
        action = self.env["ir.actions.actions"]._for_xml_id("payroll_extra.overtime_bonus_form")
        action['res_id'] = self.id
        return action


class HrEmployee(models.Model):
    _inherit = 'hr.employee'

    overtime_line_ids = fields.One2many('overtime.bonus', 'employee_id', string='Overtime')


class HrPayslipRun(models.Model):
    _inherit = 'hr.payslip.run'

    def _generate_payslips(self):
        for run in self:
            valid_versions = run.version_ids - run.slip_ids.version_id
            if run.structure_id:
                valid_versions = valid_versions.filtered(
                    lambda c: c.structure_type_id.id == run.structure_id.type_id.id
                )
            employee_ids = valid_versions.employee_id.ids

            if employee_ids and run.date_start and run.date_end:
                date_start_dt = datetime.combine(fields.Date.to_date(run.date_start), time.min)
                date_end_dt = datetime.combine(fields.Date.to_date(run.date_end), time.max)

                draft_ot = self.env['overtime.bonus'].search([
                    ('employee_id', 'in', employee_ids),
                    ('date_from', '>=', date_start_dt),
                    ('date_from', '<=', date_end_dt),
                    ('state', '=', 'draft'),
                ], limit=1)

                if draft_ot:
                    raise UserError(
                        _("Please review and either approve or reject the draft overtime entries prior to generating the payslip.")
                    )

        return super()._generate_payslips()