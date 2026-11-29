# 06 — HR Officer User Manual

**Role Group:** `HR Officer` (`contractor_core.group_contractor_hr_officer`, plus `wps_report` & `payroll_extra`)  
**Main Workspace:** **Contractor ERP** → **HR, Payroll & Workforce**, **Labor Governance**, **Site Operations & Daily Costs** (`Site Staff Schedules`, `Daily Site Attendance & OT`), **Finance & Accounting Governance** (`Employee Advances & Loans`); **Contractor Analytics** → **Site Operations & HR**.  
*Note: If using `wps_report` (`WPS Sponsors`, `Payroll Automations`) or `payroll_extra` (`Benefits → Incentives`), ensure the user also holds `HR Extra Access` (`wps_report.group_hr_extra`) / `Benefits Approve` (`payroll_extra.group_benefit_manager`) or Unrestricted menu access where applicable.*

---

## 1. Role Overview & Responsibilities

As **HR Officer**, you manage the complete construction workforce lifecycle across **3 Workforce Tracks** (Permanent Direct Staff, Temporary/Daily Wage Workers, and Outsourced Manpower Supply): employee onboarding, effective-dated wage/billing rate histories, Manpower Supply SLAs, leave & air ticket entitlements, monthly/daily/agency payroll processing, Qatar WPS export, overtime/bonus incentives, employee advances, tool custody oversight, and End-of-Service Benefit (EOSB) final settlements.

---

## 2. Workforce Master & Effective-Dated Labor Rates

### A. Workforce Master
**Menu:** `Contractor ERP → HR, Payroll & Workforce → Workforce Master`

1. Maintain employee records (`hr.employee`) with **Workforce Category**:
   - `Permanent Direct Staff` (monthly salaried + OT, Qatar WPS Track 1)
   - `Temporary / Daily Wage Worker` (daily/hourly settlement Track 2)
   - `Outsourced Manpower Supply` (linked to a Manpower Agency SLA Track 3)
2. Record statutory details: Qatar ID (`QID`), Passport, Visa/Sponsorship (`WPS Sponsor`), Contract/Wage settings, Bank IBAN, and leave/ticket eligibility dates.
   - *Governance:* Reclassifying a worker's category or overriding hourly rates requires a Contractor Manager (**Reclassify Workforce Category** / **Approve Hourly Rate Override**).

### B. Labor Rate Histories (Non-Retroactive)
**Menu:** `Contractor ERP → Labor Governance → Labor Rate Histories`

- All hourly cost rates and billing rates are stored with **Effective Dates** (`contractor.dated.rate.history`).
- Always add a new effective-dated rate record rather than overwriting historical rates; past site attendance and daily cost postings never recalculate retroactively.

---

## 3. Manpower Supply SLAs

**Menu:** `Contractor ERP → HR, Payroll & Workforce → Manpower Supply SLAs`

1. Create SLA agreements (`contractor.agency.agreement`) with manpower agencies specifying trade/designation rates, regular/OT rules, and contract dates.
2. Click **Activate SLA Agreement** once signed, and **Terminate Agreement** when expired or closed.

---

## 4. Leave, Leave Salary & Air Ticket Allowances

- **Time Off & Leave Requests** (`HR, Payroll & Workforce → Time Off & Leave Requests`):
  - Review annual/sick/emergency leave requests. Leave overlapping a project's blackout period requires **PM Acknowledge Milestone Leave** before approval.
- **Leave Salary Requests** (`HR, Payroll & Workforce → Leave Salary Requests`):
  - Prepare annual leave salary advances/payouts (based on `annual_leave_salary_days`) and click **Submit by HR** for Senior Accountant audit and Manager release.
- **Air Ticket Allowance Requests** (`HR, Payroll & Workforce → Air Ticket Allowance Requests`):
  - Verify employee air ticket entitlement due dates and click **Submit by HR** for Accountant/Senior Accountant audit and Manager disbursement/booking.

---

## 5. Three-Track Contractor Payroll & Qatar WPS

### Track 1: Monthly Payroll Runs (Permanent Direct Staff)
**Menu:** `Contractor ERP → HR, Payroll & Workforce → Monthly Payroll Runs (Permanent)`
1. Create a monthly payroll run (`contractor.payroll.run`) for the payroll period.
2. Click **Calculate Payroll** to pull PM-approved site attendance, overtime multipliers (`ot_workday_multiplier`, `ot_friday_multiplier`, `ot_holiday_multiplier`), approved incentives/bonuses, and active advance installments.
3. Verify totals and click **Submit by HR** → routes to Senior Accountant (**Audit & Approve**) → Contractor Manager (**Release & Disburse**).

### Track 2: Temporary Wage Settlements (Daily Workers)
**Menu:** `Contractor ERP → HR, Payroll & Workforce → Temporary Wage Settlements (Daily)`
1. Select the **Project** and settlement period.
2. Click **Compute Wages from Site Attendance** to aggregate approved daily hours and OT.
3. Click **Submit by Site Engineer / HR** → Senior Accountant (**Audit & Approve**) → Manager (**Disburse Wages**).

### Track 3: Agency Invoice Reconciliations (Outsourced Manpower)
**Menu:** `Contractor ERP → HR, Payroll & Workforce → Agency Invoice Reconciliations`
1. Select the Manpower Agency SLA and billing period.
2. Click **Pull Site Hours & Reconcile** to compare vendor-billed hours against PM-approved site attendance hours.
3. Investigate any variance and click **Resolve Discrepancy** before Accounts clears the vendor bill.

### Overtime & Bonus Incentives (`payroll_extra`) & Qatar WPS (`wps_report`)
- **Overtime & Bonus (`Benefits → Incentives` / `Benefits → Incentive Type`):** Log ad-hoc overtime or bonus entries (`overtime.bonus`) and click **Approve** (`group_benefit_manager`) so payslip rules include them (`Load Odoo 20 Salary Rules` on Salary Structures).
- **Payroll Automations (`Payroll Automations`):** Configure scheduled monthly batch generation or click **Generate Payslip Batch Now**.
- **Qatar WPS Transfer Sheet:** From a Payslip Run (`hr.payslip.run`) or wizard (`Generate Transfer Sheet`), select the **WPS Sponsor** (`WPS Sponsors`) and export the Qatar Central Bank WPS `.CSV`/SIF salary transfer sheet.
- **HR Printable PDFs (`wps_report`):** Print **Salary Certificate** and **Time Off Details** reports directly from employee/wizard actions.

---

## 6. Advances, Site Schedules, Tools & Employee Exit (EOSB)

- **Employee Advances & Loans** (`Finance & Accounting Governance → Employee Advances & Loans`):
  - Enter salary advances, personal loans, or site operational advances (`Submit Request`) and verify eligibility (`HR Verify`) before Management approval and disbursement.
- **Site Staff Schedules & Daily Attendance** (`Site Operations & Daily Costs`):
  - Monitor scheduled vs. actual attendance and assist with workforce allocation.
- **Labour Cost Adjustments** (`HR, Payroll & Workforce → Labour Cost Adjustments`):
  - Initiate or review labour cost corrections across projects.
- **Hand & Power Tool Custody** (`HR, Payroll & Workforce → Hand & Power Tool Custody`):
  - Track unreturned or damaged tools before clearing employee leave or exit settlements.
- **Employee Exit & EOSB Settlements** (`HR, Payroll & Workforce → Employee Exit & EOSB Settlements`):
  1. Create an exit record (`contractor.employee.exit`) on resignation/termination/end of contract.
  2. Click **Auto-Pull Leave, Tickets & Advances** to compute EOSB gratuity (`eosb_first_5yr_days` / `eosb_after_5yr_days`), pending leave salary, ticket dues, unrecovered advances, and damaged/lost tool deductions.
  3. Click **Submit by HR** → Senior Accountant (**Audit & Approve**) → Contractor Manager (**Release Settlement & Revoke Access**).

---

## 7. HR & Workforce Analytics

**Menu:** `Contractor Analytics → Site Operations & HR`

- `Site Attendance & Workforce Cost Breakdown`
- `Employee Wage & Billing Rate History Audit`
- `Daily Labour Deployment & Cost by Project`
- `Overtime Hours & Premium Cost Analysis`
- `Tool Custody & Physical Location Register` & `Unreturned & Damaged Tools by Operative`
- `Manpower Agency Reconciliation & Hours Audit`
- `Payroll Summary by Workforce Track`
- `Annual Leave Utilization vs Blackout Periods`
- `Leave Salary Advance & Entitlement Payout`
- `Air Ticket Allowance Schedule & Due Dates`
- `End-of-Service Gratuity (EOSB) Liability`
- `Employee Exit & Final Settlement Register`
- `Employee Advances & Personal Loans Ledger`
