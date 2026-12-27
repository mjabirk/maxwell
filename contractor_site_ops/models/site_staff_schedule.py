# -*- coding: utf-8 -*-
from datetime import timedelta
from markupsafe import Markup
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError, ValidationError


class ContractorSiteSchedule(models.Model):
    _name = 'contractor.site.schedule'
    _description = 'Next-Day Site Staff Schedule'
    _inherit = [
        'mail.thread',
        'mail.activity.mixin',
        'contractor.site.lock.mixin',
        'contractor.state.lock.mixin',
        'contractor.no.delete.mixin',
    ]
    _order = 'schedule_date desc, id desc'

    name = fields.Char(
        string='Schedule Number',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New Schedule'),
        index=True,
    )
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
        index=True,
    )
    schedule_date = fields.Date(
        string='Deployment Date',
        required=True,
        default=lambda self: fields.Date.context_today(self) + timedelta(days=1),
        tracking=True,
        index=True,
        help='Target operational date for scheduled workforce on site (typically next working day).',
    )
    break_time = fields.Float(
        string='Break Time',
        default=60.0,
        tracking=True,
        help="Break duration (in minutes) deducted from each operative's shift duration. Default is 60 minutes (1 hour).",
    )
    state = fields.Selection([
        ('draft', 'Draft Schedule'),
        ('confirmed', 'Confirmed & Attendance Generated'),
        ('cancelled', 'Cancelled'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    line_ids = fields.One2many(
        'contractor.site.schedule.line',
        'schedule_id',
        string='Scheduled Operatives',
        copy=True,
    )
    project_ids = fields.Many2many(
        'project.project',
        string='Projects',
        compute='_compute_line_summary',
        search='_search_project_ids',
    )
    site_engineer_ids = fields.Many2many(
        'res.users',
        string='Site Engineers',
        compute='_compute_line_summary',
        search='_search_site_engineer_ids',
    )
    total_workers = fields.Integer(
        string='Total Operatives',
        compute='_compute_totals',
        store=True,
    )
    total_planned_hours = fields.Float(
        string='Total Planned Shift Hours',
        compute='_compute_totals',
        store=True,
    )
    attendance_id = fields.Many2one(
        'contractor.site.attendance',
        string='Pre-Populated Attendance Sheet',
        readonly=True,
        copy=False,
    )
    attendance_ids = fields.One2many(
        'contractor.site.attendance',
        'schedule_id',
        string='Generated Attendance Sheets',
        readonly=True,
    )
    attendance_count = fields.Integer(
        string='Attendance Sheets',
        compute='_compute_attendance_count',
    )

    _check_break_time_non_negative = models.Constraint(
        'CHECK(break_time >= 0)',
        'Break Time cannot be negative.',
    )

    @api.constrains('break_time')
    def _check_break_time_constraint(self):
        for sch in self:
            if (sch.break_time or 0.0) < 0:
                raise ValidationError(_("Break Time cannot be negative."))

    def _auto_init(self):
        res = super()._auto_init()
        cr = self.env.cr
        cr.execute(
            "ALTER TABLE contractor_site_schedule "
            "DROP CONSTRAINT IF EXISTS contractor_site_schedule_check_uniq_project_schedule_date"
        )
        cr.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'contractor_site_schedule'
              AND column_name = 'project_id'
        """)
        if cr.fetchone():
            cr.execute("""
                UPDATE contractor_site_schedule s
                SET company_id = p.company_id
                FROM project_project p
                WHERE s.project_id = p.id
                  AND s.company_id IS NULL
                  AND p.company_id IS NOT NULL
            """)
        cr.execute("""
            UPDATE contractor_site_schedule
            SET company_id = (SELECT id FROM res_company ORDER BY id LIMIT 1)
            WHERE company_id IS NULL
        """)
        return res

    @api.depends('line_ids.project_id', 'line_ids.site_engineer_id')
    def _compute_line_summary(self):
        for sch in self:
            sch.project_ids = sch.line_ids.mapped('project_id')
            sch.site_engineer_ids = sch.line_ids.mapped('site_engineer_id')

    def _search_project_ids(self, operator, value):
        return [('line_ids.project_id', operator, value)]

    def _search_site_engineer_ids(self, operator, value):
        return [('line_ids.site_engineer_id', operator, value)]

    @api.depends('attendance_ids')
    def _compute_attendance_count(self):
        for sch in self:
            sch.attendance_count = len(sch.attendance_ids)

    @api.depends('line_ids.planned_shift_hours')
    def _compute_totals(self):
        for sch in self:
            sch.total_workers = len(sch.line_ids)
            sch.total_planned_hours = sum(sch.line_ids.mapped('planned_shift_hours'))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New Schedule')) == _('New Schedule'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.site.schedule') or _('New Schedule')
        return super().create(vals_list)

    def _get_report_project_groups(self):
        """Return schedule lines grouped by project in order of first appearance."""
        self.ensure_one()
        groups = []
        by_project = {}
        for line in self.line_ids:
            pid = line.project_id.id
            if pid not in by_project:
                eng = line.site_engineer_id or line.project_id.site_engineer_id
                entry = {
                    'project': line.project_id,
                    'engineer': eng,
                    'engineer_phone': eng.sudo().partner_id.phone if eng else '',
                    'lines': self.env['contractor.site.schedule.line'],
                }
                by_project[pid] = entry
                groups.append(entry)
            elif not by_project[pid]['engineer'] and (line.site_engineer_id or line.project_id.site_engineer_id):
                eng = line.site_engineer_id or line.project_id.site_engineer_id
                by_project[pid]['engineer'] = eng
                by_project[pid]['engineer_phone'] = eng.sudo().partner_id.phone if eng else ''
            by_project[pid]['lines'] |= line
        return groups

    def get_schedule_report_filename(self):
        self.ensure_one()
        projects = self.line_ids.mapped('project_id')
        if len(projects) == 1:
            base_name = projects.name or self.name or 'Site Schedule'
        else:
            base_name = self.name or 'Site Schedule'
        base_name = base_name.replace('/', '-').replace('\\', '-').strip()
        date_str = self.schedule_date.strftime('%Y-%m-%d') if self.schedule_date else ''
        return f"{base_name} - {date_str}" if date_str else base_name

    @api.model
    def format_shift_hours(self, hours):
        total_mins = int(round((hours or 0.0) * 60))
        h, m = divmod(total_mins, 60)
        if h and m:
            return f"{h}h {m:02d}m"
        if h:
            return f"{h}h"
        if m:
            return f"{m}m"
        return "0h"

    @api.model
    def format_break_time(self, minutes):
        total_mins = int(round(minutes or 0.0))
        if total_mins <= 0:
            return "0m"
        h, m = divmod(total_mins, 60)
        if h and m:
            return f"{h}h {m:02d}m"
        if h:
            return f"{h}h ({total_mins}m)"
        return f"{m}m"

    def _to_local_dt(self, dt):
        self.ensure_one()
        if not dt:
            return False
        tz_name = (
            self.env.context.get('tz')
            or self.env.user.tz
            or (self.company_id.partner_id.tz if self.company_id and self.company_id.partner_id else False)
        )
        if tz_name:
            return fields.Datetime.context_timestamp(self.with_context(tz=tz_name), dt)
        return dt

    def format_shift_time_range(self, line):
        self.ensure_one()
        if not (line.shift_start and line.shift_end):
            return ""
        start_local = self._to_local_dt(line.shift_start)
        end_local = self._to_local_dt(line.shift_end)
        if start_local.date() == end_local.date():
            if self.schedule_date and start_local.date() != self.schedule_date:
                return f"{start_local.strftime('%d %b, %I:%M %p')} - {end_local.strftime('%I:%M %p')}"
            return f"{start_local.strftime('%I:%M %p')} - {end_local.strftime('%I:%M %p')}"
        return f"{start_local.strftime('%d %b %I:%M %p')} - {end_local.strftime('%d %b %I:%M %p')}"

    def format_pickup_time(self, line):
        self.ensure_one()
        if not line.pickup_time:
            return ""
        pickup_local = self._to_local_dt(line.pickup_time)
        if self.schedule_date and pickup_local.date() != self.schedule_date:
            return pickup_local.strftime('%d %b, %I:%M %p')
        return pickup_local.strftime('%I:%M %p')

    def action_print_schedule_pdf(self):
        self.ensure_one()
        return self.env.ref('contractor_site_ops.action_report_site_staff_schedule').report_action(self)

    def action_open_quick_update(self):
        self.ensure_one()
        self._ensure_state('draft', _("quick update schedule timings"))
        if not self.line_ids:
            raise UserError(_("Please add at least one operative line before using Quick Update."))
        return {
            'name': _('Quick Update Schedule Timings'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.schedule.quick.update',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_schedule_id': self.id,
            },
        }

    def action_view_attendances(self):
        self.ensure_one()
        if len(self.attendance_ids) == 1:
            return {
                'name': _('Site Attendance Sheet'),
                'type': 'ir.actions.act_window',
                'res_model': 'contractor.site.attendance',
                'res_id': self.attendance_ids.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return {
            'name': _('Site Attendance Sheets'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.attendance',
            'view_mode': 'list,form',
            'domain': [('schedule_id', '=', self.id)],
            'context': {'default_schedule_id': self.id},
        }

    def action_confirm_schedule(self):
        """Confirms schedule and generates/updates a separate Daily Site Attendance sheet per project."""
        self.ensure_one()
        self._ensure_state('draft', _("confirm schedule"))
        if not self.line_ids:
            raise UserError(_("Please add at least one operative to the deployment schedule."))

        missing_project_lines = self.line_ids.filtered(lambda l: not l.project_id)
        if missing_project_lines:
            raise UserError(_("Please select a Project Site on every schedule line before confirming."))

        lines_by_project = {}
        project_order = []
        for line in self.line_ids:
            pid = line.project_id.id
            if pid not in lines_by_project:
                lines_by_project[pid] = (line.project_id, [])
                project_order.append(pid)
            lines_by_project[pid][1].append(line)

        Attendance = self.env['contractor.site.attendance']
        generated_attendances = Attendance.browse()
        for pid in project_order:
            project, plines = lines_by_project[pid]
            site_eng = next(
                (l.site_engineer_id for l in plines if l.site_engineer_id),
                project.site_engineer_id or self.env.user,
            )

            attendance_lines = []
            for line in plines:
                attendance_lines.append((0, 0, {
                    'employee_id': line.employee_id.id,
                    'scheduled_hours': line.planned_shift_hours,
                    'regular_hours': line.planned_shift_hours,
                    'attendance_status': 'present',
                    'work_zone': line.notes or '',
                }))

            attendance = Attendance.search([
                ('project_id', '=', project.id),
                ('attendance_date', '=', self.schedule_date),
            ], limit=1)

            if not attendance:
                attendance = Attendance.create({
                    'project_id': project.id,
                    'attendance_date': self.schedule_date,
                    'site_engineer_id': site_eng.id if site_eng else self.env.user.id,
                    'schedule_id': self.id,
                    'line_ids': attendance_lines,
                })
            elif attendance.state == 'draft':
                attendance.line_ids.unlink()
                update_vals = {
                    'schedule_id': self.id,
                    'line_ids': attendance_lines,
                }
                if site_eng:
                    update_vals['site_engineer_id'] = site_eng.id
                attendance.write(update_vals)

            generated_attendances |= attendance

        self.with_context(bypass_state_lock=True).write({
            'state': 'confirmed',
            'attendance_id': generated_attendances[:1].id if generated_attendances else False,
        })

        links = Markup(', ').join(
            Markup("<a href='#' data-oe-model='contractor.site.attendance' data-oe-id='%s'>%s (%s)</a>") % (
                att.id, att.name, att.project_id.name
            )
            for att in generated_attendances
        )
        self.message_post(
            body=Markup(_("<strong>Schedule Confirmed:</strong> Pre-populated %d Site Attendance Sheet(s): %s for %d operatives.")) % (
                len(generated_attendances), links, len(self.line_ids)
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

        if len(generated_attendances) == 1:
            return {
                'name': _('Site Attendance Sheet'),
                'type': 'ir.actions.act_window',
                'res_model': 'contractor.site.attendance',
                'res_id': generated_attendances.id,
                'view_mode': 'form',
                'target': 'current',
            }
        return {
            'name': _('Generated Site Attendance Sheets'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.attendance',
            'view_mode': 'list,form',
            'domain': [('id', 'in', generated_attendances.ids)],
            'target': 'current',
        }

    def action_copy_previous_schedule(self):
        """Pre-fill draft schedule lines from the latest non-cancelled schedule."""
        self.ensure_one()
        self._ensure_state('draft', _("copy previous schedule"))

        prev_schedule = self.search([
            ('id', '!=', self.id),
            ('company_id', '=', self.company_id.id),
            ('state', '!=', 'cancelled'),
        ], order='schedule_date desc, id desc', limit=1)

        if not prev_schedule or not prev_schedule.line_ids:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('No Previous Schedule Found'),
                    'message': _('No prior deployment schedule was found to copy.'),
                    'type': 'warning',
                    'sticky': False,
                },
            }

        existing_emp_ids = set(self.line_ids.mapped('employee_id').ids)
        day_delta = (
            timedelta(days=(self.schedule_date - prev_schedule.schedule_date).days)
            if (self.schedule_date and prev_schedule.schedule_date)
            else timedelta(0)
        )
        new_lines = []
        for sline in prev_schedule.line_ids:
            if sline.employee_id.id not in existing_emp_ids and sline.employee_id.active:
                eng = sline.site_engineer_id or sline.project_id.site_engineer_id
                vals = {
                    'project_id': sline.project_id.id,
                    'site_engineer_id': eng.id if eng else False,
                    'employee_id': sline.employee_id.id,
                    'notes': sline.notes or '',
                }
                if sline.shift_start and sline.shift_end:
                    vals['shift_start'] = sline.shift_start + day_delta
                    vals['shift_end'] = sline.shift_end + day_delta
                else:
                    vals['planned_shift_hours'] = sline.planned_shift_hours or 8.0
                if sline.pickup_time:
                    vals['pickup_time'] = sline.pickup_time + day_delta
                new_lines.append((0, 0, vals))

        if new_lines:
            self.write({'line_ids': new_lines})
            return True

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Schedule Copy'),
                'message': _("All operatives from '%s' are already in this schedule.") % prev_schedule.name,
                'type': 'info',
                'sticky': False,
            },
        }

    def _delete_draft_attendances(self):
        """Delete linked draft attendance sheets and keep non-draft sheets intact."""
        self.ensure_one()
        linked = self.attendance_ids | self.attendance_id
        draft_sheets = linked.filtered(lambda a: a.state == 'draft')
        remaining = linked - draft_sheets
        deleted_names = draft_sheets.mapped('name')
        new_att_id = remaining[:1].id if remaining else False
        if self.attendance_id.id != new_att_id:
            self.with_context(bypass_state_lock=True).write({'attendance_id': new_att_id})
        if draft_sheets:
            draft_sheets.sudo().unlink()
        return deleted_names

    def action_cancel(self):
        self.ensure_one()
        self._ensure_state(('draft', 'confirmed'), _("cancel schedule"))
        deleted_names = self._delete_draft_attendances()
        self.with_context(bypass_state_lock=True).write({'state': 'cancelled'})
        if deleted_names:
            msg = Markup(_("<strong>Schedule Cancelled:</strong> Cancelled by %s. Deleted draft attendance sheet(s): %s.")) % (
                self.env.user.name, ', '.join(deleted_names)
            )
        else:
            msg = Markup(_("<strong>Schedule Cancelled:</strong> Cancelled by %s.")) % self.env.user.name
        self.message_post(body=msg, message_type='notification', subtype_xmlid='mail.mt_note')
        return True

    def action_reset_to_draft(self):
        """Resets a confirmed or cancelled deployment schedule back to Draft, deleting draft attendance sheets."""
        self.ensure_one()
        self._ensure_state(('confirmed', 'cancelled'), _("set schedule to draft"))
        if not (
            self.env.su
            or self.env.user.has_group('contractor_core.group_contractor_site_engineer')
            or self.env.user.has_group('contractor_core.group_contractor_hr_officer')
            or self.env.user.has_group('contractor_core.group_contractor_project_manager')
            or self.env.user.has_group('contractor_core.group_contractor_manager')
        ):
            raise AccessError(_("Access Denied: Only Site Engineers, HR Officers, Project Managers, or Managers can set schedules back to draft."))
        deleted_names = self._delete_draft_attendances()
        self.with_context(bypass_state_lock=True).write({'state': 'draft'})
        if deleted_names:
            msg = Markup(_("<strong>Schedule Set to Draft:</strong> Reset by %s for revision. Deleted draft attendance sheet(s): %s.")) % (
                self.env.user.name, ', '.join(deleted_names)
            )
        else:
            msg = Markup(_("<strong>Schedule Set to Draft:</strong> Reset by %s for revision.")) % self.env.user.name
        self.message_post(body=msg, message_type='notification', subtype_xmlid='mail.mt_note')
        return True


class ContractorSiteScheduleLine(models.Model):
    _name = 'contractor.site.schedule.line'
    _description = 'Site Schedule Operative Line'
    _inherit = ['contractor.line.state.lock.mixin']
    _order = 'project_id, employee_id, id'
    _line_parent_field = 'schedule_id'

    schedule_id = fields.Many2one(
        'contractor.site.schedule',
        string='Schedule Reference',
        required=True,
        ondelete='cascade',
    )
    project_id = fields.Many2one(
        'project.project',
        string='Project Site',
        required=True,
        index=True,
    )
    site_engineer_id = fields.Many2one(
        'res.users',
        string='Site Engineer',
        index=True,
    )
    schedule_date = fields.Date(
        string='Deployment Date',
        related='schedule_id.schedule_date',
        store=True,
        readonly=True,
    )
    employee_id = fields.Many2one(
        'hr.employee',
        string='Operative / Employee',
        required=True,
        domain="[('active', '=', True)]",
    )
    worker_category = fields.Selection(
        related='employee_id.worker_category',
        string='Worker Category',
        store=True,
        readonly=True,
    )
    job_title_id = fields.Many2one(
        'hr.job',
        related='employee_id.job_id',
        string='Designation / Trade',
        store=True,
        readonly=True,
    )
    pickup_time = fields.Datetime(
        string='Pickup Time',
        help='Scheduled pickup time to inform workers.',
    )
    shift_start = fields.Datetime(
        string='Shift Start',
        help='Scheduled shift start date and time.',
    )
    shift_end = fields.Datetime(
        string='Shift End',
        help='Scheduled shift end date and time (must be later than Shift Start).',
    )
    planned_shift_hours = fields.Float(
        string='Planned Shift Hours',
        compute='_compute_planned_shift_hours',
        store=True,
        precompute=True,
        readonly=False,
        required=True,
    )
    notes = fields.Char(
        string='Assigned Zone / Task',
    )

    @api.depends('shift_start', 'shift_end', 'schedule_id.break_time')
    def _compute_planned_shift_hours(self):
        for line in self:
            if line.shift_start and line.shift_end:
                if line.shift_end > line.shift_start:
                    delta_hours = (line.shift_end - line.shift_start).total_seconds() / 3600.0
                    break_hours = (line.schedule_id.break_time or 0.0) / 60.0
                    line.planned_shift_hours = round(max(0.0, delta_hours - break_hours), 2)
                else:
                    line.planned_shift_hours = 0.0
            elif not line.planned_shift_hours:
                line.planned_shift_hours = 8.0

    @api.onchange('shift_start', 'shift_end')
    def _onchange_shift_times(self):
        if self.shift_start and self.shift_end and self.shift_end <= self.shift_start:
            self.shift_end = False
            return {
                'warning': {
                    'title': _('Invalid Shift End Time'),
                    'message': _('Shift End must be a future date and time later than Shift Start.'),
                }
            }

    @api.constrains('shift_start', 'shift_end')
    def _check_shift_times(self):
        for line in self:
            if bool(line.shift_start) != bool(line.shift_end):
                raise ValidationError(_("Please specify both Shift Start and Shift End on the schedule line."))
            if line.shift_start and line.shift_end and line.shift_end <= line.shift_start:
                raise ValidationError(_("Shift End must be a future date and time later than Shift Start."))

    def _auto_init(self):
        res = super()._auto_init()
        cr = self.env.cr
        cr.execute("""
            SELECT column_name
            FROM information_schema.columns
            WHERE table_name = 'contractor_site_schedule'
              AND column_name IN ('project_id', 'site_engineer_id')
        """)
        legacy_cols = {row[0] for row in cr.fetchall()}
        if 'project_id' in legacy_cols:
            cr.execute("""
                UPDATE contractor_site_schedule_line sl
                SET project_id = s.project_id
                FROM contractor_site_schedule s
                WHERE sl.schedule_id = s.id
                  AND sl.project_id IS NULL
                  AND s.project_id IS NOT NULL
            """)
        if 'site_engineer_id' in legacy_cols:
            cr.execute("""
                UPDATE contractor_site_schedule_line sl
                SET site_engineer_id = s.site_engineer_id
                FROM contractor_site_schedule s
                WHERE sl.schedule_id = s.id
                  AND sl.site_engineer_id IS NULL
                  AND s.site_engineer_id IS NOT NULL
            """)
        cr.execute("""
            UPDATE contractor_site_schedule_line sl
            SET site_engineer_id = p.site_engineer_id
            FROM project_project p
            WHERE sl.project_id = p.id
              AND sl.site_engineer_id IS NULL
              AND p.site_engineer_id IS NOT NULL
        """)
        return res

    @api.onchange('project_id')
    def _onchange_project_id(self):
        if self.project_id:
            self.site_engineer_id = self.project_id.site_engineer_id or False

    @api.model_create_multi
    def create(self, vals_list):
        project_ids = {
            vals['project_id']
            for vals in vals_list
            if vals.get('project_id') and not vals.get('site_engineer_id')
        }
        proj_eng_map = {}
        if project_ids:
            for proj in self.env['project.project'].sudo().browse(list(project_ids)):
                if proj.site_engineer_id:
                    proj_eng_map[proj.id] = proj.site_engineer_id.id
        for vals in vals_list:
            if vals.get('project_id') and not vals.get('site_engineer_id'):
                eng_id = proj_eng_map.get(vals['project_id'])
                if eng_id:
                    vals['site_engineer_id'] = eng_id
        return super().create(vals_list)

    def write(self, vals):
        if vals.get('project_id') and 'site_engineer_id' not in vals:
            proj = self.env['project.project'].sudo().browse(vals['project_id'])
            vals = dict(vals, site_engineer_id=proj.site_engineer_id.id if proj.site_engineer_id else False)
        return super().write(vals)

    @api.constrains('employee_id', 'schedule_date', 'project_id')
    def _check_double_booking(self):
        """Hard-Stop: Strictly prevents the same operative from being scheduled on multiple projects (or duplicated) on the same date."""
        for line in self:
            if not line.employee_id or not line.schedule_date:
                continue

            conflicting = self.search([
                ('employee_id', '=', line.employee_id.id),
                ('schedule_date', '=', line.schedule_date),
                ('id', '!=', line.id),
                ('schedule_id.state', '!=', 'cancelled'),
            ])

            for conflict in conflicting:
                job_name = line.job_title_id.name or _('Operative')
                if conflict.project_id.id != line.project_id.id:
                    raise ValidationError(_(
                        "Site Staff Double-Booking Hard-Stop:\n\n"
                        "Operative '%s' (%s) is already scheduled on Project '%s' for deployment date '%s'.\n\n"
                        "An employee cannot be scheduled across multiple project sites on the same working day."
                    ) % (line.employee_id.name, job_name, conflict.project_id.name, line.schedule_date))
                raise ValidationError(_(
                    "Duplicate Schedule Entry:\n\n"
                    "Operative '%s' (%s) is already scheduled on Project '%s' for deployment date '%s'."
                ) % (line.employee_id.name, job_name, conflict.project_id.name, line.schedule_date))
