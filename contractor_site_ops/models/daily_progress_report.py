# -*- coding: utf-8 -*-
from datetime import datetime, time, timedelta
from markupsafe import Markup
import pytz
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError


class ContractorDailyProgressReport(models.Model):
    _name = 'contractor.daily.progress.report'
    _description = 'Contractor Daily Progress Report (DPR)'
    _inherit = [
        'mail.thread',
        'mail.activity.mixin',
        'contractor.site.lock.mixin',
        'contractor.state.lock.mixin',
        'contractor.no.delete.mixin',
    ]
    _order = 'report_date desc, id desc'

    name = fields.Char(
        string='DPR Reference',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New DPR'),
        index=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string='Project',
        required=True,
        index=True,
        tracking=True,
    )
    report_date = fields.Date(
        string='Reporting Date',
        required=True,
        default=fields.Date.context_today,
        index=True,
        tracking=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='project_id.company_id',
        store=True,
        readonly=True,
    )
    site_engineer_id = fields.Many2one(
        'res.users',
        string='Site Engineer',
        default=lambda self: self.env.user,
        tracking=True,
    )
    pm_id = fields.Many2one(
        'res.users',
        string='Project Manager',
        related='project_id.user_id',
        store=True,
        readonly=True,
    )
    cost_head = fields.Selection([
        ('civil', 'Civil & Structural'),
        ('mep', 'MEP (Mechanical, Electrical, Plumbing)'),
        ('finishing', 'Architectural & Finishing'),
        ('external', 'External & Infrastructure'),
        ('general', 'General Site Works'),
    ], string='Primary Cost Head', default='civil', required=True, tracking=True)

    work_package = fields.Char(
        string='Work Package / Structural Zone',
        required=True,
        tracking=True,
    )
    weather_conditions = fields.Selection([
        ('clear_sunny', 'Clear / Sunny'),
        ('overcast', 'Overcast / Cloudy'),
        ('rainy', 'Rain / Wet Site'),
        ('stormy', 'High Winds / Sandstorm'),
        ('extreme_heat', 'Extreme Heat (Midday Suspension)'),
    ], string='Weather Conditions', default='clear_sunny', required=True, tracking=True)

    schedule_deviation = fields.Selection([
        ('ahead', 'Ahead of Schedule'),
        ('on_schedule', 'On Schedule'),
        ('minor_delay', 'Minor Deviation (<2 Days)'),
        ('critical_delay', 'Critical Delay (>2 Days)'),
    ], string='Schedule Variance Status', default='on_schedule', required=True, tracking=True)

    work_done_summary = fields.Text(
        string='Daily Output & Works Executed',
        required=True,
        tracking=True,
        help='Detailed description of tasks completed today with structural gridlines, quantities, and milestones.',
    )
    planned_work_tomorrow = fields.Text(
        string='Planned Works for Tomorrow',
        tracking=True,
    )

    # Missing Prior Day Continuity Governance
    missing_prior_dpr_override = fields.Boolean(
        string='Missing Prior DPR Override Approved',
        default=False,
        tracking=True,
        copy=False,
    )
    missing_prior_dpr_reason = fields.Text(
        string='Prior DPR Gap Justification',
        copy=False,
        tracking=True,
    )
    missing_prior_dpr_approver_id = fields.Many2one(
        'res.users',
        string='Gap Override Approved By',
        readonly=True,
        copy=False,
    )
    missing_prior_dpr_approval_date = fields.Datetime(
        string='Gap Override Approval Date',
        readonly=True,
        copy=False,
    )

    state = fields.Selection([
        ('draft', 'Draft DPR'),
        ('submitted', 'Submitted to PM'),
        ('pm_approved', 'Approved by PM'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    approval_date = fields.Datetime(
        string='PM Approval Datetime',
        readonly=True,
        copy=False,
    )
    submitted_datetime = fields.Datetime(
        string='Submitted Timestamp',
        readonly=True,
        copy=False,
        tracking=True,
    )
    submission_deadline = fields.Datetime(
        string='Next-Day Cutoff Deadline',
        compute='_compute_submission_timeliness',
        store=True,
    )
    is_late_submission = fields.Boolean(
        string='Submitted After Next-Day Cutoff',
        compute='_compute_submission_timeliness',
        store=True,
        help='True if submitted or logged past the company DPR next-day cutoff hour (e.g. 09:00 AM).',
    )

    issue_ids = fields.One2many(
        'contractor.site.issue',
        'dpr_id',
        string='Site Issues Logged Today',
    )
    issue_count = fields.Integer(
        string='Issues Count',
        compute='_compute_counts',
    )

    _check_uniq_project_report_date = models.Constraint(
        'UNIQUE(project_id, report_date)',
        'A Daily Progress Report (DPR) already exists for this Project on this date!'
    )

    @api.depends('issue_ids')
    def _compute_counts(self):
        for dpr in self:
            dpr.issue_count = len(dpr.issue_ids)

    @api.depends('report_date', 'submitted_datetime', 'create_date', 'company_id.dpr_cutoff_hour')
    def _compute_submission_timeliness(self):
        for dpr in self:
            if not dpr.report_date:
                dpr.submission_deadline = False
                dpr.is_late_submission = False
                continue
            company = dpr.company_id or self.env.company
            cutoff_hour = company.dpr_cutoff_hour or 9.0
            hour_int = int(cutoff_hour) % 24
            minute_int = min(59, max(0, int(round((cutoff_hour % 1) * 60))))
            next_day = dpr.report_date + timedelta(days=1)
            local_deadline = datetime.combine(next_day, time(hour=hour_int, minute=minute_int))
            deadline_utc = dpr._to_utc_cutoff(local_deadline, company=company)
            dpr.submission_deadline = deadline_utc
            check_dt = dpr.submitted_datetime or dpr.create_date
            dpr.is_late_submission = bool(check_dt and check_dt > deadline_utc)

    def action_pull_yesterday_planned_works(self):
        """Copies planned_work_tomorrow from the most recent prior DPR for this project into work_done_summary."""
        self.ensure_one()
        self._ensure_state('draft', _("pull yesterday's planned works"))
        if not self.project_id:
            raise UserError(_("Please select a Project first."))
        target_date = self.report_date or fields.Date.context_today(self)
        prior_dpr = self.search([
            ('id', '!=', self.id),
            ('project_id', '=', self.project_id.id),
            ('report_date', '<', target_date),
            ('planned_work_tomorrow', '!=', False),
        ], order='report_date desc, id desc', limit=1)
        if not prior_dpr or not (prior_dpr.planned_work_tomorrow or '').strip():
            raise UserError(_("No earlier DPR with 'Planned Works for Tomorrow' was found for Project %s.") % self.project_id.name)
        pulled_text = prior_dpr.planned_work_tomorrow.strip()
        existing = (self.work_done_summary or '').strip()
        if existing:
            if pulled_text not in existing:
                self.work_done_summary = f"{existing}\n\n[From {prior_dpr.name} ({prior_dpr.report_date})]:\n{pulled_text}"
        else:
            self.work_done_summary = pulled_text
        return True

    def _get_previous_working_day(self, target_date, project):
        """Calculates the previous working day based on project calendar or standard working days."""
        calendar = project.resource_calendar_id
        tz = pytz.timezone(getattr(calendar, 'tz', False) or self.env.context.get('tz') or self.env.user.tz or 'UTC') if calendar else pytz.UTC

        curr = target_date - timedelta(days=1)
        for _i in range(14):  # Look back up to 14 days
            if calendar:
                start_dt = tz.localize(datetime.combine(curr, time.min))
                end_dt = tz.localize(datetime.combine(curr, time.max))
                intervals = calendar._work_intervals_batch(start_dt, end_dt)
                if intervals.get(False):
                    return curr
            else:
                # Default Gulf / standard construction week (e.g. Friday off)
                if curr.weekday() != 4:  # 4 is Friday
                    return curr
            curr -= timedelta(days=1)
        return target_date - timedelta(days=1)

    def _check_prior_day_continuity(self):
        """Hard-Stop: Blocks submission if previous working day DPR is missing without PM override."""
        for dpr in self:
            if not dpr.project_id or not dpr.report_date:
                continue

            # Skip continuity check for first DPR of a brand new project
            has_any_earlier_dpr = self.search_count([
                ('project_id', '=', dpr.project_id.id),
                ('report_date', '<', dpr.report_date),
            ])
            if not has_any_earlier_dpr:
                continue

            prev_working_day = dpr._get_previous_working_day(dpr.report_date, dpr.project_id)
            prior_dpr = self.search([
                ('project_id', '=', dpr.project_id.id),
                ('report_date', '=', prev_working_day),
                ('state', 'in', ['submitted', 'pm_approved']),
            ], limit=1)

            if not prior_dpr and not dpr.missing_prior_dpr_override:
                raise ValidationError(_(
                    "DPR Continuity Governance Hard-Stop:\n\n"
                    "No submitted or approved DPR exists for Project '%s' on previous working day (%s).\n\n"
                    "Daily Progress Reports must maintain an unbroken daily operational chain.\n"
                    "Submission is blocked unless a 'Missing Prior DPR Override' is authorized by a Contractor Project Manager."
                ) % (dpr.project_id.name, prev_working_day))

    @api.model_create_multi
    def create(self, vals_list):
        Attendance = self.env['contractor.site.attendance']
        Consumption = self.env['contractor.site.consumption']
        for vals in vals_list:
            if vals.get('name', _('New DPR')) == _('New DPR'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.daily.progress.report') or _('New DPR')
            proj_id = vals.get('project_id')
            rep_date = vals.get('report_date')
            if proj_id and rep_date:
                if not vals.get('attendance_id'):
                    att = Attendance.search([
                        ('project_id', '=', proj_id),
                        ('attendance_date', '=', rep_date),
                    ], limit=1)
                    if att:
                        vals['attendance_id'] = att.id
                if not vals.get('consumption_id'):
                    cons = Consumption.search([
                        ('project_id', '=', proj_id),
                        ('consumption_date', '=', rep_date),
                    ], limit=1)
                    if cons:
                        vals['consumption_id'] = cons.id
        return super().create(vals_list)

    def action_submit(self):
        self.ensure_one()
        self._ensure_state('draft', _("submit DPR"))
        clean_summary = (self.work_done_summary or '').strip()
        if len(clean_summary) < 15:
            raise UserError(_("Please provide a thorough work executed summary (minimum 15 characters)."))

        # Re-check prior day continuity on submit
        self._check_prior_day_continuity()

        now = fields.Datetime.now()
        self.with_context(bypass_state_lock=True).write({
            'state': 'submitted',
            'submitted_datetime': self.submitted_datetime or now,
        })

        # Notify PM
        pm_user = self.pm_id or self.project_id.user_id
        if pm_user:
            self.env['mail.activity'].create({
                'activity_type_id': self.env.ref('mail.mail_activity_data_todo').id,
                'res_model_id': self.env['ir.model']._get_id('contractor.daily.progress.report'),
                'res_id': self.id,
                'user_id': pm_user.id,
                'summary': f"Review & Approve DPR {self.name} for {self.project_id.name}",
                'note': _("DPR submitted for date %s (%s). Work package: %s.") % (
                    self.report_date, self.cost_head, self.work_package
                ),
                'date_deadline': fields.Date.context_today(self),
            })

        self.message_post(
            body=Markup(_("<strong>DPR Submitted:</strong> Dispatched to Project Manager for verification.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_pm_approve(self):
        self.ensure_one()
        self._ensure_state(('draft', 'submitted'), _("approve DPR"))
        if not self.env.user.has_group('contractor_core.group_contractor_project_manager'):
            raise UserError(_("Access Denied: Only a Contractor Project Manager can approve DPRs."))

        self.with_context(bypass_state_lock=True).write({
            'state': 'pm_approved',
            'approval_date': fields.Datetime.now(),
        })
        self.env['res.users']._complete_contractor_todo_activities(self, feedback=_("DPR approved by PM."))

        self.message_post(
            body=Markup(_("<strong>DPR Approved:</strong> Verified and signed off by Project Manager %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_override_missing_prior(self):
        """Allows Project Manager to grant an explicit override for a gap in DPR continuity."""
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_project_manager'):
            raise UserError(_("Access Denied: Only a Contractor Project Manager can authorize a prior-day DPR gap override."))

        return {
            'name': _('Authorize DPR Continuity Gap Override'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.reason.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_res_model': self._name,
                'default_res_id': self.id,
                'default_action_type': 'override',
                'default_callback_method': '_callback_missing_prior_override',
            },
        }

    def _callback_missing_prior_override(self, reason=None):
        self.with_context(bypass_state_lock=True).write({
            'missing_prior_dpr_override': True,
            'missing_prior_dpr_reason': reason or getattr(self, 'last_action_reason', _('Authorized by Project Manager.')),
            'missing_prior_dpr_approver_id': self.env.user.id,
            'missing_prior_dpr_approval_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Missing Prior Day DPR Override Granted:</strong> Authorized by %s.<br/>Reason: %s")) % (
                self.env.user.name, self.missing_prior_dpr_reason
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    # -------------------------------------------------------------------------
    # UX Cockpit: Unified Daily Site Snapshot (Attendance, Consumption, Work Logs)
    # -------------------------------------------------------------------------
    attendance_id = fields.Many2one(
        'contractor.site.attendance',
        string='Linked Daily Attendance',
        domain="[('project_id', '=', project_id)]",
        tracking=True,
        help='Link an already-created Daily Site Attendance sheet (auto-populated if one matches Project & Date).',
    )
    consumption_id = fields.Many2one(
        'contractor.site.consumption',
        string='Linked Material Consumption',
        domain="[('project_id', '=', project_id)]",
        tracking=True,
        help='Link an already-created Daily Material Consumption sheet (auto-populated if one matches Project & Date).',
    )
    attendance_sheet_ids = fields.Many2many(
        'contractor.site.attendance',
        string='Daily Attendance Sheets',
        compute='_compute_cockpit_records',
    )
    attendance_line_ids = fields.Many2many(
        'contractor.site.attendance.line',
        string='Daily Operative Attendance',
        compute='_compute_cockpit_records',
    )
    attendance_count = fields.Integer(
        string='Attendance Count',
        compute='_compute_cockpit_records',
    )
    consumption_sheet_ids = fields.Many2many(
        'contractor.site.consumption',
        string='Daily Material Consumption',
        compute='_compute_cockpit_records',
    )
    consumption_count = fields.Integer(
        string='Consumption Count',
        compute='_compute_cockpit_records',
    )
    work_log_ids = fields.Many2many(
        'contractor.site.work.log',
        string='Daily Work Output Logs',
        compute='_compute_cockpit_records',
    )
    work_log_count = fields.Integer(
        string='Work Log Count',
        compute='_compute_cockpit_records',
    )

    @api.onchange('project_id', 'report_date')
    def _onchange_auto_link_daily_sheets(self):
        if not self.project_id or not self.report_date:
            return
        att = self.env['contractor.site.attendance'].search([
            ('project_id', '=', self.project_id.id),
            ('attendance_date', '=', self.report_date),
        ], limit=1)
        if att:
            self.attendance_id = att.id
        cons = self.env['contractor.site.consumption'].search([
            ('project_id', '=', self.project_id.id),
            ('consumption_date', '=', self.report_date),
        ], limit=1)
        if cons:
            self.consumption_id = cons.id

    @api.depends('project_id', 'report_date', 'attendance_id', 'consumption_id')
    def _compute_cockpit_records(self):
        Attendance = self.env['contractor.site.attendance']
        Consumption = self.env['contractor.site.consumption']
        WorkLog = self.env['contractor.site.work.log']
        for dpr in self:
            if not dpr.project_id or not dpr.report_date:
                att_sheets = dpr.attendance_id
                cons_sheets = dpr.consumption_id
                dpr.attendance_sheet_ids = att_sheets
                dpr.attendance_line_ids = att_sheets.mapped('line_ids')
                dpr.attendance_count = len(att_sheets)
                dpr.consumption_sheet_ids = cons_sheets
                dpr.consumption_count = len(cons_sheets)
                dpr.work_log_ids = WorkLog
                dpr.work_log_count = 0
                continue
            att_sheets = Attendance.search([
                ('project_id', '=', dpr.project_id.id),
                ('attendance_date', '=', dpr.report_date),
            ]) | dpr.attendance_id
            cons_sheets = Consumption.search([
                ('project_id', '=', dpr.project_id.id),
                ('consumption_date', '=', dpr.report_date),
            ]) | dpr.consumption_id
            work_logs = WorkLog.search([
                ('project_id', '=', dpr.project_id.id),
                ('work_date', '=', dpr.report_date),
            ])
            dpr.attendance_sheet_ids = att_sheets
            dpr.attendance_line_ids = att_sheets.mapped('line_ids')
            dpr.attendance_count = len(att_sheets)
            dpr.consumption_sheet_ids = cons_sheets
            dpr.consumption_count = len(cons_sheets)
            dpr.work_log_ids = work_logs
            dpr.work_log_count = len(work_logs)

    def action_open_daily_attendance(self):
        self.ensure_one()
        existing = self.attendance_id or self.env['contractor.site.attendance'].search([
            ('project_id', '=', self.project_id.id),
            ('attendance_date', '=', self.report_date),
        ], limit=1)
        if existing and not self.attendance_id:
            self.with_context(bypass_state_lock=True).write({'attendance_id': existing.id})
        action = {
            'name': _('Daily Site Attendance'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.attendance',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_project_id': self.project_id.id,
                'default_attendance_date': self.report_date,
            },
        }
        if existing:
            action['res_id'] = existing.id
        return action

    def action_open_daily_consumption(self):
        self.ensure_one()
        existing = self.consumption_id or self.env['contractor.site.consumption'].search([
            ('project_id', '=', self.project_id.id),
            ('consumption_date', '=', self.report_date),
        ], limit=1)
        if existing and not self.consumption_id:
            self.with_context(bypass_state_lock=True).write({'consumption_id': existing.id})
        action = {
            'name': _('Daily Material Consumption'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.consumption',
            'view_mode': 'form',
            'target': 'current',
            'context': {
                'default_project_id': self.project_id.id,
                'default_consumption_date': self.report_date,
            },
        }
        if existing:
            action['res_id'] = existing.id
        return action

    def action_open_daily_work_logs(self):
        self.ensure_one()
        return {
            'name': _('Daily Work Output Logs'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.work.log',
            'view_mode': 'list,form',
            'domain': [
                ('project_id', '=', self.project_id.id),
                ('work_date', '=', self.report_date),
            ],
            'context': {
                'default_project_id': self.project_id.id,
                'default_work_date': self.report_date,
            },
        }

    def action_open_daily_issues(self):
        self.ensure_one()
        return {
            'name': _('Site Issues & Photos'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.issue',
            'view_mode': 'list,form',
            'domain': [
                '|',
                ('dpr_id', '=', self.id),
                '&', ('project_id', '=', self.project_id.id), ('issue_date', '=', self.report_date),
            ],
            'context': {
                'default_project_id': self.project_id.id,
                'default_issue_date': self.report_date,
                'default_dpr_id': self.id,
            },
        }


