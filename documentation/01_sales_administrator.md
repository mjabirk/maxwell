# 01 — Sales Administrator User Manual

**Role Group:** `Sales Administrator` (`contractor_core.group_contractor_sales_admin`)  
**Main Workspace:** **Contractor ERP** → **Inquiries & Estimation**, **Projects & Variations**, **Document Governance**; **Contractor Analytics** → **Sales & Variations**.

---

## 1. Role Overview & Responsibilities

As **Sales Administrator**, you manage the front-end commercial lifecycle from initial client inquiry through quotation drafting, management approval, client dispatch, follow-ups, negotiation, signed acceptance, and handover into an active Project & Master Budget.

**Key Governance Rules:**
- **Site Visit Upload Gate:** You cannot create a Cost Estimate / Quotation from a Lead until at least one Site Inspection & Visit is marked **Completed** with photos/drawings attached.
- **Margin Floor Compliance:** Quotations below the company's **Minimum Quotation Margin (%)** cannot be submitted unless a Contractor Manager approves a **Margin Override**.
- **Dispatch Gate:** You cannot email, print, or dispatch a quotation to a client while it is in `Draft` or `Submitted` status; formal Manager approval is mandatory first.
- **Customer Acceptance Gate:** A quotation cannot be converted to a Project or confirmed as a Sales Order without uploaded client acceptance documents (Signed Quote, LPO, or Contract).

---

## 2. Managing Contracting Leads & Inquiries

**Menu:** `Contractor ERP → Inquiries & Estimation → Contracting Leads & Inquiries`

1. Click **New** to create an inquiry.
2. Fill mandatory lead fields:
   - **Customer (`partner_id`)**, **Contact Name**, **Inquiry Source**, **Description / Scope**, and **Assigned Manager**.
3. Move leads through controlled contractor stages (`Open` → `Site Visit` → `Quoted` → `Sent to Client` → `Negotiation` → `Won` / `Lost` / `On Hold` / `Declined`).
4. **Putting On Hold, Marking Lost, or Declining:**
   - Click **Put On Hold**, **Mark as Lost**, or **Decline Inquiry**.
   - The **Mandatory Reason Wizard** opens; enter a clear commercial justification before the status updates.
5. **Reopening a Lead:**
   - Click **Reopen Lead**. If the lead was closed longer than the company's reassessment threshold, the system flags **Requires Fresh Cost Review**, blocking quotation submission until a Contractor Manager clears it via **Attest Fresh Cost Review**.

**Menu:** `Contractor ERP → Inquiries & Estimation → Customers`  
Maintain client master records (billing address, TRN/tax details, primary contacts).

---

## 3. Coordinating Site Inspections & Visits

**Menu:** `Contractor ERP → Inquiries & Estimation → Site Inspections & Visits`

1. From a Lead, click **Schedule Site Visit** (or create a record directly from the menu).
2. Assign the **Site Engineer**, **Scheduled Date**, and **Site Location / Notes**.
3. Wait for the Site Engineer to complete the site survey, upload measurements/photos/drawings, and click **Complete Inspection (Upload Gate)**.
4. Once completed, return to the Lead and click **Create Cost Estimate**.

---

## 4. Creating 4-Block Cost Estimates & Quotations

**Menu:** `Contractor ERP → Inquiries & Estimation → Cost Estimates & Quotations`

Every contractor quotation uses a structured **4-Block Cost Estimation** notebook tab:

1. **Block 1 — Labor Cost Estimation (`est_labour_line_ids`):**
   - Specify Worker Category (`Permanent` / `Temporary`), Trade, Role/Designation, Calculation Mode (`Hours × Rate` or `Lump Sum`), Estimated Hours/Direct Amount, and Rate.
2. **Block 2 — Material Cost Estimation (`est_material_line_ids`):**
   - Select catalog products or enter a non-catalog **New SKU** with mandatory **Cost Basis Justification**.
3. **Block 3 — Legal, Permits & Statutory Fees (`est_legal_line_ids`):**
   - Add municipality fees, civil defense permits, road occupancy charges, and gate passes.
4. **Block 4 — Miscellaneous & Site Indirects (`est_misc_line_ids`):**
   - Add logistics, PPE, site welfare, temporary power/water, and lab testing costs.
5. **Configure Margin & Payment Terms:**
   - Choose **Margin Type** (`Percentage` or `Fixed Amount`) and enter the margin value.
   - Monitor the **Live Margin & Cost Simulator** banner on the quotation header to verify **Total Estimated Cost**, **Proposed Margin %**, and **Proposed Quotation Value**.
   - Set **Payment Terms**.
6. **Submit for Manager Approval:**
   - Click **Submit for Manager Approval**.
   - *Submission Hard-Stops:* Labor cost must be `> 0`, Material cost must be `> 0`, Payment Terms must be set, any Fresh Cost Review flag must be cleared, and **Proposed Margin %** must meet the company minimum (unless Manager clicks **Approve Margin Override**).
   - Once submitted, the quotation becomes read-only (commercial fields locked) and enters the Manager's approval queue (`Quotation Approvals`).

---

## 5. Dispatch Gate, Follow-Ups & Client Negotiation

### A. Dispatching an Approved Quotation
1. Once the Contractor Manager clicks **Manager Approve (As-Is)** or **Manager Edit & Approve (v2 Snapshot)**, an SLA release countdown starts (`Sales Release SLA`).
2. Click **Sales Release: Dispatch to Client** to unlock client communication and dispatch the quote.
3. To print Maxwell's formatted quotation PDF, use **Print → Quotation / Order** (`maxwell_custom`).

### B. Follow-Ups & Non-Conversion Tracking
**Menu:** `Contractor ERP → Inquiries & Estimation → Quotation Follow-ups`
- Track sent quotes awaiting client response.
- Click **Update Non-Conversion Status** to record structured client feedback and follow-up milestones when quotes remain open beyond the benchmark period.

### C. Client Negotiation & Revisions
1. If the client requests scope or price changes:
   - Click **Log Client Negotiation** to open the negotiation wizard, attach client correspondence/notes, archive a **Version Snapshot**, and re-route for Manager approval.
   - Or click **Revise Quotation (New Version)** / **Generate New Quotation (New Revision)** to issue a controlled revision while preserving v1 history.
2. If the client rejects the offer, click **Mark as Lost** or **Client Declined** (Reason Wizard required).

---

## 6. Customer Acceptance & Project Conversion

When the client awards the contract:

1. Open the approved/dispatched quotation and upload the signed acceptance document(s) (**Signed Quote**, **LPO**, or **Contract**).
2. Click **Record Customer Acceptance**.
3. Click **Convert to Active Project & Master Budget**:
   - Generates a unique **Project Code** (e.g., `PRJ-2026-0001`).
   - Creates the `project.project` record, links its dedicated **Analytic Account**, and sets **Baseline Contract Value**.
   - Automatically initializes the **Project Master Budget** (`contractor.project.budget`) carrying forward all 4 estimation blocks as baseline budget lines.
   - Confirms the underlying Sales Order (`sale`).

> **Note:** Projects generated from a Sales Order are protected by the platform's **Project Deletion Guard** and cannot be deleted.

---

## 7. Variation Orders (VO) & Document Governance

**Menu:** `Contractor ERP → Projects & Variations → Variation Orders (VO)`

1. Click **New** and select the active **Project**.
2. Enter the **Scope Narrative**, **Reason Type**, **Schedule Impact (Days)**, and fill the 4 cost blocks (Labor, Material, Legal, Misc) + VO billing value.
3. Click **Submit for Review** (routes to Contractor Manager, and to **Managing Director** if value or cumulative VO ratio exceeds company thresholds).
4. Once internally approved, click **Send to Client**.
5. After uploading client signed VO acceptance, click **Record Client Acceptance** so the Project Manager / Manager can integrate it into the Master Budget (`VO 1`, `VO 2`, ...).

**Menu:** `Contractor ERP → Document Governance → Version Snapshots`  
View immutable historical JSON/HTML snapshots of all quotation revisions and negotiation changes.

---

## 8. Sales Analytics Reports

**Menu:** `Contractor Analytics → Sales & Variations`

| Report | Purpose |
|---|---|
| **Lead Pipeline Funnel Analysis** | Tracks inquiry volume and conversion across contracting stages. |
| **Lead-to-Project Win Rate Analysis** | Measures won vs. lost/declined leads by salesperson and source. |
| **Loss & Decline Reason Analysis** | Breaks down lost/declined quotes and inquiries by reason. |
| **Quotation Approval SLA Timeframe** | Monitors Manager turnaround time vs. SLA hours. |
| **Quotation Ageing Analysis** | Highlights aging open/sent quotations. |
| **Quotation-to-Invoice Conversion Time** | Tracks elapsed days from quotation to project/first invoice. |
| **Non-Converted Approved Quotations** | Lists approved quotes not yet accepted/converted. |
| **Quotation Revision History & Negotiation Log** | Audits multi-version quote revisions and margin changes. |
| **Draft Estimation Stagnation Report** | Flags draft estimates idle beyond stagnation days. |
| **Margin Erosion & Floor Compliance Analysis** | Compares proposed vs. floor margin and override usage. |
| **Sales-to-Project Release SLA Timeframe** | Measures Sales Admin dispatch speed after Manager approval. |
| **Pending Client Sign-Off Handover** | Tracks accepted/approved deals pending final handover. |
| **Variation Order (VO) Register** | Full list of VOs, status, and cost/billing values. |
| **VO Approval SLA Timeframe** | Tracks approval cycle times for Variation Orders. |
| **VO Cumulative Impact vs Contract Value** | Monitors total VOs as a percentage of initial contract award. |
| **Declined Variation Order Analysis** | Reviews rejected VOs and reasons. |
