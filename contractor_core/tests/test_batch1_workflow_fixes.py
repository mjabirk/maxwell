# -*- coding: utf-8 -*-
import io
from datetime import datetime, time, timedelta

import pypdf

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests.common import TransactionCase, tagged
from odoo.tools.safe_eval import safe_eval


@tagged('post_install', '-at_install')
class TestBatch1WorkflowFixes(TransactionCase):
    """Regression suite covering Batch 1 critical workflow & deadlock fixes across Maxwell modules."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env['res.partner'].create({
            'name': 'Batch1 Test Client',
            'is_company': True,
        })
        cls.vendor = cls.env['res.partner'].create({
            'name': 'Batch1 Preferred Vendor',
            'is_company': True,
            'supplier_rank': 1,
        })
        cls.product = cls.env['product.product'].create({
            'name': 'Batch1 Rebar 12mm',
            'type': 'consu',
            'standard_price': 100.0,
        })
        cls.uom_unit = cls.env.ref('uom.product_uom_unit')

        cls.user_pm = cls._create_role_user('b1_pm', ['contractor_core.group_contractor_project_manager'])
        cls.user_mgr = cls._create_role_user('b1_mgr', ['contractor_core.group_contractor_manager'])
        cls.user_md = cls._create_role_user('b1_md', ['contractor_core.group_contractor_md'])
        cls.user_hr = cls._create_role_user('b1_hr', ['contractor_core.group_contractor_hr_officer'])
        cls.user_acc = cls._create_role_user('b1_acc', ['contractor_core.group_contractor_accountant'])
        cls.user_sacc = cls._create_role_user('b1_sacc', ['contractor_core.group_contractor_senior_accountant'])
        cls.user_store = cls._create_role_user('b1_store', ['contractor_core.group_contractor_storekeeper'])
        cls.user_site = cls._create_role_user('b1_site', ['contractor_core.group_contractor_site_engineer'])

        cls.project = cls.env['project.project'].create({
            'name': 'Batch1 Regression Project',
            'partner_id': cls.partner.id,
            'company_id': cls.company.id,
            'user_id': cls.user_pm.id,
        })
        cls.emp_perm = cls.env['hr.employee'].create({
            'name': 'Batch1 Permanent Mason',
            'company_id': cls.company.id,
            'workforce_category': 'permanent',
            'monthly_basic_salary': 3000.0,
            'monthly_total_salary': 4500.0,
        })
        cls.emp_temp = cls.env['hr.employee'].create({
            'name': 'Batch1 Temp Helper',
            'company_id': cls.company.id,
            'workforce_category': 'temporary',
            'daily_wage': 160.0,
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

    def test_01_quotation_and_vo_gross_margin_math_and_revision_reset(self):
        """Gross Margin formula proposed = cost / (1 - pct/100), <100% check, and stale revision fields cleared."""
        so = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'margin_type': 'percentage',
            'contractor_margin_percent': 20.0,
            'est_labour_line_ids': [(0, 0, {
                'trade': 'mason',
                'calculation_mode': 'hours_rate',
                'estimated_hours': 10.0,
                'hourly_cost_rate': 80.0,
            })],
        })
        self.assertAlmostEqual(so.total_estimated_cost, 800.0, places=2)
        self.assertAlmostEqual(so.proposed_quotation_value, 1000.0, places=2)
        self.assertAlmostEqual(so.effective_margin_pct, 20.0, places=2)

        with self.assertRaises(ValidationError):
            so.write({'contractor_margin_percent': 100.0})

        so.write({
            'contractor_quote_state': 'approved_pending_release',
            'margin_override_approved': True,
            'margin_override_reason': 'Old low-margin exception',
            'approved_date': fields.Datetime.now(),
            'submitted_date': fields.Datetime.now(),
        })
        so._callback_revise_quotation(reason='Client updated structural drawings for foundation')
        self.assertEqual(so.contractor_quote_state, 'draft')
        self.assertFalse(so.margin_override_approved)
        self.assertFalse(so.margin_override_reason)
        self.assertFalse(so.approved_date)
        self.assertFalse(so.submitted_date)

        vo = self.env['contractor.variation.order'].create({
            'name': 'VO-B1-001',
            'project_id': self.project.id,
            'reason_type': 'client_request',
            'scope_description': 'Additional retaining wall concrete work',
            'margin_type': 'percentage',
            'margin_percent': 20.0,
            'est_labour_line_ids': [(0, 0, {
                'trade': 'mason',
                'calculation_mode': 'hours_rate',
                'estimated_hours': 10.0,
                'hourly_cost_rate': 80.0,
            })],
        })
        self.assertAlmostEqual(vo.total_vo_value, 1000.0, places=2)
        with self.assertRaises(ValidationError):
            vo.write({'margin_percent': 105.0})

    def test_02_material_requisition_preferred_vendor_and_reason_wizard_order(self):
        """MR preferred_vendor_id remains editable after approval, and Reason Wizard callbacks run before lock."""
        budget = self.env['contractor.project.budget'].create({
            'name': 'Batch1 Regression Master Budget',
            'project_id': self.project.id,
            'contract_amount': 200000.0,
        })
        self.env['contractor.project.budget.line'].create({
            'budget_id': budget.id,
            'name': 'Material Cost Head',
            'block_type': 'material',
            'planned_amount': 50000.0,
        })
        mr = self.env['contractor.material.requisition'].create({
            'name': 'MR-B1-001',
            'project_id': self.project.id,
            'required_date': fields.Date.today() + timedelta(days=3),
            'purpose': 'Foundation rebar requirement',
            'stock_checked': True,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 5.0,
            })],
        })
        mr.action_submit()
        mr.with_user(self.user_mgr).action_manager_approve()
        self.assertEqual(mr.state, 'approved')

        # Procurement Officer assigning preferred_vendor_id post-approval must succeed
        mr.write({'preferred_vendor_id': self.vendor.id})
        self.assertEqual(mr.preferred_vendor_id, self.vendor)

        # Second MR declined via Reason Wizard can then be revised back to Draft
        mr2 = self.env['contractor.material.requisition'].create({
            'name': 'MR-B1-002',
            'project_id': self.project.id,
            'required_date': fields.Date.today() + timedelta(days=4),
            'purpose': 'Formwork plywood requirement',
            'stock_checked': True,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 10.0,
            })],
        })
        mr2.action_submit()
        wiz = self.env['contractor.reason.wizard'].with_user(self.user_mgr).create({
            'res_model': 'contractor.material.requisition',
            'res_id': mr2.id,
            'action_type': 'decline',
            'target_state': 'declined',
            'reason': 'Revised bar bending schedule from consultant.',
        })
        wiz.action_confirm()
        self.assertEqual(mr2.state, 'declined')
        mr2.action_revise_mr()
        self.assertEqual(mr2.state, 'draft')

    def test_03_site_attendance_schedule_reset_and_late_amendment_reopen(self):
        """Declined attendance & cancelled schedule can reset to draft; locked attendance reopens cleanly."""
        past_date = fields.Date.today() - timedelta(days=5)
        atn = self.env['contractor.site.attendance'].create({
            'name': 'ATN-B1-001',
            'project_id': self.project.id,
            'attendance_date': past_date,
            'line_ids': [(0, 0, {
                'employee_id': self.emp_temp.id,
                'attendance_status': 'present',
                'regular_hours': 8.0,
            })],
        })
        self.assertTrue(atn.is_entry_locked)

        # Request & approve late amendment via callbacks without state-lock errors
        atn.with_user(self.user_site)._callback_request_late_amendment(reason='Biometric terminal synced late')
        self.assertTrue(atn.late_amendment_requested)
        atn.with_user(self.user_pm)._callback_late_amendment(reason='Verified against security gate register')
        self.assertTrue(atn.late_amendment_approved)

        # Decline via Reason Wizard / callback -> then reset to draft
        atn.with_user(self.user_pm).action_decline()
        atn.with_context(bypass_state_lock=True).write({'state': 'declined'})
        atn.with_user(self.user_site).action_reset_to_draft()
        self.assertEqual(atn.state, 'draft')

        # Submit with late_amendment_approved, approve, then reopen via action_reopen_after_late_amendment
        atn.with_user(self.user_site).action_submit()
        atn.with_user(self.user_pm).action_pm_approve()
        self.assertEqual(atn.state, 'pm_approved')
        atn.with_user(self.user_pm).action_reopen_after_late_amendment()
        self.assertEqual(atn.state, 'draft')

        sched = self.env['contractor.site.schedule'].create({
            'name': 'SCH-B1-001',
            'schedule_date': fields.Date.today(),
            'line_ids': [(0, 0, {
                'project_id': self.project.id,
                'employee_id': self.emp_perm.id,
                'planned_shift_hours': 8.0,
            })],
        })
        sched.action_cancel()
        self.assertEqual(sched.state, 'cancelled')
        sched.action_reset_to_draft()
        self.assertEqual(sched.state, 'draft')

    def test_04_subcontractor_work_log_rate_edit_and_dpr_draft_without_prior_day(self):
        """PM can set agreed_unit_rate in submitted work log; DPR saves draft despite missing prior day."""
        wlog = self.env['contractor.site.work.log'].create({
            'name': 'SWL-B1-001',
            'project_id': self.project.id,
            'work_date': fields.Date.today(),
            'crew_type': 'subcontractor',
            'subcontractor_id': self.vendor.id,
            'work_package': 'Plastering Block A',
            'uom_id': self.uom_unit.id,
            'site_verified_qty': 10.0,
            'agreed_unit_rate': 0.0,
        })
        wlog.with_user(self.user_site).action_submit()
        self.assertEqual(wlog.state, 'submitted')
        wlog.with_user(self.user_pm).write({
            'site_verified_qty': 12.0,
            'agreed_unit_rate': 50.0,
        })
        self.assertAlmostEqual(wlog.accrued_subcontractor_cost, 600.0, places=2)

        # Creating prior DPR leaves an earlier gap when a later DPR is saved in draft
        self.env['contractor.daily.progress.report'].create({
            'name': 'DPR-B1-001',
            'project_id': self.project.id,
            'report_date': fields.Date.today() - timedelta(days=4),
            'cost_head': 'civil',
            'work_package': 'Excavation',
            'weather_conditions': 'clear_sunny',
            'schedule_deviation': 'on_schedule',
            'work_done_summary': 'Day 1 excavation',
        })
        dpr_today = self.env['contractor.daily.progress.report'].create({
            'name': 'DPR-B1-002',
            'project_id': self.project.id,
            'report_date': fields.Date.today(),
            'cost_head': 'civil',
            'work_package': 'Concrete Pour',
            'weather_conditions': 'clear_sunny',
            'schedule_deviation': 'on_schedule',
            'work_done_summary': 'Day 5 pour',
        })
        self.assertEqual(dpr_today.state, 'draft')

    def test_05_bank_reconciliation_odoo20_payment_fetch_and_rejected_reset(self):
        """Bank Rec computes fallback currency, fetches Odoo 20 paid payments cleanly, and resets from rejected."""
        bank_journal = self.env['account.journal'].create({
            'name': 'Batch1 Bank Journal',
            'type': 'bank',
            'code': 'B1BK',
            'company_id': self.company.id,
        })
        payment = self.env['account.payment'].create({
            'payment_type': 'outbound',
            'partner_type': 'supplier',
            'partner_id': self.vendor.id,
            'amount': 250.0,
            'date': fields.Date.today(),
            'journal_id': bank_journal.id,
            'memo': 'Batch1 Bank Payment Memo',
        })
        payment.with_user(self.user_acc).action_prepare_payment()
        payment.with_user(self.user_mgr).action_approve_payment()
        payment.with_user(self.user_sacc).action_release_payment()
        self.assertIn(payment.state, ('paid', 'reconciled'))

        rec = self.env['contractor.bank.reconciliation'].create({
            'name': 'BREC-B1-001',
            'journal_id': bank_journal.id,
            'company_id': self.company.id,
            'statement_date': fields.Date.today(),
            'opening_balance': 0.0,
            'closing_balance': 0.0,
        })
        self.assertEqual(rec.currency_id, self.company.currency_id)

        rec.action_fetch_unreconciled_items()
        fetched = rec.line_ids.filtered(lambda l: l.payment_id == payment)
        self.assertTrue(fetched)
        self.assertEqual(fetched.ref, 'Batch1 Bank Payment Memo')

        rec.with_user(self.user_acc).action_submit()
        rec.with_user(self.user_sacc).action_reject()
        self.assertEqual(rec.state, 'rejected')
        rec.with_user(self.user_acc).action_reset_to_draft()
        self.assertEqual(rec.state, 'draft')

    def test_06_audit_query_open_responded_closed_workflow(self):
        """Audit query moves open -> responded -> closed and enforces MD authorization for adjustments."""
        pclose = self.env['contractor.period.close'].create({
            'name': 'PC-B1-001',
            'period_type': 'month_end',
            'date_start': fields.Date.today().replace(day=1) - timedelta(days=30),
            'date_end': fields.Date.today().replace(day=1) - timedelta(days=1),
            'company_id': self.company.id,
        })
        query = self.env['contractor.audit.query'].create({
            'name': 'AQ-B1-001',
            'period_close_id': pclose.id,
            'query_ref': 'PBC-101',
            'auditor_firm': 'External Audit LLP',
            'query_text': 'Provide supporting schedule for accrued retention.',
            'has_audit_adjustment': True,
            'adjustment_amount': 12000.0,
        })
        with self.assertRaises(UserError):
            query.with_user(self.user_sacc).action_mark_responded()

        query.write({'management_response': 'Retention schedule reconciled and attached.'})
        query.with_user(self.user_sacc).action_mark_responded()
        self.assertEqual(query.status, 'responded')

        with self.assertRaises(UserError):
            query.with_user(self.user_sacc).action_close_query()

        query.with_user(self.user_md).action_approve_md()
        query.with_user(self.user_sacc).action_close_query()
        self.assertEqual(query.status, 'closed')

    def test_07_hrms_payroll_settlement_reset_cancel_and_tool_repair_completion(self):
        """HRMS payroll/wage settlements support non-released reset/cancel; damaged tools return from repair."""
        d_start = fields.Date.today() - timedelta(days=90)
        d_end = fields.Date.today() - timedelta(days=61)
        prun = self.env['contractor.payroll.run'].create({
            'name': 'PR-B1-001',
            'company_id': self.company.id,
            'date_start': d_start,
            'date_end': d_end,
            'line_ids': [(0, 0, {
                'employee_id': self.emp_perm.id,
                'net_payable': 4500.0,
            })],
        })
        prun.with_user(self.user_hr).action_hr_prepare()
        prun.with_user(self.user_sacc).action_accountant_approve()
        self.assertEqual(prun.state, 'accountant_approved')

        prun.with_user(self.user_hr).action_reset_to_draft()
        self.assertEqual(prun.state, 'draft')
        self.assertFalse(prun.accountant_id)

        prun.with_user(self.user_hr).action_cancel()
        self.assertEqual(prun.state, 'cancelled')
        prun.with_user(self.user_hr).action_reset_to_draft()
        self.assertEqual(prun.state, 'draft')

        tws = self.env['contractor.temp.wage.settlement'].create({
            'name': 'TWS-B1-001',
            'company_id': self.company.id,
            'project_id': self.project.id,
            'date_start': d_start,
            'date_end': d_end,
            'line_ids': [(0, 0, {
                'employee_id': self.emp_temp.id,
                'total_payable': 1600.0,
            })],
        })
        tws.with_user(self.user_hr).action_hr_prepare()
        tws.with_user(self.user_sacc).action_reset_to_draft()
        self.assertEqual(tws.state, 'draft')
        tws.with_user(self.user_hr).action_cancel()
        self.assertEqual(tws.state, 'cancelled')

        tool = self.env['contractor.tool.asset'].create({
            'name': 'Batch1 Hilti Rotary Hammer',
            'tool_code': 'TL-B1-001',
            'tool_type': 'power_tool',
            'purchase_value': 1200.0,
            'company_id': self.company.id,
        })
        tool.action_issue_tool(self.emp_perm.id, self.project.id)
        tool.action_return_tool(return_condition='damaged', notes='Chuck replacement needed')
        self.assertEqual(tool.status, 'under_repair')

        tool.with_user(self.user_store).action_complete_repair()
        self.assertEqual(tool.status, 'in_store')
        self.assertEqual(tool.condition, 'good')

        with self.assertRaises(AccessError):
            tool.with_user(self.user_store).action_write_off()
        tool.with_user(self.user_mgr).action_write_off()
        self.assertEqual(tool.status, 'written_off')

    def test_08_approval_inbox_per_user_isolation_and_md_vo_quick_approve(self):
        """Approval Inbox isolates rows per user_id and MD can quick-approve a high-value submitted VO."""
        # Create a VO that triggers MD approval by exceeding company VO MD threshold
        self.company.vo_md_approval_threshold = 500.0
        vo = self.env['contractor.variation.order'].create({
            'name': 'VO-B1-INBOX',
            'project_id': self.project.id,
            'reason_type': 'client_request',
            'scope_description': 'MD-level variation order for inbox test',
            'margin_type': 'fixed',
            'margin_amount': 200.0,
            'est_labour_line_ids': [(0, 0, {
                'trade': 'mason',
                'calculation_mode': 'hours_rate',
                'estimated_hours': 10.0,
                'hourly_cost_rate': 100.0,
            })],
        })
        vo.action_submit()
        self.assertEqual(vo.state, 'submitted')
        self.assertTrue(vo.requires_md_approval)

        Inbox = self.env['contractor.approval.inbox']
        Inbox.with_user(self.user_md).action_refresh_inbox()
        Inbox.with_user(self.user_site).action_refresh_inbox()

        md_items = Inbox.with_user(self.user_md).search([
            ('user_id', '=', self.user_md.id),
            ('res_model', '=', 'contractor.variation.order'),
            ('res_id', '=', vo.id),
        ])
        self.assertEqual(len(md_items), 1)
        self.assertFalse(Inbox.search([
            ('user_id', '=', self.user_site.id),
            ('res_model', '=', 'contractor.variation.order'),
            ('res_id', '=', vo.id),
        ]))

        md_items.with_user(self.user_md).action_quick_approve()
        self.assertEqual(vo.state, 'md_approved')

    def test_09_hr_officer_site_schedule_and_attendance_permissions(self):
        """HR Officer can create and update Site Staff Schedules and Daily Site Attendance & OT, but not PM-approve."""
        sched_date = fields.Date.today() + timedelta(days=2)
        atn_date = fields.Date.today() + timedelta(days=3)

        # 1. Create Site Staff Schedule as HR Officer
        sched = self.env['contractor.site.schedule'].with_user(self.user_hr).create({
            'schedule_date': sched_date,
            'line_ids': [
                (0, 0, {'project_id': self.project.id, 'employee_id': self.emp_perm.id, 'planned_shift_hours': 8.0}),
                (0, 0, {'project_id': self.project.id, 'employee_id': self.emp_temp.id, 'planned_shift_hours': 8.0}),
            ],
        })
        self.assertEqual(len(sched.line_ids), 2)

        # 2. Update schedule & lines (modify hours, remove one line, re-add a line)
        perm_line = sched.line_ids.filtered(lambda l: l.employee_id == self.emp_perm)
        temp_line = sched.line_ids.filtered(lambda l: l.employee_id == self.emp_temp)
        sched.with_user(self.user_hr).write({
            'line_ids': [
                (1, perm_line.id, {'planned_shift_hours': 9.0, 'notes': 'Zone A'}),
                (2, temp_line.id, 0),
            ],
        })
        self.assertEqual(len(sched.line_ids), 1)
        self.assertAlmostEqual(sched.line_ids[0].planned_shift_hours, 9.0, places=2)
        sched.with_user(self.user_hr).write({
            'line_ids': [(0, 0, {'project_id': self.project.id, 'employee_id': self.emp_temp.id, 'planned_shift_hours': 7.5})],
        })
        self.assertEqual(len(sched.line_ids), 2)

        # 3. Cancel & reset schedule to draft as HR Officer
        sched.with_user(self.user_hr).action_cancel()
        self.assertEqual(sched.state, 'cancelled')
        sched.with_user(self.user_hr).action_reset_to_draft()
        self.assertEqual(sched.state, 'draft')

        # 4. Confirm schedule -> auto-generates Daily Site Attendance sheet
        sched.with_user(self.user_hr).action_confirm_schedule()
        self.assertEqual(sched.state, 'confirmed')
        gen_atn = sched.attendance_id
        self.assertTrue(gen_atn)
        self.assertEqual(len(gen_atn.line_ids), 2)

        # 5. Update generated Daily Site Attendance & lines as HR Officer
        gen_perm_line = gen_atn.line_ids.filtered(lambda l: l.employee_id == self.emp_perm)
        gen_temp_line = gen_atn.line_ids.filtered(lambda l: l.employee_id == self.emp_temp)
        gen_atn.with_user(self.user_hr).write({
            'line_ids': [
                (1, gen_perm_line.id, {
                    'regular_hours': 8.0,
                    'overtime_hours': 2.0,
                    'ot_reason': 'Concrete pour completion',
                }),
                (2, gen_temp_line.id, 0),
            ],
        })
        self.assertEqual(len(gen_atn.line_ids), 1)
        gen_atn.with_user(self.user_hr).write({
            'line_ids': [(0, 0, {
                'employee_id': self.emp_temp.id,
                'attendance_status': 'present',
                'regular_hours': 8.0,
                'overtime_hours': 1.0,
                'ot_reason': 'Material staging',
            })],
        })
        self.assertEqual(len(gen_atn.line_ids), 2)
        gen_atn.with_user(self.user_hr).action_mark_all_present()
        gen_atn.with_user(self.user_hr).action_verify_all_ot()

        # 6. Create standalone Daily Site Attendance & OT sheet as HR Officer, update, and submit
        atn = self.env['contractor.site.attendance'].with_user(self.user_hr).create({
            'project_id': self.project.id,
            'attendance_date': atn_date,
            'line_ids': [(0, 0, {
                'employee_id': self.emp_perm.id,
                'attendance_status': 'present',
                'regular_hours': 8.0,
                'overtime_hours': 1.5,
                'ot_reason': 'Steel fixing',
            })],
        })
        atn.with_user(self.user_hr).write({
            'line_ids': [(1, atn.line_ids[0].id, {'overtime_hours': 2.0})],
        })
        self.assertAlmostEqual(atn.total_overtime_hours, 2.0, places=2)
        atn.with_user(self.user_hr).action_submit()
        self.assertEqual(atn.state, 'submitted')

        # 7. Verify HR Officer cannot PM-approve
        with self.assertRaises(UserError):
            atn.with_user(self.user_hr).action_pm_approve()

        # 8. PM declines -> HR Officer can reset to draft
        atn.with_user(self.user_pm).action_decline()
        atn.with_context(bypass_state_lock=True).write({'state': 'declined'})
        atn.with_user(self.user_hr).action_reset_to_draft()
        self.assertEqual(atn.state, 'draft')

    def test_10_site_staff_schedule_mobile_whatsapp_pdf_report(self):
        """Site Staff Schedule generates a mobile-friendly PDF named '<Project Name> - <Date>.pdf'."""
        project_slash = self.env['project.project'].create({
            'name': 'Tower A / Site 1',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'user_id': self.user_pm.id,
        })
        sched_date = fields.Date.today() + timedelta(days=4)
        sched = self.env['contractor.site.schedule'].with_user(self.user_hr).create({
            'schedule_date': sched_date,
            'line_ids': [
                (0, 0, {
                    'project_id': project_slash.id,
                    'employee_id': self.emp_perm.id,
                    'planned_shift_hours': 9.0,
                    'notes': 'Block B - Level 3',
                }),
                (0, 0, {
                    'project_id': project_slash.id,
                    'employee_id': self.emp_temp.id,
                    'planned_shift_hours': 8.5,
                    'notes': 'Ground Yard',
                }),
            ],
        })

        report = self.env.ref('contractor_site_ops.action_report_site_staff_schedule')
        expected_base = f"Tower A - Site 1 - {sched_date.strftime('%Y-%m-%d')}"
        self.assertEqual(safe_eval(report.print_report_name, {'object': sched}), expected_base)

        action = sched.with_user(self.user_hr).action_print_schedule_pdf()
        self.assertEqual(action.get('report_name'), 'contractor_site_ops.report_site_staff_schedule')

        pdf_bytes, fmt = report.with_user(self.user_hr).with_context(
            force_report_rendering=True,
        )._render_qweb_pdf(report.id, [sched.id])
        self.assertEqual(fmt, 'pdf')
        self.assertTrue(pdf_bytes.startswith(b'%PDF'))

        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        self.assertGreaterEqual(len(reader.pages), 1)
        width_pt = float(reader.pages[0].mediabox.width)
        self.assertGreaterEqual(width_pt, 360.0)
        self.assertLessEqual(width_pt, 410.0)

        extracted_text = '\n'.join(page.extract_text() or '' for page in reader.pages)
        self.assertIn('Tower A / Site 1', extracted_text)
        self.assertIn(self.emp_perm.name, extracted_text)
        self.assertIn(self.emp_temp.name, extracted_text)
        self.assertIn('Block B - Level 3', extracted_text)
        self.assertIn('9h', extracted_text)
        self.assertIn('8h 30m', extracted_text)

    def test_11_project_ignore_budget_restriction(self):
        """Projects with ignore_budget_restriction=True bypass missing/over-budget hard-stops without approval."""
        legacy_proj = self.env['project.project'].create({
            'name': 'Legacy No-Budget Project',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'ignore_budget_restriction': False,
        })
        Budget = self.env['contractor.project.budget']

        # 1. Without ignore_budget_restriction, missing budget raises UserError
        with self.assertRaises(UserError):
            Budget.check_budget_availability(legacy_proj.id, 'material', 5000.0)

        # 2. Check MR & PO traffic status without flag
        mr = self.env['contractor.material.requisition'].create({
            'project_id': legacy_proj.id,
            'purpose': 'Legacy project material test',
            'required_date': fields.Date.today() + timedelta(days=5),
            'stock_checked': True,
            'line_ids': [(0, 0, {
                'product_id': self.product.id,
                'qty': 10.0,
                'estimated_unit_cost': 500.0,
            })],
        })
        self.assertFalse(mr.budget_healthy)
        self.assertEqual(mr.budget_traffic_status, 'no_budget')

        po = self.env['purchase.order'].create({
            'partner_id': self.vendor.id,
            'project_id': legacy_proj.id,
            'cost_head': 'material',
            'order_line': [(0, 0, {
                'product_id': self.product.id,
                'product_qty': 10.0,
                'price_unit': 500.0,
            })],
        })
        self.assertEqual(po.budget_traffic_status, 'no_budget')

        # 3. Enable ignore_budget_restriction -> bypasses missing budget
        legacy_proj.ignore_budget_restriction = True
        self.assertTrue(Budget.check_budget_availability(legacy_proj.id, 'material', 5000.0))
        mr.invalidate_recordset(['budget_healthy', 'budget_traffic_status'])
        po.invalidate_recordset(['budget_traffic_status'])
        self.assertTrue(mr.budget_healthy)
        self.assertEqual(mr.budget_traffic_status, 'budget_ignored')
        self.assertEqual(po.budget_traffic_status, 'budget_ignored')

        # 4. Also bypasses active budget overrun & negative revision floor without override_approved
        budget = Budget.create({
            'name': 'Legacy Small Budget',
            'project_id': legacy_proj.id,
            'company_id': self.company.id,
            'is_active': True,
            'line_ids': [(0, 0, {
                'block_type': 'material',
                'name': 'Materials',
                'quantity': 1.0,
                'unit_cost': 100.0,
                'planned_amount': 100.0,
            })],
        })
        self.assertFalse(budget.override_approved)
        self.assertTrue(Budget.check_budget_availability(legacy_proj.id, 'material', 5000.0))
        mr.action_submit()
        self.assertEqual(mr.state, 'submitted')

        rev = self.env['contractor.budget.revision'].create({
            'budget_id': budget.id,
            'cost_head': 'material',
            'revision_amount': -500.0,
            'reason': 'Legacy adjustment exceeding small baseline budget.',
        })
        rev.action_submit()
        self.assertEqual(rev.state, 'pm_submitted')
        rev.with_user(self.user_mgr).action_manager_approve()
        self.assertEqual(rev.state, 'manager_approved')

    def test_12_analytic_account_create_related_project(self):
        """Create Related Project creates projects only for analytic accounts without an existing project."""
        plan = self.env['account.analytic.plan'].search([], limit=1)
        if not plan:
            plan = self.env['account.analytic.plan'].create({'name': 'Test Plan'})
        aa_existing = self.env['account.analytic.account'].create({
            'name': 'AA With Existing Project',
            'code': 'JOB-EXIST-01',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'plan_id': plan.id,
        })
        existing_proj = self.env['project.project'].create({
            'name': 'Already Linked Project',
            'account_id': aa_existing.id,
            'company_id': self.company.id,
        })
        aa_new_1 = self.env['account.analytic.account'].create({
            'name': 'AA Needs Project 1',
            'code': 'JOB-NEW-01',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'plan_id': plan.id,
        })
        aa_new_2 = self.env['account.analytic.account'].create({
            'name': 'AA Needs Project 2',
            'company_id': self.company.id,
            'plan_id': plan.id,
        })

        # Multi-record bulk call
        res = (aa_existing | aa_new_1 | aa_new_2).with_user(self.user_pm).action_create_related_project()
        self.assertEqual(res.get('tag'), 'display_notification')
        self.assertEqual(res['params']['type'], 'success')

        # Existing analytic account still linked to original project only
        self.assertEqual(aa_existing.project_ids, existing_proj)
        self.assertEqual(len(aa_new_1.project_ids), 1)
        self.assertEqual(aa_new_1.project_ids.name, 'AA Needs Project 1')
        self.assertEqual(aa_new_1.project_ids.project_code, 'JOB-NEW-01')
        self.assertEqual(aa_new_1.project_ids.partner_id, self.partner)
        self.assertEqual(len(aa_new_2.project_ids), 1)
        self.assertEqual(aa_new_2.project_ids.name, 'AA Needs Project 2')
        self.assertTrue(aa_new_2.project_ids.project_code)

        # Single-record call on already-linked AA returns warning notification
        warn_res = aa_existing.with_user(self.user_pm).action_create_related_project()
        self.assertEqual(warn_res.get('tag'), 'display_notification')
        self.assertEqual(warn_res['params']['type'], 'warning')

        # Single-record call on fresh AA opens the created project form
        aa_single = self.env['account.analytic.account'].create({
            'name': 'AA Single Project',
            'code': 'JOB-SINGLE-01',
            'company_id': self.company.id,
            'plan_id': plan.id,
        })
        open_res = aa_single.with_user(self.user_pm).action_create_related_project()
        self.assertEqual(open_res.get('type'), 'ir.actions.act_window')
        self.assertEqual(open_res.get('res_model'), 'project.project')
        self.assertEqual(open_res.get('res_id'), aa_single.project_ids.id)

        # Unauthorized user cannot invoke
        with self.assertRaises(AccessError):
            aa_single.with_user(self.user_site).action_create_related_project()

    def test_13_multi_project_site_schedule_and_engineer(self):
        """Single schedule manages multiple projects with auto-filled site engineer & separate attendance sheets."""
        eng_a = self._create_role_user('b1_eng_a', ['contractor_core.group_contractor_site_engineer'])
        eng_b = self._create_role_user('b1_eng_b', ['contractor_core.group_contractor_site_engineer'])
        proj_a = self.env['project.project'].create({
            'name': 'Site Alpha',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'user_id': self.user_pm.id,
            'site_engineer_id': eng_a.id,
        })
        proj_b = self.env['project.project'].create({
            'name': 'Site Beta',
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'user_id': self.user_pm.id,
            'site_engineer_id': eng_b.id,
        })
        sched_date = fields.Date.today() + timedelta(days=5)

        sched = self.env['contractor.site.schedule'].with_user(self.user_hr).create({
            'schedule_date': sched_date,
            'line_ids': [
                (0, 0, {'project_id': proj_a.id, 'employee_id': self.emp_perm.id, 'planned_shift_hours': 8.0, 'notes': 'Alpha Zone 1'}),
                (0, 0, {'project_id': proj_b.id, 'employee_id': self.emp_temp.id, 'planned_shift_hours': 9.0, 'notes': 'Beta Zone 2'}),
            ],
        })
        line_a = sched.line_ids.filtered(lambda l: l.project_id == proj_a)
        line_b = sched.line_ids.filtered(lambda l: l.project_id == proj_b)
        self.assertEqual(line_a.site_engineer_id, eng_a)
        self.assertEqual(line_b.site_engineer_id, eng_b)
        self.assertEqual(set(sched.project_ids.ids), {proj_a.id, proj_b.id})

        # Double-booking same employee on another project same date is blocked
        with self.assertRaises(ValidationError):
            self.env['contractor.site.schedule.line'].create({
                'schedule_id': sched.id,
                'project_id': proj_b.id,
                'employee_id': self.emp_perm.id,
                'planned_shift_hours': 8.0,
            })

        # Confirm generates two separate Daily Site Attendance sheets
        confirm_action = sched.with_user(self.user_hr).action_confirm_schedule()
        self.assertEqual(sched.state, 'confirmed')
        self.assertEqual(sched.attendance_count, 2)
        self.assertEqual(confirm_action.get('view_mode'), 'list,form')

        att_a = self.env['contractor.site.attendance'].search([('project_id', '=', proj_a.id), ('attendance_date', '=', sched_date)])
        att_b = self.env['contractor.site.attendance'].search([('project_id', '=', proj_b.id), ('attendance_date', '=', sched_date)])
        self.assertEqual(len(att_a), 1)
        self.assertEqual(len(att_b), 1)
        self.assertEqual(att_a.site_engineer_id, eng_a)
        self.assertEqual(att_b.site_engineer_id, eng_b)
        self.assertEqual(att_a.line_ids.mapped('employee_id'), self.emp_perm)
        self.assertEqual(att_b.line_ids.mapped('employee_id'), self.emp_temp)

        # Standalone attendance crew loader pulls only its own project's scheduled workers
        att_a.line_ids.unlink()
        att_a.action_load_scheduled_or_previous_crew()
        self.assertEqual(att_a.line_ids.mapped('employee_id'), self.emp_perm)

        # Multi-project PDF report renders cleanly with both project names & engineers
        report = self.env.ref('contractor_site_ops.action_report_site_staff_schedule')
        pdf_bytes, fmt = report.with_user(self.user_hr).with_context(force_report_rendering=True)._render_qweb_pdf(report.id, [sched.id])
        self.assertEqual(fmt, 'pdf')
        self.assertTrue(pdf_bytes.startswith(b'%PDF'))
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        extracted = '\n'.join(page.extract_text() or '' for page in reader.pages)
        self.assertIn('Site Alpha', extracted)
        self.assertIn('Site Beta', extracted)
        self.assertIn(eng_a.name, extracted)
        self.assertIn(eng_b.name, extracted)

    def test_13_site_staff_schedule_shift_times_pickup_and_report(self):
        """Schedule lines auto-compute duration from shift_start/shift_end, validate future end, copy offset, and render on PDF."""
        sched_date = fields.Date.today() + timedelta(days=6)
        next_date = sched_date + timedelta(days=1)

        pickup_1 = datetime.combine(sched_date, time(5, 30))
        start_1 = datetime.combine(sched_date, time(6, 30))
        end_1 = datetime.combine(sched_date, time(15, 0))  # 8.5h same-day

        pickup_2 = datetime.combine(sched_date, time(21, 0))
        start_2 = datetime.combine(sched_date, time(22, 0))
        end_2 = datetime.combine(next_date, time(6, 0))  # 8.0h overnight

        sched = self.env['contractor.site.schedule'].with_user(self.user_hr).create({
            'schedule_date': sched_date,
            'line_ids': [
                (0, 0, {
                    'project_id': self.project.id,
                    'employee_id': self.emp_perm.id,
                    'pickup_time': pickup_1,
                    'shift_start': start_1,
                    'shift_end': end_1,
                    'notes': 'Zone Day',
                }),
                (0, 0, {
                    'project_id': self.project.id,
                    'employee_id': self.emp_temp.id,
                    'pickup_time': pickup_2,
                    'shift_start': start_2,
                    'shift_end': end_2,
                    'notes': 'Zone Night',
                }),
            ],
        })
        line_1 = sched.line_ids.filtered(lambda l: l.employee_id == self.emp_perm)
        line_2 = sched.line_ids.filtered(lambda l: l.employee_id == self.emp_temp)
        self.assertAlmostEqual(line_1.planned_shift_hours, 8.5, places=2)
        self.assertAlmostEqual(line_2.planned_shift_hours, 8.0, places=2)
        self.assertAlmostEqual(sched.total_planned_hours, 16.5, places=2)

        # Updating shift_end recalculates planned_shift_hours & total_planned_hours
        line_1.with_user(self.user_hr).write({'shift_end': datetime.combine(sched_date, time(16, 0))})
        self.assertAlmostEqual(line_1.planned_shift_hours, 9.5, places=2)
        self.assertAlmostEqual(sched.total_planned_hours, 17.5, places=2)
        line_1.with_user(self.user_hr).write({'shift_end': end_1})
        self.assertAlmostEqual(line_1.planned_shift_hours, 8.5, places=2)

        # Constraint: shift_end == shift_start raises ValidationError
        with self.assertRaises(ValidationError):
            line_1.with_user(self.user_hr).write({'shift_end': start_1})

        # Constraint: shift_end < shift_start on write raises ValidationError
        with self.assertRaises(ValidationError):
            line_1.with_user(self.user_hr).write({'shift_end': start_1 - timedelta(hours=1)})

        # Constraint: shift_end < shift_start on create raises ValidationError
        bad_date = sched_date + timedelta(days=2)
        with self.assertRaises(ValidationError):
            self.env['contractor.site.schedule'].with_user(self.user_hr).create({
                'schedule_date': bad_date,
                'line_ids': [(0, 0, {
                    'project_id': self.project.id,
                    'employee_id': self.emp_perm.id,
                    'shift_start': datetime.combine(bad_date, time(9, 0)),
                    'shift_end': datetime.combine(bad_date, time(8, 0)),
                })],
            })

        # Constraint: only shift_start without shift_end raises ValidationError
        with self.assertRaises(ValidationError):
            self.env['contractor.site.schedule'].with_user(self.user_hr).create({
                'schedule_date': bad_date,
                'line_ids': [(0, 0, {
                    'project_id': self.project.id,
                    'employee_id': self.emp_perm.id,
                    'shift_start': datetime.combine(bad_date, time(9, 0)),
                })],
            })

        # Constraint: only shift_end without shift_start raises ValidationError
        with self.assertRaises(ValidationError):
            self.env['contractor.site.schedule'].with_user(self.user_hr).create({
                'schedule_date': bad_date,
                'line_ids': [(0, 0, {
                    'project_id': self.project.id,
                    'employee_id': self.emp_perm.id,
                    'shift_end': datetime.combine(bad_date, time(17, 0)),
                })],
            })

        # Render PDF report (with no TZ set so UTC times are deterministic, matching format helpers)
        report = self.env.ref('contractor_site_ops.action_report_site_staff_schedule')
        pdf_bytes, fmt = report.with_user(self.user_hr).with_context(
            force_report_rendering=True,
            tz=False,
        )._render_qweb_pdf(report.id, [sched.id])
        self.assertEqual(fmt, 'pdf')
        self.assertTrue(pdf_bytes.startswith(b'%PDF'))
        reader = pypdf.PdfReader(io.BytesIO(pdf_bytes))
        extracted = '\n'.join(page.extract_text() or '' for page in reader.pages)
        self.assertIn('06:30 AM - 03:00 PM', extracted)
        self.assertIn('8h 30m', extracted)
        self.assertIn('8h', extracted)
        self.assertIn('Bus Pickup: 05:30 AM', extracted)
        self.assertIn('Bus Pickup: 09:00 PM', extracted)
        self.assertIn(start_2.strftime('%d %b %I:%M %p'), extracted)
        self.assertIn(end_2.strftime('%d %b %I:%M %p'), extracted)

        # Copy previous schedule shifts datetimes by date offset and preserves computed duration
        copy_date = sched_date + timedelta(days=3)
        offset = timedelta(days=3)
        sched_copy = self.env['contractor.site.schedule'].with_user(self.user_hr).create({
            'schedule_date': copy_date,
        })
        sched_copy.with_user(self.user_hr).action_copy_previous_schedule()
        copy_line_1 = sched_copy.line_ids.filtered(lambda l: l.employee_id == self.emp_perm)
        copy_line_2 = sched_copy.line_ids.filtered(lambda l: l.employee_id == self.emp_temp)
        self.assertEqual(copy_line_1.shift_start, start_1 + offset)
        self.assertEqual(copy_line_1.shift_end, end_1 + offset)
        self.assertEqual(copy_line_1.pickup_time, pickup_1 + offset)
        self.assertAlmostEqual(copy_line_1.planned_shift_hours, 8.5, places=2)
        self.assertEqual(copy_line_2.shift_start, start_2 + offset)
        self.assertEqual(copy_line_2.shift_end, end_2 + offset)
        self.assertEqual(copy_line_2.pickup_time, pickup_2 + offset)
        self.assertAlmostEqual(copy_line_2.planned_shift_hours, 8.0, places=2)

        # Confirm schedule transfers computed planned_shift_hours to generated attendance sheet
        sched.with_user(self.user_hr).action_confirm_schedule()
        att = sched.attendance_id
        self.assertTrue(att)
        att_line_1 = att.line_ids.filtered(lambda l: l.employee_id == self.emp_perm)
        att_line_2 = att.line_ids.filtered(lambda l: l.employee_id == self.emp_temp)
        self.assertAlmostEqual(att_line_1.scheduled_hours, 8.5, places=2)
        self.assertAlmostEqual(att_line_1.regular_hours, 8.5, places=2)
        self.assertAlmostEqual(att_line_2.scheduled_hours, 8.0, places=2)
        self.assertAlmostEqual(att_line_2.regular_hours, 8.0, places=2)
