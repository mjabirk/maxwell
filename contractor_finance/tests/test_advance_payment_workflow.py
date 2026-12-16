# -*- coding: utf-8 -*-
from odoo import fields
from odoo.exceptions import UserError, ValidationError
from odoo.tests import Form
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestAdvancePaymentWorkflow(TransactionCase):
    """End-to-end test suite for Customer Advance Payment recording, recovery/allocation, retention integration, and PDF reports."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.acc_ar = cls.env['account.account'].create({
            'name': 'Advance Test Trade AR',
            'code': '121881',
            'account_type': 'asset_receivable',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_ret_ar = cls.env['account.account'].create({
            'name': 'Advance Test Client Retention AR',
            'code': '122881',
            'account_type': 'asset_current',
            'reconcile': True,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_unearned = cls.env['account.account'].create({
            'name': 'Customer Advances / Unearned Revenue',
            'code': '218881',
            'account_type': 'liability_current',
            'reconcile': False,
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_income = cls.env['account.account'].create({
            'name': 'Advance Test Contracting Revenue',
            'code': '400881',
            'account_type': 'income',
            'company_ids': [(4, cls.company.id)],
        })
        cls.acc_bank = cls.env['account.account'].create({
            'name': 'Advance Test Bank',
            'code': '101881',
            'account_type': 'asset_cash',
            'company_ids': [(4, cls.company.id)],
        })

        cls.sale_journal = cls.env['account.journal'].search([
            ('type', '=', 'sale'), ('company_id', '=', cls.company.id),
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'Adv Test Sales Journal', 'code': 'ATSJ', 'type': 'sale', 'company_id': cls.company.id,
        })
        cls.misc_journal = cls.env['account.journal'].search([
            ('type', '=', 'general'), ('company_id', '=', cls.company.id),
        ], limit=1) or cls.env['account.journal'].create({
            'name': 'Adv Test General Journal', 'code': 'ATMJ', 'type': 'general', 'company_id': cls.company.id,
        })

        cls.adv_categ = cls.env['product.category'].create({
            'name': 'Advance Payment Category',
        })
        cls.adv_product = cls.env['product.product'].create({
            'name': 'Customer Mobilization Advance',
            'type': 'service',
            'sale_ok': True,
            'purchase_ok': False,
            'categ_id': cls.adv_categ.id,
            'property_account_income_id': cls.acc_unearned.id,
            'taxes_id': [(5, 0, 0)],
        })

        cls.company.write({
            'advance_payment_product_id': cls.adv_product.id,
            'advance_only_paid': True,
            'default_client_retention_account_id': cls.acc_ret_ar.id,
            'default_retention_pct': 10.0,
        })

        cls.client_a = cls.env['res.partner'].create({
            'name': 'Advance Client Alpha WLL',
            'ref': 'CUST-ADV-A',
            'is_company': True,
            'property_account_receivable_id': cls.acc_ar.id,
        })
        cls.client_b = cls.env['res.partner'].create({
            'name': 'Advance Client Beta WLL',
            'ref': 'CUST-ADV-B',
            'is_company': True,
            'property_account_receivable_id': cls.acc_ar.id,
        })

        cls.project_a = cls.env['project.project'].create({
            'name': 'Advance Tower Project A',
            'partner_id': cls.client_a.id,
            'company_id': cls.company.id,
            'baseline_contract_value': 500000.0,
            'retention_pct': 10.0,
        })
        cls.project_b = cls.env['project.project'].create({
            'name': 'Advance Villa Project B',
            'partner_id': cls.client_a.id,
            'company_id': cls.company.id,
            'baseline_contract_value': 300000.0,
            'retention_pct': 10.0,
        })

    def _pay_invoice(self, invoice, amount):
        """Post a bank receipt journal entry and reconcile it against the invoice receivable line."""
        pay_je = self.env['account.move'].create({
            'journal_id': self.misc_journal.id,
            'company_id': self.company.id,
            'date': fields.Date.today(),
            'move_type': 'entry',
            'project_id': invoice.project_id.id,
            'line_ids': [
                (0, 0, {
                    'name': f'Cash Receipt {invoice.name}',
                    'account_id': self.acc_bank.id,
                    'debit': amount,
                    'credit': 0.0,
                    'partner_id': invoice.partner_id.id,
                    'project_id': invoice.project_id.id,
                }),
                (0, 0, {
                    'name': f'AR Settlement {invoice.name}',
                    'account_id': self.acc_ar.id,
                    'debit': 0.0,
                    'credit': amount,
                    'partner_id': invoice.partner_id.id,
                    'project_id': invoice.project_id.id,
                }),
            ],
        })
        pay_je.action_post()
        self.env['contractor.retention.register']._reconcile_account_lines(
            invoice, pay_je, self.acc_ar, invoice.partner_id
        )
        return pay_je

    def _create_posted_advance_invoice(self, amount, project=None, partner=None, paid_amount=0.0):
        project = project or self.project_a
        partner = partner or self.client_a
        adv_inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': partner.id,
            'journal_id': self.sale_journal.id,
            'project_id': project.id,
            'invoice_date': fields.Date.today(),
            'is_advance_invoice': True,
        })
        adv_inv.invoice_line_ids[0].write({
            'price_unit': amount,
            'tax_ids': [(5, 0, 0)],
        })
        adv_inv.action_post()
        if paid_amount > 0:
            self._pay_invoice(adv_inv, paid_amount)
        return adv_inv

    def test_01_settings_validation_auto_line_and_mutual_exclusivity(self):
        """Ticking is_advance_invoice auto-populates Advance Product + Unearned Revenue once and enforces exclusivity."""
        # Missing product in settings raises clear UserError
        self.company.advance_payment_product_id = False
        with self.assertRaises(UserError):
            self.env['account.move'].create({
                'move_type': 'out_invoice',
                'partner_id': self.client_a.id,
                'journal_id': self.sale_journal.id,
                'project_id': self.project_a.id,
                'is_advance_invoice': True,
            })

        # Product without income account (and category without income account) raises UserError
        no_acc_categ = self.env['product.category'].create({
            'name': 'No Account Category',
            'property_account_income_categ_id': False,
        })
        no_acc_prod = self.env['product.product'].create({
            'name': 'Unconfigured Advance Product',
            'type': 'service',
            'sale_ok': True,
            'categ_id': no_acc_categ.id,
            'property_account_income_id': False,
        })
        self.company.advance_payment_product_id = no_acc_prod.id
        with self.assertRaises(UserError):
            self.env['account.move'].create({
                'move_type': 'out_invoice',
                'partner_id': self.client_a.id,
                'journal_id': self.sale_journal.id,
                'project_id': self.project_a.id,
                'is_advance_invoice': True,
            })

        # Restore configured advance product and verify UI Form onchange auto-population without duplication
        self.company.advance_payment_product_id = self.adv_product.id
        with Form(self.env['account.move'].with_context(default_move_type='out_invoice')) as inv_form:
            inv_form.partner_id = self.client_a
            inv_form.project_id = self.project_a
            inv_form.is_advance_invoice = True
            self.assertEqual(len(inv_form.invoice_line_ids), 1)
            with inv_form.invoice_line_ids.edit(0) as line:
                line.price_unit = 5000.0
            inv_saved = inv_form.save()

        self.assertEqual(len(inv_saved.invoice_line_ids), 1)
        self.assertEqual(inv_saved.invoice_line_ids[0].product_id, self.adv_product)
        self.assertEqual(inv_saved.invoice_line_ids[0].quantity, 1.0)
        self.assertEqual(inv_saved.invoice_line_ids[0].account_id, self.acc_unearned)

        # Updating project on draft advance invoice must not duplicate the advance line
        inv_saved.write({'project_id': self.project_b.id})
        self.assertEqual(len(inv_saved.invoice_line_ids), 1)

        # Mutual exclusivity constraints
        with self.assertRaises(ValidationError):
            inv_saved.write({'allocate_advance': True})
        with self.assertRaises(ValidationError):
            inv_saved.write({'has_retention': True})

    def test_02_remaining_advance_paid_vs_posted_and_scoping(self):
        """remaining_advance_amount respects advance_only_paid toggle, credit notes, and partner/project scoping."""
        adv_inv = self._create_posted_advance_invoice(50000.0, paid_amount=0.0)

        probe_a = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        probe_other_proj = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_b.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        probe_other_partner = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_b.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })

        # Unpaid advance invoice -> 0 when advance_only_paid=True
        self.company.advance_only_paid = True
        probe_a._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_a.remaining_advance_amount, 0.0, places=2)

        # Switching advance_only_paid=False -> full posted amount available
        self.company.advance_only_paid = False
        probe_a._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_a.remaining_advance_amount, 50000.0, places=2)

        # Different project or different partner must see 0.0
        probe_other_proj._compute_remaining_advance_amount()
        probe_other_partner._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_other_proj.remaining_advance_amount, 0.0, places=2)
        self.assertAlmostEqual(probe_other_partner.remaining_advance_amount, 0.0, places=2)

        # Switch back to advance_only_paid=True and pay 30,000 of 50,000
        self.company.advance_only_paid = True
        self._pay_invoice(adv_inv, 30000.0)
        probe_a._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_a.remaining_advance_amount, 30000.0, places=2)

        # A credit note against the remaining unpaid 20,000 must NOT inflate paid advance
        adv_cn = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'reversed_entry_id': adv_inv.id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [(0, 0, {
                'product_id': self.adv_product.id,
                'name': 'Cancel Unpaid Portion',
                'account_id': self.acc_unearned.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 20000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        adv_cn.action_post()
        self.env['contractor.retention.register']._reconcile_account_lines(
            adv_inv, adv_cn, self.acc_ar, self.client_a
        )
        probe_a._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_a.remaining_advance_amount, 30000.0, places=2)

    def test_03_allocate_by_percent_and_fixed_amount_with_balanced_je(self):
        """Percentage and fixed-amount advance allocations post balanced JEs and update amount_residual accurately."""
        self._create_posted_advance_invoice(30000.0, paid_amount=30000.0)

        # 1. Percentage allocation: 50% of 30,000 total advance collected = 15,000 (independent of invoice amount)
        inv1 = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'invoice_date': fields.Date.today(),
            'allocate_advance': True,
            'advance_allocation_type': 'percent',
            'advance_allocation_percent': 50.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC #1 Civil Works',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 100000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        self.assertAlmostEqual(inv1.total_advance_collected, 30000.0, places=2)
        self.assertAlmostEqual(inv1.remaining_advance_amount, 30000.0, places=2)
        self.assertAlmostEqual(inv1.advance_allocation_amount, 15000.0, places=2)

        # Changing draft invoice line price must NOT change advance_allocation_amount (percentage is based on collected advance)
        inv1.invoice_line_ids[0].price_unit = 120000.0
        self.assertAlmostEqual(inv1.advance_allocation_amount, 15000.0, places=2)
        inv1.invoice_line_ids[0].price_unit = 100000.0

        inv1.action_post()

        self.assertAlmostEqual(inv1.amount_residual, 85000.0, places=2)
        self.assertAlmostEqual(inv1.amount_untaxed, 100000.0, places=2)
        rec_je1 = inv1.advance_recovery_move_id
        self.assertTrue(rec_je1 and rec_je1.state == 'posted')
        unearned_line = rec_je1.line_ids.filtered(lambda l: l.account_id == self.acc_unearned)
        ar_line = rec_je1.line_ids.filtered(lambda l: l.account_id == self.acc_ar)
        self.assertAlmostEqual(unearned_line.debit, 15000.0, places=2)
        self.assertAlmostEqual(ar_line.credit, 15000.0, places=2)

        # 2. Fixed amount allocation: 15,000 on 50,000 invoice (syncs effective % to 50.0% of 30,000 collected advance)
        inv2 = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'invoice_date': fields.Date.today(),
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 15000.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC #2 MEP Works',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 50000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        self.assertAlmostEqual(inv2.remaining_advance_amount, 15000.0, places=2)
        self.assertAlmostEqual(inv2.advance_allocation_percent, 50.0, places=2)
        inv2.action_post()
        self.assertAlmostEqual(inv2.amount_residual, 35000.0, places=2)
        next_probe = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        next_probe._compute_remaining_advance_amount()
        self.assertAlmostEqual(next_probe.remaining_advance_amount, 0.0, places=2)

    def test_04_combined_retention_and_advance_and_pdf_report(self):
        """Combined Retention + Advance Allocation produces exact net residual and renders complete PDF summary."""
        self._create_posted_advance_invoice(50000.0, paid_amount=50000.0)

        inv = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'invoice_date': fields.Date.today(),
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'allocate_advance': True,
            'advance_allocation_type': 'percent',
            'advance_allocation_percent': 40.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'IPC Combined Deductions',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 100000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        self.assertAlmostEqual(inv.retention_amount, 10000.0, places=2)
        self.assertAlmostEqual(inv.advance_allocation_amount, 20000.0, places=2)
        self.assertAlmostEqual(inv.net_payable_after_deductions, 70000.0, places=2)
        inv.action_post()

        self.assertAlmostEqual(inv.amount_residual, 70000.0, places=2)
        self.assertTrue(inv.retention_register_id)
        self.assertTrue(inv.advance_recovery_move_id)
        next_probe = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        next_probe._compute_remaining_advance_amount()
        self.assertAlmostEqual(next_probe.remaining_advance_amount, 30000.0, places=2)

        html_bytes, _ = self.env['ir.actions.report']._render_qweb_html('account.account_invoices', [inv.id])
        html_text = html_bytes.decode('utf-8') if isinstance(html_bytes, bytes) else str(html_bytes)
        self.assertIn('Gross Certified Total', html_text)
        self.assertIn('Less: Retention Withheld', html_text)
        self.assertIn('10,000.00', html_text)
        self.assertIn('Less: Advance Payment Allocated', html_text)
        self.assertIn('<span>40.00</span>%', html_text)
        self.assertIn('20,000.00', html_text)
        self.assertIn('Net Amount Due / Payable', html_text)
        self.assertIn('70,000.00', html_text)
        self.assertIn('Remaining Unallocated Advance Balance', html_text)
        self.assertIn('30,000.00', html_text)

    def test_05_blocking_overallocation_and_consumed_advance_cancellation(self):
        """Over-allocation, zero allocation, and reset/cancel of consumed advance invoices are blocked."""
        adv_inv = self._create_posted_advance_invoice(20000.0, paid_amount=20000.0)

        # 1. Zero allocation blocked on post
        inv_zero = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 0.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'Zero Alloc',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 10000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        with self.assertRaises(UserError):
            inv_zero.action_post()

        # 2. Exceeding remaining_advance_amount blocked
        inv_over_pool = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 25000.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'Over Pool',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 50000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        with self.assertRaises(UserError):
            inv_over_pool.action_post()

        # 3. Exceeding invoice payable after retention blocked
        inv_over_net = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'has_retention': True,
            'retention_pct': 10.0,
            'retention_account_id': self.acc_ret_ar.id,
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 9500.0,  # 10,000 - 1,000 retention = 9,000 max
            'invoice_line_ids': [(0, 0, {
                'name': 'Over Net',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 10000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        with self.assertRaises(UserError):
            inv_over_net.action_post()

        # 4. Consume 15,000 of the 20,000 advance -> advance invoice reset/cancel must be blocked
        inv_valid = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 15000.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'Consume 15k',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 30000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        inv_valid.action_post()

        with self.assertRaises(UserError):
            adv_inv.button_draft()
        with self.assertRaises(UserError):
            adv_inv.button_cancel()

    def test_06_restore_advance_on_reset_draft_and_credit_note(self):
        """Resetting to draft and posting credit notes reverse recovery JEs and restore remaining_advance_amount."""
        adv_inv = self._create_posted_advance_invoice(40000.0, paid_amount=40000.0)

        inv1 = self.env['account.move'].create({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'invoice_date': fields.Date.today(),
            'allocate_advance': True,
            'advance_allocation_type': 'amount',
            'advance_allocation_amount': 25000.0,
            'invoice_line_ids': [(0, 0, {
                'name': 'Progress Bill 1',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 50000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        inv1.action_post()
        probe = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        probe._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe.remaining_advance_amount, 15000.0, places=2)

        # Partial Credit Note for 20,000 (40% of 50,000) -> restores 40% of 25,000 = 10,000
        cn = self.env['account.move'].create({
            'move_type': 'out_refund',
            'partner_id': self.client_a.id,
            'journal_id': self.sale_journal.id,
            'project_id': self.project_a.id,
            'reversed_entry_id': inv1.id,
            'invoice_date': fields.Date.today(),
            'invoice_line_ids': [(0, 0, {
                'name': 'Partial Credit Reversal',
                'account_id': self.acc_income.id,
                'project_id': self.project_a.id,
                'quantity': 1.0,
                'price_unit': 20000.0,
                'tax_ids': [(5, 0, 0)],
            })],
        })
        cn.action_post()
        self.assertTrue(cn.allocate_advance)
        self.assertAlmostEqual(cn.advance_allocation_amount, 10000.0, places=2)
        self.assertTrue(cn.advance_recovery_move_id and cn.advance_recovery_move_id.state == 'posted')
        probe._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe.remaining_advance_amount, 25000.0, places=2)

        # Resetting cn and inv1 to draft reverses all recovery JEs and restores full 40,000
        cn.button_draft()
        cn.button_cancel()
        inv1.button_draft()
        inv1.button_cancel()

        probe_restored = self.env['account.move'].new({
            'move_type': 'out_invoice',
            'partner_id': self.client_a.id,
            'project_id': self.project_a.id,
            'company_id': self.company.id,
            'currency_id': self.company.currency_id.id,
        })
        probe_restored._compute_remaining_advance_amount()
        self.assertAlmostEqual(probe_restored.remaining_advance_amount, 40000.0, places=2)

        # Now that no posted allocations remain, advance invoice can be reset to draft cleanly
        adv_inv.line_ids.remove_move_reconcile()
        adv_inv.button_draft()
        self.assertEqual(adv_inv.state, 'draft')
