# 02 — Site Engineer User Manual

**Role Group:** `Site Engineer` (`contractor_core.group_contractor_site_engineer`)  
**Main Workspace:** **Contractor ERP** → **Inquiries & Estimation**, **Projects & Variations**, **Site Operations & Daily Costs**, **Procurement & Material Control**, **Document Governance**; **Contractor Analytics** → **Site Operations & HR**.

---

## 1. Role Overview & Responsibilities

As **Site Engineer**, you execute pre-award site inspections and manage daily field operations on active projects: next-day crew scheduling, Daily Progress Reports (DPR), Daily Site Attendance & Overtime, Daily Material Consumption, Subcontractor Work Logs, Site Incidents, Material Requisitions, Goods Receipts (GRN), Inter-Project Stock Transfers, and Petty Cash Voucher approvals.

**Critical Field Governance Rules:**
- **48-Hour Site Entry Lockout:** Site logs (DPR, Attendance, Material Consumption, Subcontractor Work Logs) lock automatically after the configured lockout window (`site_entry_lock_hours`, default 48 hours). After lockout, click **Request Late Amendment** (requires PM/Manager authorization).
- **DPR Cutoff & Continuity:** DPRs submitted after the daily cutoff hour (`dpr_cutoff_hour`) are flagged as late. If the prior working day's DPR is missing, submission requires a PM override (**Authorize Missing Prior DPR Override**).

---

## 2. Pre-Award Site Inspections & Visits

**Menu:** `Contractor ERP → Inquiries & Estimation → Site Inspections & Visits`

1. Open your assigned scheduled site visit.
2. Record **Site Observations**, **Measurements**, and upload **Site Photos** and **Drawings**.
3. Click **Complete Inspection (Upload Gate)**.
   - Completing this record with attachments unlocks the Sales team's ability to create the Cost Estimate / Quotation.
4. Use **Cancel Visit** (Reason Wizard) if a visit is cancelled.

---

## 3. Daily Site Operations Workflow

**Menu:** `Contractor ERP → Site Operations & Daily Costs`

### A. Next-Day Site Staff Schedules
**Menu:** `Site Staff Schedules`
1. Create a schedule for the upcoming workday and select the **Project**.
2. Add operatives and shifts, or click **Copy Previous Schedule** to reuse the prior day's crew.
3. Click **Confirm & Generate Attendance** to lock the schedule and pre-populate the next day's attendance sheet.

### B. Daily Progress Reports (DPR)
**Menu:** `Daily Progress Reports (DPR)`
1. Create today's DPR for your assigned **Project**, specifying **Report Date**, **Cost Head**, **Work Package**, physical progress achieved, manpower/equipment summary, and site photos.
2. Click **Submit to PM** before the daily cutoff hour.
   - If the previous day's DPR was not submitted, the Project Manager must click **Authorize Missing Prior DPR Override** before approval.
   - If locked after 48 hours, click **Request Late Amendment** with justification.

### C. Daily Site Attendance & Overtime (OT)
**Menu:** `Daily Site Attendance & OT`
1. Open the auto-generated attendance sheet (or click **New** and select **Project** + **Date**).
2. Use helper buttons:
   - **Load Scheduled / Previous Crew** to populate operatives.
   - **Mark All Present** for quick entry, then adjust absences/no-shows or unscheduled additions.
   - Enter Regular Hours and Overtime Hours, then click **Verify All OT**.
3. Click **Submit to PM** for Project Manager approval and labour costing.

### D. Site Material Consumption
**Menu:** `Site Material Consumption`
1. Create a daily consumption log for your **Project** and click **Load Issued Site Materials** to pull materials issued to the site location.
2. Record **Consumed Today Qty**, **Returned Qty**, and **Work Location**.
   - Deviations beyond the company's **Material Variance Tolerance (%)** are highlighted for reconciliation.
3. Click **Submit to Storekeeper** (Storekeeper reconciles store receipts before PM final approval and cost posting).

### E. Subcontractor Daily Work Logs
**Menu:** `Subcontractor Daily Work Logs`
1. Log daily measured work executed by subcontractor crews (`crew_type = 'subcontractor'`), selecting **Project**, **Subcontractor**, **Work Package**, **Site Verified Qty**, and **Agreed Unit Rate**.
2. Click **Submit to PM** so the Project Manager can certify daily output and accrue cost.

### F. Site Obstructions & Incidents
**Menu:** `Site Obstructions & Incidents`
1. Log safety incidents, client delays, permit holds, or material obstructions against the **Project** (used for delay claims and Project 360° open-issue KPIs).
2. Once mitigated, click **Resolve & Close Issue**.

---

## 4. Material Requisitions, Stock Checks & Transfers

**Menu:** `Contractor ERP → Procurement & Material Control`

### A. Check Consolidated Stock Before Requesting Purchase
**Menu:** `Consolidated Stock Availability`  
Always check whether required materials are already available in the Central Warehouse or as surplus at another project site before raising a purchase requisition.

### B. Material Requisitions (MR)
**Menu:** `Material Requisitions (MR)`
1. Click **New**, select the **Project**, **Required Date**, and **Purpose**.
2. Mark **Stock Checked** (or click **Check Consolidated Stock** in the form header to launch the Consolidated Multi-Project Stock Check wizard and optionally generate an Inter-Project Transfer).
3. Add required products, quantities, and estimated unit costs.
4. Review the **Remaining Budget (Before MR)** and **Budget Health** bar at the bottom of the form (`Within Budget` vs `Exceeds Budget - Override Required`).
5. Click **Submit for Approval**.
   - If declined, click **Revise & Resubmit (New Version)** to adjust and re-submit.

### C. Inter-Project Transfers (STN)
**Menu:** `Inter-Project Transfers (STN)`
- When transferring surplus stock from a donor project to a receiving project:
  1. Click **Submit to Donor Engineer**.
  2. If you are the donor project's engineer, click **Donor Engineer Approve** to release the materials for Manager approval and Storekeeper execution.

### D. Goods Receipts (GRN)
**Menu:** `Goods Receipts (GRN)`  
Inspect incoming site deliveries against Purchase Orders and validate quantities received at site.

---

## 5. Site Petty Cash Voucher Approval & Variation Inputs

- **Petty Cash Vouchers:** Site Engineers are authorized to review scanned cash receipts attached to site vouchers and click **Approve Voucher** (via PM/Accounts coordination when accessing vouchers).
- **Projects & Variations:** View **Active Contractor Projects** (`Contractor ERP → Projects & Variations → Active Contractor Projects`) and initiate/review **Variation Orders (VO)** or **Contracting Leads & Inquiries** as needed.

---

## 6. Site Engineer Analytics Reports

**Menu:** `Contractor Analytics → Site Operations & HR`

- **DPR Compliance & Submission Timeliness** — monitor on-time vs. late DPR submissions.
- **Daily Site Material Consumption Variance** — track site wastage/variance against issued materials.
- **Site Incident, Delay & Safety Obstruction Log** — review open and closed site issues.
- **48h Locked Entries Late Amendment Register** — audit late amendment requests.
- **Next-Day Site Schedule vs Actual Attendance** — compare scheduled vs. actual site turnout.
