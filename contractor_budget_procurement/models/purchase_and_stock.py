# -*- coding: utf-8 -*-
import logging
from markupsafe import Markup
from psycopg2 import Error
from odoo import models, fields, api, _
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.fields import Domain

_logger = logging.getLogger(__name__)


# =========================================================================
# 1. Purchase Order Revisions & Governance
# =========================================================================
class PurchaseOrder(models.Model):
    _name = 'purchase.order'
    _inherit = ['purchase.order', 'contractor.version.mixin', 'contractor.reason.mixin', 'contractor.no.delete.mixin']

    requisition_id = fields.Many2one(
        'contractor.material.requisition',
        string='Material Requisition',
        copy=False,
        index=True,
    )
    comparative_statement_id = fields.Many2one(
        'contractor.comparative.statement',
        string='Comparative Statement',
        copy=False,
        index=True,
    )
    cost_head = fields.Selection([
        ('labour', 'Labour Cost (Block 1)'),
        ('material', 'Material Cost (Block 2)'),
        ('legal', 'Legal & Permits (Block 3)'),
        ('misc', 'Miscellaneous & Indirects (Block 4)'),
        ('subcontractor', 'Subcontractor Package'),
    ], string='Default Budget Cost Head', default='material', required=True, tracking=True)
    requires_md_approval = fields.Boolean(
        string='Requires Managing Director Approval',
        compute='_compute_po_approvals',
        store=True,
    )
    md_approval_state = fields.Selection([
        ('not_required', 'Not Required'),
        ('pending', 'Pending MD Approval'),
        ('approved', 'Approved by MD'),
        ('declined', 'Declined by MD'),
    ], string='Executive Sign-Off Status', default='not_required', tracking=True, copy=False)

    md_approver_id = fields.Many2one(
        'res.users',
        string='MD Approver',
        readonly=True,
        copy=False,
    )
    md_approval_date = fields.Datetime(
        string='MD Approval Date',
        readonly=True,
        copy=False,
    )

    @api.depends('amount_total', 'company_id.po_md_approval_threshold')
    def _compute_po_approvals(self):
        for po in self:
            thresh = po.company_id.po_md_approval_threshold or 50000.0
            po.requires_md_approval = (po.amount_total or 0.0) >= thresh
            if not po.requires_md_approval and po.md_approval_state == 'pending':
                po.md_approval_state = 'not_required'

    def action_request_md_approval(self):
        self.ensure_one()
        self._compute_po_approvals()
        if not self.requires_md_approval:
            raise UserError(_("This Purchase Order is below the Executive Threshold and does not require MD approval."))

        self.md_approval_state = 'pending'
        for user in self.env['res.users']._get_contractor_group_users('contractor_core.group_contractor_md', company=self.company_id):
            self.env['mail.activity'].create({
                'activity_type_id': self.env.ref('mail.mail_activity_data_todo').id,
                'res_model_id': self.env['ir.model']._get_id('purchase.order'),
                'res_id': self.id,
                'user_id': user.id,
                'summary': f"Executive Clearance Required: PO {self.name}",
                'note': _("Purchase order of %s %.2f exceeds executive threshold. Approval required.") % (
                    self.currency_id.symbol or '', self.amount_total
                ),
                'date_deadline': fields.Date.context_today(self),
            })

        self.message_post(
            body=Markup(_("<strong>Executive Approval Requested:</strong> Forwarded to Managing Director.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def action_md_approve_po(self):
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_md'):
            raise UserError(_("Access Denied: Only the Managing Director can execute executive PO approvals."))

        self.write({
            'md_approval_state': 'approved',
            'md_approver_id': self.env.user.id,
            'md_approval_date': fields.Datetime.now(),
        })
        self.env['res.users']._complete_contractor_todo_activities(self, feedback=_("MD granted executive PO approval."))
        self.message_post(
            body=Markup(_("<strong>Executive Approval Granted:</strong> Authorized by Managing Director %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    emergency_status_badge = fields.Char(
        string='Emergency Status',
        compute='_compute_emergency_status_badge',
    )

    @api.depends('is_emergency_purchase')
    def _compute_emergency_status_badge(self):
        for po in self:
            po.emergency_status_badge = _('EMERGENCY') if po.is_emergency_purchase else False

    def button_confirm(self):
        """Hard-Stops on Confirmation:
        1. Project-linked standard POs must be linked to an approved MR, an authorized Emergency Purchase, or Central Store Replenishment.
           Non-project POs (company assets, company expenses, etc.) may be confirmed directly without an MR.
        2. Managing Director approval check if threshold exceeded.
        3. Project budget overrun check (skipped for Central Store Replenishment and non-project POs).
        """
        # Accumulate batch budget impact across all orders in self per (project_id, cost_head)
        batch_budget_requests = {}
        seen_mr_offsets = set()
        for order in self:
            is_central = bool(getattr(order, 'is_central_stock_purchase', False))
            is_emergency = bool(getattr(order, 'is_emergency_purchase', False))

            # 1A. Central Store Replenishment Hard-Stops
            if is_central:
                if order.project_id:
                    raise UserError(_(
                        "Purchase Order '%s' is marked as Central Store Replenishment and cannot have a Project Code assigned.\n\n"
                        "Clear the Project Code, or uncheck 'Central Store Replenishment' if this order is for a specific project."
                    ) % order.name)
                company = order.company_id or self.env.company
                wh = order.picking_type_id.warehouse_id if order.picking_type_id else False
                if not wh:
                    central_pt = order._get_default_central_receipt_picking_type(company)
                    if central_pt:
                        order.picking_type_id = central_pt
                        wh = central_pt.warehouse_id
                if not wh or getattr(wh, 'warehouse_type', False) == 'project_site' or getattr(wh, 'project_id', False):
                    raise UserError(_(
                        "Central Store Replenishment PO '%s' cannot be delivered to a Project Site Store.\n\n"
                        "Change 'Deliver To' to a Central Warehouse / Store operation type before confirming."
                    ) % order.name)
                if getattr(wh, 'warehouse_type', False) != 'central':
                    has_dedicated_central = bool(self.env['stock.warehouse'].search_count([
                        ('company_id', '=', company.id),
                        ('warehouse_type', '=', 'central'),
                    ], limit=1))
                    if has_dedicated_central:
                        raise UserError(_(
                            "Central Store Replenishment PO '%s' must deliver to a Central Warehouse / Store.\n\n"
                            "Select a 'Deliver To' operation type belonging to a warehouse with Store Type = 'Central Warehouse / Store'."
                        ) % order.name)

            # 1B. MR or Emergency Purchase Hard-Stop (Standard project POs require MR; Emergency requires Manager sign-off)
            if is_emergency:
                if not getattr(order, 'emergency_reason_code', False) or len((getattr(order, 'emergency_explanation', '') or '').strip()) < 15:
                    raise UserError(_(
                        "Emergency PO '%s' is missing a valid Emergency Classification or Justification (minimum 15 characters required).\n\n"
                        "Select an Emergency Classification and enter at least 15 characters of justification before confirming."
                    ) % order.name)
                if not getattr(order, 'emergency_manager_approved', False):
                    raise UserError(_(
                        "Emergency PO '%s' has not been authorized by a Contractor Manager.\n\n"
                        "Ask a Contractor Manager to click 'Authorize Emergency Purchase' before confirming."
                    ) % order.name)
                cap = order.company_id.emergency_po_cap or 15000.0
                if order.amount_total > cap:
                    raise UserError(_(
                        "Emergency PO '%s' total (%s %.2f) exceeds the company Emergency Cap (%s %.2f).\n\n"
                        "Reduce the PO amount within the cap, or process the purchase through a standard "
                        "Material Requisition and Comparative Statement."
                    ) % (
                        order.name,
                        order.currency_id.symbol or order.currency_id.name or 'QAR', order.amount_total,
                        order.currency_id.symbol or order.currency_id.name or 'QAR', cap,
                    ))
            elif not is_central and order.project_id:
                if not order.requisition_id:
                    raise UserError(_(
                        "Project Purchase Order '%s' cannot be confirmed without an approved Material Requisition or Emergency Purchase authorization.\n\n"
                        "Link an approved Material Requisition, obtain Emergency Purchase authorization, or clear the Project Code "
                        "if this is a non-project company expense or Central Store Replenishment."
                    ) % order.name)
                if order.requisition_id.state not in ('approved', 'cs_in_progress', 'po_created', 'done'):
                    raise UserError(_(
                        "Linked Material Requisition '%s' is currently '%s' and must be approved before confirming PO '%s'.\n\n"
                        "Complete approval of the Material Requisition first, then confirm this Purchase Order."
                    ) % (order.requisition_id.name, order.requisition_id.state, order.name))

            # 2. Executive Threshold Check
            if order.requires_md_approval and order.md_approval_state != 'approved':
                if self.env.user.has_group('contractor_core.group_contractor_md'):
                    order.write({
                        'md_approval_state': 'approved',
                        'md_approver_id': self.env.user.id,
                        'md_approval_date': fields.Datetime.now(),
                    })
                else:
                    raise UserError(_(
                        "Purchase Order '%s' value (%s %.2f) meets or exceeds the MD approval threshold (%s %.2f).\n\n"
                        "Click 'Request MD Approval' and obtain Managing Director sign-off before confirming."
                    ) % (
                        order.name, order.currency_id.symbol or order.currency_id.name or 'QAR', order.amount_total,
                        order.currency_id.symbol or order.currency_id.name or 'QAR', order.company_id.po_md_approval_threshold or 50000.0
                    ))

            # 3. Accumulate Budget Request (untaxed, post-discount, company currency, avoiding duplicate MR offsets)
            if order.project_id and not is_central:
                company = order.company_id or self.env.company
                comp_curr = company.currency_id
                po_curr = order.currency_id
                conv_date = order.date_order or fields.Date.today()
                head_totals = {}
                for pl in order.order_line.filtered(lambda l: not l.display_type):
                    head = pl.cost_head or order.cost_head or 'material'
                    amt = pl.price_subtotal or 0.0
                    if po_curr and comp_curr and po_curr != comp_curr:
                        amt = po_curr._convert(amt, comp_curr, company, conv_date)
                    head_totals[head] = head_totals.get(head, 0.0) + amt
                if not head_totals:
                    amt = order.amount_untaxed or order.amount_total or 0.0
                    if po_curr and comp_curr and po_curr != comp_curr:
                        amt = po_curr._convert(amt, comp_curr, company, conv_date)
                    head_totals[order.cost_head or 'material'] = amt

                mr_offset_remaining = 0.0
                if order.requisition_id and order.requisition_id.id not in seen_mr_offsets and order.requisition_id.state in ('approved', 'cs_in_progress', 'po_created'):
                    has_prior_confirmed_po = any(
                        p.id not in self.ids and p.state in ('purchase', 'done')
                        for p in order.requisition_id.purchase_order_ids
                    )
                    if not has_prior_confirmed_po:
                        mr_offset_remaining = order.requisition_id.total_estimated_amount or 0.0
                        seen_mr_offsets.add(order.requisition_id.id)

                for head, req_amt in head_totals.items():
                    if head == 'material' and mr_offset_remaining > 0.0:
                        req_amt = max(req_amt - mr_offset_remaining, 0.0)
                    if req_amt > 0:
                        key = (order.project_id.id, head)
                        batch_budget_requests[key] = batch_budget_requests.get(key, 0.0) + req_amt

        for (proj_id, head), total_req_amt in batch_budget_requests.items():
            if total_req_amt > 0:
                self.env['contractor.project.budget'].check_budget_availability(
                    project_id=proj_id,
                    cost_head=head,
                    requested_amount=total_req_amt,
                )

        res = super().button_confirm()
        project_ids = [p.id for p in self.mapped('project_id') if p]
        if project_ids:
            self.env['contractor.project.budget']._refresh_project_consumption(project_ids)

        # Propagate emergency & central stock flags to pickings
        for order in self:
            if getattr(order, 'is_emergency_purchase', False):
                order.picking_ids.write({
                    'is_emergency_purchase': True,
                    'emergency_reason_code': order.emergency_reason_code,
                    'emergency_explanation': order.emergency_explanation,
                })
            if getattr(order, 'is_central_stock_purchase', False):
                order.picking_ids.write({
                    'is_central_stock_purchase': True,
                    'project_id': False,
                })
                order.picking_ids.mapped('move_ids').write({
                    'is_central_stock_purchase': True,
                    'project_id': False,
                })
        return res

    @api.onchange('requisition_id', 'comparative_statement_id')
    def _onchange_procurement_lineage_project(self):
        if not self.project_id and not self.is_central_stock_purchase:
            if self.requisition_id and self.requisition_id.project_id:
                self.project_id = self.requisition_id.project_id
            elif self.comparative_statement_id and self.comparative_statement_id.project_id:
                self.project_id = self.comparative_statement_id.project_id

    revision_reason = fields.Text(
        string='Last Revision Reason',
        tracking=True,
        copy=False,
    )

    @api.onchange('cost_head')
    def _onchange_cost_head_lines(self):
        for line in self.order_line:
            if not line.display_type and not line.cost_head:
                line.cost_head = self.cost_head or 'material'

    _PO_COMMERCIAL_LOCKED_FIELDS = {
        'order_line',
        'partner_id',
        'partner_ref',
        'currency_id',
        'fiscal_position_id',
        'payment_term_id',
        'project_id',
        'cost_head',
        'is_central_stock_purchase',
        'picking_type_id',
        'company_id',
    }

    def _has_active_grns(self):
        self.ensure_one()
        return bool(self.picking_ids.filtered(lambda p: p.state != 'cancel'))

    def _has_done_grns(self):
        self.ensure_one()
        return bool(self.picking_ids.filtered(lambda p: p.state == 'done'))

    def _is_po_commercially_locked(self):
        self.ensure_one()
        return self.state in ('purchase', 'done', 'cancel') or self._has_active_grns()

    def write(self, vals):
        ctx = self.env.context
        if not ctx.get('from_po_revision'):
            if self._PO_COMMERCIAL_LOCKED_FIELDS & set(vals.keys()):
                for po in self:
                    if po._is_po_commercially_locked():
                        raise UserError(_(
                            "Purchase Order %s is confirmed or has linked Goods Receipt Notes (GRNs) and is strictly locked. "
                            "Direct inline modifications to vendor, project, terms, quantities, or pricing are prohibited. "
                            "Use 'Revise PO (New Version)' before delivery or 'Cancel' with a mandatory reason."
                        ) % po.display_name)
        return super().write(vals)

    def unlink(self):
        for po in self:
            if po.state in ('purchase', 'done') or po.picking_ids or po.version_history_ids:
                raise UserError(_(
                    "Purchase Order %s cannot be deleted after confirmation, GRN linkage, or version archival. "
                    "Use Cancellation with a mandatory documented reason to preserve the audit trail."
                ) % po.display_name)
        return super().unlink()

    def action_revise_po(self):
        """Opens mandatory Reason Wizard to formally revise an un-delivered PO into a new editable draft version."""
        self.ensure_one()
        if self._has_done_grns():
            raise UserError(_(
                "Purchase Order %s already has validated (Done) Goods Receipt Notes and cannot be revised. "
                "Please cancel remaining open quantities or issue a separate Purchase Order."
            ) % self.display_name)
        if any(inv.state not in ('cancel', 'draft') for inv in self.invoice_ids):
            raise UserError(_(
                "Purchase Order %s has posted Vendor Bills and cannot be revised."
            ) % self.display_name)
        if self.state not in ('purchase', 'to approve', 'sent'):
            raise UserError(_(
                "Only Sent, Pending Approval, or Confirmed Purchase Orders can be formally revised via PO Revision."
            ))
        return self.action_open_reason_wizard(
            action_type='return',
            target_state=None,
            callback_method='_callback_revise_po',
        )

    def _callback_revise_po(self, reason=None):
        """Archives immutable PO version snapshot, cancels open pre-delivery pickings, and reopens PO to draft."""
        self.ensure_one()
        if self._has_done_grns():
            raise UserError(_(
                "Purchase Order %s already has validated (Done) Goods Receipt Notes and cannot be revised."
            ) % self.display_name)
        if any(inv.state not in ('cancel', 'draft') for inv in self.invoice_ids):
            raise UserError(_(
                "Purchase Order %s has posted Vendor Bills and cannot be revised."
            ) % self.display_name)
        clean_reason = (reason or self.env.context.get('revision_reason') or '').strip()
        if not clean_reason or len(clean_reason) < 5:
            raise UserError(_(
                "A mandatory revision reason (minimum 5 characters) is required for formal PO Revision."
            ))

        self._create_version_snapshot(
            reason=_("Formal PO Revision: %s") % clean_reason,
            editor_user=self.env.user,
        )
        if self.locked:
            self.with_context(from_po_revision=True).write({'locked': False})
        self.with_context(skip_reason_check=True, from_po_revision=True).button_cancel()
        self.with_context(skip_reason_check=True, from_po_revision=True).button_draft()

        rev_vals = {
            'revision_reason': clean_reason,
            'last_action_reason': clean_reason,
            'last_action_by_id': self.env.user.id,
            'last_action_date': fields.Datetime.now(),
            'md_approver_id': False,
            'md_approval_date': False,
            'md_approval_state': 'pending' if self.requires_md_approval else 'not_required',
        }
        self.with_context(from_po_revision=True).write(rev_vals)
        if self.project_id:
            self.env['contractor.project.budget']._refresh_project_consumption([self.project_id.id])
        self.message_post(
            body=Markup(_(
                "<p><strong>Purchase Order Formally Revised (v%s):</strong> Reopened to Draft before delivery.</p>"
                "<p><strong>Revision Reason:</strong> %s</p>"
            )) % (self.version_number, clean_reason),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def button_cancel(self):
        ctx = self.env.context
        if not ctx.get('skip_reason_check'):
            ctx_reason = (ctx.get('cancel_reason') or '').strip()
            if ctx_reason:
                if len(ctx_reason) < 5:
                    raise UserError(_("A mandatory cancellation reason (minimum 5 characters) is required."))
                for po in self:
                    if po.state in ('purchase', 'done'):
                        po._create_version_snapshot(
                            reason=_("PO Cancelled: %s") % ctx_reason,
                            editor_user=self.env.user,
                        )
                    po.with_context(from_po_revision=True).write({
                        'last_action_reason': ctx_reason,
                        'last_action_by_id': self.env.user.id,
                        'last_action_date': fields.Datetime.now(),
                    })
            else:
                active_pos = self.filtered(lambda p: p.state != 'cancel')
                if active_pos:
                    if len(active_pos) > 1:
                        raise UserError(_(
                            "A mandatory cancellation reason is required to cancel Purchase Orders. "
                            "Please cancel Purchase Orders individually to document the reason."
                        ))
                    return active_pos.action_open_reason_wizard(
                        action_type='cancel',
                        target_state=None,
                        callback_method='_callback_cancel_po',
                    )
        res = super().button_cancel()
        self.env['contractor.project.budget']._refresh_project_consumption(self.mapped('project_id').ids)
        return res

    def _callback_cancel_po(self, reason=None):
        clean_reason = (reason or '').strip()
        if not clean_reason or len(clean_reason) < 5:
            raise UserError(_("A mandatory cancellation reason (minimum 5 characters) is required."))
        for po in self:
            if po.state in ('purchase', 'done'):
                po._create_version_snapshot(
                    reason=_("PO Cancelled: %s") % clean_reason,
                    editor_user=self.env.user,
                )
        return self.with_context(skip_reason_check=True).button_cancel()


class PurchaseOrderLine(models.Model):
    _inherit = 'purchase.order.line'

    cost_head = fields.Selection([
        ('labour', 'Labour Cost (Block 1)'),
        ('material', 'Material Cost (Block 2)'),
        ('legal', 'Legal & Permits (Block 3)'),
        ('misc', 'Miscellaneous & Indirects (Block 4)'),
        ('subcontractor', 'Subcontractor Package'),
    ], string='Budget Cost Head', default='material')

    _PO_LINE_COMMERCIAL_FIELDS = {
        'order_id',
        'product_id',
        'name',
        'product_qty',
        'uom_id',
        'product_uom_id',
        'product_uom',
        'price_unit',
        'discount',
        'discount_amount',
        'tax_ids',
        'taxes_id',
        'cost_head',
        'display_type',
    }
    


    def _check_parent_po_lock(self, orders, action_label):
        if self.env.context.get('from_po_revision'):
            return
        for po in orders:
            if po and po._is_po_commercially_locked():
                raise UserError(_(
                    "Cannot %s lines on Purchase Order %s because it is confirmed or has linked GRNs. "
                    "Use 'Revise PO (New Version)' before delivery or 'Cancel' with a mandatory reason."
                ) % (action_label, po.display_name))

    @api.model_create_multi
    def create(self, vals_list):
        order_ids = {v['order_id'] for v in vals_list if v.get('order_id')}
        order_map = {}
        if order_ids:
            orders = self.env['purchase.order'].browse(list(order_ids))
            self._check_parent_po_lock(orders, _("add"))
            order_map = {po.id: po.cost_head or 'material' for po in orders}
        for vals in vals_list:
            if not vals.get('cost_head') and vals.get('order_id') in order_map:
                vals['cost_head'] = order_map[vals['order_id']]
        return super().create(vals_list)

    def write(self, vals):
        if self._PO_LINE_COMMERCIAL_FIELDS & set(vals.keys()):
            target_orders = self.mapped('order_id')
            if vals.get('order_id'):
                target_orders |= self.env['purchase.order'].browse(vals['order_id'])
            self._check_parent_po_lock(target_orders, _("modify"))
        return super().write(vals)

    def unlink(self):
        self._check_parent_po_lock(self.mapped('order_id'), _("delete"))
        return super().unlink()

    def _prepare_account_move_line(self, move=False):
        res = super()._prepare_account_move_line(move=move)
        res['cost_head'] = self.cost_head or self.order_id.cost_head or 'material'
        return res

    def _prepare_stock_move_vals(self, picking, price_unit, product_uom_qty, product_uom):
        vals = super()._prepare_stock_move_vals(picking, price_unit, product_uom_qty, product_uom)
        if self.order_id.is_central_stock_purchase or (picking and picking.is_central_stock_purchase):
            vals['is_central_stock_purchase'] = True
            vals['project_id'] = False
        else:
            project = self.order_id.project_id or (picking and picking.project_id)
            if project:
                vals['project_id'] = project.id
        return vals


class StockRule(models.Model):
    _inherit = 'stock.rule'

    def _prepare_purchase_order(self, company_id, origins, values):
        res = super()._prepare_purchase_order(company_id, origins, values)
        if not res.get('project_id'):
            for val in values:
                if val.get('project_id'):
                    proj_val = val['project_id']
                    res['project_id'] = proj_val[0] if isinstance(proj_val, list) else proj_val
                    break
        return res


# =========================================================================
# 2. Stock Picking GRN Controls & Over-Delivery Protection
# =========================================================================
class StockPicking(models.Model):
    _inherit = 'stock.picking'

    over_delivery_detected = fields.Boolean(
        string='Over-Delivery Detected',
        compute='_compute_over_delivery',
        store=True,
    )
    over_delivery_approved = fields.Boolean(
        string='Over-Delivery Authorized by Manager',
        default=False,
        tracking=True,
        copy=False,
    )
    over_delivery_approved_by = fields.Many2one(
        'res.users',
        string='Over-Delivery Approved By',
        readonly=True,
        copy=False,
    )
    over_delivery_reason = fields.Text(
        string='Over-Delivery Acceptance Reason',
        readonly=True,
        copy=False,
    )
    has_line_rejections = fields.Boolean(
        string='Has Rejected Items',
        compute='_compute_rejections',
    )

    @api.depends('move_ids.quantity', 'move_ids.product_uom_qty', 'company_id.over_delivery_tolerance_pct')
    def _compute_over_delivery(self):
        for picking in self:
            detected = False
            tolerance = picking.company_id.over_delivery_tolerance_pct or 0.0
            mult = 1.0 + (tolerance / 100.0)
            for move in picking.move_ids:
                if move.product_uom_qty > 0 and move.quantity > (move.product_uom_qty * mult):
                    detected = True
                    break
            picking.over_delivery_detected = detected

    @api.depends('move_ids.rejected_qty')
    def _compute_rejections(self):
        for picking in self:
            picking.has_line_rejections = any(m.rejected_qty > 0 for m in picking.move_ids)

    def action_approve_over_delivery(self):
        self.ensure_one()
        if not self.env.user.has_group('contractor_core.group_contractor_manager'):
            raise UserError(_("Access Denied: Only a Contractor Manager can authorize excess deliveries."))

        return self.action_open_reason_wizard(
            action_type='override',
            callback_method='_callback_over_delivery',
        )

    def _callback_over_delivery(self, reason=None):
        self.write({
            'over_delivery_approved': True,
            'over_delivery_approved_by': self.env.user.id,
            'over_delivery_reason': reason or self.last_action_reason,
        })
        self.message_post(
            body=Markup(_("<strong>Over-Delivery Authorized:</strong> Approved by Contractor Manager %s.<br/>Reason: %s")) % (
                self.env.user.name, self.over_delivery_reason
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )

    def button_validate(self):
        grn_allowed_groups = (
            'contractor_core.group_contractor_storekeeper',
            'contractor_core.group_contractor_site_engineer',
            'contractor_core.group_contractor_project_manager',
            'contractor_core.group_contractor_manager',
            'contractor_core.group_contractor_md',
            'base.group_system',
        )
        for picking in self:
            if picking.picking_type_code == 'incoming' and not self.env.su:
                if not any(self.env.user.has_group(g) for g in grn_allowed_groups):
                    raise AccessError(_(
                        "You do not have permission to validate Goods Receipt Notes.\n\n"
                        "Ask an authorized Storekeeper, Site Engineer, Project Manager, or Contractor Manager to validate this receipt."
                    ))
            tolerance = picking.company_id.over_delivery_tolerance_pct or 0.0
            mult = 1.0 + (tolerance / 100.0)
            rejection_notes = []
            for move in picking.move_ids:
                rej_qty = move.rejected_qty or 0.0
                if rej_qty < 0.0:
                    raise UserError(_("Rejected quantity cannot be negative for product '%s'.") % move.product_id.display_name)
                if picking.picking_type_code == 'incoming' and move.product_uom_qty > 0 and (move.quantity + rej_qty) > (move.product_uom_qty * mult):
                    if not picking.over_delivery_approved:
                        raise UserError(_(
                            "Over-delivery on '%s': total received quantity (accepted %.2f + rejected %.2f = %.2f) "
                            "exceeds the ordered quantity (%.2f) beyond the %.1f%% tolerance (max allowed: %.2f).\n\n"
                            "Adjust the received quantities to match the order, or request Contractor Manager over-delivery approval before validating."
                        ) % (
                            move.product_id.display_name,
                            move.quantity, rej_qty, move.quantity + rej_qty,
                            move.product_uom_qty, tolerance, move.product_uom_qty * mult,
                        ))
                if rej_qty > 0:
                    if not (move.rejection_reason or '').strip():
                        raise UserError(_(
                            "Missing rejection reason for '%s' (rejected quantity: %.2f).\n\n"
                            "Enter the 'Reason for Rejection' on the line before validating the receipt."
                        ) % (move.product_id.display_name, move.rejected_qty))
                    if not move.rejection_action:
                        move.rejection_action = 'return_to_vendor'
                    action_label = dict(move._fields['rejection_action'].selection).get(move.rejection_action, move.rejection_action)
                    rejection_notes.append(
                        f"<li>{move.product_id.display_name}: Accepted {move.quantity:.2f}, Rejected {move.rejected_qty:.2f} "
                        f"({action_label}) — {move.rejection_reason}</li>"
                    )
            if rejection_notes:
                picking.message_post(
                    body=Markup(_(
                        "<strong>GRN Quality Rejections Logged (Excluded from Accepted Stock):</strong><ul>%s</ul>"
                    )) % Markup(''.join(rejection_notes)),
                    message_type='notification',
                    subtype_xmlid='mail.mt_note',
                )
        return super().button_validate()


class StockMove(models.Model):
    _inherit = 'stock.move'

    rejected_qty = fields.Float(
        string='Rejected Qty (Damaged/Non-Compliant)',
        default=0.0,
    )
    rejection_reason = fields.Char(
        string='Reason for Rejection',
    )
    rejection_action = fields.Selection([
        ('return_to_vendor', 'Return to Vendor'),
        ('debit_note', 'Debit Note / Credit'),
        ('replacement', 'Await Vendor Replacement'),
    ], string='Rejection Disposition')


# =========================================================================
# 3. Leftover Stock Disposition Model (LOD)
# =========================================================================
class ContractorLeftoverDisposition(models.Model):
    _name = 'contractor.leftover.disposition'
    _description = 'Contractor Leftover Material Disposition'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.version.mixin', 'contractor.reason.mixin', 'contractor.no.delete.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='Disposition Number',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New LOD'),
        index=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string='Source Project',
        required=True,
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
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        related='company_id.currency_id',
        readonly=True,
    )
    disposition_type = fields.Selection([
        ('return_to_store', 'Return to Central Store'),
        ('transfer_to_project', 'Transfer to Another Active Project'),
        ('write_off', 'Scrap / Inventory Write-Off'),
    ], string='Disposition Strategy', required=True, default='return_to_store', tracking=True)

    target_warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Target Central Warehouse',
        domain="[('warehouse_type', '=', 'central')]",
    )
    target_project_id = fields.Many2one(
        'project.project',
        string='Target Project',
    )
    state = fields.Selection([
        ('draft', 'Draft Disposition'),
        ('submitted', 'Submitted for Verification'),
        ('verified', 'Verified by Storekeeper / Receiving PM'),
        ('approved', 'Approved by Manager / PM'),
        ('md_approved', 'Approved by Managing Director'),
        ('executed', 'Executed & Transferred'),
        ('declined', 'Declined'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    verified_by_id = fields.Many2one(
        'res.users',
        string='Verified By (Storekeeper / Receiving PM)',
        readonly=True,
        copy=False,
    )
    requires_md_approval = fields.Boolean(
        string='Requires MD Approval (Write-Off)',
        compute='_compute_total_value',
        store=True,
    )
    approver_id = fields.Many2one(
        'res.users',
        string='Approved By',
        readonly=True,
        copy=False,
    )
    execution_date = fields.Datetime(
        string='Execution Date',
        readonly=True,
        copy=False,
    )
    line_ids = fields.One2many(
        'contractor.leftover.disposition.line',
        'disposition_id',
        string='Surplus Materials',
        copy=True,
    )
    total_value = fields.Monetary(
        string='Total Surplus Value',
        currency_field='currency_id',
        compute='_compute_total_value',
        store=True,
    )
    picking_id = fields.Many2one(
        'stock.picking',
        string='Generated Stock Picking',
        readonly=True,
        copy=False,
    )
    cost_adjustment_move_id = fields.Many2one(
        'account.move',
        string='Project Cost Adjustment Entry',
        readonly=True,
        copy=False,
    )

    @api.depends('line_ids.subtotal_cost', 'disposition_type', 'company_id.po_md_approval_threshold')
    def _compute_total_value(self):
        for lod in self:
            tot = sum(lod.line_ids.mapped('subtotal_cost'))
            lod.total_value = tot
            thresh = (lod.company_id or self.env.company).po_md_approval_threshold or 50000.0
            lod.requires_md_approval = (lod.disposition_type == 'write_off' and tot >= thresh)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New LOD')) == _('New LOD'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.leftover.disposition') or _('New LOD')
        return super().create(vals_list)

    def action_view_picking(self):
        self.ensure_one()
        if not self.picking_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.picking_id.display_name,
            'res_model': 'stock.picking',
            'res_id': self.picking_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_view_cost_adjustment_move(self):
        self.ensure_one()
        if not self.cost_adjustment_move_id:
            return {'type': 'ir.actions.act_window_close'}
        return {
            'type': 'ir.actions.act_window',
            'name': self.cost_adjustment_move_id.display_name,
            'res_model': 'account.move',
            'res_id': self.cost_adjustment_move_id.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_load_project_surplus_stock(self):
        """Populates Draft LOD lines with all unreserved positive project stock across internal locations."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Surplus stock can only be loaded while Leftover Disposition is in Draft."))
        if not self.project_id:
            raise UserError(_("Please select a Source Project first."))
        quants = self.env['stock.quant'].sudo().search([
            ('location_id.usage', '=', 'internal'),
            ('quantity', '>', 0.0),
            '|',
            ('project_id', '=', self.project_id.id),
            '&',
            ('project_id', '=', False),
            ('location_id.project_id', '=', self.project_id.id),
        ])
        by_product = {}
        for q in quants:
            if not q.product_id:
                continue
            avail = max((q.quantity or 0.0) - (q.reserved_quantity or 0.0), 0.0)
            if avail > 0.0:
                by_product[q.product_id] = by_product.get(q.product_id, 0.0) + avail
        existing_pids = set(self.line_ids.mapped('product_id').ids)
        new_lines = []
        for prod, qty in by_product.items():
            if prod.id in existing_pids:
                continue
            existing_pids.add(prod.id)
            new_lines.append((0, 0, {
                'product_id': prod.id,
                'qty': qty,
                'unit_cost': prod.standard_price or 0.0,
            }))
        if not new_lines:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Load Project Surplus Stock'),
                    'message': _("No unreserved project stock found for '%s'.") % self.project_id.display_name,
                    'type': 'info',
                    'sticky': False,
                },
            }
        self.write({'line_ids': new_lines})
        return True

    def action_submit(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Only Draft leftover dispositions can be submitted."))
        if not self.line_ids:
            raise UserError(_("Please specify at least one surplus material item."))

        if self.disposition_type == 'return_to_store' and not self.target_warehouse_id:
            raise UserError(_("Target Central Warehouse is mandatory for Return to Central Store."))
        if self.disposition_type == 'transfer_to_project' and not self.target_project_id:
            raise UserError(_("Target Project is mandatory for Transfer to Another Project."))
        if self.disposition_type == 'transfer_to_project' and self.target_project_id.id == self.project_id.id:
            raise UserError(_("Source Project and Target Project must be distinct."))

        self.state = 'submitted'
        for user in self.env['res.users']._get_contractor_group_users('contractor_core.group_contractor_manager', company=self.company_id):
            self.env['mail.activity'].create({
                'activity_type_id': self.env.ref('mail.mail_activity_data_todo').id,
                'res_model_id': self.env['ir.model']._get_id('contractor.leftover.disposition'),
                'res_id': self.id,
                'user_id': user.id,
                'summary': f"Approve Surplus Stock Disposition: {self.name}",
                'note': _("Disposition plan for project %s valued at %s %.2f requires approval.") % (
                    self.project_id.name, self.currency_id.symbol or '', self.total_value
                ),
                'date_deadline': fields.Date.context_today(self),
            })

        self.message_post(
            body=Markup(_("<strong>Surplus Disposition Submitted:</strong> Forwarded to Contractor Manager for sign-off.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_verify(self):
        """Physical/operational verification step (Storekeeper for Return/Write-Off; Receiving PM for Project Transfer)."""
        self.ensure_one()
        if self.state != 'submitted':
            raise UserError(_("Only Submitted leftover dispositions can be verified."))
        if not (
            self.env.su
            or self.env.user.has_group('contractor_core.group_contractor_storekeeper')
            or self.env.user.has_group('contractor_core.group_contractor_project_manager')
            or self.env.user.has_group('contractor_core.group_contractor_manager')
        ):
            raise AccessError(_("Access Denied: Only Storekeepers, Project Managers, or Managers can verify leftover stock."))
        self.write({
            'state': 'verified',
            'verified_by_id': self.env.user.id,
        })
        self.message_post(
            body=Markup(_("<strong>Surplus Stock Verified:</strong> Quantity &amp; condition verified by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_manager_approve(self):
        self.ensure_one()
        if self.state != 'verified':
            raise UserError(_("Only Verified leftover dispositions can be approved by Manager."))
        is_pm_allowed = (
            self.disposition_type == 'return_to_store'
            and self.env.user.has_group('contractor_core.group_contractor_project_manager')
        )
        if not (self.env.user.has_group('contractor_core.group_contractor_manager') or is_pm_allowed):
            raise UserError(_("Access Denied: Only a Contractor Manager (or Donor PM for Store Returns) can authorize leftover material dispositions."))

        if self.requires_md_approval and not self.env.user.has_group('contractor_core.group_contractor_md'):
            raise UserError(_(
                "Executive Threshold Exceeded:\n\n"
                "Write-off value (%s %.2f) requires Managing Director approval."
            ) % (self.currency_id.symbol or '', self.total_value))

        target_state = 'md_approved' if (self.requires_md_approval and self.env.user.has_group('contractor_core.group_contractor_md')) else 'approved'
        self.write({
            'state': target_state,
            'approver_id': self.env.user.id,
        })
        self.message_post(
            body=Markup(_("<strong>Disposition Plan Approved:</strong> Authorized by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_md_approve(self):
        self.ensure_one()
        if self.state not in ('verified', 'approved'):
            raise UserError(_("Leftover disposition must be Verified before Managing Director approval."))
        if not self.env.user.has_group('contractor_core.group_contractor_md'):
            raise UserError(_("Access Denied: Only the Managing Director can approve high-value write-offs."))
        self.write({
            'state': 'md_approved',
            'approver_id': self.env.user.id,
        })
        self.message_post(
            body=Markup(_("<strong>Executive Approval Granted:</strong> Write-off authorized by Managing Director %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def _post_project_cost_adjustment_entry(self):
        """Credits donor project cost for returns/transfers and debits central accrual or receiving project."""
        self.ensure_one()
        if self.total_value <= 0 or self.cost_adjustment_move_id:
            return False
        misc_journal = self.env['account.journal'].search([
            ('type', '=', 'general'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)
        expense_acc = self.company_id.default_expense_account_id or self.env['account.account'].search([
            ('internal_group', '=', 'expense'),
            ('company_ids', 'in', self.company_id.ids),
        ], limit=1)
        clearing_acc = self.company_id.default_cost_accrual_account_id or expense_acc
        if not misc_journal or not expense_acc:
            return False

        donor_analytic = {str(self.project_id.account_id.id): 100.0} if self.project_id.account_id else False
        move_lines = []
        if self.disposition_type == 'return_to_store':
            move_lines = [
                (0, 0, {
                    'name': f"Leftover Return Credit: {self.name} ({self.project_id.name})",
                    'account_id': expense_acc.id,
                    'debit': 0.0,
                    'credit': self.total_value,
                    'project_id': self.project_id.id,
                    'cost_head': 'material',
                    'analytic_distribution': donor_analytic,
                }),
                (0, 0, {
                    'name': f"Central Store Inventory Return: {self.name}",
                    'account_id': clearing_acc.id,
                    'debit': self.total_value,
                    'credit': 0.0,
                }),
            ]
        elif self.disposition_type == 'transfer_to_project' and self.target_project_id:
            recv_analytic = {str(self.target_project_id.account_id.id): 100.0} if self.target_project_id.account_id else False
            move_lines = [
                (0, 0, {
                    'name': f"Leftover Transfer Out Credit: {self.name} ({self.project_id.name})",
                    'account_id': expense_acc.id,
                    'debit': 0.0,
                    'credit': self.total_value,
                    'project_id': self.project_id.id,
                    'cost_head': 'material',
                    'analytic_distribution': donor_analytic,
                }),
                (0, 0, {
                    'name': f"Leftover Transfer In Charge: {self.name} ({self.target_project_id.name})",
                    'account_id': expense_acc.id,
                    'debit': self.total_value,
                    'credit': 0.0,
                    'project_id': self.target_project_id.id,
                    'cost_head': 'material',
                    'analytic_distribution': recv_analytic,
                }),
            ]
        else:
            # Write-off: no credit to donor project cost; optionally reclassify/log as write-off
            return False

        move = self.env['account.move'].create({
            'journal_id': misc_journal.id,
            'date': fields.Date.context_today(self),
            'ref': f"LOD {self.name}",
            'move_type': 'entry',
            'project_id': self.project_id.id,
            'line_ids': move_lines,
        })
        move.action_post()
        return move

    def action_execute(self):
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_storekeeper') or self.env.user.has_group('contractor_core.group_contractor_procurement_officer')):
            raise AccessError(_("Access Denied: Only Storekeepers, Procurement Officers, or Managers can execute surplus dispositions."))
        allowed_states = ('md_approved',) if self.requires_md_approval else ('approved', 'md_approved')
        if self.state not in allowed_states:
            raise UserError(_("Only approved dispositions can be executed."))
        if self.picking_id:
            raise UserError(_("A stock picking (%s) has already been processed for this disposition.") % self.picking_id.name)

        # Create picking or inventory scrap
        picking_type = self.env['stock.picking.type'].search([
            ('code', '=', 'internal'),
            ('company_id', '=', self.company_id.id),
        ], limit=1)

        dest_location = False
        if self.disposition_type == 'return_to_store' and self.target_warehouse_id:
            dest_location = self.target_warehouse_id.lot_stock_id
        elif self.disposition_type == 'transfer_to_project' and self.target_project_id:
            dest_location = self.env['stock.location'].search([
                ('usage', '=', 'internal'),
                ('project_id', '=', self.target_project_id.id),
            ], limit=1)
        elif self.disposition_type == 'write_off':
            dest_location = self.env['stock.location'].search([
                ('usage', '=', 'inventory'),
                ('company_id', 'in', [self.company_id.id, False]),
            ], limit=1)

        if not dest_location:
            dest_location = self.env['stock.location'].search([
                ('usage', '=', 'internal'),
                ('company_id', 'in', [self.company_id.id, False]),
            ], limit=1)

        source_location = self.env['stock.location'].search([
            ('usage', '=', 'internal'),
            ('project_id', '=', self.project_id.id),
        ], limit=1)
        if not source_location:
            proj_quant = self.env['stock.quant'].sudo().search([
                ('project_id', '=', self.project_id.id),
                ('location_id.usage', '=', 'internal'),
                ('quantity', '>', 0),
                ('location_id.company_id', 'in', [self.company_id.id, False]),
            ], order='quantity desc', limit=1)
            source_location = proj_quant.location_id if proj_quant else False
        if not source_location:
            wh = self.env['stock.warehouse'].search([('company_id', '=', self.company_id.id)], limit=1)
            source_location = wh.lot_stock_id if wh else self.env['stock.location'].search([
                ('usage', '=', 'internal'),
                ('company_id', 'in', [self.company_id.id, False]),
            ], limit=1)

        if not picking_type:
            raise UserError(_("No Internal Transfer operation type found for company '%s'.") % self.company_id.name)
        if not source_location or not dest_location:
            raise UserError(_("Could not resolve valid source/destination locations to execute disposition '%s'.") % self.name)

        if self.disposition_type == 'return_to_store':
            dest_project_id = False
            is_central_dest = True
        elif self.disposition_type == 'transfer_to_project' and self.target_project_id:
            dest_project_id = self.target_project_id.id
            is_central_dest = False
        else:
            dest_project_id = self.project_id.id
            is_central_dest = False

        moves = []
        for line in self.line_ids:
            moves.append((0, 0, {
                'description_picking': f"Surplus Disposition: {line.product_id.display_name}",
                'product_id': line.product_id.id,
                'uom_id': line.product_uom_id.id,
                'product_uom_qty': line.qty,
                'location_id': source_location.id,
                'location_dest_id': dest_location.id,
                'company_id': self.company_id.id,
                'project_id': dest_project_id,
                'is_central_stock_purchase': is_central_dest,
                'source_project_id': self.project_id.id,
                'restrict_source_project': True,
            }))

        picking = self.env['stock.picking'].create({
            'picking_type_id': picking_type.id if picking_type else False,
            'location_id': source_location.id,
            'location_dest_id': dest_location.id,
            'origin': self.name,
            'project_id': dest_project_id,
            'is_central_stock_purchase': is_central_dest,
            'move_ids': moves,
        })
        picking.action_confirm()
        picking.action_assign()
        for move in picking.move_ids:
            move.quantity = move.product_uom_qty
            move.move_line_ids.write({
                'source_project_id': self.project_id.id,
                'source_quant_pinned': True,
            })
        picking.button_validate()

        cost_move = self._post_project_cost_adjustment_entry()

        self.write({
            'state': 'executed',
            'execution_date': fields.Datetime.now(),
            'picking_id': picking.id,
            'cost_adjustment_move_id': cost_move.id if cost_move else False,
        })

        proj_ids = [self.project_id.id]
        if self.target_project_id:
            proj_ids.append(self.target_project_id.id)
        self.env['contractor.project.budget']._refresh_project_consumption(proj_ids)

        self.message_post(
            body=Markup(_("<strong>Disposition Executed:</strong> Stock picking %s processed.%s")) % (
                picking.name,
                f" Cost adjustment JE: {cost_move.name}." if cost_move else "",
            ),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_decline(self):
        self.ensure_one()
        if self.state in ('executed', 'declined'):
            raise UserError(_("Cannot decline a leftover disposition that is already %s.") % self.state)
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_manager')):
            raise AccessError(_("Access Denied: Only a Contractor Manager can decline surplus dispositions."))
        return self.action_open_reason_wizard(action_type='decline', target_state='declined')

    def write(self, vals):
        allowed_meta_fields = {
            'message_follower_ids', 'message_ids', 'activity_ids',
            'message_main_attachment_id', 'website_message_ids',
            'last_action_reason', 'last_action_by_id', 'last_action_date',
        }
        if any(rec.state == 'executed' for rec in self) and not set(vals.keys()).issubset(allowed_meta_fields):
            raise UserError(_("Executed Leftover Dispositions are locked and cannot be modified."))
        return super().write(vals)


class ContractorLeftoverDispositionLine(models.Model):
    _name = 'contractor.leftover.disposition.line'
    _description = 'Surplus Material Item'

    disposition_id = fields.Many2one(
        'contractor.leftover.disposition',
        string='Disposition Reference',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Product / SKU',
        required=True,
    )
    product_uom_id = fields.Many2one(
        'uom.uom',
        string='UoM',
        related='product_id.uom_id',
        readonly=True,
    )
    qty = fields.Float(
        string='Surplus Qty',
        required=True,
        default=1.0,
    )
    unit_cost = fields.Monetary(
        string='Unit Cost',
        currency_field='currency_id',
        compute='_compute_default_cost',
        store=True,
        readonly=False,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='disposition_id.currency_id',
        readonly=True,
    )
    subtotal_cost = fields.Monetary(
        string='Subtotal Cost',
        currency_field='currency_id',
        compute='_compute_subtotal',
        store=True,
    )
    disposition_reason = fields.Char(
        string='Condition / Remarks',
        default='Usable surplus from project milestone completion',
    )

    @api.depends('product_id')
    def _compute_default_cost(self):
        for line in self:
            if not line.unit_cost and line.product_id:
                line.unit_cost = line.product_id.standard_price or 0.0

    @api.depends('qty', 'unit_cost')
    def _compute_subtotal(self):
        for line in self:
            line.subtotal_cost = (line.qty or 0.0) * (line.unit_cost or 0.0)

    def write(self, vals):
        if any(line.disposition_id.state == 'executed' for line in self):
            raise UserError(_("Lines of an executed Leftover Disposition cannot be modified."))
        return super().write(vals)

    def unlink(self):
        if any(line.disposition_id.state == 'executed' for line in self):
            raise UserError(_("Lines of an executed Leftover Disposition cannot be deleted."))
        return super().unlink()


# =========================================================================
# 4. Physical Stock Adjustment Note (SAN)
# =========================================================================
class ContractorStockAdjustmentNote(models.Model):
    _name = 'contractor.stock.adjustment.note'
    _description = 'Physical Stock Count & Variance Investigation Note'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.version.mixin', 'contractor.reason.mixin', 'contractor.no.delete.mixin']
    _order = 'create_date desc, id desc'

    name = fields.Char(
        string='SAN Number',
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _('New SAN'),
        index=True,
    )
    warehouse_id = fields.Many2one(
        'stock.warehouse',
        string='Warehouse / Store',
        required=True,
        tracking=True,
    )
    location_id = fields.Many2one(
        'stock.location',
        string='Storage Location',
        required=True,
        domain="[('usage', '=', 'internal')]",
        tracking=True,
    )
    project_id = fields.Many2one(
        'project.project',
        string='Associated Project',
        compute='_compute_project_id',
        store=True,
        readonly=False,
    )

    @api.depends('warehouse_id', 'warehouse_id.project_id')
    def _compute_project_id(self):
        for san in self:
            if san.warehouse_id and san.warehouse_id.project_id:
                san.project_id = san.warehouse_id.project_id
            elif not san.project_id:
                san.project_id = False
    company_id = fields.Many2one(
        'res.company',
        string='Company',
        related='warehouse_id.company_id',
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        related='company_id.currency_id',
        readonly=True,
    )
    count_date = fields.Date(
        string='Physical Count Date',
        default=fields.Date.context_today,
        required=True,
        tracking=True,
    )
    state = fields.Selection([
        ('draft', 'Draft Physical Count'),
        ('investigation', 'Under Variance Investigation'),
        ('manager_approved', 'Approved by Contractor Manager'),
        ('md_approved', 'Approved by Managing Director'),
        ('adjusted', 'Stock Adjusted & Reconciled'),
        ('declined', 'Declined'),
    ], string='Status', default='draft', required=True, tracking=True, copy=False)

    investigation_report = fields.Text(
        string='Investigation Findings & Reconciliation Report',
        tracking=True,
    )
    requires_md_approval = fields.Boolean(
        string='Requires Managing Director Approval',
        compute='_compute_totals',
        store=True,
    )
    approver_id = fields.Many2one(
        'res.users',
        string='Approved By',
        readonly=True,
        copy=False,
    )
    site_engineer_verified_by = fields.Many2one(
        'res.users',
        string='Jointly Co-Verified By (Site Engineer / Storekeeper)',
        readonly=True,
        copy=False,
    )
    approval_date = fields.Datetime(
        string='Approval Date',
        readonly=True,
        copy=False,
    )
    line_ids = fields.One2many(
        'contractor.stock.adjustment.note.line',
        'san_id',
        string='Count Variance Items',
        copy=True,
    )
    total_variance_value = fields.Monetary(
        string='Net Variance Value',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )
    total_abs_variance_value = fields.Monetary(
        string='Absolute Variance Value',
        currency_field='currency_id',
        compute='_compute_totals',
        store=True,
    )

    @api.depends('line_ids.variance_value', 'company_id.internal_budget_rev_md_threshold')
    def _compute_totals(self):
        for san in self:
            net = sum(san.line_ids.mapped('variance_value'))
            abs_val = sum(abs(v) for v in san.line_ids.mapped('variance_value'))
            san.total_variance_value = net
            san.total_abs_variance_value = abs_val
            threshold = san.company_id.internal_budget_rev_md_threshold or 25000.0
            san.requires_md_approval = abs_val >= threshold

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', _('New SAN')) == _('New SAN'):
                vals['name'] = self.env['ir.sequence'].next_by_code('contractor.stock.adjustment.note') or _('New SAN')
        return super().create(vals_list)

    def action_submit_investigation(self):
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Only Draft Stock Adjustment Notes can be submitted for investigation."))
        if not self.line_ids:
            raise UserError(_("Please add counted stock items before submitting for investigation."))

        self.state = 'investigation'
        self.message_post(
            body=Markup(_("<strong>Physical Count Submitted:</strong> Discrepancies moved to investigation status.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_co_verify(self):
        """Records joint Site Engineer / Storekeeper count verification sign-off."""
        self.ensure_one()
        if self.state != 'investigation':
            raise UserError(_("Stock Adjustment Notes can only be co-verified while Under Investigation."))
        if not (
            self.env.su
            or self.env.user.has_group('contractor_core.group_contractor_site_engineer')
            or self.env.user.has_group('contractor_core.group_contractor_storekeeper')
            or self.env.user.has_group('contractor_core.group_contractor_project_manager')
            or self.env.user.has_group('contractor_core.group_contractor_manager')
        ):
            raise AccessError(_("Access Denied: Only Site Engineers, Storekeepers, or Managers can co-verify physical counts."))
        self.write({'site_engineer_verified_by': self.env.user.id})
        self.message_post(
            body=Markup(_("<strong>Joint Physical Count Verification:</strong> Co-verified by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_manager_approve(self):
        self.ensure_one()
        if self.state != 'investigation':
            raise UserError(_("Stock Adjustment Notes must be Under Investigation before Manager approval."))
        if not self.env.user.has_group('contractor_core.group_contractor_manager'):
            raise UserError(_("Access Denied: Only a Contractor Manager can authorize stock adjustments."))

        if self.requires_md_approval and not self.env.user.has_group('contractor_core.group_contractor_md'):
            raise UserError(_(
                "Executive Threshold Exceeded:\n\n"
                "Total absolute stock count discrepancy (%s %.2f) requires Managing Director authorization."
            ) % (self.currency_id.symbol or '', self.total_abs_variance_value))

        target_state = 'md_approved' if self.env.user.has_group('contractor_core.group_contractor_md') and self.requires_md_approval else 'manager_approved'
        self.write({
            'state': target_state,
            'approver_id': self.env.user.id,
            'approval_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Stock Adjustment Approved:</strong> Authorized by %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_md_approve(self):
        self.ensure_one()
        if self.state not in ('investigation', 'manager_approved'):
            raise UserError(_("Stock Adjustment Notes must be Under Investigation before MD approval."))
        if not self.env.user.has_group('contractor_core.group_contractor_md'):
            raise UserError(_("Access Denied: Only the Managing Director can authorize this high-value stock adjustment."))

        self.write({
            'state': 'md_approved',
            'approver_id': self.env.user.id,
            'approval_date': fields.Datetime.now(),
        })
        self.message_post(
            body=Markup(_("<strong>Executive Sign-Off Granted:</strong> Authorized by Managing Director %s.")) % self.env.user.name,
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    def action_apply_adjustment(self):
        """Applies inventory quant adjustments in Odoo stock system."""
        self.ensure_one()
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_storekeeper')):
            raise AccessError(_("Access Denied: Only Storekeepers or Managers can apply inventory adjustments."))
        if self.state not in ('manager_approved', 'md_approved'):
            raise UserError(_("Adjustments can only be posted after manager or executive sign-off."))

        for line in self.line_ids:
            proj_id = self.project_id.id or False
            quants = self.env['stock.quant'].search([
                ('product_id', '=', line.product_id.id),
                ('location_id', '=', self.location_id.id),
                ('project_id', '=', proj_id),
            ], order='id asc')

            if quants:
                for extra_q in quants[1:]:
                    if extra_q.quantity:
                        extra_q.inventory_quantity = 0.0
                        extra_q.action_apply_inventory()
                primary_q = quants[0]
                primary_q.inventory_quantity = line.counted_qty
                primary_q.action_apply_inventory()
            else:
                new_quant = self.env['stock.quant'].with_context(quant_project_id=proj_id).create({
                    'product_id': line.product_id.id,
                    'location_id': self.location_id.id,
                    'project_id': proj_id,
                    'inventory_quantity': line.counted_qty,
                })
                new_quant.action_apply_inventory()

        self.write({
            'state': 'adjusted',
        })
        if self.project_id:
            self.env['contractor.project.budget']._refresh_project_consumption(self.project_id.id)
        self.message_post(
            body=Markup(_("<strong>Stock Quantities Reconciled:</strong> Inventory adjustments successfully applied to store records.")),
            message_type='notification',
            subtype_xmlid='mail.mt_note',
        )
        return True

    @api.onchange('warehouse_id')
    def _onchange_warehouse_id_default_location(self):
        if self.warehouse_id and self.warehouse_id.lot_stock_id:
            self.location_id = self.warehouse_id.lot_stock_id

    def action_load_location_stock(self):
        """Pre-loads all positive-qty stock.quant products in location_id (and project) into SAN lines."""
        self.ensure_one()
        if self.state != 'draft':
            raise UserError(_("Location stock can only be loaded while the Stock Adjustment Note is in Draft."))
        if not self.location_id:
            raise UserError(_("Please select a Storage Location first."))
        domain = [
            ('location_id', '=', self.location_id.id),
            ('quantity', '>', 0.0),
        ]
        if self.project_id:
            domain.append(('project_id', '=', self.project_id.id))
        else:
            domain.append(('project_id', '=', False))
        quants = self.env['stock.quant'].sudo().search(domain)
        by_product = {}
        for q in quants:
            if not q.product_id:
                continue
            by_product[q.product_id] = by_product.get(q.product_id, 0.0) + (q.quantity or 0.0)
        existing_pids = set(self.line_ids.mapped('product_id').ids)
        new_lines = []
        for prod, qty in by_product.items():
            if prod.id in existing_pids:
                continue
            existing_pids.add(prod.id)
            new_lines.append((0, 0, {
                'product_id': prod.id,
                'counted_qty': qty,
                'unit_cost': prod.standard_price or 0.0,
            }))
        if not new_lines:
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Load Location Stock'),
                    'message': _('No additional stocked products found in %s.') % self.location_id.display_name,
                    'type': 'info',
                    'sticky': False,
                },
            }
        self.write({'line_ids': new_lines})
        return True

    def action_decline(self):
        self.ensure_one()
        if self.state in ('adjusted', 'declined'):
            raise UserError(_("Cannot decline a Stock Adjustment Note that is already %s.") % self.state)
        if not (self.env.su or self.env.user.has_group('contractor_core.group_contractor_manager')):
            raise AccessError(_("Access Denied: Only a Contractor Manager can decline Stock Adjustment Notes."))
        return self.action_open_reason_wizard(action_type='decline', target_state='declined')

    def write(self, vals):
        allowed_meta_fields = {
            'message_follower_ids', 'message_ids', 'activity_ids',
            'message_main_attachment_id', 'website_message_ids',
            'last_action_reason', 'last_action_by_id', 'last_action_date',
        }
        if any(rec.state == 'adjusted' for rec in self) and not set(vals.keys()).issubset(allowed_meta_fields):
            raise UserError(_("Adjusted Stock Adjustment Notes are locked and cannot be modified."))
        return super().write(vals)


class ContractorStockAdjustmentNoteLine(models.Model):
    _name = 'contractor.stock.adjustment.note.line'
    _description = 'Physical Stock Adjustment Line'

    san_id = fields.Many2one(
        'contractor.stock.adjustment.note',
        string='SAN Reference',
        required=True,
        ondelete='cascade',
    )
    product_id = fields.Many2one(
        'product.product',
        string='Product / SKU',
        required=True,
    )
    product_uom_id = fields.Many2one(
        'uom.uom',
        string='UoM',
        related='product_id.uom_id',
        readonly=True,
    )
    system_qty = fields.Float(
        string='System On-Hand Qty',
        compute='_compute_system_qty',
        store=True,
        readonly=False,
    )
    counted_qty = fields.Float(
        string='Physical Counted Qty',
        required=True,
        default=0.0,
    )
    variance_qty = fields.Float(
        string='Variance Qty',
        compute='_compute_variance',
        store=True,
    )
    unit_cost = fields.Monetary(
        string='Unit Cost',
        currency_field='currency_id',
        compute='_compute_default_cost',
        store=True,
        readonly=False,
    )
    currency_id = fields.Many2one(
        'res.currency',
        related='san_id.currency_id',
        readonly=True,
    )
    variance_value = fields.Monetary(
        string='Variance Value',
        currency_field='currency_id',
        compute='_compute_variance',
        store=True,
    )
    variance_reason = fields.Char(
        string='Explanation / Discrepancy Reason',
        help='Reason for variance (breakage, measurement rounding, theft, unrecorded receipt).',
    )

    @api.depends('product_id', 'san_id.location_id', 'san_id.project_id')
    def _compute_system_qty(self):
        for line in self:
            if line.product_id and line.san_id.location_id:
                proj_id = line.san_id.project_id.id or False
                quants = self.env['stock.quant'].search([
                    ('product_id', '=', line.product_id.id),
                    ('location_id', '=', line.san_id.location_id.id),
                    ('project_id', '=', proj_id),
                ])
                line.system_qty = sum(quants.mapped('quantity'))
            else:
                line.system_qty = 0.0

    @api.depends('product_id')
    def _compute_default_cost(self):
        for line in self:
            if not line.unit_cost and line.product_id:
                line.unit_cost = line.product_id.standard_price or 0.0

    @api.depends('counted_qty', 'system_qty', 'unit_cost')
    def _compute_variance(self):
        for line in self:
            diff = (line.counted_qty or 0.0) - (line.system_qty or 0.0)
            line.variance_qty = diff
            line.variance_value = diff * (line.unit_cost or 0.0)

    def write(self, vals):
        if any(line.san_id.state == 'adjusted' for line in self):
            raise UserError(_("Lines of an adjusted Stock Adjustment Note cannot be modified."))
        return super().write(vals)

    def unlink(self):
        if any(line.san_id.state == 'adjusted' for line in self):
            raise UserError(_("Lines of an adjusted Stock Adjustment Note cannot be deleted."))
        return super().unlink()


# =========================================================================
# 5. Single-Location Project-Tagged Quant Segregation
# =========================================================================
class StockQuant(models.Model):
    _inherit = 'stock.quant'

    project_id = fields.Many2one(
        'project.project',
        string='Allocated Project',
        index=True,
        help='Project ownership tag allowing Free Stock and multiple Project Stocks to coexist in one warehouse location.',
    )

    @api.model_create_multi
    def create(self, vals_list):
        ctx = self.env.context
        has_ctx_proj = 'quant_project_id' in ctx
        ctx_proj = (ctx.get('quant_project_id') or False) if has_ctx_proj else False
        for vals in vals_list:
            if 'project_id' not in vals:
                if has_ctx_proj:
                    vals['project_id'] = ctx_proj
                elif vals.get('location_id'):
                    loc = self.env['stock.location'].sudo().browse(vals['location_id'])
                    if getattr(loc, 'project_id', False):
                        vals['project_id'] = loc.project_id.id
        quants = super().create(vals_list)
        quants_cache = ctx.get('quants_cache')
        if quants_cache is not None:
            for q in quants:
                key = (q.product_id.id, q.location_id.id, q.lot_id.id, q.package_id.id, q.owner_id.id)
                quants_cache[key] |= q
        return quants

    def _resolve_context_project_filter(self, location_id, strict):
        ctx = self.env.context
        if 'quant_project_id' in ctx:
            return True, (ctx.get('quant_project_id') or False)
        if 'allowed_quant_project_ids' in ctx:
            return False, None
        if strict and location_id:
            loc_proj = getattr(location_id, 'project_id', False)
            return True, (loc_proj.id if loc_proj else False)
        return False, None

    def _get_gather_domain(self, product_id, location_id, lot_id=None, package_id=None, owner_id=None, strict=False):
        domain = super()._get_gather_domain(
            product_id, location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict
        )
        ctx = self.env.context
        has_exact, exact_proj = self._resolve_context_project_filter(location_id, strict)
        if has_exact:
            domain &= Domain('project_id', '=', exact_proj)
        elif 'allowed_quant_project_ids' in ctx:
            allowed = list(ctx.get('allowed_quant_project_ids') or [False])
            domain &= Domain('project_id', 'in', allowed)
        return domain

    def _gather(self, product_id, location_id, lot_id=None, package_id=None, owner_id=None, strict=False, qty=0):
        res = super()._gather(
            product_id, location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict, qty=qty
        )
        ctx = self.env.context
        has_exact, exact_proj = self._resolve_context_project_filter(location_id, strict)
        if has_exact:
            return res.filtered(lambda q: (q.project_id.id or False) == exact_proj)
        if 'allowed_quant_project_ids' in ctx:
            allowed = ctx.get('allowed_quant_project_ids') or [False]
            allowed_set = set(allowed)
            res = res.filtered(lambda q: (q.project_id.id or False) in allowed_set)
            prefer_proj = ctx.get('prefer_quant_project_id')
            if prefer_proj:
                res = res.sorted(key=lambda q: (0 if q.project_id.id == prefer_proj else 1, q.id))
        return res

    @api.model
    def _merge_quants(self):
        """Override core quant merge to keep Free Stock and per-Project quants segregated."""
        params = []
        query = """WITH
                        dupes AS (
                            SELECT min(id) as to_update_quant_id,
                                (array_agg(id ORDER BY id))[2:array_length(array_agg(id), 1)] as to_delete_quant_ids,
                                GREATEST(0, SUM(reserved_quantity)) as reserved_quantity,
                                SUM(inventory_quantity) as inventory_quantity,
                                SUM(quantity) as quantity,
                                MIN(in_date) as in_date
                            FROM stock_quant
        """
        if self._ids:
            query += """
                            WHERE
                                location_id in %s
                                AND product_id in %s
            """
            params = [tuple(self.location_id.ids), tuple(self.product_id.ids)]
        query += """
                            GROUP BY product_id, company_id, location_id, lot_id, package_id, owner_id, project_id
                            HAVING count(id) > 1
                        ),
                        _up AS (
                            UPDATE stock_quant q
                                SET quantity = d.quantity,
                                    reserved_quantity = d.reserved_quantity,
                                    inventory_quantity = d.inventory_quantity,
                                    in_date = d.in_date
                            FROM dupes d
                            WHERE d.to_update_quant_id = q.id
                        )
                   DELETE FROM stock_quant WHERE id in (SELECT unnest(to_delete_quant_ids) from dupes)
        """
        try:
            with self.env.cr.savepoint():
                self.env.cr.execute(query, params)
                self.env.invalidate_all()
        except Error as e:
            _logger.info('an error occurred while merging quants: %s', e.pgerror)

    def _get_inventory_move_values(self, qty, location_id, location_dest_id, package_id=False, package_dest_id=False):
        res = super()._get_inventory_move_values(
            qty, location_id, location_dest_id, package_id=package_id, package_dest_id=package_dest_id
        )
        proj_id = self.project_id.id or False
        res['project_id'] = proj_id
        res['source_project_id'] = proj_id
        res['restrict_source_project'] = True
        res['is_central_stock_purchase'] = not bool(proj_id)
        for cmd in res.get('move_line_ids', []):
            if isinstance(cmd, (list, tuple)) and len(cmd) == 3 and cmd[0] == 0 and isinstance(cmd[2], dict):
                cmd[2]['source_project_id'] = proj_id
                cmd[2]['source_quant_pinned'] = True
        return res


class StockMoveProjectQuant(models.Model):
    _inherit = 'stock.move'

    source_project_id = fields.Many2one(
        'project.project',
        string='Source Project Tag',
        copy=False,
        help='Optional explicit source project quant tag when transferring from a shared location (e.g., STN).',
    )
    restrict_source_project = fields.Boolean(
        string='Strict Source Project Matching',
        default=False,
        copy=False,
        help='When True, reservation and consumption match only stock.quant rows with source_project_id.',
    )

    def _get_reservation_project_context(self, location_id):
        self.ensure_one()
        if self.restrict_source_project:
            return {'quant_project_id': self.source_project_id.id or False}
        if getattr(location_id, 'project_id', False):
            return {'quant_project_id': location_id.project_id.id}
        if self.project_id:
            return {
                'allowed_quant_project_ids': [self.project_id.id, False],
                'prefer_quant_project_id': self.project_id.id,
            }
        return {'quant_project_id': False}

    def _update_reserved_quantity_vals(self, need, location_id, lot_id=None, package_id=None, owner_id=None, strict=True):
        proj_ctx = self._get_reservation_project_context(location_id)
        return super(StockMoveProjectQuant, self.with_context(**proj_ctx))._update_reserved_quantity_vals(
            need, location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict
        )

    def _prepare_move_line_vals(self, quantity=None, reserved_quant=None):
        vals = super()._prepare_move_line_vals(quantity=quantity, reserved_quant=reserved_quant)
        if reserved_quant is not None:
            vals['source_project_id'] = reserved_quant.project_id.id if reserved_quant.project_id else False
            vals['source_quant_pinned'] = True
        elif self.restrict_source_project:
            vals['source_project_id'] = self.source_project_id.id or False
            vals['source_quant_pinned'] = True
        return vals


class StockMoveLineProjectQuant(models.Model):
    _inherit = 'stock.move.line'

    source_project_id = fields.Many2one(
        'project.project',
        string='Source Project Quant',
        copy=False,
    )
    source_quant_pinned = fields.Boolean(
        string='Source Quant Pinned',
        default=False,
        copy=False,
    )

    def _resolve_effective_source_project_id(self):
        self.ensure_one()
        move = self.move_id
        if self.source_quant_pinned:
            return self.source_project_id.id or False
        if move and move.restrict_source_project:
            return move.source_project_id.id or False
        if self.location_id and getattr(self.location_id, 'project_id', False):
            return self.location_id.project_id.id
        if move and move.project_id and self.location_id and self.location_id.usage == 'internal':
            has_proj_quant = self.env['stock.quant'].sudo().search_count([
                ('product_id', '=', self.product_id.id),
                ('location_id', '=', self.location_id.id),
                ('project_id', '=', move.project_id.id),
                '|', ('quantity', '>', 0), ('reserved_quantity', '>', 0),
            ], limit=1)
            if has_proj_quant:
                return move.project_id.id
        return False

    def _resolve_effective_dest_project_id(self, location):
        self.ensure_one()
        if not location or location.usage != 'internal':
            return False
        move = self.move_id
        picking = move.picking_id if move else self.picking_id
        is_central = (
            getattr(move, 'is_central_stock_purchase', False)
            or getattr(picking, 'is_central_stock_purchase', False)
        )
        if is_central:
            return False
        return (
            (location.project_id.id if getattr(location, 'project_id', False) else False)
            or (move.project_id.id if move and move.project_id else False)
            or (picking.project_id.id if picking and picking.project_id else False)
            or False
        )

    def _action_done(self):
        # Pin source project tags consistently before _synchronize_quant deducts reservation + available
        for ml in self:
            if not ml.source_quant_pinned:
                eff_src = ml._resolve_effective_source_project_id()
                ml.write({
                    'source_project_id': eff_src,
                    'source_quant_pinned': True,
                })
        return super()._action_done()

    def _synchronize_quant(self, quantity, location, action="available", in_date=False, **quants_value):
        if location and location.id == self.location_dest_id.id and quantity > 0 and action == "available":
            target_proj = self._resolve_effective_dest_project_id(location)
        else:
            target_proj = self._resolve_effective_source_project_id()
        return super(StockMoveLineProjectQuant, self.with_context(quant_project_id=target_proj))._synchronize_quant(
            quantity, location, action=action, in_date=in_date, **quants_value
        )

