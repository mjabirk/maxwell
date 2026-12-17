# -*- coding: utf-8 -*-
from odoo import api, models


class ProductTemplate(models.Model):
    _inherit = 'product.template'

    def _get_available_uoms(self):
        if not self:
            return self.env['uom.uom']
        self.ensure_one()
        if not self.env['res.groups']._is_feature_enabled('uom.group_uom'):
            return self.uom_id

        # Keep eCommerce product pages restricted to configured packagings
        if self.env.context.get('website_id'):
            return super()._get_available_uoms()

        if self.uom_id and self.uom_id.parent_path:
            root_id = int(self.uom_id.parent_path.split('/')[0])
            same_ref_uoms = self.env['uom.uom'].search([('id', 'child_of', root_id)])
            return same_ref_uoms | super()._get_available_uoms()
        return super()._get_available_uoms()


class ProductPricelistItem(models.Model):
    _inherit = 'product.pricelist.item'

    @api.depends('product_tmpl_id', 'product_tmpl_id.uom_id', 'product_tmpl_id.uom_ids')
    def _compute_allowed_uom_ids(self):
        for item in self:
            item.allowed_uom_ids = item.product_tmpl_id._get_available_uoms()
