# -*- coding: utf-8 -*-
from datetime import timedelta
from odoo import fields
from odoo.exceptions import AccessError, UserError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestRetentionWorkflow(TransactionCase):
    """End-to-end test suite for Contractor Retention accounting, caps, TOC sync, split releases, back-charges & reports."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.acc_ar = cls.env['account.account'].create({
            'name': 'Test Trade AR',
            'code': '121991',
            'account_type': 'asset_receivable',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_ap = cls.env['account.account'].create({
            'name': 'Test Trade AP',
            'code': '211991',
            'account_type': 'liability_payable',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_ret_ar = cls.env['account.account'].create({
            'name': 'Test Client Retention Receivable',
            'code': '122991',
            'account_type': 'asset_current',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_ret_ap = cls.env['account.account'].create({
            'name': 'Test Subcontractor Retention Payable',
            'code': '212991',
            'account_type': 'liability_current',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_income = cls.env['account.account'].create({
            'name': 'Test Contracting Revenue',
            'code': '400991',
            'account_type': 'income',
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_expense = cls.env['account.account'].create({
            'name': 'Test Subcontractor Expense',
            'code': '500991',
            'account_type': 'expense_direct_cost',
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_backcharge = cls.env['account.account'].create({
            'name': 'Test Defect Backcharge Recovery',
            'code': '410991',
            'account_type': 'income_other',
            'company_ids': [(4, cls.company.id)],
        })

        cls.company.write({
            'default_client_retention_account_id': cls.acc_ret_ar.id,
            'default_subcontractor_retention_account_id': cls.acc_ret_ap.id,
            'default_retention_backcharge_account_id': cls.acc_backcharge.id,
            'default_retention_pct': 10.0,
            'default_dlp_days': 365,
        })

        cls.sale_journal = cls.env['account.journal'].search([
            ('type', '=', 'sale'), ('company_id', '=', cls.company.id),
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'Test Sales Journal', 'code': 'TSJ', 'type': 'sale', 'company_id': cls.company.id,
        })
        cls.purchase_journal = cls.env['account.journal'].search([
            ('type', '=', 'purchase'), ('company_id', '=', cls.company.id),
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'Test Purchase Journal', 'code': 'TPJ', 'type': 'purchase', 'company_id': cls.company.id,
        })
        cls.misc_journal = cls.env['account.journal'].search([
            ('type', '=', 'general'), ('company_id', '=', cls.company.id),
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'Test General Journal', 'code': 'TMJ', 'type': 'general', 'company_id': cls.company.id,
        })

        cls.client = cls.env['res.partner'].create({
            'name': 'Retention Test Client WLL',
            'ref': 'CUST-RET-01',
            'is_company': True,
            'property_account_receivable_id': cls.acc_ar.id,
        })
        cls.subcon = cls.env['res.partner'].create({
            'name': 'Retention Test Subcontractor WLL',
            'is_company': True,
            'supplier_rank': 1,
            'property_account_payable_id': cls.acc_ap.id,
        })

        cls.user_pm = cls._create_role_user('ret_pm', ['contractor_core.group_contractor_project_manager'])
        cls.user_mgr = cls._create_role_user('ret_mgr', ['contractor_core.group_contractor_manager'])
        cls.user_md = cls._create_role_user('ret_md', ['contractor_core.group_contractor_md'])
        cls.user_sacc = cls._create_role_user(
            'ret_sacc',
            ['contractor_core.group_contractor_senior_accountant', 'account.group_account_invoice'],
        )

        cls.project = cls.env['project.project'].create({
            'name': 'Retention Test Tower Project',
            'partner_id': cls.client.id,
            'company_id': cls.company.id,
            'user_id': cls.user_pm.id,
            'baseline_contract_value': 200000.0,
            'retention_pct': 10.0,
            'retention_cap_pct': 7.5,  # Cap = 15,000.00
            'dlp_duration_days': 365,
        })

    @classmethod
    def _create_role_user(cls, login, group_xmlids):
        group_ids = [cls.env.ref('base.group_user').id]
        for xmlid in group_xmlids:
            grp = cls.env.ref(xmlid, raise_if_not_found=False)
            if grp:
                group_ids.append(grp.id)
        return cls.env['res.users'].with_context(no_reset_password=True).create({
            'name': f'User {login}',
            'login': login,
            'email': f'{login}@example.com',
            'company_id': cls.company.id,
            'company_ids': [(6, 0, [cls.company.id])],
            'group_ids': [(6, 0, group_ids)],
        })

    def test_01_distinct_account_validation(self):
        """Posting retention without distinct retention GL account raises clear UserError."""
        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ar.id,  # invalid: same as trade AR
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC #1',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 50000.0,
            })],
        })
        with self.assertRaises(UserError):
            inv.action_post()

    def test_02_client_retention_reconcile_cap_toc_partial_and_final_release(self):
        """Client AR auto-reconciliation, retention cap, TOC bulk sync, 50% TOC commercial claim, snag gate & final release."""
        # 1. IPC #1: 100,000 -> 10% = 10,000 withheld; Trade AR residual must become 90,000 immediately
        inv1 = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC #1 Civil Works',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 100000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        self.assertEqual(inv1.retention_amount, 10000.0)
        self.assertEqual(inv1.net_payable_after_retention, 90000.0)
        inv1.action_post()

        self.assertAlmostEqual(inv1.amount_residual, 90000.0, places=2)
        reg1 = inv1.retention_register_id
        self.assertTrue(reg1 and reg1.withholding_move_id)
        self.assertEqual(reg1.remaining_amount, 10000.0)

        # 2. IPC #2: 100,000 -> raw 10% = 10,000, but 7.5% cap on 200k = 15,000 -> capped at 5,000!
        inv2 = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC #2 MEP Works',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 100000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        self.assertEqual(inv2.retention_cap_remaining, 5000.0)
        self.assertEqual(inv2.retention_amount, 5000.0)
        self.assertEqual(inv2.net_payable_after_retention, 95000.0)
        inv2.action_post()
        self.assertAlmostEqual(inv2.amount_residual, 95000.0, places=2)
        self.assertAlmostEqual(self.project.client_retention_held_amount, 15000.0, places=2)

        # 3. Project TOC Date bulk sync
        toc_dt = fields.Date.today() - timedelta(days=10)
        self.project.toc_date = toc_dt
        self.project.action_apply_toc_date_to_retentions()
        self.assertEqual(reg1.dlp_start_date, toc_dt)
        self.assertEqual(reg1.dlp_expiry_date, toc_dt + timedelta(days=365))

        # 4. 50% TOC Partial Release via Wizard generating formal Commercial Release Claim Invoice (no revenue double-count)
        wiz = self.env['contractor.retention.release.wizard'].with_user(self.user_mgr).create({
            'retention_id': reg1.id,
            'release_type': 'toc_partial',
            'release_amount': 5000.0,
            'create_commercial_invoice': True,
            'notes': '50% TOC Release',
        })
        wiz.action_confirm_release()
        self.assertEqual(reg1.state, 'partially_released')
        self.assertEqual(reg1.released_amount, 5000.0)
        self.assertEqual(reg1.remaining_amount, 5000.0)
        claim_inv = reg1.release_line_ids[:1].claim_invoice_id
        self.assertTrue(claim_inv and claim_inv.is_retention_release_move)
        # Ensure claim invoice credited Retention AR, NOT Income account
        self.assertEqual(claim_inv.invoice_line_ids[0].account_id, self.acc_ret_ar)

        # 5. Final release blocked before PM snag clearance
        with self.assertRaises(UserError):
            reg1.with_user(self.user_sacc).action_release_retention()

        # 6. PM certifies snags, Manager approves, Senior Accountant posts final 5,000 release
        reg1.snag_notes = 'All final handover snag items verified and signed off.'
        reg1.with_user(self.user_pm).action_confirm_snags_rectified()
        reg1.with_user(self.user_mgr).action_approve_retention_release()
        reg1.with_user(self.user_sacc).action_release_retention()
        self.assertEqual(reg1.state, 'released')
        self.assertEqual(reg1.remaining_amount, 0.0)

        # 7. Verify SQL GL Reconciliation Report balances to 0.00 variance
        if 'contractor.report.retention.gl.reconciliation' in self.env:
            gl_rows = self.env['contractor.report.retention.gl.reconciliation'].search([
                ('project_id', '=', self.project.id),
            ])
            self.assertTrue(gl_rows)
            for row in gl_rows:
                self.assertAlmostEqual(row.variance_amount, 0.0, places=2)
                self.assertTrue(row.is_reconciled)

        # 8. Verify Invoice & Retention Claim Statement QWeb HTML rendering + exact retention/due amounts
        inv_html, _ = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', [inv1.id])
        inv_text = inv_html.decode('utf-8') if isinstance(inv_html, bytes) else str(inv_html)
        self.assertIn('Gross Certified Total', inv_text)
        self.assertIn('Less: Retention Withheld', inv_text)
        self.assertIn('10,000.00', inv_text)
        self.assertIn('Net Payable / Due After Retention', inv_text)
        self.assertIn('90,000.00', inv_text)
        self.assertIn('Amount In Words', inv_text)
        self.assertIn('(Net Payable)', inv_text)

        # 8b. Apply a partial payment against inv1 (10,000) -> residual becomes 80,000 and PDF shows balance due
        bank_acc = self.env['account.account'].create({
            'name': 'Test Bank Clearing',
            'code': '101991',
            'account_type': 'asset_cash',
            'company_ids': [(4, self.company.id)],
        })
        pay_je = self.env['account.move'].create({
            'journal_id': self.misc_journal.id,
            'company_id': self.company.id,
            'date': fields.Date.today(),
            'move_type': 'entry',
            'line_ids': [
                (0, 0, {'name': 'Partial Receipt', 'account_id': bank_acc.id, 'debit': 10000.0, 'credit': 0.0, 'partner_id': self.client.id}),
                (0, 0, {'name': 'AR Settlement', 'account_id': self.acc_ar.id, 'debit': 0.0, 'credit': 10000.0, 'partner_id': self.client.id}),
            ],
        })
        pay_je.action_post()
        self.env['contractor.retention.register']._reconcile_account_lines(inv1, pay_je, self.acc_ar, self.client)
        self.assertAlmostEqual(inv1.amount_residual, 80000.0, places=2)

        inv_paid_html, _ = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', [inv1.id])
        inv_paid_text = inv_paid_html.decode('utf-8') if isinstance(inv_paid_html, bytes) else str(inv_paid_html)
        self.assertIn('Less: Payments / Credits Applied', inv_paid_text)
        self.assertIn('Remaining Balance Due', inv_paid_text)
        self.assertIn('80,000.00', inv_paid_text)
        self.assertIn('(Balance Due)', inv_paid_text)

        ret_html, _ = self.env['ir.actions.report']._render_qweb_html('contractor_finance.action_report_retention_statement', [reg1.id])
        ret_text = ret_html.decode('utf-8') if isinstance(ret_html, bytes) else str(ret_html)
        self.assertIn('CLIENT RETENTION RELEASE CLAIM', ret_text)
        self.assertIn('50% TOC Release', ret_text)

    def test_03_subcontractor_backcharge_and_credit_note_reversal(self):
        """Subcontractor AP split + defect back-charge deduction + credit note proportional reversal & draft reset."""
        bill = self.env['account.move'].create({
            'move_type': 'in_invoice',
            'partner_id': self.subcon.id,
            'journal_id': self.purchase_journal.id,
            'project_id': self.project.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ap.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Subcon MEP Install',
                'account_id': self.acc_expense.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 40000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        bill.action_post()
        self.assertAlmostEqual(bill.amount_residual, 36000.0, places=2)
        sub_reg = bill.retention_register_id
        self.assertEqual(sub_reg.retention_type, 'subcontractor_payable')
        self.assertEqual(self.project.subcontractor_retention_held_amount, 4000.0)

        # Manager deducts 1,500 defect back-charge
        bc_wiz = self.env['contractor.retention.backcharge.wizard'].with_user(self.user_mgr).create({
            'retention_id': sub_reg.id,
            'backcharge_amount': 1500.0,
            'offset_account_id': self.acc_backcharge.id,
            'reason': 'Rectification of damaged chilled water valve by Maxwell crew.',
        })
        bc_wiz.action_confirm_backcharge()
        self.assertEqual(sub_reg.backcharge_amount, 1500.0)
        self.assertEqual(sub_reg.remaining_amount, 2500.0)

        # Attempting to reset bill with active back-charge must be blocked
        with self.assertRaises(UserError):
            bill.button_draft()

        # Test Credit Note reversal on a fresh client invoice & draft reset on another
        inv_rev = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Reversible IPC',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 20000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        # Reset cap on project so full 2,000 applies
        self.project.retention_cap_pct = 0.0
        inv_rev.action_post()
        rev_reg = inv_rev.retention_register_id
        self.assertEqual(rev_reg.remaining_amount, 2000.0)

        # Partial Credit Note for 5,000 -> reverses 500 retention
        cn = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'reversed_entry_id': inv_rev.id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [(0, 0, {
                'name': 'Partial Credit',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 5000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        cn.action_post()
        self.assertEqual(rev_reg.reversed_amount, 500.0)
        self.assertEqual(rev_reg.remaining_amount, 1500.0)

        # Full draft reset on another clean invoice cancels its register & split JE
        inv_draft = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'invoice_line_ids': [(0, 0, {
                'name': 'Draft Reset Test',
                'account_id': self.acc_income.id,
                'project_id': self.project.id,
                'quantity': 1.0,
                'price_unit': 10000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        inv_draft.action_post()
        draft_reg = inv_draft.retention_register_id
        inv_draft.button_draft()
        self.assertEqual(draft_reg.state, 'cancelled')
        self.assertFalse(inv_draft.retention_register_id)
