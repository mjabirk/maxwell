# 07 — Accountant User Manual

**Role Group:** `Accountant` (`contractor_core.group_contractor_accountant`)  
**Main Workspace:** **Contractor ERP** → **Finance & Accounting Governance**, **Site Operations & Daily Costs**, **Projects & Variations**, **Procurement & Material Control**, **HR, Payroll & Workforce**, **Document Governance**; **Contractor Analytics** → all 4 reporting categories.

---

## 1. Role Overview & Responsibilities

As **Accountant**, you handle day-to-day construction accounting: verifying Project Code & Analytic compliance on all postings, posting Daily Project Cost Postings (DCP), issuing Customer Invoices and receipts, processing Vendor Bills through the 3-Way Match gate, preparing Vendor/Advance Payments (Step 1 of 3-Step Maker-Checker), managing Site Petty Cash Floats & Vouchers, preparing Bank Reconciliations (Maker), maintaining Fixed Asset verifications, preparing Retention/PoC WIP schedules, and assisting with Month-End Period Close.

**Mandatory Project Code Rule:**  
All operational income and expense lines (`account.move.line`) on new invoices, vendor bills, and project-linked journal entries strictly require a **Project Code** (`project_id`), which automatically syncs 100% `analytic_distribution` to the project's Analytic Account (entries prior to the configured `project_restriction_start_date` or marked `Imported Legacy Record` are exempt).

---

## 2. Daily Project Cost Postings (DCP) & Corrections

**Menu:** `Contractor ERP → Site Operations & Daily Costs → Daily Project Cost Postings`

1. Click **Run Daily Completeness Check** to identify active projects with missing DPR/site logs for a date.
2. Review each project's daily cost summary (Labour + Material Consumption + Subcontractor Work Log accruals).
3. If accurate, click **Post to Budget & Accounts** to create and post the GL journal entry tagged by `project_id`, `cost_head`, and `analytic_distribution` and refresh Project Master Budget actuals.
4. If numbers look wrong (e.g., wrong hours or material qty), click **Flag Correction to PM** to create an **Accounting Cost Correction** (`Site Operations & Daily Costs → Accounting Cost Corrections`) for the Project Manager to rectify.

---

## 3. Accounts Receivable (AR): Invoicing & Receipts

**Menu:** `Contractor ERP → Finance & Accounting Governance`

- **Customer Invoices (AR):**
  - Create progress/milestone invoices linked to **Project Code** (`project_id`).
  - Print Maxwell's custom tax invoice PDF (`Print → Invoices`, `maxwell_custom`).
  - Monitor overdue invoices via `Contractor Analytics → Finance & Profitability → AR Aging & Milestone Escalation Log`.
- **Customer Receipts:**
  - Record and reconcile client collections against posted invoices.

---

## 4. Accounts Payable (AP), 3-Way Match & Payment Step 1

### A. Vendor Bills (AP) & 3-Way Match Hold
**Menu:** `Contractor ERP → Finance & Accounting Governance → Vendor Bills (AP)`

1. Ensure the **Project Code** is set on the bill and bill lines.
2. Open the **3-Way Match Breakdown** tab to compare **PO Qty / Price** vs. **GRN Accepted Qty** vs. **Invoice Qty / Price**:
   - **Matched:** Safe to post.
   - **Exception (`3-Way Match Hold Active`):** Posting and payment release are blocked if billed qty exceeds GRN qty (beyond tolerance) or billed price exceeds PO price. Escalate to Senior Accountant / Manager to **Clear 3-Way Match Hold** if justified.
3. **Vendor Mobilization Advances:** If the **Open Vendor Mobilization Advance** alert appears, click **Apply Vendor Advance** to deduct unadjusted advances on the bill.

### B. Vendor & Advance Payments (3-Step Maker-Checker — Step 1)
**Menu:** `Contractor ERP → Finance & Accounting Governance → Vendor & Advance Payments`

1. Create the payment (enable **Is Vendor Advance** and link the **Purchase Order** if paying a mobilization advance).
2. Verify supporting bills/PO/GRN and click **Step 1: Certify & Prepare Payment**.
   - Routes to Contractor Manager for **Step 2: Manager Approve Payment**, then Senior Accountant/Manager for **Step 3: Release & Disburse Payment**.

---

## 5. Site Petty Cash Floats, Vouchers & Cost Head Assignment

**Menu:** `Contractor ERP → Finance & Accounting Governance → Site Petty Cash Floats` & `Petty Cash Vouchers`

1. **Replenish Imprest Float:** On a Site Petty Cash Float, click **Replenish Imprest Float** to top up cash balances.
2. **Petty Cash Vouchers:**
   - Ensure a scanned receipt/bill is attached (mandatory hard-stop).
   - Select the **Project**, **Expense Account**, and **Budget Cost Head (`cost_head`)**:
     - `Labour Cost (Block 1)` (`labour`)
     - `Material Cost (Block 2)` (`material`)
     - `Legal & Permits (Block 3)` (`legal`) — use for municipality/permit/gate-pass fees
     - `Miscellaneous & Indirects (Block 4)` (`misc`) — use for site welfare, logistics, testing, utilities
     - `Subcontractor Package` (`subcontractor`)
   - Click **Approve Voucher** (if not already approved by Site Engineer), then **Disburse Cash** (validates float balance and posts the GL entry tagged with `project_id`, `analytic_distribution`, and `cost_head`).

> **Note on Vendor Bills & Manual Journal Entries:** While `account.move.line` supports `cost_head` in the database, standard Vendor Bill / Journal Entry line views do not display a `cost_head` column by default; untagged expense lines default to `material` (Block 2) on the Project Master Budget.

---

## 6. Bank Reconciliations (Maker Role)

**Menu:** `Contractor ERP → Finance & Accounting Governance → Bank Reconciliations (Maker-Checker)`

1. Create a reconciliation sheet for a **Bank Journal** and **Cutoff Date**, and enter the bank statement **Closing Balance**.
2. Click **Fetch Outstanding Bank Items** to pull GL balances, uncleared payments, and undeposited receipts.
3. Reconcile matched items until variance is resolved, then click **Step 1: Submit for Audit (Maker)**.
   - Segregation of duties prevents the Maker from self-certifying Step 2 (Checker must be a Senior Accountant or Manager).

---

## 7. Fixed Assets, Retentions, PoC WIP & Month-End Close

- **Fixed Asset Register (NCA)** & **Physical Asset Verifications:**
  - Draft asset records (`Compute Depreciation Schedule`) and run site verifications (`Load Site / Yard Assets` → `Submit Verification`).
- **Retention Register & DLP Gate:**
  - Monitor held client AR and subcontractor AP retentions and track DLP expiry dates.
- **Project PoC WIP Schedules (`Contractor ERP → Finance & Accounting Governance → Project PoC WIP Schedules`):**
  1. Select **Project Site** and **Month-End Period Date**.
  2. Click **Fetch Contract & Invoiced Amounts** to pull revised contract value and cumulative billed amounts.
  3. Enter **Certified Cumulative Progress (%)** and upload Client/Engineer IPC Certificates if certificate-based.
  4. Click **Submit WIP Schedule** (shows **Under-Billing / Contract Asset** or **Over-Billing / Contract Liability** variance) for Manager approval and Senior Accountant GL posting.
- **Month-End / Year-End Close (`Contractor ERP → Finance & Accounting Governance → Month-End / Year-End Close`):**
  - Click **Run Automated System Checks** to evaluate the 10 period-close gates and use **Inspect Records** links to resolve any open exceptions before Senior Accountant review.

---

## 8. Viewing Project Budgets, Project P&L & Financial Analytics

- **Project Budget:** `Contractor ERP → Projects & Variations → Project Master Budgets` (or `Active Contractor Projects` → **Master Budget** / **Project 360° Health Summary**).
- **Project Profit & Loss (Profitability):** `Contractor Analytics → Finance & Profitability → Project Profitability & Cost Variance` (List, Pivot, Graph: Approved Budget, Committed Spend, Actual Incurred Cost, Total Certified Billings, Gross Margin / (Loss), Cost Overrun %).
- **Other Finance Reports (`Contractor Analytics → Finance & Profitability`):**
  - `PoC WIP & Over/Under-Billing Schedule`
  - `Retention Money & DLP Expiry Ageing`
  - `Bank Rec Status & Variance Tracker`
  - `AR Aging & Milestone Escalation Log` & `AP Aging & Trade Payables Schedule`
  - `Petty Cash Float Reconciliation Sheet`
  - `Fixed Asset Depreciation Schedule`
  - `10-Point Period-End Close Checklist`
  - `Monthly Financial Pack & Close KPIs`
