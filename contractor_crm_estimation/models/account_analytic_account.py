# -*- coding: utf-8 -*-
from odoo import models, _
from odoo.exceptions import AccessError


class AccountAnalyticAccount(models.Model):
    _inherit = 'account.analytic.account'

    _ALLOWED_PROJECT_CREATE_GROUPS = (
        'project.group_project_manager',
        'account.group_account_manager',
        'contractor_core.group_contractor_project_manager',
        'contractor_core.group_contractor_senior_accountant',
        'contractor_core.group_contractor_manager',
        'base.group_system',
    )

    def _check_create_related_project_access(self):
        if self.env.su:
            return
        if not any(self.env.user.has_group(xmlid) for xmlid in self._ALLOWED_PROJECT_CREATE_GROUPS):
            raise AccessError(_(
                "Access Denied: You do not have permission to create related projects from analytic accounts."
            ))

    def action_create_related_project(self):
        """Create related projects only for analytic accounts that do not already have one."""
        self._check_create_related_project_access()
        if not self:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Create Related Project'),
                    'message': _('Please select at least one analytic account.'),
                    'type': 'warning',
                    'sticky': False,
                },
            }

        Project = self.env['project.project'].sudo()
        existing_projects = Project.search([('account_id', 'in', self.ids)])
        existing_aa_ids = set(existing_projects.mapped('account_id').ids)

        vals_list = []
        seq = self.env['ir.sequence']
        for acc in self:
            if acc.id in existing_aa_ids:
                continue
            vals_list.append({
                'name': acc.name,
                'account_id': acc.id,
                'partner_id': acc.partner_id.id if acc.partner_id else False,
                'company_id': acc.company_id.id if acc.company_id else self.env.company.id,
                'project_code': acc.code or seq.next_by_code('contractor.project.code') or False,
                'allow_billable': True,
            })

        created_projects = Project.create(vals_list) if vals_list else Project.browse()
        skipped_count = len(self) - len(vals_list)

        if len(self) == 1:
            if created_projects:
                return {
                    'type': 'ir.actions.act_window',
                    'name': created_projects.display_name or _('Project'),
                    'res_model': 'project.project',
                    'res_id': created_projects.id,
                    'view_mode': 'form',
                    'views': [(False, 'form')],
                    'target': 'current',
                }
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Project Already Exists'),
                    'message': _("Analytic account '%s' already has a related project.") % self.name,
                    'type': 'warning',
                    'sticky': False,
                },
            }

        if created_projects:
            msg = _('Created %d project(s).') % len(created_projects)
            if skipped_count:
                msg = _('Created %d project(s). Skipped %d analytic account(s) that already have a project.') % (
                    len(created_projects), skipped_count
                )
            notif_type = 'success'
        else:
            msg = _('Skipped %d analytic account(s) that already have a project. No new projects created.') % skipped_count
            notif_type = 'warning'

        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Create Related Project'),
                'message': msg,
                'type': notif_type,
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
