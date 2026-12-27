# -*- coding: utf-8 -*-
from markupsafe import Markup
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ContractorSiteScheduleQuickUpdate(models.TransientModel):
    _name = 'contractor.site.schedule.quick.update'
    _description = 'Quick Update Site Schedule Timings'

    schedule_id = fields.Many2one(
        'contractor.site.schedule',
        string='Schedule Reference',
        required=True,
        readonly=True,
        ondelete='cascade',
    )
    schedule_date = fields.Date(
        string='Deployment Date',
        related='schedule_id.schedule_date',
        readonly=True,
    )
    break_time = fields.Float(
        string='Break Time',
        related='schedule_id.break_time',
        readonly=True,
    )
    available_project_ids = fields.Many2many(
        'project.project',
        compute='_compute_available_projects',
    )
    project_id = fields.Many2one(
        'project.project',
        string='Project Site',
        domain="[('id', 'in', available_project_ids)]",
        help='Optional: select a project site to update only its operatives. Leave empty to update all lines on the schedule.',
    )
    pickup_time = fields.Datetime(
        string='Pickup Time',
        help='Leave empty to keep each line\'s existing pickup time.',
    )
    shift_start = fields.Datetime(
        string='Shift Start',
        help='Must be provided together with Shift End. Leave both empty to keep existing shift times.',
    )
    shift_end = fields.Datetime(
        string='Shift End',
        help='Must be later than Shift Start and provided together with Shift Start.',
    )
    matching_line_ids = fields.Many2many(
        'contractor.site.schedule.line',
        string='Matching Lines',
        compute='_compute_preview',
    )
    matching_line_count = fields.Integer(
        string='Matching Operatives',
        compute='_compute_preview',
    )
    computed_duration = fields.Float(
        string='Net Shift Duration',
        compute='_compute_preview',
        help='Calculated shift duration after deducting the schedule break time.',
    )

    @api.depends('schedule_id.line_ids.project_id')
    def _compute_available_projects(self):
        for wiz in self:
            wiz.available_project_ids = wiz.schedule_id.line_ids.mapped('project_id')

    @api.depends(
        'schedule_id.line_ids',
        'schedule_id.line_ids.project_id',
        'project_id',
        'shift_start',
        'shift_end',
        'break_time',
    )
    def _compute_preview(self):
        Line = self.env['contractor.site.schedule.line']
        for wiz in self:
            if not wiz.schedule_id:
                wiz.matching_line_ids = Line
                wiz.matching_line_count = 0
            elif wiz.project_id:
                lines = wiz.schedule_id.line_ids.filtered(lambda l: l.project_id == wiz.project_id)
                wiz.matching_line_ids = lines
                wiz.matching_line_count = len(lines)
            else:
                lines = wiz.schedule_id.line_ids
                wiz.matching_line_ids = lines
                wiz.matching_line_count = len(lines)

            if wiz.shift_start and wiz.shift_end and wiz.shift_end > wiz.shift_start:
                delta_hours = (wiz.shift_end - wiz.shift_start).total_seconds() / 3600.0
                break_hours = (wiz.break_time or 0.0) / 60.0
                wiz.computed_duration = round(max(0.0, delta_hours - break_hours), 2)
            else:
                wiz.computed_duration = 0.0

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

    def action_apply(self):
        self.ensure_one()
        schedule = self.schedule_id
        schedule._ensure_state('draft', _("quick update schedule timings"))

        has_pickup = bool(self.pickup_time)
        has_start = bool(self.shift_start)
        has_end = bool(self.shift_end)

        if has_start != has_end:
            raise UserError(_("Please provide both Shift Start and Shift End together, or leave both empty to keep existing shift times."))
        if not has_pickup and not has_start:
            raise UserError(_("Please specify Pickup Time and/or Shift Start & Shift End to apply."))
        if has_start and self.shift_end <= self.shift_start:
            raise UserError(_("Shift End must be a future date and time later than Shift Start."))

        target_lines = (
            schedule.line_ids.filtered(lambda l: l.project_id == self.project_id)
            if self.project_id
            else schedule.line_ids
        )
        if not target_lines:
            raise UserError(_("No schedule lines match the selected project filter."))

        update_vals = {}
        updated_labels = []
        if has_pickup:
            update_vals['pickup_time'] = self.pickup_time
            updated_labels.append(_("Pickup Time"))
        if has_start:
            update_vals['shift_start'] = self.shift_start
            update_vals['shift_end'] = self.shift_end
            updated_labels.append(_("Shift Start & End"))

        target_lines.write(update_vals)

        scope = self.project_id.name if self.project_id else _("All Projects")
        schedule.message_post(
            body=Markup(_(
                "<strong>Quick Update Applied:</strong> Updated %s on %d operative line(s) (Scope: %s)."
            )) % (', '.join(updated_labels), len(target_lines), scope),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return {'type': 'ir.actions.act_window_close'}
