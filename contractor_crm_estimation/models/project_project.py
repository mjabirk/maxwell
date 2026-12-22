# -*- coding: utf-8 -*-
from markupsafe import Markup
from odoo import models, fields, api, _
from odoo.exceptions import UserError


class ProjectProject(models.Model):
    _inherit = 'project.project'

    project_code = fields.Char(
        string='Project Code',
        index=True,
        copy=False,
        help='Unique alphanumeric project reference e.g. PRJ-2026-0001.',
    )
    site_engineer_id = fields.Many2one(
        'res.users',
        string='Site Engineer',
        tracking=True,
        domain="[('share', '=', False), '|', ('company_id', '=?', company_id), ('company_ids', 'in', company_id)]",
        help='Default Site Engineer assigned to this project (auto-populated on Site Staff Schedule lines).',
    )
    ignore_budget_restriction = fields.Boolean(
        string='Ignore Budget Restriction',
        default=False,
        tracking=True,
        help='Allow overriding or bypassing project budget restrictions without approval (intended for legacy/old projects).',
    )
    sale_order_id = fields.Many2one(
        'sale.order',
        string='Original Contract Quotation',
        related=False,
        store=True,
        readonly=False,
        ondelete='set null',
        copy=False,
    )
    budget_ids = fields.One2many(
        'contractor.project.budget',
        'project_id',
        string='Project Budgets',
    )
    variation_order_ids = fields.One2many(
        'contractor.variation.order',
        'project_id',
        string='Variation Orders',
    )
    baseline_contract_value = fields.Monetary(
        string='Baseline Contract Value',
        currency_field='currency_id',
        copy=False,
        help='Initial awarded contract amount before any scope variation orders.',
    )
    total_approved_vo_value = fields.Monetary(
        string='Approved Variation Orders Value',
        currency_field='currency_id',
        compute='_compute_vo_totals',
        store=True,
    )
    revised_contract_value = fields.Monetary(
        string='Revised Total Contract Value',
        currency_field='currency_id',
        compute='_compute_vo_totals',
        store=True,
        help='Current contractual value including baseline contract and all client-accepted VOs.',
    )
    total_schedule_extension_days = fields.Integer(
        string='Cumulative Schedule Extension (Days)',
        compute='_compute_vo_totals',
        store=True,
        help='Total contractual days added to project completion deadline from accepted VOs.',
    )
    budget_count = fields.Integer(
        string='Master Budgets Count',
        compute='_compute_contract_stat_counts',
    )
    variation_order_count = fields.Integer(
        string='Variation Orders Count',
        compute='_compute_contract_stat_counts',
    )

    @api.depends('budget_ids', 'variation_order_ids')
    def _compute_contract_stat_counts(self):
        for project in self:
            project.budget_count = len(project.budget_ids)
            project.variation_order_count = len(project.variation_order_ids)

    @api.depends(
        'baseline_contract_value',
        'variation_order_ids.state',
        'variation_order_ids.total_vo_value',
        'variation_order_ids.timeline_impact_days',
    )
    def _compute_vo_totals(self):
        for project in self:
            integrated_vos = project.variation_order_ids.filtered(
                lambda v: v.state in ('client_accepted', 'integrated')
            )
            vo_val = sum(integrated_vos.mapped('total_vo_value'))
            ext_days = sum(integrated_vos.mapped('timeline_impact_days'))

            project.total_approved_vo_value = vo_val
            project.revised_contract_value = (project.baseline_contract_value or 0.0) + vo_val
            project.total_schedule_extension_days = ext_days

    def action_view_budgets(self):
        self.ensure_one()
        action = {
            'type': 'ir.actions.act_window',
            'name': _('Project Budgets'),
            'res_model': 'contractor.project.budget',
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }
        if len(self.budget_ids) == 1:
            action.update({
                'view_mode': 'form',
                'res_id': self.budget_ids.id,
                'views': [(False, 'form')],
            })
        else:
            action['view_mode'] = 'list,form'
        return action

    def action_view_variation_orders(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Variation Orders'),
            'res_model': 'contractor.variation.order',
            'view_mode': 'list,form',
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }

    def action_view_sales_contract(self):
        self.ensure_one()
        if not self.sale_order_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.sale_order_id.display_name or _('Sales Contract'),
            'res_model': 'sale.order',
            'res_id': self.sale_order_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }



class ProjectProject360Ux(models.Model):
    _inherit = 'project.project'

    total_approved_budget = fields.Monetary(
        string='Total Approved Budget',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    committed_plus_actual_cost = fields.Monetary(
        string='Committed + Actual Cost',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    remaining_project_budget = fields.Monetary(
        string='Remaining Project Budget',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    earned_poc_revenue = fields.Monetary(
        string='Earned PoC Revenue',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    total_billed_to_date = fields.Monetary(
        string='Total Billed to Date',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    retention_held_amount = fields.Monetary(
        string='Retention Held',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    client_retention_held_amount = fields.Monetary(
        string='Client Retention Held (AR)',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    subcontractor_retention_held_amount = fields.Monetary(
        string='Subcontractor Retention Held (AP)',
        currency_field='currency_id',
        compute='_compute_project_360_kpis',
    )
    retention_pct = fields.Float(
        string='Contract Retention (%)',
        default=lambda self: self.env.company.default_retention_pct or 5.0,
        help='Default contractual retention percentage applied to project billings.',
    )
    retention_cap_pct = fields.Float(
        string='Retention Cap (% of Contract)',
        default=lambda self: self.env.company.default_retention_cap_pct or 0.0,
        help='Maximum cumulative client retention as percentage of Revised Contract Value (0 = uncapped).',
    )
    dlp_duration_days = fields.Integer(
        string='DLP Duration (Days)',
        default=lambda self: self.env.company.default_dlp_days or 365,
        help='Contractual Defect Liability Period (DLP) duration following Taking Over Certificate (TOC).',
    )
    toc_date = fields.Date(
        string='Taking Over Certificate (TOC) Date',
        tracking=True,
        help='Official project handover / Practical Completion date used to anchor Defect Liability Period expiry.',
    )
    open_site_issues_count = fields.Integer(
        string='Open Site Issues',
        compute='_compute_project_360_kpis',
    )

    def _compute_project_360_kpis(self):
        Budget = self.env.get('contractor.project.budget')
        BudgetLine = self.env.get('contractor.project.budget.line')
        Wip = self.env.get('contractor.project.wip.schedule')
        AccountMove = self.env.get('account.move')
        Retention = self.env.get('contractor.retention.register')
        SiteIssue = self.env.get('contractor.site.issue')

        for proj in self:
            approved_budget = 0.0
            committed_actual = 0.0
            remaining_budget = 0.0

            if Budget is not None:
                b_dom = [('project_id', '=', proj.id)]
                if 'is_active' in Budget._fields:
                    b_dom.append(('is_active', '=', True))
                budget = Budget.sudo().search(b_dom, limit=1, order='id desc')
                if not budget and 'is_active' in Budget._fields:
                    budget = Budget.sudo().search([('project_id', '=', proj.id)], limit=1, order='id desc')
                if budget:
                    if BudgetLine is not None and 'total_approved_budget' in BudgetLine._fields:
                        approved_budget = sum(budget.line_ids.mapped('total_approved_budget'))
                        committed = sum(budget.line_ids.mapped('committed_amount'))
                        actual = sum(budget.line_ids.mapped('actual_cost_amount'))
                        committed_actual = committed + actual
                        remaining_budget = sum(budget.line_ids.mapped('remaining_budget'))
                    else:
                        approved_budget = sum(budget.line_ids.mapped('planned_amount'))
                        remaining_budget = approved_budget

            earned_rev = 0.0
            if Wip is not None:
                latest_wip = Wip.sudo().search([
                    ('project_id', '=', proj.id),
                ], order='period_date desc, id desc', limit=1)
                if latest_wip:
                    earned_rev = latest_wip.earned_revenue_to_date or 0.0

            billed = 0.0
            if AccountMove is not None and 'project_id' in AccountMove._fields:
                inv_dom = [
                    ('project_id', '=', proj.id),
                    ('move_type', 'in', ('out_invoice', 'out_refund')),
                    ('state', '=', 'posted'),
                ]
                if 'is_retention_release_move' in AccountMove._fields:
                    inv_dom.append(('is_retention_release_move', '=', False))
                invs = AccountMove.sudo().search(inv_dom)
                billed = sum(invs.mapped('amount_untaxed_signed'))

            client_retention_held = 0.0
            subcontractor_retention_held = 0.0
            if Retention is not None:
                rets = Retention.sudo().search([
                    ('project_id', '=', proj.id),
                    ('state', 'not in', ('released', 'cancelled')),
                ])
                use_rem = 'remaining_amount' in Retention._fields
                for ret in rets:
                    bal = ret.remaining_amount if use_rem else ret.retention_amount
                    if ret.retention_type == 'subcontractor_payable':
                        subcontractor_retention_held += bal
                    else:
                        client_retention_held += bal

            issues_cnt = 0
            if SiteIssue is not None:
                issues_cnt = SiteIssue.sudo().search_count([
                    ('project_id', '=', proj.id),
                    ('state', 'in', ['open', 'escalated']),
                ])

            proj.total_approved_budget = approved_budget
            proj.committed_plus_actual_cost = committed_actual
            proj.remaining_project_budget = remaining_budget
            proj.earned_poc_revenue = earned_rev
            proj.total_billed_to_date = billed
            proj.client_retention_held_amount = client_retention_held
            proj.subcontractor_retention_held_amount = subcontractor_retention_held
            proj.retention_held_amount = client_retention_held
            proj.open_site_issues_count = issues_cnt

    def action_view_site_issues(self):
        self.ensure_one()
        if 'contractor.site.issue' not in self.env:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'name': _('Open Site Issues & Obstructions'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.site.issue',
            'view_mode': 'list,form',
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }

    def action_view_project_retentions(self):
        self.ensure_one()
        if 'contractor.retention.register' not in self.env:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'name': _('Project Retention Ledger'),
            'type': 'ir.actions.act_window',
            'res_model': 'contractor.retention.register',
            'view_mode': 'list,form',
            'domain': [('project_id', '=', self.id)],
            'context': {'default_project_id': self.id},
        }

    def action_apply_toc_date_to_retentions(self):
        """Anchor open retention records on this project to the certified TOC date and DLP duration."""
        self.ensure_one()
        if not self.toc_date:
            raise UserError(_("Please set the Taking Over Certificate (TOC) Date on the project before syncing retentions."))
        Retention = self.env.get('contractor.retention.register')
        if Retention is None:
            return {'type': 'ir.actions.act_window_close'}
        open_rets = Retention.search([
            ('project_id', '=', self.id),
            ('state', 'not in', ('released', 'cancelled')),
        ])
        for ret in open_rets:
            ret.write({
                'dlp_start_date': self.toc_date,
                'dlp_duration_days': self.dlp_duration_days or 365,
            })
            ret.message_post(
                body=Markup(_("<strong>TOC Applied:</strong> DLP anchored to TOC date %s (%d days) -> new expiry %s.")) % (
                    self.toc_date, ret.dlp_duration_days, ret.dlp_expiry_date,
                ),
                message_type='notification',
                subtype_xmlid='mail.mt_note',
            )
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Project TOC Synced'),
                'message': _('Updated DLP start and expiry dates on %d open retention record(s).') % len(open_rets),
                'type': 'success',
                'sticky': False,
            },
        }
