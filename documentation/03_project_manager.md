# 03 — Project Manager User Manual

**Role Group:** `Project Manager` (`contractor_core.group_contractor_project_manager`)  
*Inherits all permissions of `Site Engineer`.*  
**Main Workspace:** **Contractor ERP** → **Executive Approval Inbox**, **Projects & Variations**, **Site Operations & Daily Costs**, **Procurement & Material Control**, **HR, Payroll & Workforce**, **Finance & Accounting Governance**; **Contractor Analytics** → **Procurement & Stores**, **Site Operations & HR**.

---

## 1. Role Overview & Responsibilities

As **Project Manager**, you have end-to-end operational and budget responsibility for project execution: monitoring the Project 360° Health Card and Project Master Budget, certifying daily site logs (DPR, Attendance, Material Consumption, Subcontractor Work Logs), authorizing late amendments and prior-DPR overrides, managing Internal Budget Revisions and Variation Orders, resolving Accounting Cost Corrections, approving mid-tier Comparative Statements, certifying Retention DLP snag rectification, and monitoring PoC progress.

---

## 2. Project 360° Health & Master Budget Control

### A. Active Contractor Projects (Project 360° Single-Screen Health Card)
**Menu:** `Contractor ERP → Projects & Variations → Active Contractor Projects`

Open any project to view:
- **Project Code** (`PRJ-YYYY-NNNN`), Original Contract Quotation, Baseline Contract Value, Approved Variation Orders Value, Revised Total Contract Value, and Cumulative Schedule Extension (Days).
- **Project 360° Single-Screen Health Summary Banner:**
  - **Revised Contract** | **Approved Budget** | **Committed + Actual** | **Remaining Budget** (green/red) | **Earned PoC / Billed** | **Retention Held**.
- **Smart Buttons:** **Master Budget**, **Variation Orders**, **Open Site Issues**, and **Retentions Held**.

### B. Project Master Budgets
**Menu:** `Contractor ERP → Projects & Variations → Project Master Budgets`

Each active budget (`contractor.project.budget`) tracks:
- **Baseline Cost Items (4 Blocks + Subcontractor):**
  - `Baseline Budget (Quoted)` + `Approved VO Allocation` + `Internal Revisions` = `Total Approved Budget`
  - `Committed Cost` (open MRs, unbilled confirmed POs, submitted attendance)
  - `Actual Posted Cost` (posted GL expense lines by `cost_head`, plus unposted PM-approved attendance/consumption/subcontractor work logs and paid petty cash vouchers)
  - `Remaining Budget` = `Total Approved Budget - Committed Cost - Actual Posted Cost`
- Use the **Check Stock** link on material budget lines to check multi-project stock availability before ordering.

### C. Internal Budget Revisions & Variation Orders
- **Internal Budget Revisions** (`Contractor ERP → Projects & Variations → Internal Budget Revisions`):
  1. Click **New**, select the **Project Master Budget**, **Affected Cost Head** (`labour`, `material`, `legal`, `misc`, or `subcontractor`), **Revision Net Amount** (positive or negative reallocation), and enter **Mandatory Technical Justification** (minimum 10 characters).
  2. Click **Submit to Management** (routes to Contractor Manager, and to Managing Director if `|amount| >= internal_budget_rev_md_threshold`).
  *Note:* Negative revisions cannot reduce a cost head below already committed/actual spend without an approved Budget Overrun Override.
- **Variation Orders (VO)** (`Contractor ERP → Projects & Variations → Variation Orders (VO)`):
  - Review VO scope, schedule impact, and 4-block costs; once client acceptance is recorded, verify **Integrate into Master Budget (VO Line)** so the VO appears under the **Integrated Variation Orders (`VO 1`, `VO 2`...)** tab without altering baseline lines.

---

## 3. Daily Site Certifications & Lockout Governance

**Menu:** `Contractor ERP → Site Operations & Daily Costs`

Use **Executive Approval Inbox** (`Contractor ERP → Executive Approval Inbox`) or open each register directly:

1. **Daily Progress Reports (DPR):**
   - Review site engineer observations, progress %, and attachments, then click **PM Verify & Sign Off**.
   - If a prior day's DPR was missed, click **Authorize Missing Prior DPR Override** (with documented reason) when warranted.
2. **Daily Site Attendance & OT:**
   - Review regular and overtime hours and click **PM Approve Attendance & OT** to lock hours for labour costing and payroll.
3. **Site Material Consumption:**
   - After the Storekeeper clicks **Reconcile Store Receipts**, review consumed quantities and variances and click **PM Approve & Cost**.
4. **Subcontractor Daily Work Logs:**
   - Verify quantities (`site_verified_qty`) and rates (`agreed_unit_rate`), then click **Certify Daily Output (Accrue Cost)**.
5. **48-Hour Locked Entries:**
   - Review requests flagged by Site Engineers and click **Authorize Late Amendment** when justified.
6. **Daily Project Cost Postings & Accounting Cost Corrections:**
   - Monitor `Daily Project Cost Postings` generated for your projects.
   - If Accounts flags a discrepancy via `Accounting Cost Corrections`, review the query and click **PM Acknowledge**, **PM Rectify & Re-Sync** (after fixing the source attendance/consumption/log), or **PM Reject Request**.

---

## 4. Procurement, Inventory, Tools & Labour Oversight

### A. Comparative Statements, RFQs & Leftovers
**Menu:** `Contractor ERP → Procurement & Material Control`
- **Comparative Statements (3-Vendor RFQ):** For bid matrices within the PM approval threshold (`approval_tier = 'pm'`), click **Project Manager Approve** (or **Decline** with reason).
- **Vendor RFQ Invitations (Portal)** & **Inter-Project Transfers (STN):** Monitor vendor quotes and inter-project material movements.
- **Leftover Material Dispositions:** Review surplus material return/transfer/write-off plans submitted by Storekeepers.

### B. Hand & Power Tool Custody & Temp Wages
**Menu:** `Contractor ERP → HR, Payroll & Workforce`
- **Hand & Power Tool Custody** and **Bulk Tool Issue / Return:** Monitor tool assignments on your project sites and resolve damaged/unreturned tools.
- **Temporary Wage Settlements (Daily):** Review computed daily wage settlements derived from site attendance.
- **Labour Cost Adjustments:** Submit project labour cost adjustments (`Submit to Manager`) when reallocating or correcting project labour charges.
- **Milestone Leave:** On leave requests overlapping project blackout periods, click **PM Acknowledge Milestone Leave** when operational coverage is arranged.

---

## 5. Finance Coordination: Retentions, PoC WIP & Petty Cash

**Menu:** `Contractor ERP → Finance & Accounting Governance`

- **Retention Register & DLP Gate:**
  - When a project's Defect Liability Period (DLP) expires and all defects/snags are resolved, open the retention record and click **PM Certify Snags Cleared**. Accounts cannot release retention funds until your snag certification is completed.
- **Project PoC WIP Schedules:**
  - Coordinate with Accounts/QS on **Certified Cumulative Progress (%)** and upload Client/Engineer Certified IPC Milestone Certificates for monthly IFRS 15 PoC WIP schedules.
- **Site Petty Cash Floats & Vouchers / Fixed Asset Register (NCA):**
  - Monitor site petty cash balances, voucher approvals, and heavy equipment/fixed assets assigned to your project sites.

---

## 6. Project Manager Analytics Reports

**Menu:** `Contractor Analytics`

- **Procurement & Stores:** `Free Stock vs. Project Stock`
- **Site Operations & HR:**
  - `Site Attendance & Workforce Cost Breakdown`
  - `Daily Cost Posting Reconciliation`
  - `Site Labour Budget vs Actual Variance`
  - Plus all Site Engineer DPR, material variance, schedule vs. actual, and site issue reports.
