# 11 — System Administrator & Configuration Manual

**Role Group:** `System Administrator` / `Access Rights` (`base.group_system` / `base.group_erp_manager`)  
**Main Workspace:** **Contractor ERP → Configuration** (`Settings`, `Approval Roles & Groups`), plus Odoo standard **Settings → Users & Companies** and **Technical** menus.

---

## 1. Role Overview & Responsibilities

As **System Administrator**, you provision users, assign Contractor ERP security roles and menu visibility modes, configure company-wide operational/financial thresholds and default GL accounts, configure Qatar WPS sponsors and payroll rules, monitor scheduled automation crons, and manage legacy data import cutoffs.

---

## 2. User Provisioning & Role-Based Menu Lockdown

### A. Assigning Contractor ERP Roles
**Menu:** `Contractor ERP → Configuration → Approval Roles & Groups` (or `Settings → Users & Companies → Users → Access Rights → Contractor ERP`)

Assign each employee **one** primary Contractor ERP role (senior roles automatically inherit subordinate roles):
1. `Sales Administrator` (`group_contractor_sales_admin`)
2. `Site Engineer` (`group_contractor_site_engineer`)
3. `Project Manager` (`group_contractor_project_manager` → implies Site Engineer)
4. `Procurement Officer` (`group_contractor_procurement_officer`)
5. `Storekeeper` (`group_contractor_storekeeper`)
6. `HR Officer` (`group_contractor_hr_officer`)
7. `Accountant` (`group_contractor_accountant`)
8. `Senior Accountant` (`group_contractor_senior_accountant` → implies Accountant)
9. `Contractor Manager` (`group_contractor_manager` → implies PM, Sales Admin, Procurement, Storekeeper, Senior Accountant, HR Officer)
10. `Managing Director` (`group_contractor_md` → implies Contractor Manager)

*Additional optional payroll/HR groups (if used outside Contractor Manager):*
- `HR Extra Access` (`wps_report.group_hr_extra`) — access to Notice Period / Air Ticket time-off extras.
- `Benefits Approve` (`payroll_extra.group_benefit_manager`) — approval of `overtime.bonus` incentive records.

### B. Menu Access Level (`contractor_menu_mode`)
On each user's form (`res.users`), configure:
- **`Role-Based Restricted (Default)`:** Hides standard apps (Discuss, Calendar, Contacts, CRM, Sales, Dashboards, Accounting, Project, Purchase, Inventory, Employees, Attendances, Time Off, Apps) and scopes menus strictly to the user's Contractor role.
- **`Contractor ERP & Analytics Only`:** Shows only **Contractor ERP** and **Contractor Analytics** top-level apps.
- **`Unrestricted (Show Standard Apps)`:** Shows all standard Odoo apps (useful for System Admins or Accountants needing native Odoo Accounting GL/P&L reports).
- **`Additional Hidden Menus` (`contractor_hidden_menu_ids`):** Hide specific menu items per user.

---

## 3. Contractor ERP Settings Hub

**Menu:** `Contractor ERP → Configuration → Settings`

| Section | Configurable Parameters |
|---|---|
| **Role-Based Menu & Access Controls** | `Hide Unwanted Standard Menus (Normal Users)` (`restrict_menus_by_role`), `Contractor Workspace Isolation (Contractor ERP & Analytics Only)` (`restrict_contractor_top_menus_only`). |
| **Quotation & Variation Orders** | `min_quotation_margin_pct`, `vo_md_approval_threshold`, `vo_cumulative_ratio_trigger_pct`, `vo_use_approval_sla_timers`, `new_sku_requires_manager_review`, `quote_approval_sla_hours`, `quote_escalation_sla_hours`, `sales_release_sla_hours`, `sales_release_escalation_hours`, `client_followup_days`, `non_conversion_benchmark_days`, `draft_stagnation_days`, `lead_reopen_reassessment_days`. |
| **Procurement Controls** | `rfq_three_vendor_threshold`, `cs_pm_approval_threshold`, `po_md_approval_threshold`, `internal_budget_rev_md_threshold`, `emergency_po_cap`, `mr_escalation_sla_hours`, `emergency_review_timeline_days`, `over_delivery_tolerance_pct`, `physical_count_frequency`. |
| **Site Operations & Daily Logs** | `dpr_cutoff_hour`, `site_entry_lock_hours` (default 48h), `material_variance_tolerance_pct`. |
| **Human Resources & Labor Governance** | `standard_monthly_hours`, `standard_daily_hours`, `annual_leave_salary_days`, `eosb_first_5yr_days`, `eosb_after_5yr_days`, `agency_reconciliation_frequency`, `ot_workday_multiplier`, `ot_friday_multiplier`, `ot_holiday_multiplier`. |
| **Financial Controls & Compliance** | `nca_capitalization_threshold`, `rpt_materiality_threshold`, `default_retention_pct`, `default_dlp_days`, `ar_escalation_overdue_days`, `bank_unmatched_escalation_days`, `petty_cash_default_float_limit`, `petty_cash_count_frequency`, `bad_debt_provisioning_days`, `bad_debt_provisioning_pct`, `month_end_close_day`, `covenant_review_frequency`. |
| **Default GL Accounts** | `default_expense_account_id`, `default_material_expense_account_id`, `default_stock_valuation_account_id`, `default_labour_expense_account_id`, `default_subcontractor_expense_account_id`, `default_cost_accrual_account_id`, `default_payroll_payable_account_id`. |
| **Legacy Data Import & Project Code Cutoff** | `allow_legacy_import_without_project`, `project_restriction_start_date` (exempts historical entries dated before go-live or marked `Imported Legacy Record` from mandatory Project Code validation). |

---

## 4. Payroll, WPS & Benefits Setup (`wps_report` & `payroll_extra`)

- **WPS Sponsors (`WPS Sponsors`):** Configure employer Establishment ID (EID), Bank Short Name, Payer QID/Bank IBAN for Qatar WPS `.CSV` generation.
- **Salary Structure Rules:** On `hr.payroll.structure`, click **Load Odoo 20 Salary Rules** to initialize standard/bonus/overtime salary rules.
- **Payroll Automations (`Payroll Automations`):** Configure automatic monthly payslip batch generation schedules.
- **Incentive Types (`Benefits → Incentive Type`):** Define Overtime, Bonus, and Allowance types used by `overtime.bonus`.

---

## 5. Automated Cron Jobs & Data Governance Safeguards

- **Scheduled Actions (`ir.cron`):**
  - SLA Reminder & Auto-Escalation Engine (`contractor_core`) — evaluates quotation, sales release, MR, and follow-up SLAs.
  - Procurement & RFQ expiry checks (`contractor_budget_procurement`).
  - Finance crons (`contractor_finance`) — Bank Rec unmatched escalation, DLP expiry checks, AR overdue escalation, Loan interest accruals.
  - Payroll Automation cron (`wps_report`).
- **Audit & Deletion Protection:**
  - `contractor.no.delete.mixin` blocks `unlink()` on operational/financial models unless `self.env.su` during controlled system maintenance.
  - `ProjectProjectGovernance.unlink()` blocks deleting any project linked to a Sales Order or any concrete record (even under `.sudo()`), unless `bypass_project_delete_check=True` or `module_uninstall=True` is explicitly passed in context.
  - `Document Governance → Version Snapshots` retains full JSON/HTML audit history across document versions.
