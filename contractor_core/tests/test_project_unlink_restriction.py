# -*- coding: utf-8 -*-
from odoo.exceptions import UserError
from odoo.tests.common import TransactionCase, tagged


@tagged('post_install', '-at_install')
class TestProjectUnlinkRestriction(TransactionCase):
    """Verify projects generated from Sales Orders or linked to any record cannot be deleted."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env.company
        cls.partner = cls.env['res.partner'].create({
            'name': 'Project Unlink Test Client',
            'is_company': True,
        })

    def _create_project(self, name='Test Project'):
        return self.env['project.project'].create({
            'name': name,
            'partner_id': self.partner.id,
            'company_id': self.company.id,
        })

    def test_01_unlink_standalone_empty_project_allowed(self):
        """A brand-new standalone project with no SO or linked records can be deleted."""
        project = self._create_project('Standalone Empty Project')
        project_id = project.id
        project.unlink()
        self.assertFalse(self.env['project.project'].browse(project_id).exists())

    def test_02_unlink_blocked_when_linked_to_sale_order(self):
        """Projects linked to or generated from a Sales Order cannot be deleted (even via sudo)."""
        project = self._create_project('SO Generated Project')
        sale_order = self.env['sale.order'].create({
            'partner_id': self.partner.id,
            'company_id': self.company.id,
            'project_id': project.id,
        })
        self.assertEqual(sale_order.project_id, project)

        with self.assertRaises(UserError) as ctx:
            project.unlink()
        self.assertIn('Sales Order', str(ctx.exception))
        self.assertTrue(project.exists())

        with self.assertRaises(UserError) as ctx_sudo:
            project.sudo().unlink()
        self.assertIn('Sales Order', str(ctx_sudo.exception))
        self.assertTrue(project.exists())

    def test_03_unlink_blocked_when_linked_to_task_and_archived_task(self):
        """Projects with active or archived tasks cannot be deleted, and tasks are not wiped."""
        project = self._create_project('Project With Tasks')
        task = self.env['project.task'].create({
            'name': 'Site Mobilization Task',
            'project_id': project.id,
        })

        with self.assertRaises(UserError):
            project.unlink()
        self.assertTrue(project.exists())
        self.assertTrue(task.exists())

        # Archiving the task must still block project deletion
        task.active = False
        with self.assertRaises(UserError):
            project.unlink()
        self.assertTrue(project.exists())
        self.assertTrue(task.with_context(active_test=False).exists())

    def test_04_unlink_blocked_when_linked_to_contractor_or_purchase_record(self):
        """Projects linked to a Contractor Master Budget or Purchase Order cannot be deleted."""
        project = self._create_project('Project With Budget Or PO')

        if 'contractor.project.budget' in self.env:
            self.env['contractor.project.budget'].create({
                'name': 'Linked Master Budget',
                'project_id': project.id,
            })
            expected_model = self.env['contractor.project.budget']._description or 'contractor.project.budget'
        else:
            vendor = self.env['res.partner'].create({
                'name': 'Test Vendor',
                'is_company': True,
                'supplier_rank': 1,
            })
            self.env['purchase.order'].create({
                'partner_id': vendor.id,
                'company_id': self.company.id,
                'project_id': project.id,
            })
            expected_model = self.env['purchase.order']._description or 'purchase.order'

        with self.assertRaises(UserError) as ctx:
            project.unlink()
        self.assertIn(expected_model, str(ctx.exception))
        self.assertTrue(project.exists())

    def test_05_unlink_blocked_when_analytic_entries_exist(self):
        """Projects with analytic items on their linked analytic account cannot be deleted."""
        project = self._create_project('Project With Analytic Line')
        analytic_account = project._get_or_create_project_analytic_account()
        self.assertTrue(analytic_account)

        self.env['account.analytic.line'].create({
            'name': 'Site Expense Analytic Entry',
            'account_id': analytic_account.id,
            'amount': -250.0,
            'company_id': self.company.id,
        })

        with self.assertRaises(UserError) as ctx:
            project.unlink()
        self.assertIn('Analytic Items', str(ctx.exception))
        self.assertTrue(project.exists())
