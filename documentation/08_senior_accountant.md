# 08 — Senior Accountant User Manual

**Role Group:** `Senior Accountant` (`contractor_core.group_contractor_senior_accountant`)  
*Inherits all permissions of `Accountant`.*  
**Main Workspace:** **Contractor ERP** → **Executive Approval Inbox**, **Finance & Accounting Governance**, **Projects & Variations** (`Internal Budget Revisions`), **Procurement & Material Control** (`Comparative Statements`, `Physical Stock Audits`), **HR, Payroll & Workforce**, **Labor Governance**; **Contractor Analytics** → **Finance & Profitability** (including RPT, Loan, Audit, and Partner Current Account reports).

---

## 1. Role Overview & Responsibilities

As **Senior Accountant**, you act as financial controller, checker, and audit gatekeeper: clearing 3-Way Match AP exceptions, executing Step 3 payment disbursements, serving as Bank Reconciliation Checker, activating Fixed Assets and posting depreciation/impairment, executing Retention DLP GL releases, posting IFRS 15 PoC WIP and Monthly Provisions, governing Related Party (RPT) & Partner Current Accounts, auditing HR payroll/settlements, and leading the 10-Point Period Close and External Audit Queries.

---

## 2. AP 3-Way Match Clearance & Payment Release (Step 3)

- **Clear 3-Way Match Hold** (`Finance & Accounting Governance → Vendor Bills (AP)`):
  - Review the **3-Way Match Breakdown** tab on held vendor bills. If a quantity or price variance is commercially valid, click **Clear 3-Way Match Hold** (Reason Wizard required) to allow bill posting.
- **Step 3: Release & Disburse Payment** (`Finance & Accounting Governance → Vendor & Advance Payments`):
  - Once an Accountant completes Step 1 (**Certify & Prepare Payment**) and a Contractor Manager completes Step 2 (**Manager Approve Payment**), execute **Step 3: Release & Disburse Payment** to finalize and post the disbursement.

---

## 3. Bank Reconciliation Checker (Maker-Checker)

**Menu:** `Contractor ERP → Finance & Accounting Governance → Bank Reconciliations (Maker-Checker)`

1. Open reconciliations submitted by an Accountant (`Submitted for Review (Maker Done)`).
2. Verify statement closing balance, GL balance, uncleared payments, undeposited receipts, and zero variance.
3. Click **Step 2: Certify Reconciliation (Checker)** (blocked if you were the Maker who submitted it), or **Reject back to Maker** if discrepancies remain.

---

## 4. Fixed Assets (NCA), Retentions, PoC WIP & Provisions

### A. Fixed Asset Register (NCA) & Physical Verifications
**Menu:** `Contractor ERP → Finance & Accounting Governance → Fixed Asset Register (NCA)` & `Physical Asset Verifications`
- Review asset capitalization above `nca_capitalization_threshold` and click **Confirm & Activate Asset**.
- Run monthly depreciation via **Post Due Depreciation** (automatically attributes depreciation expense to the assigned project's analytic account with `cost_head = 'misc'`).
- Process asset disposals via **Dispose / Write-Off Asset** and post impairment entries from verified physical counts via **Post GL Impairment Entries**.

### B. Retention Register & DLP Release Execution
**Menu:** `Contractor ERP → Finance & Accounting Governance → Retention Register & DLP Gate`
- After DLP expiry, Project Manager snag clearance (**PM Certify Snags Cleared**), and Contractor Manager approval (**Approve Retention Release**), click **Execute Release & Post GL** to release the withheld AR/AP retention balance.

### C. Project PoC WIP Schedules
**Menu:** `Contractor ERP → Finance & Accounting Governance → Project PoC WIP Schedules`
- After Manager approval (**Approve Schedule**), click **Post WIP Entry to GL** to record Contract Asset (Under-Billing) or Contract Liability (Over-Billing) adjustments.

### D. Monthly Accounting Provisions
**Menu:** `Contractor ERP → Finance & Accounting Governance → Monthly Accounting Provisions`
1. Click **Sync HRMS Statutory EOSB** to pull current End-of-Service Gratuity liabilities from HRMS, or calculate bad-debt (ECL) and warranty provisions.
2. After Manager approval (**Approve Provision**), click **Post to General Ledger**.

---

## 5. Chart of Accounts, Loans, RPTs & Partner Current Accounts

- **Chart of Accounts (COA) Governance** (`Finance & Accounting Governance → Chart of Accounts`):
  - Propose structural COA changes or project cost-head reclassifications (`action_propose_coa_change`). Note that modifying `is_project_cost_head` or `cost_head_category` is locked to the **Managing Director**.
- **Financing & Loan Facilities** (`Finance & Accounting Governance → Financing & Loan Facilities`):
  - Track debt facilities, record drawdowns (**Confirm Drawdown**) after MD authorization, and log periodic covenant compliance (**Log Covenant Review**).
- **Related Party (RPT) Register & Partner Current Accounts** (`Finance & Accounting Governance → Related Party (RPT) Register` / `Partner Current Accounts`):
  - Monitor shareholder/affiliate transactions (preventing suspense account leakage), post approved entries (**Post GL Move**), and click **Certify Month-End Reconciliation**.

---

## 6. Auditing HR Payroll, Leaves, Tickets & Exit Settlements

**Menu:** `Contractor ERP → HR, Payroll & Workforce` (or via `Executive Approval Inbox`)

You serve as the **Financial Audit Gate** (`Audit & Approve`) before Management release on:
- **Monthly Payroll Runs (Permanent)** — verify gross/net pay, OT, advance deductions, and WPS totals, then click **Audit & Approve**.
- **Temporary Wage Settlements (Daily)** — verify site attendance wage calculations and click **Audit & Approve**.
- **Agency Invoice Reconciliations** — verify reconciled agency hours before vendor bill approval.
- **Leave Salary Requests** & **Air Ticket Allowance Requests** — verify accruals/entitlements and click **Audit & Approve**.
- **Employee Exit & EOSB Settlements** — audit gratuity, leave/ticket balances, advance recoveries, and tool deductions, then click **Audit & Approve**.

---

## 7. 10-Point Period Close & External Audit Queries

**Menu:** `Contractor ERP → Finance & Accounting Governance → Month-End / Year-End Close`

1. Click **Run Automated System Checks** and verify all **10 Monthly Gates** (and 3 extra Year-End Gates when closing a fiscal year):
   - Gate 1: Bank Reconciliations Approved
   - Gate 2: AP 3-Way Match Exceptions Cleared & Unbilled Accruals Posted
   - Gate 3: HRMS Payroll Runs Released & Monthly EOSB Provision Synced
   - Gate 4: Site Physical Inventory & Leftover Surplus Reconciled
   - Gate 5: Non-Current Asset (NCA) Depreciation Posted to Projects
   - Gate 6: Bad Debts (ECL), Stock & Warranty Provisions Reviewed
   - Gate 7: PoC Revenue & Over/Under-Billing (WIP) Posted to GL
   - Gate 8: Client & Subcontractor Retention DLP Register Audited
   - Gate 9: Related Party (RPT) & Partner Current Accounts Approved
   - Gate 10: Budget-vs-Actual Project Profitability Generated
2. Use **Inspect Records** next to any incomplete gate to clear exceptions.
3. Click **Submit for Management Review** so the Contractor Manager can lock the period.
4. Track auditor PBC inquiries under `Finance & Accounting Governance → External Audit Queries`.

**Dedicated Senior Finance Analytics (`Contractor Analytics → Finance & Profitability`):**
- `Related Party Transaction (RPT) Register`
- `Partner & Shareholder Current Account`
- `Loan Facility & Covenant Compliance`
- `External Audit Query & Adjustment Tracker`
- Plus all standard Finance & Profitability reports (`Project Profitability & Cost Variance`, `PoC WIP`, `Monthly Financial Pack`, etc.).
