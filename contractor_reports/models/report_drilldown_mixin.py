# -*- coding: utf-8 -*-
from odoo import models, _
from odoo.exceptions import UserError

_LATE_AMEND_MODEL_MAP = {
    'Daily Progress Report': 'contractor.daily.progress.report',
    'Site Attendance Sheet': 'contractor.site.attendance',
    'Material Consumption Sheet': 'contractor.site.consumption',
    'Site Work Progress Log': 'contractor.site.work.log',
}

_SOURCE_FIELD_PRIORITY = (
    'lead_id',
    'vo_id',
    'order_id',
    'dpr_id',
    'attendance_id',
    'consumption_id',
    'issue_id',
    'dcp_id',
    'stn_id',
    'mr_id',
    'requisition_id',
    'cs_id',
    'disposition_id',
    'san_id',
    'picking_id',
    'po_id',
    'purchase_order_id',
    'payment_id',
    'wip_id',
    'retention_id',
    'reconciliation_id',
    'move_id',
    'account_move_id',
    'account_record_id',
    'float_id',
    'asset_id',
    'facility_id',
    'query_id',
    'close_id',
    'period_close_id',
    'recon_id',
    'agreement_id',
    'leave_id',
    'request_id',
    'exit_id',
    'advance_id',
    'budget_id',
    'tool_id',
    'history_id',
    'schedule_line_id',
    'custodian_employee_id',
    'current_employee_id',
    'employee_id',
    'project_id',
    'current_project_id',
    'donor_project_id',
    'receiving_project_id',
    'rpt_id',
    'product_id',
    'product_tmpl_id',
    'agency_id',
    'lender_id',
    'partner_id',
)


class ContractorReportDrilldownMixin(models.AbstractModel):
    _name = 'contractor.report.drilldown.mixin'
    _description = 'Shared Drilldown Navigation Mixin for Contractor SQL Reports'

    def action_open_source_record(self):
        """Opens the underlying transactional form record for the selected report row."""
        self.ensure_one()
        target_model = False
        target_id = False

        if 'doc_source' in self._fields and 'res_id' in self._fields and self.res_id:
            target_model = _LATE_AMEND_MODEL_MAP.get(self.doc_source)
            target_id = self.res_id

        if not (target_model and target_id):
            for fname in _SOURCE_FIELD_PRIORITY:
                if fname in self._fields and self[fname]:
                    target_model = self[fname]._name
                    target_id = self[fname].id
                    break

        if not (target_model and target_id):
            raise UserError(_("No linked source document is available for this report row."))

        return {
            'type': 'ir.actions.act_window',
            'res_model': target_model,
            'res_id': target_id,
            'view_mode': 'form',
            'target': 'current',
        }
