# 09 — Contractor Manager User Manual

**Role Group:** `Contractor Manager` (`contractor_core.group_contractor_manager`)  
*Inherits all permissions of `Project Manager`, `Sales Administrator`, `Procurement Officer`, `Storekeeper`, `Senior Accountant`, and `HR Officer`.*  
**Main Workspace:** **Contractor ERP** (all operational & governance menus) and **Contractor Analytics** (all 70 reports).

---

## 1. Role Overview & Responsibilities

As **Contractor Manager**, you provide operational and financial oversight across the entire business: reviewing and approving quotations, margins, budgets, variation orders, procurement matrices, emergency purchases, HR payroll releases, payments, retentions, provisions, and accounting period locks.

---

## 2. Executive Approval Inbox (Central Command Queue)

**Menu:** `Contractor ERP → Executive Approval Inbox`

1. Displays all pending approvals across Quotations, Variation Orders, Material Requisitions, Comparative Statements, Purchase Orders, Payments, Payroll Runs, and Period Close schedules in List or Kanban view.
2. Color-coded SLA badges highlight urgency:
   - **On Track** (green) | **Nearing SLA** (amber) | **SLA Breached** (red)
3. Actions on each row:
   - **Approve** — quick-approve directly from the inbox.
   - **Decline** — decline/return with mandatory reason.
   - **Open** — open the full source document for detailed review.
   - **Refresh Inbox** — rescan all queues on demand.

---

## 3. Commercial & Estimation Approvals

**Menus:** `Inquiries & Estimation → Quotation Approvals` & `Projects & Variations → Variation Orders (VO)`

- **3-Option Quotation Review:**
  - **Manager Approve (As-Is):** Approves the estimate and starts the Sales Admin dispatch SLA timer.
  - **Manager Edit & Approve (v2 Snapshot):** Archives v1 as an immutable snapshot, applies manager adjustments, and approves v2.
  - **Manager Return (Correction):** Returns to Sales Admin with mandatory correction notes.
- **Margin & Cost Overrides:**
  - **Approve Margin Override** when strategic bids fall below `min_quotation_margin_pct`.
  - **Attest Fresh Cost Review** on reopened leads flagged for cost re-verification.
- **Variation Orders (VO):**
  - Click **Manager Approve**, **Return for Revision**, or **Decline**. (VOs above `vo_md_approval_threshold` or `vo_cumulative_ratio_trigger_pct` escalate to the Managing Director.)

---

## 4. Budget & Procurement Governance

**Menus:** `Projects & Variations` & `Procurement & Material Control`

- **Budget Overrun Override:** On a Project Master Budget, click **Authorize Budget Overrun Override** (Reason Wizard) to permit procurement beyond remaining budget when justified.
- **Internal Budget Revisions:** Click **Manager Approve** or **Decline** (`>= internal_budget_rev_md_threshold` escalates to MD).
- **Material Requisitions (MR):** Click **Manager Approve** or **Decline**.
- **Comparative Statements (3-Vendor RFQ):** Click **Manager Approve** or **Decline** (`>= po_md_approval_threshold` routes to MD).
- **Emergency Purchases:** Review the emergency justification on the PO and click **Authorize Emergency Purchase** (subject to `emergency_po_cap` and post-facto MD audit).
- **GRN Over-Delivery & Inventory Transfers:**
  - Click **Authorize Excess Delivery** on GRNs exceeding delivery tolerance.
  - Click **Manager Approve** on Inter-Project Transfers (STN), **Manager / PM Approve** on Leftover Material Dispositions, and **Manager Approve** on Physical Stock Audits (SAN).

---

## 5. HR, Payroll & Workforce Authorizations

**Menu:** `Contractor ERP → HR, Payroll & Workforce`

- **Workforce Governance:** **Reclassify Workforce Category** and **Approve Hourly Rate Override** on employee records; **Approve & Post Cost** on Labour Cost Adjustments.
- **Payroll & Disbursement Releases (after Senior Accountant Audit):**
  - Monthly Payroll Runs (Permanent): **Release & Disburse**
  - Temporary Wage Settlements (Daily): **Disburse Wages**
  - Leave Salary Requests: **Disburse Leave Salary**
  - Air Ticket Allowance Requests: **Disburse Allowance / Book Ticket**
  - Employee Advances & Loans: **Management Approve**
  - Employee Exit & EOSB Settlements: **Authorize Tool Clearance Exception** (if needed) and **Release Settlement & Revoke Access**

---

## 6. Finance, Treasury & Period Close Governance

**Menu:** `Contractor ERP → Finance & Accounting Governance`

- **Payments (3-Step Maker-Checker):** Perform **Step 2: Manager Approve Payment** after Accountant preparation (before Senior Accountant release).
- **3-Way Match & Retentions:** **Clear 3-Way Match Hold** on justified bill exceptions; **Approve Retention Release** after PM snag certification.
- **PoC WIP, Assets & Provisions:**
  - **Approve Schedule** on Project PoC WIP Schedules.
  - **Approve Discrepancies** on Physical Asset Verifications.
  - **Approve Provision** on Monthly Accounting Provisions.
- **RPT & COA Endorsement:**
  - **Approve Material RPT** on Related Party transactions (below/alongside MD rules).
  - Endorse proposed Chart of Accounts changes (`action_manager_approve_coa`) for MD final sign-off.
- **Month-End / Year-End Period Close:**
  - Review the 10-Point (or 13-Point Year-End) checklist, click **Year-End Manager Sign-Off**, **Approve External Auditor Access** when needed, and click **Formally Lock Accounting Period**.
  - Only a Contractor Manager can click **Reopen Closed Period** (with mandatory audit justification).

---

## 7. Analytics & Project P&L Oversight

Use **Contractor Analytics** across all 4 sections (`Sales & Variations`, `Procurement & Stores`, `Site Operations & HR`, `Finance & Profitability`) — especially **Project Profitability & Cost Variance**, **PoC WIP & Over/Under-Billing Schedule**, **Margin Erosion & Floor Compliance Analysis**, **Budget Override Register**, and **Monthly Financial Pack & Close KPIs**.
