# 10 — Managing Director (MD) User Manual

**Role Group:** `Managing Director` (`contractor_core.group_contractor_md`)  
*Inherits all permissions of `Contractor Manager` and all subordinate Contractor ERP roles.*  
**Main Workspace:** **Contractor ERP** → **Executive Approval Inbox** & all governance modules; **Contractor Analytics** → Executive & Finance dashboards.

---

## 1. Role Overview & Executive Authorities

As **Managing Director**, you hold final executive sign-off authority for high-value thresholds, escalated SLAs, debt and related-party governance, Chart of Accounts structural changes, Emergency PO post-facto audits, and statutory audit adjustments.

---

## 2. Executive Approval Inbox & Escalations

**Menu:** `Contractor ERP → Executive Approval Inbox`

- Items escalated due to **24h / SLA Breaches** (Quotations, Material Requisitions, etc.) or exceeding **MD Financial Thresholds** appear in your inbox with red/amber SLA indicators.
- Click **Approve**, **Decline**, or **Open** to inspect supporting attachments, version history, and manager endorsements before signing off.

---

## 3. High-Value Commercial, Budget & Procurement Sign-Offs

1. **Variation Orders (VO)** (`Projects & Variations → Variation Orders (VO)`):
   - Automatically routed for **Managing Director Approve** when VO value meets/exceeds `vo_md_approval_threshold` or cumulative VOs exceed `vo_cumulative_ratio_trigger_pct` of the original contract.
2. **Internal Budget Revisions** (`Projects & Variations → Internal Budget Revisions`):
   - Revisions with `|revision_amount| >= internal_budget_rev_md_threshold` require Manager endorsement followed by **Managing Director Approve**.
3. **Comparative Statements & Purchase Orders** (`Procurement & Material Control`):
   - Bid matrices and POs meeting/exceeding `po_md_approval_threshold` require **Managing Director Approve** / **MD Approve PO** before PO confirmation.
4. **High-Value Inventory Dispositions & Stock Audits:**
   - Authorize **Managing Director Approve** on high-value Leftover Material Dispositions and Physical Stock Audits (SAN).
5. **Emergency Purchase Post-Facto Audit (`Procurement & Material Control → Purchase Orders`):**
   - Review all Emergency POs under the **Contractor Governance & Emergency Audit** tab (or via `Contractor Analytics → Procurement & Stores → Emergency PO MD Post-Facto Review Log`).
   - Click **Accept Emergency Audit** if compliant, or **Flag Audit Exception** (with review notes) if policy was misused.

---

## 4. Exclusive Financial, Debt, RPT, COA & Audit Controls

**Menu:** `Contractor ERP → Finance & Accounting Governance`

1. **Financing & Loan Facilities (`Financing & Loan Facilities`):**
   - Exclusively execute **MD Authorize Facility** before drawdowns or covenant bookings can proceed.
2. **Related Party Transactions & Partner Current Accounts (`Related Party (RPT) Register` / `Partner Current Accounts`):**
   - Execute **Approve Material RPT** for related-party transactions exceeding `rpt_materiality_threshold`, and **MD Approve** on Partner/Shareholder Current Account entries.
3. **Chart of Accounts (COA) Governance Lockout (`Chart of Accounts`):**
   - Modifying `Is Project Cost Head Account` or `Project Cost Head Classification` on any GL account is strictly locked to the Managing Director.
   - Review Senior Accountant proposals endorsed by the Manager and execute final MD COA approval (`action_md_approve_coa`), recording an immutable entry in `contractor.account.mapping.history`.
4. **External Audit Queries (`External Audit Queries`):**
   - Execute **MD Authorize Audit Adjustment** for statutory/external auditor adjustments during period close.

---

## 5. Executive KPIs & Analytics

**Menu:** `Contractor Analytics`

Key executive views across the business:
- **Finance & Profitability:** `Project Profitability & Cost Variance`, `PoC WIP & Over/Under-Billing Schedule`, `Monthly Financial Pack & Close KPIs`, `Loan Facility & Covenant Compliance`, `Related Party Transaction (RPT) Register`, `External Audit Query & Adjustment Tracker`.
- **Sales & Variations:** `Margin Erosion & Floor Compliance Analysis`, `VO Cumulative Impact vs Contract Value`, `Lead-to-Project Win Rate Analysis`.
- **Procurement & Stores:** `Budget Override Register with Approver`, `Emergency PO Frequency by Project & Month`, `Emergency PO MD Post-Facto Review Log`.
- **Site Operations & HR:** `Site Labour Budget vs Actual Variance`, `End-of-Service Gratuity (EOSB) Liability`, `Payroll Summary by Workforce Track`.
