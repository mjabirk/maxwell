# -*- coding: utf-8 -*-
from odoo import models, fields, api, _
from odoo.exceptions import UserError


class ContractorDocumentVersion(models.Model):
    _name = 'contractor.document.version'
    _description = 'Contractor Document Immutable Version Snapshot'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'contractor.no.delete.mixin']
    _mail_post_access = 'read'
    _order = 'version_number desc, id desc'
    _rec_name = 'display_name'

    name = fields.Char(
        string='Version Reference',
        required=True,
        index=True,
        readonly=True,
    )
    res_model = fields.Char(
        string='Target Document Model',
        required=True,
        index=True,
        readonly=True,
    )
    res_id = fields.Integer(
        string='Target Document ID',
        required=True,
        index=True,
        readonly=True,
    )
    version_number = fields.Integer(
        string='Version Number',
        default=1,
        required=True,
        index=True,
        readonly=True,
    )
    editor_id = fields.Many2one(
        'res.users',
        string='Editor / Author',
        default=lambda self: self.env.user,
        required=True,
        readonly=True,
    )
    timestamp = fields.Datetime(
        string='Snapshot Timestamp',
        default=fields.Datetime.now,
        required=True,
        readonly=True,
    )
    reason = fields.Text(
        string='Revision Reason',
        required=True,
        readonly=True,
    )
    cost = fields.Monetary(
        string='Snapshot Cost',
        currency_field='currency_id',
        readonly=True,
    )
    margin = fields.Float(
        string='Snapshot Margin (%)',
        readonly=True,
    )
    total_value = fields.Monetary(
        string='Snapshot Total Value',
        currency_field='currency_id',
        readonly=True,
    )
    approval_state = fields.Char(
        string='Document State at Snapshot',
        readonly=True,
    )
    currency_id = fields.Many2one(
        'res.currency',
        string='Currency',
        readonly=True,
    )
    snapshot_data = fields.Text(
        string='Raw JSON Snapshot Data',
        readonly=True,
        help='Serialized JSON string storing full record attributes and line items.',
    )
    snapshot_html = fields.Html(
        string='Snapshot HTML Preview',
        readonly=True,
        sanitize=True,
        help='Rendered read-only table representation of the document at snapshot time.',
    )
    attachment_ids = fields.Many2many(
        'ir.attachment',
        'contractor_document_version_attachment_rel',
        'version_id',
        'attachment_id',
        string='Archived Attachments',
        readonly=True,
        help='Attachments archived with this document version for future reference.',
    )
    attachment_count = fields.Integer(
        string='Attachments',
        compute='_compute_attachment_count',
    )

    @api.depends('attachment_ids')
    def _compute_attachment_count(self):
        for rec in self:
            rec.attachment_count = len(rec.attachment_ids)

    @api.depends('name', 'version_number', 'res_model', 'res_id')
    def _compute_display_name(self):
        for record in self:
            record.display_name = record.name or f"v{record.version_number} [{record.res_model} #{record.res_id}]"

    def action_open_source_document(self):
        """Opens the live source document referenced by this immutable version snapshot."""
        self.ensure_one()
        if not self.res_model or not self.res_id or self.res_model not in self.env:
            raise UserError(_("The source document model '%s' is unavailable or no longer exists.") % (self.res_model or ''))
        target = self.env[self.res_model].browse(self.res_id).exists()
        if not target:
            raise UserError(_("Source document #%s on model '%s' no longer exists.") % (self.res_id, self.res_model))
        return {
            'type': 'ir.actions.act_window',
            'name': target.display_name or self.name,
            'res_model': self.res_model,
            'res_id': target.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

