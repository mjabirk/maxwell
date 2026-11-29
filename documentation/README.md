# Maxwell Contractor ERP Documentation

**Target Platform:** Odoo 20.0 (`/home/erp/workspace/20/maxwell`)  
**Primary Navigation:** Open the Odoo App Launcher and select **Contractor ERP** or **Contractor Analytics** (standard Odoo apps such as Contacts, Sales, Purchase, Accounting, Employees, and Time Off are hidden by default when Role-Based Menu Restrictions are enabled).

---

## 1. Installed Maxwell & Contractor ERP Modules

| Module | Purpose |
|---|---|
| `contractor_core` | Platform governance mixins (`contractor.project.mixin`, `contractor.no.delete.mixin`, `contractor.version.mixin`, `contractor.reason.mixin`, `contractor.effective.date.mixin`), 10 hierarchical Contractor ERP security roles, centralized settings hub, Executive Approval Inbox, SLA escalation crons, Role-Based Menu Lockdown, and Project deletion protection. |
| `contractor_crm_estimation` | Contracting CRM pipeline, mandatory Site Inspection Upload Gate, 4-Block Cost Estimation (`contractor.sale.est.*`), Margin Floor governance, 3-Option Manager Review, Client Dispatch Gate, Negotiation & Version Snapshots, Customer Acceptance Gate, Project & Master Budget conversion, Project 360° Health Card, and traceable Variation Orders (VO). |
| `contractor_budget_procurement` | Project Master Budget live consumption tracking (Committed / Actual / Remaining), Internal Budget Revisions, Budget Overrun Overrides, Material Requisitions (MR), Consolidated Multi-Project Stock Availability, Inter-Project Stock Transfer Notes (STN), Zero-Login Vendor RFQ Portal, 3-Vendor Comparative Statements, PO MD thresholds, Emergency Purchases, GRN over-delivery controls, Leftover Dispositions, and Physical Stock Audits (SAN). |
| `contractor_site_ops` | Next-day Site Staff Schedules, Daily Progress Reports (DPR) with cutoff & continuity checks, Daily Site Attendance & OT, Site Material Consumption reconciliation, Subcontractor Daily Work Logs, Site Obstructions & Incidents, 48-hour Site Entry Lockout & Late Amendment approvals, Daily Project Cost Postings (DCP), and Accounting Cost Corrections. |
| `contractor_hrms` | 3-Track Workforce Master (Permanent Direct Staff, Temporary/Daily Wage, Outsourced Manpower Supply), Effective-Dated Labor Rate Histories, Manpower Supply SLAs, Monthly Payroll Runs, Temporary Wage Settlements, Agency Invoice Reconciliations, Labour Cost Adjustments, Hand & Power Tool Custody, Leave Salary & Air Ticket Requests, and Employee Exit / EOSB Settlements. |
| `contractor_finance` | Non-Current Asset (NCA) Register & Physical Verifications, 3-Way Match AP Hold & Vendor Advance adjustments, 3-Step Payment Maker-Checker, Client & Subcontractor Retention Register with DLP & Snag Gate, Maker-Checker Bank Reconciliations, Related Party (RPT) & Partner Current Accounts, Site Petty Cash Floats & Vouchers, Loan Facilities, Monthly Accounting Provisions, IFRS 15 PoC WIP Schedules, COA Governance, and 10-Point Period Close Lockout. |
| `contractor_reports` | **Contractor Analytics** app providing 70 SQL-backed operational, procurement, HR/site, and financial/profitability reports with List, Pivot, and Graph views. |
| `maxwell_custom` | Maxwell Trading & Contracting W.L.L custom PDF report formats and company branding for Sales Orders / Quotations, Purchase Orders, and Customer Invoices. |
| `payroll_extra` | Overtime and Bonus (`overtime.bonus`) incentive tracking with approval workflow for payroll integration. |
| `wps_report` | Qatar Wage Protection System (WPS) `.CSV` / Transfer Sheet export, WPS Sponsors, Payroll Automations, Odoo 20 Salary Rules loader, Salary Certificate PDF, and Time Off Details PDF report. |

---

## 2. Role Hierarchy & End-to-End Lifecycle

### Role Inheritance Hierarchy

```mermaid
flowchart TB
    MD["Managing Director<br/>(group_contractor_md)"] --> CM["Contractor Manager<br/>(group_contractor_manager)"]
    CM --> PM["Project Manager<br/>(group_contractor_project_manager)"]
    CM --> SA["Sales Administrator<br/>(group_contractor_sales_admin)"]
    CM --> PO["Procurement Officer<br/>(group_contractor_procurement_officer)"]
    CM --> SK["Storekeeper<br/>(group_contractor_storekeeper)"]
    CM --> SACC["Senior Accountant<br/>(group_contractor_senior_accountant)"]
    CM --> HR["HR Officer<br/>(group_contractor_hr_officer)"]
    PM --> SE["Site Engineer<br/>(group_contractor_site_engineer)"]
    SACC --> ACC["Accountant<br/>(group_contractor_accountant)"]
    SYS["System Administrator<br/>(base.group_system / base.group_erp_manager)"] -.->|"Platform Config & Users"| CM
    VEND["External Vendor<br/>(Zero-Login Tokenized Portal)"] -.->|"RFQ Quote Submission"| PO
```

### End-to-End Contracting Lifecycle

```mermaid
flowchart LR
    L["1. Lead & Site Visit<br/>Sales Admin + Site Engineer"] --> Q["2. 4-Block Estimate & Review<br/>Sales Admin → Manager"]
    Q --> C["3. Acceptance & Conversion<br/>Project + Master Budget"]
    C --> P["4. Procurement & Stores<br/>MR → Stock Check / RFQ / CS → PO → GRN"]
    C --> S["5. Site Ops & HRMS<br/>Schedule → DPR / Attendance / Consumption / Logs"]
    P --> F["6. Finance & Costing<br/>DCP · 3-Way Match AP · 3-Step Payments · Petty Cash"]
    S --> F
    S --> H["7. Payroll & WPS<br/>Perm / Temp / Agency · Incentives · WPS Sheet"]
    F --> R["8. Period Close & Analytics<br/>PoC WIP · 10-Gate Close · Project P&L"]
    H --> R
```

---

## 3. User Manuals by Role

| Role / User Type | Odoo Security Group / Access Scope | User Manual |
|---|---|---|
| **Sales Administrator** | `contractor_core.group_contractor_sales_admin` | [01 — Sales Administrator User Manual](./01_sales_administrator.md) |
| **Site Engineer** | `contractor_core.group_contractor_site_engineer` | [02 — Site Engineer User Manual](./02_site_engineer.md) |
| **Project Manager** | `contractor_core.group_contractor_project_manager` | [03 — Project Manager User Manual](./03_project_manager.md) |
| **Procurement Officer** | `contractor_core.group_contractor_procurement_officer` | [04 — Procurement Officer User Manual](./04_procurement_officer.md) |
| **Storekeeper** | `contractor_core.group_contractor_storekeeper` | [05 — Storekeeper User Manual](./05_storekeeper.md) |
| **HR Officer** | `contractor_core.group_contractor_hr_officer` (+ `wps_report`, `payroll_extra`) | [06 — HR Officer User Manual](./06_hr_officer.md) |
| **Accountant** | `contractor_core.group_contractor_accountant` | [07 — Accountant User Manual](./07_accountant.md) |
| **Senior Accountant** | `contractor_core.group_contractor_senior_accountant` | [08 — Senior Accountant User Manual](./08_senior_accountant.md) |
| **Contractor Manager** | `contractor_core.group_contractor_manager` | [09 — Contractor Manager User Manual](./09_contractor_manager.md) |
| **Managing Director (MD)** | `contractor_core.group_contractor_md` | [10 — Managing Director User Manual](./10_managing_director.md) |
| **System Administrator** | `base.group_system` / `base.group_erp_manager` | [11 — System Administrator & Configuration Manual](./11_system_administrator.md) |
| **External Vendor (Portal)** | Tokenized URL `/rfq/quote/<id>/<token>` (no login) | [12 — External Vendor RFQ Portal Manual](./12_vendor_rfq_portal.md) |

---

## 4. Core Platform Governance Rules (Applies Across Roles)

1. **Strict No-Delete Governance (`contractor.no.delete.mixin`):** Operational and financial records (Quotations, Budgets, Revisions, VOs, MRs, POs, GRNs, DPRs, Attendance, Payroll, Invoices, Assets, Retentions, Period Close, Employees) cannot be deleted once created. Use **Cancel**, **Decline**, or **Withdraw** with a mandatory documented reason.
2. **Project Deletion Protection (`ProjectProjectGovernance.unlink`):** Projects generated from a Sales Order or linked to **any** record (including archived tasks, budgets, MRs, POs, invoices, site logs, or analytic entries) are strictly blocked from deletion, even via administrative actions. **Archive** inactive projects instead of deleting them.
3. **Mandatory Project Code & Analytic Alignment (`contractor.project.mixin`):** Operational cost/revenue lines (`account.move.line`), Purchase Orders (unless flagged **Central Store Replenishment**), Stock Pickings, and Site Logs require a **Project Code** (`project_id`), which automatically syncs `analytic_distribution` (`100%`) to the project's Analytic Account.
4. **Immutable Version Snapshots (`contractor.version.mixin`):** Revisions to Quotations, Budgets, MRs, and POs archive JSON/HTML snapshots under `Contractor ERP → Document Governance → Version Snapshots`.
5. **Mandatory Reason Wizard (`contractor.reason.mixin`):** Declining, returning, cancelling, or overriding thresholds requires entering a written justification.
6. **48-Hour Site Entry Lockout:** Site operational logs lock automatically after the configured lock window (`site_entry_lock_hours`, default 48 hours). Subsequent changes require a **Request Late Amendment** and **PM / Manager Authorization**.
7. **Role-Based Menu Lockdown:** By default, Contractor users only see **Contractor ERP** and **Contractor Analytics** scoped to their assigned role. Assign each user only **one** primary Contractor ERP role, as senior roles automatically inherit subordinate permissions.

---

## 5. Quick-Reference FAQ

### Q1. Where do we view a Project's Budget and Project Profit & Loss (P&L)?
- **Project Budget (Planned, Committed, Actual & Remaining):**
  - Go to `Contractor ERP → Projects & Variations → Project Master Budgets` (or open a project under `Active Contractor Projects` and click the **Master Budget** smart button or view the **Project 360° Single-Screen Health Summary** banner).
- **Project Profit & Loss (Profitability & Cost Variance):**
  - Go to `Contractor Analytics → Finance & Profitability → Project Profitability & Cost Variance` (List, Pivot, and Bar Graph views showing **Approved Budget**, **Committed Spend**, **Actual Incurred Cost**, **Total Certified Billings**, **Gross Margin / (Loss)**, and **Cost Overrun / Erosion (%)**).
  - For IFRS 15 earned vs. billed revenue, see `Contractor Analytics → Finance & Profitability → PoC WIP & Over/Under-Billing Schedule`.
  - To view the standard Odoo GL P&L filtered by a project's Analytic Account, a System Administrator must set the user's **Menu Access Level** to **Unrestricted (Show Standard Apps)** so the native **Accounting** app is visible.

### Q2. How are expenses assigned to Block 3 (`Legal & Permits`) and Block 4 (`Miscellaneous & Site Indirects`)?
- **Budgeting (Planned):** Add lines in Block 3 / Block 4 on the Quotation (`sale.order`), Variation Order (`contractor.variation.order`), or submit an Internal Budget Revision (`contractor.budget.revision`) with **Affected Cost Head** set to `Legal & Permits (Block 3)` or `Miscellaneous & Site Indirects (Block 4)`.
- **Actual Expenses — Petty Cash Vouchers:** On `Contractor ERP → Finance & Accounting Governance → Petty Cash Vouchers`, set **Budget Cost Head** (`cost_head`) to `Legal & Permits (Block 3)` or `Miscellaneous & Indirects (Block 4)` before disbursing.
- **Actual Expenses — Fixed Asset Depreciation:** Automatically posts with `cost_head = 'misc'` (Block 4).
- **Note on Vendor Bills & Manual Journal Entries:** `account.move.line` supports `cost_head` at the database/model level, and budget consumption reads it, but `cost_head` is not exposed on the standard Vendor Bill / Journal Entry line form by default (untagged expense lines fall back to `'material'` / Block 2).
