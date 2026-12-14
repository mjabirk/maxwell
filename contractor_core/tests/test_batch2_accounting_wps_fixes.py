# -*- coding: utf-8 -*-
import csv
import io
from datetime import timedelta

from odoo import Command, fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestBatch2AccountingWpsFixes(TransactionCase):
    """Regression suite covering Batch 2 fixes: Cost Head/Budget, Labour Clearing, WPS/Payroll Extra, Finance & Reports."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env['res.partner'].create({'name': 'B2 Test Client', 'is_company': True})
        cls.vendor = cls.env['res.partner'].create({
            'name': 'B2 Test Vendor',
            'is_company': True,
            'supplier_rank': 1,
            'ref': 'SUP-B2-001',
        })
        cls.product = cls.env['product.product'].create({
            'name': 'B2 Structural Steel',
            'type': 'consu',
            'standard_price': 100.0,
        })

        cls.user_pm = cls._create_role_user('b2_pm', ['contractor_core.group_contractor_project_manager'])
        cls.user_mgr = cls._create_role_user('b2_mgr', ['contractor_core.group_contractor_manager'])
        cls.user_md = cls._create_role_user('b2_md', ['contractor_core.group_contractor_md'])
        cls.user_hr = cls._create_role_user('b2_hr', ['contractor_core.group_contractor_hr_officer'])
        cls.user_acc = cls._create_role_user('b2_acc', ['contractor_core.group_contractor_accountant'])
        cls.user_sacc = cls._create_role_user('b2_sacc', ['contractor_core.group_contractor_senior_accountant'])
        cls.user_ben_mgr = cls._create_role_user('b2_ben', ['payroll_extra.group_benefit_manager'])

        cls.misc_journal = cls.env['account.journal'].search([
            ('type', '=', 'general'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B2 General Journal', 'code': 'B2GJ', 'type': 'general', 'company_id': cls.company.id
        })
        cls.sale_journal = cls.env['account.journal'].search([
            ('type', '=', 'sale'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B2 Sales Journal', 'code': 'B2SJ', 'type': 'sale', 'company_id': cls.company.id
        })
        cls.purchase_journal = cls.env['account.journal'].search([
            ('type', '=', 'purchase'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B2 Purchase Journal', 'code': 'B2PJ', 'type': 'purchase', 'company_id': cls.company.id
        })
        cls.bank_journal = cls.env['account.journal'].search([
            ('type', '=', 'bank'), ('company_id', '=', cls.company.id)
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'B2 Bank Journal', 'code': 'B2BK', 'type': 'bank', 'company_id': cls.company.id
        })

        cls.acc_expense = cls._get_or_create_account('expense', 'B2501', 'B2 Direct Expense')
        cls.acc_legal_exp = cls._get_or_create_account('expense', 'B2502', 'B2 Legal Permit Expense')
        cls.acc_income = cls._get_or_create_account('income', 'B2401', 'B2 Contract Revenue')
        cls.acc_receivable = cls._get_or_create_account('asset_receivable', 'B2121', 'B2 Receivable', reconcile=True)
        cls.acc_payable = cls._get_or_create_account('liability_payable', 'B2201', 'B2 Payable', reconcile=True)
        cls.acc_accrual = cls._get_or_create_account('liability_current', 'B2210', 'B2 Cost Accrual Clearing')
        cls.acc_asset_wip = cls._get_or_create_account('asset_current', 'B2130', 'B2 Contract Asset WIP')
        cls.acc_fixed = cls._get_or_create_account('asset_fixed', 'B2150', 'B2 Fixed Asset')
        cls.acc_depr = cls._get_or_create_account('asset_fixed', 'B2151', 'B2 Accumulated Depr')

        cls.company.write({
            'default_expense_account_id': cls.acc_expense.id,
            'default_labour_expense_account_id': cls.acc_expense.id,
            'default_cost_accrual_account_id': cls.acc_accrual.id,
            'default_payroll_payable_account_id': cls.acc_payable.id,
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
    def _get_or_create_account(cls, account_type, code, name, reconcile=False):
        acc = cls.env['account.account'].search([
            ('account_type', '=', account_type),
            ('company_ids', 'in', cls.company.ids),
        ], limit=1)
        if not acc:
            acc = cls.env['account.account'].create({
                'name': name,
                'code': code,
                'account_type': account_type,
                'reconcile': reconcile,
                'company_ids': [(6, 0, [cls.company.id])],
            })
        return acc

    def _create_project_with_budget(self, name):
        project = self.env['project.project'].create({
            'name': name,
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'user_id': self.user_pm.id,
            'allow_billable': True,
        })
        project._get_or_create_project_analytic_account()
        budget = self.env['contractor.project.budget'].create({
            'name': f'Budget - {name}',
            'project_id': project.id,
            'contract_amount': 200000.0,
            'line_ids': [
                (0, 0, {'name': 'Labour Block 1', 'block_type': 'labour', 'planned_amount': 50000.0}),
                (0, 0, {'name': 'Material Block 2', 'block_type': 'material', 'planned_amount': 50000.0}),
                (0, 0, {'name': 'Legal Block 3', 'block_type': 'legal', 'planned_amount': 20000.0}),
                (0, 0, {'name': 'Misc Block 4', 'block_type': 'misc', 'planned_amount': 30000.0}),
            ],
        })
        return project, budget

    def test_01_cost_head_po_bill_propagation_revisions_and_stn_no_cancellation(self):
        """Block 3/4 cost_head flows PO->Bill->Budget; internal revisions add to total_revised_budget; 2-project JEs don't cancel."""
        project_a, budget_a = self._create_project_with_budget('B2 Project A')
        project_b, budget_b = self._create_project_with_budget('B2 Project B')

        # 1. COA cost_head_category supports 'legal' and auto-defaults on AML
        self.acc_legal_exp.with_user(self.user_md).write({
            'is_project_cost_head': True,
            'cost_head_category': 'legal',
        })
        bill_legal = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.vendor.id,
            'journal_id': self.purchase_journal.id,
            'invoice_date': fields.Date.today(),
            'project_id': project_a.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Municipality Building Permit Fee',
                'account_id': self.acc_legal_exp.id,
                'project_id': project_a.id,
                'quantity': 1.0,
                'price_unit': 2500.0,
            })],
        })
        self.assertEqual(bill_legal.invoice_line_ids[0].cost_head, 'legal')
        bill_legal.action_post()

        # 2. Block 4 Misc PO propagates cost_head into Vendor Bill
        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'company_id': self.company.id,
            'project_id': project_a.id,
            'cost_head': 'misc',
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'name': 'Temporary Site Fencing',
                'product_qty': 2.0,
                'price_unit': 500.0,
            })],
        })
        self.assertEqual(po.order_line[0].cost_head, 'misc')
        aml_vals = po.order_line[0]._prepare_account_move_line()
        self.assertEqual(aml_vals['cost_head'], 'misc')

        # 3. 2-project Material JE does NOT cancel out on Project A when move.project_id == Project A
        # Seed +2000 material bill on Project B first so -1200 credit lands at +800 (above max(..., 0.0) clamp)
        bill_b = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.vendor.id,
            'journal_id': self.purchase_journal.id,
            'invoice_date': fields.Date.today(),
            'project_id': project_b.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Site B Baseline Material',
                'account_id': self.acc_expense.id,
                'project_id': project_b.id,
                'cost_head': 'material',
                'quantity': 1.0,
                'price_unit': 2000.0,
            })],
        })
        bill_b.action_post()

        mat_je = self.env['account.move'].create({
            'journal_id': self.misc_journal.id,
            'date': fields.Date.today(),
            'move_type': 'entry',
            'project_id': project_a.id,
            'line_ids': [
                (0, 0, {
                    'name': 'STN Material In A',
                    'account_id': self.acc_expense.id,
                    'project_id': project_a.id,
                    'cost_head': 'material',
                    'debit': 1200.0,
                    'credit': 0.0,
                }),
                (0, 0, {
                    'name': 'STN Material Out B',
                    'account_id': self.acc_expense.id,
                    'project_id': project_b.id,
                    'cost_head': 'material',
                    'debit': 0.0,
                    'credit': 1200.0,
                }),
            ],
        })
        mat_je.action_post()

        # 4. Internal Budget Revision updates total_revised_budget
        rev = self.env['contractor.budget.revision'].create({
            'budget_id': budget_a.id,
            'cost_head': 'misc',
            'revision_amount': 5000.0,
            'reason': 'Additional perimeter hoarding scope approved by PM.',
        })
        rev.action_submit()
        rev.with_user(self.user_mgr).action_manager_approve()

        budget_a.line_ids._compute_line_consumption()
        budget_b.line_ids._compute_line_consumption()
        legal_line = budget_a.line_ids.filtered(lambda l: l.block_type == 'legal')
        mat_line_a = budget_a.line_ids.filtered(lambda l: l.block_type == 'material')
        mat_line_b = budget_b.line_ids.filtered(lambda l: l.block_type == 'material')
        self.assertAlmostEqual(legal_line.actual_cost_amount, 2500.0, places=2)
        self.assertAlmostEqual(mat_line_a.actual_cost_amount, 1200.0, places=2)
        self.assertAlmostEqual(mat_line_b.actual_cost_amount, 800.0, places=2)
        self.assertAlmostEqual(budget_a.total_revised_budget, 155000.0, places=2)

    def test_02_dcp_accrual_clearing_and_multi_project_temp_wage_settlement(self):
        """Multi-project Temp Wage & Permanent Payroll clear DCP accruals instead of double-counting expense."""
        proj_a, _ba = self._create_project_with_budget('B2 Labour Site A')
        proj_b, _bb = self._create_project_with_budget('B2 Labour Site B')
        emp_temp = self.env['hr.employee'].create({
            'name': 'B2 Multi-Site Temp Worker',
            'company_id': self.company.id,
            'workforce_category': 'temporary',
            'daily_wage': 160.0,
        })
        today = fields.Date.today()
        d1 = today - timedelta(days=1)
        d2 = today

        atn_a = self.env['contractor.site.attendance'].create({
            'project_id': proj_a.id,
            'attendance_date': d1,
            'line_ids': [(0, 0, {
                'employee_id': emp_temp.id,
                'attendance_status': 'present',
                'regular_hours': 8.0,
            })],
        })
        atn_b = self.env['contractor.site.attendance'].create({
            'project_id': proj_b.id,
            'attendance_date': d2,
            'line_ids': [(0, 0, {
                'employee_id': emp_temp.id,
                'attendance_status': 'present',
                'regular_hours': 8.0,
            })],
        })
        atn_a.action_submit()
        atn_a.with_user(self.user_pm).action_pm_approve()
        atn_b.action_submit()
        atn_b.with_user(self.user_pm).action_pm_approve()

        # Post DCP ONLY for proj_a (auto-created on PM approve) so proj_a cost is in accrual account, while proj_b stays unposted
        dcp_a = self.env['contractor.daily.cost.posting'].search([
            ('project_id', '=', proj_a.id),
            ('cost_date', '=', d1),
        ], limit=1) or self.env['contractor.daily.cost.posting'].create({
            'project_id': proj_a.id,
            'cost_date': d1,
        })
        dcp_a.with_user(self.user_acc).action_post_to_budget_and_accounts()
        accrued_a = sum(atn_a.line_ids.mapped('calculated_labour_cost'))
        unaccrued_b = sum(atn_b.line_ids.mapped('calculated_labour_cost'))
        self.assertGreater(accrued_a, 0.0)
        self.assertGreater(unaccrued_b, 0.0)

        # Multi-project TWS (project_id=False) pulls across both projects without list.mapped crash
        tws = self.env['contractor.temp.wage.settlement'].create({
            'company_id': self.company.id,
            'project_id': False,
            'date_start': d1,
            'date_end': d2,
        })
        tws.action_compute_settlement()
        self.assertEqual(len(tws.line_ids), 2)
        self.assertAlmostEqual(tws.total_wage_payable, accrued_a + unaccrued_b, places=2)

        tws.with_user(self.user_hr).action_hr_prepare()
        tws.with_user(self.user_sacc).action_accountant_approve()
        tws.with_user(self.user_mgr).action_release_settlement()

        # Verify accrual clearing line == accrued_a and expense line == unaccrued_b (zero double counting)
        accrual_debits = sum(tws.account_move_id.line_ids.filtered(lambda l: l.account_id == self.acc_accrual).mapped('debit'))
        exp_debits = sum(tws.account_move_id.line_ids.filtered(lambda l: l.account_id == self.acc_expense).mapped('debit'))
        self.assertAlmostEqual(accrual_debits, accrued_a, places=2)
        self.assertAlmostEqual(exp_debits, unaccrued_b, places=2)

        # Reusing overlapping period raises ValidationError; shifts are marked settled
        with self.assertRaises(ValidationError):
            self.env['contractor.temp.wage.settlement'].create({
                'company_id': self.company.id,
                'project_id': proj_a.id,
                'date_start': d1,
                'date_end': d2,
            })
        self.assertEqual(atn_a.line_ids[0].temp_settlement_id, tws)

    def test_03_joining_date_for_eosb_tickets_and_provisions(self):
        """Service tenure for EOSB, air tickets, and GL EOSB provisions uses joining_date over create_date."""
        join_dt = fields.Date.today() - timedelta(days=3 * 365)
        emp = self.env['hr.employee'].create({
            'name': 'B2 Tenured Engineer',
            'company_id': self.company.id,
            'workforce_category': 'permanent',
            'monthly_basic_salary': 6000.0,
            'monthly_total_salary': 9000.0,
            'ticket_frequency': 'annual',
            'joining_date': join_dt,
        })
        self.assertEqual(emp._get_effective_joining_date(), join_dt)
        self.assertTrue(emp.ticket_due_flag)

        exit_rec = self.env['contractor.employee.exit'].create({
            'employee_id': emp.id,
            'last_working_day': fields.Date.today(),
            'exit_type': 'resignation',
            'reason': 'Voluntary resignation after 3 years service',
        })
        self.assertEqual(exit_rec.join_date, join_dt)
        self.assertGreater(exit_rec.eosb_amount, 0.0)

        prov = self.env['contractor.accounting.provision'].create({
            'provision_date': fields.Date.today(),
            'provision_type': 'hrms_eosb_liability_sync',
            'calculation_basis': 'Annual statutory EOSB sync',
            'amount': 0.0,
            'company_id': self.company.id,
            'expense_account_id': self.acc_expense.id,
            'provision_account_id': self.acc_accrual.id,
            'journal_id': self.misc_journal.id,
        })
        prov.action_sync_hrms_eosb()
        self.assertGreater(prov.amount, 0.0)

    def test_04_wps_allowances_and_payroll_extra_fixes(self):
        """WPS SIF includes ALW-category allowances & skips missing bank accounts; overtime.bonus multi-reject & same-day multi-type."""
        # 1. Payroll Extra tests
        bt_prod = self.env['overtime.bonus.type'].create({'name': 'Units Bonus', 'type': 'fixed', 'rate': 10.0, 'ratio': 2.0})
        bt_manual = self.env['overtime.bonus.type'].create({'name': 'Spot Bonus', 'type': 'manual', 'rate': 0.0})
        bt_ot = self.env['overtime.bonus.type'].create({'name': 'Site OT', 'type': 'wage', 'rate': 0.0, 'ratio': 1.5})
        bt_ded = self.env['overtime.bonus.type'].create({'name': 'Penalty Ded', 'type': 'deduction', 'rate': 0.0, 'ratio': 0.5})
        self.assertEqual(bt_manual.ratio, 1.0)

        emp = self.env['hr.employee'].create({
            'name': 'B2 Overtime Staff',
            'company_id': self.company.id,
            'identification_id': '29012345678',
        })
        emp_version = emp.version_id or emp.current_version_id or self.env['hr.version'].create({'employee_id': emp.id, 'wage': 3650.0})
        emp_version.wage = 3650.0
        now = fields.Datetime.now()
        ob_prod = self.env['overtime.bonus'].create({
            'name': 'Slab Units',
            'employee_id': emp.id,
            'date_from': now,
            'type_id': bt_prod.id,
            'amount': 5.0,
            'notes': 'Editable note',
        })
        self.assertAlmostEqual(ob_prod.ratio, 2.0, places=2)
        self.assertAlmostEqual(ob_prod.ot_amount, 100.0, places=2)
        bt_prod.rate = 20.0
        self.assertAlmostEqual(ob_prod.ot_amount, 200.0, places=2)
        bt_prod.ratio = 1.5
        self.assertAlmostEqual(ob_prod.ot_amount, 150.0, places=2)

        # Same day, different benefit categories allowed
        ob_bonus = self.env['overtime.bonus'].create({
            'name': 'Safety Spot Award',
            'employee_id': emp.id,
            'date_from': now,
            'type_id': bt_manual.id,
            'amount': 300.0,
        })
        self.assertAlmostEqual(ob_bonus.ot_amount, 300.0, places=2)
        bt_manual.ratio = 0.5
        self.assertAlmostEqual(ob_bonus.ot_amount, 150.0, places=2)

        ob_ot = self.env['overtime.bonus'].create({
            'name': 'Weekend Pour OT',
            'employee_id': emp.id,
            'date_from': now,
            'type_id': bt_ot.id,
            'duration': 4.0,
        })
        self.assertEqual(ob_ot.type, 'overtime')
        self.assertAlmostEqual(ob_ot.ot_amount, 90.0, places=2)

        ob_ded = self.env['overtime.bonus'].create({
            'name': 'Tool Damage Ded',
            'employee_id': emp.id,
            'date_from': now,
            'type_id': bt_ded.id,
            'amount': 200.0,
        })
        self.assertEqual(ob_ded.type, 'deduction')
        self.assertAlmostEqual(ob_ded.ot_amount, -100.0, places=2)
        # Multi-record reject runs cleanly without singleton ValueError
        (ob_bonus | ob_ot).with_user(self.user_ben_mgr).button_reject()
        self.assertEqual(ob_bonus.state, 'rejected')
        self.assertEqual(ob_ot.state, 'rejected')

        # 2. WPS SIF allowance summation test
        sponsor_partner = self.env['res.partner'].create({'name': 'B2 WPS Sponsor Co'})
        sponsor_bank = self.env['res.partner.bank'].create({
            'partner_id': sponsor_partner.id,
            'account_number': '0011223344',
            'bank_name': 'QNB Test',
            'bank_bic': 'QNBAQAQA',
        })
        emp_bank = self.env['res.partner.bank'].create({
            'partner_id': self.partner.id,
            'account_number': '9988776655',
            'bank_name': 'QNB Test',
            'bank_bic': 'QNBAQAQA',
        })
        sponsor = self.env['hr.wps.sponsor'].create({
            'partner_id': sponsor_partner.id,
            'bank_account_id': sponsor_bank.id,
            'employer_eid': 'EID12345',
            'payer_eid': 'PEID12345',
            'payer_qid': '28512345678',
        })
        emp.write({'wps_sponsor_id': sponsor.id, 'primary_bank_account_id': emp_bank.id})
        emp_nobank = self.env['hr.employee'].create({
            'name': 'B2 No Bank Staff',
            'company_id': self.company.id,
            'identification_id': '29112345678',
            'wps_sponsor_id': sponsor.id,
        })

        struct_type = self.env['hr.payroll.structure.type'].search([], limit=1) or self.env['hr.payroll.structure.type'].create({'name': 'B2 Worker Type'})
        struct = self.env['hr.payroll.structure'].create({'name': 'B2 Qatar Structure', 'type_id': struct_type.id, 'country_id': False})
        cat_basic = self.env.ref('hr_payroll.BASIC')
        cat_alw = self.env.ref('hr_payroll.ALW')
        cat_net = self.env.ref('hr_payroll.NET')
        version = emp.version_id or emp.current_version_id or self.env['hr.version'].create({'employee_id': emp.id, 'wage': 3000.0})
        version.wage = 3000.0
        rule_basic = struct.rule_ids.filtered(lambda r: r.code == 'BASIC')[:1] or self.env['hr.salary.rule'].create({'name': 'Basic', 'code': 'BASIC', 'struct_ids': [Command.set([struct.id])], 'country_id': False, 'category_ids': [Command.set([cat_basic.id])], 'sequence': 1})
        rule_acco = struct.rule_ids.filtered(lambda r: r.code == 'ACCO')[:1] or self.env['hr.salary.rule'].create({'name': 'Housing', 'code': 'ACCO', 'struct_ids': [Command.set([struct.id])], 'country_id': False, 'category_ids': [Command.set([cat_alw.id])], 'sequence': 2})
        rule_food = struct.rule_ids.filtered(lambda r: r.code == 'FOOD')[:1] or self.env['hr.salary.rule'].create({'name': 'Food', 'code': 'FOOD', 'struct_ids': [Command.set([struct.id])], 'country_id': False, 'category_ids': [Command.set([cat_alw.id])], 'sequence': 3})
        rule_net = struct.rule_ids.filtered(lambda r: r.code == 'NET')[:1] or self.env['hr.salary.rule'].create({'name': 'Net', 'code': 'NET', 'struct_ids': [Command.set([struct.id])], 'country_id': False, 'category_ids': [Command.set([cat_net.id])], 'sequence': 100})

        d_start = fields.Date.today().replace(day=1)
        d_end = d_start + timedelta(days=27)
        slip1 = self.env['hr.payslip'].create({
            'name': 'Slip B2 Paid',
            'employee_id': emp.id,
            'version_id': version.id,
            'struct_id': struct.id,
            'company_id': self.company.id,
            'date_from': d_start,
            'date_to': d_end,
            'line_ids': [
                (0, 0, {'name': 'Basic', 'salary_rule_id': rule_basic.id, 'version_id': version.id, 'employee_id': emp.id, 'amount': 3000.0, 'total': 3000.0, 'quantity': 1.0, 'rate': 100.0, 'sequence': 1}),
                (0, 0, {'name': 'Housing', 'salary_rule_id': rule_acco.id, 'version_id': version.id, 'employee_id': emp.id, 'amount': 1000.0, 'total': 1000.0, 'quantity': 1.0, 'rate': 100.0, 'sequence': 2}),
                (0, 0, {'name': 'Food', 'salary_rule_id': rule_food.id, 'version_id': version.id, 'employee_id': emp.id, 'amount': 500.0, 'total': 500.0, 'quantity': 1.0, 'rate': 100.0, 'sequence': 3}),
                (0, 0, {'name': 'Net', 'salary_rule_id': rule_net.id, 'version_id': version.id, 'employee_id': emp.id, 'amount': 4500.0, 'total': 4500.0, 'quantity': 1.0, 'rate': 100.0, 'sequence': 100}),
            ],
        })
        slip2 = self.env['hr.payslip'].create({
            'name': 'Slip B2 Missing Bank',
            'employee_id': emp_nobank.id,
            'struct_id': struct.id,
            'company_id': self.company.id,
            'date_from': d_start,
            'date_to': d_end,
        })
        sheet = self.env['salary.transfer.sheet'].create({'bank_list': 'qnb'})
        skipped = []
        fname, fbytes = sheet._generate_sif_for_group(sponsor, sponsor_bank, slip1 | slip2, 'qnb', skipped_employees=skipped)
        self.assertTrue(fname and fbytes)
        self.assertEqual(len(skipped), 1)
        parsed = list(csv.reader(io.StringIO(fbytes.decode('utf-8'))))
        emp_row = parsed[-1]
        self.assertEqual(emp_row[8], '4500')   # Net Salary = 3000 + 1000 + 500
        self.assertEqual(emp_row[11], '1500')  # Extra income (Allowances) = 1500

    def test_05_three_way_match_and_payment_workflow_scope(self):
        """3-way match checks consistent price tolerance & qty_received re-check; inbound payments bypass outbound maker-checker."""
        project, _b = self._create_project_with_budget('B2 3WM Project')
        self.company.over_delivery_tolerance_pct = 5.0
        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'company_id': self.company.id,
            'project_id': project.id,
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'name': 'Steel Rebar',
                'product_qty': 10.0,
                'price_unit': 100.0,
            })],
        })
        po_line = po.order_line[0]
        # Force po_line qty_received = 10 for 3-way match test, and set billed price = 102 (2% higher -> fails 0.1% price rule)
        po_line.write({'qty_received': 10.0})
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.vendor.id,
            'journal_id': self.purchase_journal.id,
            'invoice_date': fields.Date.today(),
            'project_id': project.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Steel Rebar Billed High',
                'account_id': self.acc_expense.id,
                'purchase_line_id': po_line.id,
                'quantity': 10.0,
                'price_unit': 102.0,
            })],
        })
        # Header and breakdown line MUST both flag exception (over_delivery_tolerance_pct applies to qty, not price)
        self.assertTrue(bill.is_match_hold)
        self.assertEqual(bill.invoice_line_ids[0].line_match_status, 'price_mismatch')

        bill.invoice_line_ids[0].write({'price_unit': 100.0})
        bill.action_recheck_three_way_match()
        self.assertFalse(bill.is_match_hold)
        self.assertEqual(bill.three_way_match_status, 'matched')

        # Inbound customer receipt posts directly without outbound 3-step block
        inbound = self.env['account.payment'].create({
            'payment_type': 'inbound',
            'partner_type': 'customer',
            'partner_id': self.partner.id,
            'amount': 500.0,
            'date': fields.Date.today(),
            'journal_id': self.bank_journal.id,
        })
        inbound.action_post()
        self.assertIn(inbound.state, ('paid', 'reconciled'))

        # Outbound disbursement blocks direct post, supports reject/reset & action_draft reset
        outbound = self.env['account.payment'].create({
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'partner_id': self.vendor.id,
            'amount': 500.0,
            'date': fields.Date.today(),
            'journal_id': self.bank_journal.id,
        })
        with self.assertRaises(UserError):
            outbound.action_post()
        outbound.with_user(self.user_acc).action_prepare_payment()
        outbound.with_user(self.user_mgr)._callback_reject_payment(reason='Missing vendor delivery note copy')
        self.assertEqual(outbound.payment_workflow_state, 'rejected')
        outbound.with_user(self.user_acc).action_reset_payment_workflow()
        self.assertEqual(outbound.payment_workflow_state, 'draft')

    def test_06_fixed_assets_petty_cash_snapshot_and_provision_reverse(self):
        """Running assets lock depreciation recompute; petty cash count snapshots balance; provisions reverse cleanly."""
        asset = self.env['contractor.fixed.asset'].create({
            'name': 'B2 Tower Crane',
            'asset_code': 'FA-B2-001',
            'acquisition_date': fields.Date.today(),
            'purchase_value': 12000.0,
            'salvage_value': 0.0,
            'useful_life_months': 12,
            'depreciation_method': 'straight_line',
            'company_id': self.company.id,
            'asset_account_id': self.acc_fixed.id,
            'accumulated_depreciation_account_id': self.acc_depr.id,
            'depreciation_expense_account_id': self.acc_expense.id,
            'journal_id': self.misc_journal.id,
        })
        asset.action_generate_depreciation_schedule()
        asset.with_user(self.user_sacc).with_context(skip_purchase_doc_check=True).action_confirm()
        self.assertEqual(asset.state, 'running')
        with self.assertRaises(UserError):
            asset.action_generate_depreciation_schedule()

        # Petty Cash Count freezes expected_cash_balance even after float balance changes
        custodian = self.env['res.users'].browse(self.user_acc.id)
        pfloat = self.env['contractor.petty.cash.float'].create({
            'name': 'B2 Site Float',
            'custodian_id': custodian.id,
            'company_id': self.company.id,
            'journal_id': self.misc_journal.id,
            'float_limit': 5000.0,
        })
        pfloat.write({'current_balance': 2000.0})
        count = self.env['contractor.petty.cash.count'].create({
            'float_id': pfloat.id,
            'count_date': fields.Date.today(),
            'counted_by_id': self.user_sacc.id,
            'physical_cash_counted': 2000.0,
        })
        self.assertAlmostEqual(count.expected_cash_balance, 2000.0, places=2)
        pfloat.write({'current_balance': 1500.0})
        self.assertAlmostEqual(count.expected_cash_balance, 2000.0, places=2)
        self.assertAlmostEqual(count.variance_amount, 0.0, places=2)

        # Accounting Provision reversal
        prov = self.env['contractor.accounting.provision'].create({
            'provision_date': fields.Date.today(),
            'provision_type': 'unbilled_vendor_liability',
            'calculation_basis': 'Monthly accrual pending final measurement',
            'amount': 4000.0,
            'company_id': self.company.id,
            'expense_account_id': self.acc_expense.id,
            'provision_account_id': self.acc_accrual.id,
            'journal_id': self.misc_journal.id,
        })
        prov.with_user(self.user_mgr).action_approve()
        prov.with_user(self.user_sacc).action_post()
        prov.with_user(self.user_sacc).action_reverse()
        self.assertEqual(prov.state, 'reversed')
        self.assertTrue(prov.reversal_move_id)

    def test_07_poc_wip_credit_note_subtraction_and_incremental_netting(self):
        """PoC WIP subtracts out_refund untaxed credit notes and posts only incremental monthly delta."""
        project, _b = self._create_project_with_budget('B2 WIP Project')
        project.write({'baseline_contract_value': 100000.0})
        d1 = fields.Date.today() - timedelta(days=30)
        d2 = fields.Date.today()

        # Customer Invoice +100k untaxed, Customer Credit Note -20k untaxed => net billed = 80k
        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': d1,
            'project_id': project.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC 1', 'account_id': self.acc_income.id, 'project_id': project.id, 'quantity': 1.0, 'price_unit': 100000.0,
            })],
        })
        inv.action_post()
        cn = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.partner.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': d1,
            'project_id': project.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Deduction CN', 'account_id': self.acc_income.id, 'project_id': project.id, 'quantity': 1.0, 'price_unit': 20000.0,
            })],
        })
        cn.action_post()

        wip1 = self.env['contractor.project.wip.schedule'].create({
            'project_id': project.id,
            'period_date': d1,
            'progress_calculation_basis': 'poc_progress',
            'certified_progress_pct': 90.0,  # Earned 90k vs Billed 80k => +10k Under-Billing
            'journal_id': self.misc_journal.id,
            'contract_asset_account_id': self.acc_asset_wip.id,
            'contract_liability_account_id': self.acc_accrual.id,
            'revenue_adjustment_account_id': self.acc_income.id,
        })
        wip1.action_fetch_project_data()
        self.assertAlmostEqual(wip1.billed_to_date, 80000.0, places=2)
        self.assertAlmostEqual(wip1.adjustment_amount, 10000.0, places=2)
        wip1.action_submit()
        wip1.with_user(self.user_mgr).action_approve()
        wip1.with_user(self.user_acc).action_post_wip_entry()
        self.assertAlmostEqual(wip1.posted_signed_delta, 10000.0, places=2)

        wip2 = self.env['contractor.project.wip.schedule'].create({
            'project_id': project.id,
            'period_date': d2,
            'progress_calculation_basis': 'poc_progress',
            'certified_progress_pct': 100.0,  # Cumulative earned 100k - Billed 80k = 20k cumulative; delta = +10k
            'journal_id': self.misc_journal.id,
            'contract_asset_account_id': self.acc_asset_wip.id,
            'contract_liability_account_id': self.acc_accrual.id,
            'revenue_adjustment_account_id': self.acc_income.id,
        })
        wip2.action_fetch_project_data()
        self.assertAlmostEqual(wip2.prior_wip_balance, 10000.0, places=2)
        self.assertAlmostEqual(wip2.adjustment_amount, 10000.0, places=2)

    def test_08_profitability_report_untaxed_and_sale_project_governance(self):
        """Profitability SQL nets out_refund untaxed; ungoverned SO action_create_project blocked; convert keeps partner_id."""
        # 1. Quotation governance & allow_billable conversion check
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'margin_type': 'fixed',
            'margin_amount': 1000.0,
            'est_labour_line_ids': [(0, 0, {
                'trade': 'mason', 'calculation_mode': 'hours_rate', 'estimated_hours': 100.0, 'hourly_cost_rate': 50.0,
            })],
        })
        with self.assertRaises(UserError):
            so.action_create_project()

        so.write({'contractor_quote_state': 'accepted'})
        att = self.env['ir.attachment'].create({
            'name': 'Signed_LPO.pdf', 'raw': b'PDF', 'res_model': 'sale.order', 'res_id': so.id,
        })
        so.write({
            'acceptance_doc_type': 'lpo',
            'acceptance_ref': 'LPO-B2-100',
            'acceptance_date': fields.Date.today(),
            'acceptance_document_ids': [(4, att.id)],
        })
        so.action_convert_to_project()
        self.assertTrue(so.project_id)
        self.assertTrue(so.project_id.allow_billable)
        self.assertEqual(so.project_id.partner_id, self.partner)
        self.assertEqual(so.project_id.sale_order_id, so)

        # 2. Taxed out_invoice (5000 untaxed + 10% tax) minus out_refund (1000 untaxed + 10% tax) => SQL billed_amount == 4000
        tax = self.env['account.tax'].create({'name': 'VAT 10 B2', 'amount': 10.0, 'type_tax_use': 'sale', 'company_id': self.company.id})
        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.partner.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': fields.Date.today(),
            'project_id': so.project_id.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Progress Claim', 'account_id': self.acc_income.id, 'project_id': so.project_id.id,
                'quantity': 1.0, 'price_unit': 5000.0, 'tax_ids': [Command.set([tax.id])],
            })],
        })
        inv.action_post()
        cn = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.partner.id,
            'journal_id': self.sale_journal.id,
            'invoice_date': fields.Date.today(),
            'project_id': so.project_id.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Credit Note', 'account_id': self.acc_income.id, 'project_id': so.project_id.id,
                'quantity': 1.0, 'price_unit': 1000.0, 'tax_ids': [Command.set([tax.id])],
            })],
        })
        cn.action_post()

        self.env.flush_all()
        rep = self.env['contractor.report.project.profitability'].search([('project_id', '=', so.project_id.id)], limit=1)
        self.assertAlmostEqual(rep.billed_amount, 4000.0, places=2)

    def test_wps_net_salary_no_double_count_with_basic_work_entry(self):
        """Worked days belonging to BASIC category must not cause NET = 2*BASIC + ALW - DED."""
        emp = self.env['hr.employee'].create({
            'name': 'WPS Net Regression Emp',
            'company_id': self.company.id,
        })
        version = emp.version_id or emp.current_version_id or self.env['hr.version'].create({'employee_id': emp.id, 'wage': 2500.0})
        version.write({
            'wage': 2500.0,
            'accommodation_allowance': 2000.0,
            'food_allowance': 500.0,
        })
        struct_type = self.env['hr.payroll.structure.type'].search([], limit=1) or self.env['hr.payroll.structure.type'].create({'name': 'WPS Net Test Type'})
        struct = self.env['hr.payroll.structure'].create({
            'name': 'WPS Net Regression Struct',
            'type_id': struct_type.id,
            'country_id': False,
            'use_odoo20_salary_rules': True,
        })
        cat_basic = self.env.ref('hr_payroll.BASIC')
        wet = self.env['hr.work.entry.type'].search([('code', '=', '002.00')], limit=1) or self.env['hr.work.entry.type'].create({
            'name': 'Work Net Test',
            'code': '002.00',
            'category_ids': [Command.set([cat_basic.id])],
        })
        if cat_basic not in wet.category_ids:
            wet.category_ids = [Command.link(cat_basic.id)]

        d_start = fields.Date.from_string('2026-11-01')
        d_end = fields.Date.from_string('2026-11-30')
        slip = self.env['hr.payslip'].create({
            'name': 'WPS Net Regression Slip',
            'employee_id': emp.id,
            'version_id': version.id,
            'struct_id': struct.id,
            'company_id': self.company.id,
            'date_from': d_start,
            'date_to': d_end,
            'worked_days_line_ids': [(0, 0, {
                'name': 'Work',
                'code': wet.code,
                'work_entry_type_id': wet.id,
                'version_id': version.id,
                'number_of_days': 30.0,
                'number_of_hours': 240.0,
                'amount': 2500.0,
            })],
        })
        slip.compute_sheet()
        self.assertAlmostEqual(slip.basic_wage, 2500.0, places=2)
        self.assertAlmostEqual(slip.net_wage, 5000.0, places=2)
