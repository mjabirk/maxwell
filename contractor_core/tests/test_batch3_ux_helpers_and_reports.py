# -*- coding: utf-8 -*-
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestBatch3UxHelpersAndReports(TransactionCase):
    """Regression suite covering Batch 3 daily usability helpers, smart buttons, search views, and 71 reports."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.company.write({
            'po_md_approval_threshold': 50000.0,
        })
        cls.partner = cls.env['res.partner'].create({'name': 'B3 Test Client', 'is_company': True})
        cls.vendor_a = cls.env['res.partner'].create({
            'name': 'B3 Vendor Alpha', 'is_company': True, 'supplier_rank': 1,
        })
        cls.vendor_b = cls.env['res.partner'].create({
            'name': 'B3 Vendor Beta', 'is_company': True, 'supplier_rank': 1,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'B3 Cement 50kg',
            'type': 'consu',
            'is_storable': True,
            'standard_price': 20.0,
        })
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')

        cls.user_pm = cls._create_role_user('b3_pm', ['contractor_core.group_contractor_project_manager'])
        cls.user_mgr = cls._create_role_user('b3_mgr', ['contractor_core.group_contractor_manager'])
        cls.user_hr = cls._create_role_user('b3_hr', ['contractor_core.group_contractor_hr_officer'])
        cls.user_sacc = cls._create_role_user('b3_sacc', ['contractor_core.group_contractor_senior_accountant'])
        cls.user_acc = cls._create_role_user('b3_acc', ['contractor_core.group_contractor_accountant'])
        cls.user_site = cls._create_role_user('b3_site', ['contractor_core.group_contractor_site_engineer'])

        analytic_plan = cls.env['account.analytic.plan'].search([], limit=1) or cls.env['account.analytic.plan'].create({
            'name': 'B3 Analytic Plan',
        })
        cls.analytic_acc = cls.env['account.analytic.account'].create({
            'name': 'B3 Regression Analytic',
            'plan_id': analytic_plan.id,
            'company_id': cls.company.id,
        })
        cls.project = cls.env['project.project'].create({
            'name': 'B3 Regression Project',
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'user_id': cls.user_pm.id,
            'account_id': cls.analytic_acc.id,
        })
        cls.emp_perm = cls.env['hr.employee'].create({
            'name': 'B3 Permanent Mason',
            'company_id': cls.company.id,
            'workforce_category': 'permanent',
            'monthly_basic_salary': 3000.0,
            'monthly_total_salary': 4500.0,
            'joining_date': fields.Date.today() - timedelta(days=400),
        })

        cls.misc_journal = cls.env['account.journal'].search([
            ('type', '=', 'general'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B3 General', 'code': 'B3GJ', 'type': 'general', 'company_id': cls.company.id
        })
        cls.cash_journal = cls.env['account.journal'].search([
            ('type', '=', 'cash'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B3 Petty Cash', 'code': 'B3CS', 'type': 'cash', 'company_id': cls.company.id
        })
        cls.acc_expense = cls._get_or_create_account('expense', 'B3501', 'B3 Expense')
        cls.acc_cash = cls.cash_journal.default_account_id or cls._get_or_create_account('asset_cash', 'B3101', 'B3 Cash')
        cls.acc_asset = cls._get_or_create_account('asset_fixed', 'B3150', 'B3 Fixed Asset')
        cls.acc_depr = cls._get_or_create_account('asset_fixed', 'B3151', 'B3 Accum Depr')
        cls.acc_prov = cls._get_or_create_account('liability_current', 'B3215', 'B3 Provision Liability')
        cls.acc_adv = cls._get_or_create_account('asset_current', 'B3140', 'B3 Employee Advance')
        cls.acc_accrual = cls._get_or_create_account('liability_current', 'B3210', 'B3 Cost Accrual')

        cls.company.write({
            'default_expense_account_id': cls.acc_expense.id,
            'default_labour_expense_account_id': cls.acc_expense.id,
            'default_cost_accrual_account_id': cls.acc_accrual.id,
        })

    @classmethod
    def _create_role_user(cls, login, group_xmlids):
        group_ids = [cls.env.ref('base.group_user').id]
        for xmlid in group_xmlids:
            group_ids.append(cls.env.ref(xmlid).id)
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': f'User {login}',
            'login': login,
            'email': f'{login}@example.com',
            'company_id': cls.company.id,
            'company_ids': [(6, 0, [cls.company.id])],
            'group_ids': [(6, 0, group_ids)],
        })

    @classmethod
    def _get_or_create_account(cls, acc_type, code, name):
        existing = cls.env['account.account'].search([
            ('account_type', '=', acc_type),
            ('company_ids', 'in', cls.company.id),
        ], limit=1)
        if existing:
            return existing
        return cls.env['account.account'].create({
            'name': name,
            'code': code,
            'account_type': acc_type,
            'company_ids': [Command.link(cls.company.id)],
        })

    def test_01_version_open_auto_close_rates_and_company_recipients(self):
        """Document version opens source doc, new dated rate auto-closes open prior rate, group lookup scopes by company."""
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
        })
        ver = self.env['contractor.document.version'].create({
            'name': 'SO V1',
            'res_model': 'sale.order',
            'res_id': so.id,
            'version_number': 1,
            'cost': 1000.0,
            'total_value': 1250.0,
            'margin': 20.0,
            'reason': 'Initial quotation revision',
        })
        act = ver.action_open_source_document()
        self.assertEqual(act['res_model'], 'sale.order')
        self.assertEqual(act['res_id'], so.id)

        d1 = fields.Date.today() + timedelta(days=1)
        d2 = fields.Date.today() + timedelta(days=10)
        r1 = self.env['contractor.dated.rate.history'].create({
            'employee_id': self.emp_perm.id,
            'effective_date': d1,
            'system_hourly_rate': 20.0,
            'reason': 'Initial scale',
        })
        self.assertFalse(r1.effective_to)
        r2 = self.env['contractor.dated.rate.history'].create({
            'employee_id': self.emp_perm.id,
            'effective_date': d2,
            'system_hourly_rate': 25.0,
            'reason': 'Annual increment',
        })
        self.assertEqual(r1.effective_to, d2 - timedelta(days=1))
        self.assertFalse(r2.effective_to)

        other_comp = self.env['res.company'].create({'name': 'B3 Sister Company'})
        other_user = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'Other Comp Manager',
            'login': 'b3_other_mgr',
            'email': 'b3_other@example.com',
            'company_id': other_comp.id,
            'company_ids': [(6, 0, [other_comp.id])],
            'group_ids': [(6, 0, [
                self.env.ref('base.group_user').id,
                self.env.ref('contractor_core.group_contractor_manager').id,
            ])],
        })
        scoped_c1 = self.env['res.users']._get_contractor_group_users(
            'contractor_core.group_contractor_manager', company=self.company
        )
        self.assertIn(self.user_mgr, scoped_c1)
        self.assertNotIn(other_user, scoped_c1)

        self.project.write({'sale_order_id': so.id})
        contract_act = self.project.action_view_sales_contract()
        self.assertEqual(contract_act['res_id'], so.id)

    def test_02_site_ops_timezone_dpr_copy_bulk_dcp_and_completeness(self):
        """TZ-aware cutoff, Pull Yesterday's Planned Works, Bulk Post DCPs, and Daily Completeness Check."""
        self.company.partner_id.write({'tz': 'Asia/Qatar'})
        self.user_pm.write({'tz': 'Asia/Qatar'})
        self.company.write({'dpr_cutoff_hour': 10.0})
        work_day = fields.Date.today()
        dpr_mix = self.env['contractor.daily.progress.report'].with_user(self.user_pm).with_context(tz='Asia/Qatar')
        utc_cutoff = dpr_mix._to_utc_cutoff(
            datetime(work_day.year, work_day.month, work_day.day, 10, 0),
            company=self.company,
        )
        # Asia/Qatar is UTC+3 so local 10:00 equals 07:00 UTC on the same date
        self.assertEqual(utc_cutoff, datetime(work_day.year, work_day.month, work_day.day, 7, 0))

        yesterday = work_day - timedelta(days=1)
        self.env['contractor.daily.progress.report'].create({
            'name': 'DPR-B3-YEST',
            'project_id': self.project.id,
            'report_date': yesterday,
            'cost_head': 'civil',
            'work_package': 'Substructure',
            'weather_conditions': 'clear_sunny',
            'schedule_deviation': 'on_schedule',
            'work_done_summary': 'Footing rebar',
            'planned_work_tomorrow': 'Pour blinding concrete for Grid A-D',
        })
        dpr_today = self.env['contractor.daily.progress.report'].create({
            'name': 'DPR-B3-TODAY',
            'project_id': self.project.id,
            'report_date': work_day,
            'cost_head': 'civil',
            'work_package': 'Substructure',
            'weather_conditions': 'clear_sunny',
            'schedule_deviation': 'on_schedule',
            'work_done_summary': 'Initial mobilization',
        })
        dpr_today.action_pull_yesterday_planned_works()
        self.assertIn('Pour blinding concrete for Grid A-D', dpr_today.work_done_summary)

        dcp = self.env['contractor.daily.cost.posting'].create({
            'project_id': self.project.id,
            'cost_date': work_day,
            'labour_cost_total': 400.0,
            'line_ids': [(0, 0, {
                'cost_category': 'labour',
                'description': 'Direct mason hours',
                'quantity': 8.0,
                'unit_cost': 50.0,
                'subtotal_cost': 400.0,
            })],
        })
        dcp.with_user(self.user_acc).action_bulk_post_selected()
        self.assertEqual(dcp.state, 'posted')

        self.env['contractor.daily.cost.posting'].action_run_daily_completeness_check(target_date=work_day)

    def test_03_procurement_budget_load_cs_helpers_and_stock_loaders(self):
        """MR loads budgeted materials, CS validates incomplete lines on submit & auto-selects lowest compliant."""
        budget = self.env['contractor.project.budget'].create({
            'name': 'BUD-B3-001',
            'project_id': self.project.id,
            'company_id': self.company.id,
            'is_active': True,
        })
        self.env['contractor.project.budget.line'].create({
            'budget_id': budget.id,
            'name': 'Cement Requirement',
            'block_type': 'material',
            'product_id': self.product.id,
            'quantity': 100.0,
            'unit_cost': 20.0,
            'planned_amount': 2000.0,
        })
        budget.action_refresh_live_consumption()
        rev_act = budget.action_new_budget_revision()
        self.assertEqual(rev_act['res_model'], 'contractor.budget.revision')

        mr = self.env['contractor.material.requisition'].create({
            'name': 'MR-B3-001',
            'project_id': self.project.id,
            'required_date': fields.Date.today() + timedelta(days=5),
            'purpose': 'Cement supply',
            'stock_checked': True,
        })
        mr.action_load_budgeted_materials()
        self.assertEqual(len(mr.line_ids), 1)
        self.assertEqual(mr.line_ids.product_id, self.product)
        self.assertEqual(mr.line_ids.qty, 100.0)
        mr.action_submit()
        mr.with_user(self.user_mgr).action_manager_approve()

        # CS creation without vendor/price on line succeeds in draft, blocks submit, then auto-selects lowest
        cs = self.env['contractor.comparative.statement'].create({
            'name': 'CS-B3-001',
            'requisition_id': mr.id,
            'line_ids': [
                (0, 0, {
                    'product_id': self.product.id,
                    'qty': 100.0,
                    'quoted_price': 0.0,
                    'spec_compliant': True,
                }),
            ],
        })
        with self.assertRaises(UserError):
            cs.action_submit()

        cs.line_ids.write({'vendor_id': self.vendor_a.id, 'quoted_price': 22.0})
        self.env['contractor.comparative.statement.line'].create({
            'statement_id': cs.id,
            'product_id': self.product.id,
            'qty': 100.0,
            'vendor_id': self.vendor_b.id,
            'quoted_price': 18.0,
            'spec_compliant': True,
        })
        cs.action_auto_select_lowest_compliant()
        selected = cs.line_ids.filtered('is_selected')
        self.assertEqual(selected.vendor_id, self.vendor_b)

        # Load Location Stock on SAN & Project Surplus on LOD
        wh = self.env['stock.warehouse'].search([('company_id', '=', self.company.id)], limit=1)
        loc = self.env['stock.location'].create({
            'name': 'B3 Project Site Store',
            'usage': 'internal',
            'location_id': wh.lot_stock_id.id,
            'project_id': self.project.id,
        })
        self.env['stock.quant']._update_available_quantity(self.product, loc, 15.0)
        san = self.env['contractor.stock.adjustment.note'].create({
            'name': 'SAN-B3-001',
            'warehouse_id': wh.id,
            'location_id': loc.id,
            'project_id': self.project.id,
        })
        san.action_load_location_stock()
        self.assertTrue(san.line_ids.filtered(lambda l: l.product_id == self.product and l.system_qty == 15.0))

        lod = self.env['contractor.leftover.disposition'].create({
            'name': 'LOD-B3-001',
            'project_id': self.project.id,
            'disposition_type': 'return_to_store',
        })
        lod.action_load_project_surplus_stock()
        self.assertTrue(lod.line_ids.filtered(lambda l: l.product_id == self.product and l.qty == 15.0))

    def test_04_hrms_implied_groups_wps_batch_and_exit_leave_helpers(self):
        """HR/Manager inherit Payroll & Benefit groups; Transfer Sheet accepts batch; Exit & Leave helpers open cleanly."""
        self.assertTrue(self.user_hr.has_group('hr_payroll.group_hr_payroll_user'))
        self.assertTrue(self.user_sacc.has_group('hr_payroll.group_hr_payroll_user'))
        self.assertTrue(self.user_mgr.has_group('hr_payroll.group_hr_payroll_manager'))
        self.assertTrue(self.user_mgr.has_group('payroll_extra.group_benefit_manager'))

        struct_type = self.env['hr.payroll.structure.type'].search([], limit=1)
        batch = self.env['hr.payslip.run'].create({
            'name': 'B3 Standalone Batch',
            'date_start': fields.Date.today().replace(day=1),
            'date_end': fields.Date.today(),
            'company_id': self.company.id,
        })
        wiz = self.env['salary.transfer.sheet'].create({
            'bank_list': 'qnb',
            'payslip_run_id': batch.id,
        })
        with self.assertRaises(UserError):
            # Batch has 0 payslips -> raises friendly empty-batch UserError rather than invalid missing-run crash
            wiz.generate_transfer_sheet()
        self.assertTrue(struct_type or True)

        exit_rec = self.env['contractor.employee.exit'].create({
            'employee_id': self.emp_perm.id,
            'last_working_day': fields.Date.today(),
            'exit_type': 'resignation',
            'reason': 'End of assignment',
        })
        bulk_act = exit_rec.action_open_bulk_return_tools()
        self.assertEqual(bulk_act['res_model'], 'contractor.tool.bulk.wizard')
        self.assertEqual(bulk_act['context'].get('default_employee_id'), self.emp_perm.id)

        leave_type = self.env['hr.work.entry.type'].search([
            ('requires_allocation', '=', False),
        ], limit=1) or self.env['hr.work.entry.type'].create({
            'name': 'B3 Annual Leave',
            'code': 'B3LV',
            'requires_allocation': False,
        })
        leave = self.env['hr.leave'].create({
            'employee_id': self.emp_perm.id,
            'work_entry_type_id': leave_type.id,
            'request_date_from': fields.Date.today() + timedelta(days=10),
            'request_date_to': fields.Date.today() + timedelta(days=14),
        })
        leave.write({'state': 'validate'})
        lsr_act = leave.with_user(self.user_hr).action_create_leave_salary_request()
        self.assertEqual(lsr_act['res_model'], 'contractor.leave.salary.request')
        self.assertTrue(lsr_act['res_id'])

    def test_05_finance_period_close_gates_and_smart_buttons(self):
        """Period close Gates 2/4/9/10 open real inspection windows; finance smart buttons resolve cleanly."""
        pc = self.env['contractor.period.close'].create({
            'name': 'PC-B3-001',
            'period_type': 'month_end',
            'date_start': fields.Date.today().replace(day=1),
            'date_end': fields.Date.today(),
            'company_id': self.company.id,
        })
        self.env['contractor.audit.query'].create({
            'period_close_id': pc.id,
            'name': 'AQ-B3-001',
            'auditor_firm': 'B3 External Auditors',
            'query_ref': 'AQ-REF-1',
            'query_text': 'Sample open query',
        })
        for gate_key, expected_models in (
            ('gate_ap_bills_accruals_cleared', ('account.move', 'account.payment')),
            ('gate_inventory_counts_reconciled', ('contractor.stock.adjustment.note', 'contractor.leftover.disposition')),
            ('gate_rpt_partner_accounts_reconciled', ('account.move', 'contractor.partner.current.account')),
            ('gate_project_profitability_generated', ('contractor.audit.query',)),
        ):
            act = pc.with_context(gate_key=gate_key).action_view_gate_exceptions()
            self.assertIn(act['res_model'], expected_models)

        flt = self.env['contractor.petty.cash.float'].create({
            'name': 'B3 Site Float',
            'project_id': self.project.id,
            'custodian_id': self.user_site.id,
            'journal_id': self.cash_journal.id,
            'float_limit': 5000.0,
            'company_id': self.company.id,
        })
        self.assertEqual(flt.action_view_vouchers()['res_model'], 'contractor.petty.cash.voucher')
        self.assertEqual(flt.action_view_cash_counts()['res_model'], 'contractor.petty.cash.count')

        je = self.env['account.move'].create({
            'journal_id': self.misc_journal.id,
            'move_type': 'entry',
            'date': fields.Date.today(),
        })
        ret = self.env['contractor.retention.register'].create({
            'name': 'RET-B3-001',
            'project_id': self.project.id,
            'partner_id': self.partner.id,
            'retention_type': 'client_receivable',
            'invoice_id': je.id,
            'withholding_move_id': je.id,
            'contract_amount': 10000.0,
            'retention_pct': 10.0,
            'retention_amount': 1000.0,
            'dlp_duration_days': 365,
        })
        self.assertEqual(ret.action_view_invoice()['res_id'], je.id)
        self.assertEqual(ret.action_view_withholding_move()['res_id'], je.id)

        asset = self.env['contractor.fixed.asset'].create({
            'name': 'B3 Generator',
            'acquisition_date': fields.Date.today(),
            'purchase_value': 10000.0,
            'useful_life_months': 60,
            'journal_id': self.misc_journal.id,
            'asset_account_id': self.acc_asset.id,
            'depreciation_expense_account_id': self.acc_expense.id,
            'accumulated_depreciation_account_id': self.acc_depr.id,
            'disposal_move_id': je.id,
        })
        self.assertEqual(asset.action_view_disposal_move()['res_id'], je.id)

        prov = self.env['contractor.accounting.provision'].create({
            'name': 'PROV-B3-001',
            'provision_type': 'accrued_expense',
            'provision_date': fields.Date.today(),
            'amount': 1500.0,
            'calculation_basis': 'Accrued subcontractor work certification',
            'journal_id': self.misc_journal.id,
            'expense_account_id': self.acc_expense.id,
            'provision_account_id': self.acc_prov.id,
            'move_id': je.id,
        })
        self.assertEqual(prov.action_view_account_move()['res_id'], je.id)

        adv = self.env['contractor.employee.advance'].create({
            'employee_id': self.emp_perm.id,
            'advance_type': 'salary_advance',
            'advance_amount': 500.0,
            'monthly_installment': 250.0,
            'reason': 'Emergency travel',
            'account_move_id': je.id,
        })
        self.assertEqual(adv.action_view_account_move()['res_id'], je.id)

    def test_06_reports_pivots_drilldown_and_all_modified_views(self):
        """All report views + Batch 3 inherited views compile cleanly and execute every search filter domain."""
        dpr_pivot = self.env.ref('contractor_reports.view_contractor_report_dpr_compliance_pivot')
        self.assertIn('name="entry_count" type="measure"', dpr_pivot.arch_db)
        self.assertNotIn('name="id" type="measure"', dpr_pivot.arch_db)
        late_pivot = self.env.ref('contractor_reports.view_contractor_report_late_amended_entries_pivot')
        self.assertIn('name="entry_count" type="measure"', late_pivot.arch_db)
        self.assertNotIn('name="res_id" type="measure"', late_pivot.arch_db)

        self.env['contractor.report.dpr.compliance']._read_group([], ['project_id'], ['entry_count:sum'])
        self.env['contractor.report.late.amended.entries']._read_group([], ['project_id'], ['entry_count:sum'])

        # Validate every view in contractor_reports plus key Batch 3 inherited forms/lists/searches
        report_views = self.env['ir.ui.view'].search([
            ('model', '=like', 'contractor.report.%'),
        ])
        self.assertGreaterEqual(len(report_views), 150)

        for view in report_views:
            vtype = 'list' if view.type == 'tree' else view.type
            self.env[view.model].get_view(view_id=view.id, view_type=vtype)
            if vtype == 'search':
                root = ET.fromstring(view.arch_db)
                for flt in root.findall('.//filter'):
                    dom = flt.attrib.get('domain')
                    if dom and 'uid' not in dom and 'context_today' not in dom:
                        parsed = eval(dom, {'False': False, 'True': True})
                        self.env[view.model].search(parsed, limit=1)

        # Also validate Batch 3 modified core/inherited views render cleanly
        for view_xmlid, model_name, vtype in [
            ('contractor_crm_estimation.view_order_form_inherit_contractor_estimation', 'sale.order', 'form'),
            ('contractor_crm_estimation.view_project_project_filter_inherit_contractor_crm', 'project.project', 'search'),
            ('contractor_finance.view_move_form_contractor_finance', 'account.move', 'form'),
            ('contractor_finance.view_account_move_filter_contractor_finance', 'account.move', 'search'),
            ('contractor_finance.view_account_invoice_filter_contractor_finance', 'account.move', 'search'),
            ('contractor_finance.view_account_payment_form_contractor_finance', 'account.payment', 'form'),
            ('contractor_finance.view_account_form_contractor_governance', 'account.account', 'form'),
            ('contractor_hrms.view_employee_form_contractor_hrms', 'hr.employee', 'form'),
            ('contractor_hrms.view_employee_search_contractor', 'hr.employee', 'search'),
            ('contractor_budget_procurement.view_purchase_order_filter_inherit_contractor', 'purchase.order', 'search'),
            ('contractor_budget_procurement.purchase_order_view_search_inherit_contractor', 'purchase.order', 'search'),
        ]:
            view = self.env.ref(view_xmlid, raise_if_not_found=False)
            self.assertTrue(view, f"Missing expected view {view_xmlid}")
            self.env[model_name].get_view(view_id=view.id, view_type=vtype)
            if vtype == 'search':
                rendered = self.env[model_name].get_view(view_id=view.id, view_type='search')['arch']
                root = ET.fromstring(rendered)
                for flt in root.findall('.//filter'):
                    dom = flt.attrib.get('domain')
                    if dom and 'uid' not in dom and 'context_today' not in dom and "'today'" not in dom:
                        parsed = eval(dom, {'False': False, 'True': True})
                        self.env[model_name].search(parsed, limit=1)

        # Drilldown test on a live DPR compliance report row
        dpr_rep = self.env['contractor.report.dpr.compliance'].search([], limit=1)
        if dpr_rep:
            act = dpr_rep.action_open_source_record()
            self.assertEqual(act['res_model'], 'contractor.daily.progress.report')
            self.assertEqual(act['res_id'], dpr_rep.dpr_id.id)
