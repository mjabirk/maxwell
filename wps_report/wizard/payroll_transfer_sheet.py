# -*- coding: utf-8 -*-

from odoo import models, fields, api, _
import base64
import csv
import time
import io
import zipfile
import logging
from odoo.exceptions import UserError
from collections import defaultdict

_logger = logging.getLogger(__name__)


class SalaryTransferSheet(models.TransientModel):
    """
    Salary Transfer Sheet
    Generates a ZIP file containing one or more SIF (Salary Information File)
    reports, grouped by the WPS Sponsor specified on the employee.
    """

    _name = "salary.transfer.sheet"
    _description = "Salary Transfer Sheet"

    export_file = fields.Binary(
        string='File',
        readonly=True
    )
    bank_list = fields.Selection([
        ('hsb', 'HSBC Bank Middle East'),
        ('mar', 'Masraf Al Rayyan Bank'),
        ('qnb', 'Qatar National Bank'),
        ('cbq', 'Commercial Bank of Qatar')
    ], string='Bank', required=True, default='qnb')
    payslip_run_id = fields.Many2one(
        'hr.payslip.run',
        string='Payroll Batch',
        help='Select a Payroll Batch when generating WPS SIF directly from the standalone menu.',
    )

    export_filename = fields.Char(
        string='File Name',
        help="Name of the export file generated for this transfer sheet",
        store=True,
        readonly=True
    )

    @api.model
    def _get_line_category_codes(self, line):
        """Return all salary rule category codes attached to a payslip line or its rule."""
        codes = set()
        for rec in (line, getattr(line, 'salary_rule_id', False)):
            if not rec:
                continue
            if 'category_ids' in rec._fields:
                codes.update(c.code for c in rec.category_ids if c.code)
            if 'category_id' in rec._fields and rec.category_id and rec.category_id.code:
                codes.add(rec.category_id.code)
        return codes

    @api.model
    def _format_wps_amount(self, value):
        """Format whole amounts as integers and fractional amounts with 2 decimals."""
        val = round(float(value or 0.0), 2)
        if abs(val) < 0.005:
            return '0'
        if val == int(val):
            return str(int(val))
        return f'{val:.2f}'

    @api.model
    def _compute_wps_slip_values(self, payslip):
        """Compute authoritative WPS columns and reconcile Net == Basic + Extra - Deductions."""
        paid_work_codes = {
            'WORK100', '002.00', '002.08', 'PAIDLEAVE106', 'LEAVE110',
            'Business', 'Leave_Reimbursement', 'Sick_Leave', 'Termination', 'Resignation',
        }
        overtime_work_codes = {'OT', '040.00', 'OVERTIME_PH', 'OVTWD', 'OVTWDN', 'OVTOD'}
        allowance_codes = {
            'ALW', 'ACCO', 'FOOD', 'OT', 'BONUS', 'INC', 'TRANS', 'OTHER',
            'AIRTKT', 'EOS', 'ELP', 'LP', 'COMM',
        }
        deduction_codes = {'DED', 'LOAN'}

        overtime_hours = 0.0
        total_working_days = 0.0
        for worked_days_line in payslip.worked_days_line_ids:
            if worked_days_line.code in paid_work_codes:
                total_working_days += worked_days_line.number_of_days
            elif worked_days_line.code in overtime_work_codes:
                overtime_hours += worked_days_line.number_of_hours

        if payslip.employee_id and 'overtime_line_ids' in payslip.employee_id._fields and payslip.date_from and payslip.date_to:
            date_to_end = f"{payslip.date_to} 23:59:59"
            approved_ot = self.env['overtime.bonus'].search([
                ('employee_id', '=', payslip.employee_id.id),
                ('date_from', '>=', payslip.date_from),
                ('date_from', '<=', date_to_end),
                ('type', '=', 'overtime'),
                ('state', '=', 'approved'),
            ])
            overtime_hours += sum(approved_ot.mapped('duration'))

        basic = 0.0
        allowance = 0.0
        deduction = 0.0
        has_net_line = False
        net_line_total = 0.0
        housing_allowance = 0.0
        food_allowance = 0.0
        transportation_allowance = 0.0
        overtime_allowance = 0.0

        for line in payslip.line_ids:
            line_code = line.code or (line.salary_rule_id.code if line.salary_rule_id else '')
            cat_codes = self._get_line_category_codes(line)
            if line_code == 'NET' or 'NET' in cat_codes:
                has_net_line = True
                net_line_total += line.total
            elif line_code == 'BASIC' or 'BASIC' in cat_codes:
                basic += line.total
            elif 'ALW' in cat_codes or line_code in allowance_codes:
                if line.total >= 0:
                    allowance += line.total
                else:
                    deduction += abs(line.total)
            elif 'DED' in cat_codes or line_code in deduction_codes:
                deduction += abs(line.total)

            if line_code == 'ACCO':
                housing_allowance += line.total
            elif line_code == 'FOOD':
                food_allowance += line.total
            elif line_code == 'TRANS':
                transportation_allowance += line.total
            elif line_code == 'OT':
                overtime_allowance += line.total

        if has_net_line:
            net_salary = net_line_total
        elif payslip.net_wage:
            net_salary = payslip.net_wage
        else:
            net_salary = basic + allowance - deduction
        net_salary = round(float(net_salary or 0.0), 2)

        contract_wage = round(float((payslip.version_id.wage if payslip.version_id else 0.0) or basic), 2)
        basic_diff = round(basic - contract_wage, 2)

        reason_code = '04' if deduction > 0 else ''
        if basic_diff < 0:
            reason_code = '01'
            deduction = round(deduction - basic_diff, 2)
        elif basic_diff > 0:
            allowance = round(allowance + basic_diff, 2)

        allowance = round(allowance, 2)
        deduction = round(deduction, 2)

        residual = round(net_salary - round(contract_wage + allowance - deduction, 2), 2)
        if residual > 0:
            allowance = round(allowance + residual, 2)
        elif residual < 0:
            deduction = round(deduction - residual, 2)
            if not reason_code:
                reason_code = '04'

        return {
            'total_working_days': total_working_days,
            'overtime_hours': overtime_hours,
            'net_salary': net_salary,
            'contract_wage': contract_wage,
            'allowance': allowance,
            'deduction': deduction,
            'housing_allowance': round(housing_allowance, 2),
            'food_allowance': round(food_allowance, 2),
            'transportation_allowance': round(transportation_allowance, 2),
            'overtime_allowance': round(overtime_allowance, 2),
            'reason_code': reason_code,
        }

    def _generate_sif_for_group(self, sponsor, sponsor_bank_ac, slips, bank_format, skipped_employees=None):
        """
        Helper method to generate the SIF file content for a single group of payslips.
        Returns a tuple: (file_name, file_content_bytes)
        """
        rows = []

        # 1. Get Sponsor's Bank and Company Details
        bank_bic = sponsor_bank_ac.bank_bic or 'CONFIG_BIC'
        raw_sponsor_acc = sponsor_bank_ac.account_number or ''
        bank_acc_number = raw_sponsor_acc.replace(" ", "") or 'CONFIG_ACC'

        # Use sponsor's details from hr.wps.sponsor model
        employer_eid = sponsor.employer_eid or ''
        payer_eid = sponsor.payer_eid or ''
        payer_qid = sponsor.payer_qid or ''

        if not all([employer_eid, payer_eid, payer_qid, bank_bic != 'CONFIG_BIC', bank_acc_number != 'CONFIG_ACC']):
            _logger.warning(
                f"Skipping sponsor {sponsor.partner_id.name} due to incomplete WPS configuration (Employer/Payer EID, Payer QID, or Bank Details)."
            )
            return None, None

        # Fetch Salary Month from the first payslip in the group
        if slips and slips[0].date_from:
            salary_month_str = slips[0].date_from.strftime('%Y%m')
        else:
            salary_month_str = time.strftime('%Y%m')

        # 2. Generate Header Rows
        file_creation_date = time.strftime('%Y%m%d')
        file_creation_time = time.strftime('%H%M')

        header_cols_1 = [
            'Employer EID', 'File Creation Date', 'File Creation Time',
            'Payer EID', 'Payer QID', 'Payer Bank Short Name', 'Payer IBAN',
            'Salary Year and Month', 'Total Salaries', 'Total Records'
        ]
        header_data_1 = [
            employer_eid, file_creation_date, file_creation_time,
            payer_eid, payer_qid, bank_bic, bank_acc_number,
            salary_month_str, '__Total_Transfer__', '__Total_Records__'
        ]

        if bank_format in ('hsb', 'cbq'):
            header_cols_1.append('SIF Version')
            header_data_1.append('01')

        hsb_additional_header = ''
        if bank_format == 'hsb':
            hsb_additional_header = sponsor.additional_header and time.strftime(sponsor.additional_header) or ''

        rows.append(header_cols_1)
        rows.append(header_data_1)

        # 3. Generate Data Column Header Row
        data_cols = [
            'Record Sequence', 'Employee QID', 'Employee Visa ID', 'Employee Name',
            'Employee Bank Short Name', 'Employee Account', 'Salary Frequency',
            'Number of Working days', 'Net Salary', 'Basic Salary', 'Extra hours',
            'Extra income', 'Deductions', 'Payment Type', 'Notes / Comments'
        ]
        if bank_format in ('hsb', 'cbq'):
            data_cols.extend([
                'Housing Allowance', 'Food Allowance', 'Transportation Allowance',
                'Overtime Allowance', 'Deduction Reason Code', 'Extra Field 1', 'Extra Field 2'
            ])

        rows.append(data_cols)

        # 4. Loop through Slips and Generate Data Rows
        total_rec = 0
        total_amount = 0.0
        for payslip in slips:
            emp = payslip.employee_id
            emp_bank = emp.primary_bank_account_id
            if not emp_bank or not emp_bank.account_number or not emp_bank.account_number.strip():
                msg = f"{emp.name} ({sponsor.partner_id.name})"
                if skipped_employees is not None:
                    skipped_employees.append(msg)
                _logger.warning(
                    "Skipping employee %s (in sponsor group %s) due to missing bank account number.",
                    emp.name, sponsor.partner_id.name,
                )
                continue

            if not emp.identification_id:
                raise UserError(_("Please add QID/Identification No for employee %s.") % emp.name)

            total_rec += 1

            vals = self._compute_wps_slip_values(payslip)
            total_amount = round(total_amount + vals['net_salary'], 2)

            emp_id = emp.identification_id.strip()
            emp_qid = emp_id if len(emp_id) == 11 else ''
            emp_visa_id = emp_id if len(emp_id) != 11 else ''

            emp_bank_bic = (emp_bank.bank_bic or '').strip()
            if not emp_bank_bic:
                raise UserError(_("Please configure Bank Short Name (BIC) on bank account %s for employee %s.") % (
                    emp_bank.account_number, emp.name,
                ))
            emp_bank_acc = emp_bank.account_number.replace(" ", "")

            clean_note = ' '.join((payslip.note or '').replace(',', ';').splitlines()).strip()
            data_line_items = [
                total_rec,
                emp_qid,
                emp_visa_id,
                emp.name,
                emp_bank_bic,
                emp_bank_acc,
                'M',
                int(round(vals['total_working_days'])),
                self._format_wps_amount(vals['net_salary']),
                self._format_wps_amount(vals['contract_wage']),
                round(vals['overtime_hours'], 2) if vals['overtime_hours'] else 0,
                self._format_wps_amount(vals['allowance']),
                self._format_wps_amount(vals['deduction']),
                'Normal Payment' if bank_format == 'hsb' else '',
                clean_note
            ]

            if bank_format in ('hsb', 'cbq'):
                data_line_items.extend([
                    self._format_wps_amount(vals['housing_allowance']),
                    self._format_wps_amount(vals['food_allowance']),
                    self._format_wps_amount(vals['transportation_allowance']),
                    self._format_wps_amount(vals['overtime_allowance']),
                    vals['reason_code'],
                    '',
                    ''
                ])

            rows.append(data_line_items)

        if total_rec == 0:
            _logger.info("No valid payslips found for sponsor %s. No file generated.", sponsor.partner_id.name)
            return None, None

        buf = io.StringIO()
        if hsb_additional_header:
            buf.write(hsb_additional_header + '\n')
        writer = csv.writer(buf, lineterminator='\n')
        writer.writerows(rows)
        data = buf.getvalue()
        data = data.replace('__Total_Records__', str(total_rec))
        data = data.replace('__Total_Transfer__', self._format_wps_amount(total_amount))

        file_name = f'SIF_{payer_eid}_{bank_bic}_{file_creation_date}_{file_creation_time}.csv'

        return file_name, data.encode('utf-8')

    def generate_transfer_sheet(self, given_payroll_reg=False):
        """
        Main method to generate SIF files.
        Collects payslips dynamically from context (runs or direct slips),
        groups them by sponsor, and generates files.
        """
        context = self.env.context
        active_model = context.get('active_model')
        active_ids = context.get('active_ids', [])

        slips = self.env['hr.payslip']

        # Determine which payslips to process based on context/arguments
        if given_payroll_reg:
            slips = given_payroll_reg.mapped('slip_ids')
        elif active_model == 'hr.payslip.run' and active_ids:
            runs = self.env['hr.payslip.run'].browse(active_ids)
            slips = runs.mapped('slip_ids')
        elif active_model == 'hr.payslip' and active_ids:
            slips = self.env['hr.payslip'].browse(active_ids)
        elif context.get('active_id') and active_model == 'hr.payslip.run':
            run = self.env['hr.payslip.run'].browse(context.get('active_id'))
            slips = run.mapped('slip_ids')
        elif self.payslip_run_id:
            slips = self.payslip_run_id.mapped('slip_ids')
        slips = slips.filtered(lambda s: s.state != 'cancel')
        if not slips:
            raise UserError(_("No payslips found to process. Select a Payroll Batch first."))

        # -- DATE VALIDATION --
        date_ranges = set((slip.date_from, slip.date_to) for slip in slips)
        if len(date_ranges) > 1:
            raise UserError(
                _("All selected payslips or pay runs must have the exact same start and end dates. Please adjust your selection."))

        # Group payslips by sponsor
        grouped_slips = defaultdict(list)
        for slip in slips:
            sponsor = slip.employee_id.wps_sponsor_id

            if not sponsor:
                # Fallback check if company has a sponsor mapped (optional customization)
                if hasattr(slip.company_id.partner_id, 'wps_sponsor_id') and slip.company_id.partner_id.wps_sponsor_id:
                    sponsor = slip.company_id.partner_id.wps_sponsor_id
                else:
                    raise UserError(_("WPS Sponsor is missing for employee %s.") % slip.employee_id.name)

            grouped_slips[sponsor].append(slip)

        generated_files = []
        skipped_employees = []

        for sponsor, sponsor_slips in grouped_slips.items():
            # Extract the bank_account_id directly from the hr.wps.sponsor record
            sponsor_bank_ac = sponsor.bank_account_id
            if not sponsor_bank_ac or not sponsor_bank_ac.account_number:
                _logger.warning(
                    "WPS SIF generation skipped for sponsor %s (ID: %s) "
                    "due to missing bank account/account number on their WPS Sponsor record.",
                    sponsor.partner_id.name, sponsor.id,
                )
                continue

            file_name, file_content = self._generate_sif_for_group(
                sponsor, sponsor_bank_ac, sponsor_slips, self.bank_list, skipped_employees=skipped_employees
            )
            if file_name and file_content:
                generated_files.append((file_name, file_content))

        if not generated_files:
            skip_detail = ""
            if skipped_employees:
                skip_detail = _("\nSkipped employees missing bank account numbers: %s") % ", ".join(skipped_employees)
            raise UserError(
                _("No valid employee payslips or sponsor configurations found. No SIF files were generated.%s") % skip_detail
            )

        if skipped_employees:
            _logger.warning("WPS SIF export skipped %d employee(s) with missing bank account numbers: %s",
                            len(skipped_employees), ", ".join(skipped_employees))

        final_filename = ""
        final_b64_content = None

        if len(generated_files) == 1:
            # --- SINGLE FILE CASE ---
            file_name, file_content = generated_files[0]
            final_filename = file_name
            final_b64_content = base64.b64encode(file_content)

        else:
            # --- MULTIPLE FILES CASE (ZIP Logic) ---
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, 'a', zipfile.ZIP_DEFLATED, False) as zip_file:
                seen_names = {}
                for file_name, file_content in generated_files:
                    out_name = file_name
                    if out_name in seen_names:
                        seen_names[out_name] += 1
                        stem, ext = out_name.rsplit('.', 1)
                        out_name = f"{stem}_{seen_names[out_name]}.{ext}"
                    else:
                        seen_names[out_name] = 1
                    zip_file.writestr(out_name, file_content)

            final_b64_content = base64.b64encode(zip_buffer.getvalue())

            # Formulate the zip filename dynamically
            run_names = list(set(slips.mapped('payslip_run_id.name')))
            name_prefix = run_names[0].replace(' ', '_') if len(run_names) == 1 and run_names[0] else 'Multiple_Runs'
            final_filename = f"WPS_SIF_Files_{name_prefix}_{time.strftime('%Y%m%d')}.zip"

        if given_payroll_reg:
            return (final_filename, final_b64_content)
        else:
            self.export_file = final_b64_content.decode('utf-8')
            self.export_filename = final_filename

            return {
                "view_mode": "form",
                "res_model": "salary.transfer.sheet",
                "res_id": self.id,
                "type": "ir.actions.act_window",
                "target": "new",
                "context": self.env.context,
                "nodestroy": True,
            }