# 04 — Procurement Officer User Manual

**Role Group:** `Procurement Officer` (`contractor_core.group_contractor_procurement_officer`)  
**Main Workspace:** **Contractor ERP** → **Procurement & Material Control**, **Projects & Variations**, **HR, Payroll & Workforce** (`Manpower Supply SLAs`), **Document Governance**; **Contractor Analytics** → **Procurement & Stores**.

---

## 1. Role Overview & Responsibilities

As **Procurement Officer**, you convert approved Material Requisitions (MR) into stock transfers or compliant external purchases: enforcing internal stock checks first, collecting 3-vendor quotations via the Zero-Login RFQ Portal, evaluating Comparative Statements, issuing Purchase Orders (Project POs, Central Store Replenishments, and Emergency POs), and managing supplier master records and Manpower Supply SLAs.

**Key Procurement Governance Rules:**
- **Budget Hard-Stop:** Every project-linked MR, Comparative Statement, and PO is validated against the project's **Remaining Budget** for that cost head (`contractor.project.budget.check_budget_availability`). Exceeding remaining budget blocks confirmation unless a Contractor Manager grants a **Budget Overrun Override**.
- **Stock-First Check:** Always inspect **Consolidated Stock Availability** before external buying to transfer idle/free stock via **Stock Transfer Notes (STN)** where available.
- **3-Vendor RFQ Rule:** Purchases at or above the company's **RFQ 3-Vendor Threshold** require a Comparative Statement comparing 3 vendor quotations (or a documented sole-source justification).
- **PO MD Threshold:** Purchase Orders meeting or exceeding **PO MD Approval Threshold** require Managing Director sign-off before confirmation.

---

## 2. Processing Material Requisitions & Stock Checks

**Menu:** `Contractor ERP → Procurement & Material Control → Material Requisitions (MR)`

1. Filter for requisitions in `Approved` state (`Manager Approve` completed).
2. Click **Check Consolidated Stock** (or open `Consolidated Stock Availability`) to inspect stock across Central Warehouse and all Project Sites.
   - If stock exists at another site or warehouse, click **Create STN** / **Create Stock Transfer Note** directly from the wizard instead of ordering externally.
3. Choose the appropriate procurement path:
   - **Below RFQ Threshold (`is_below_rfq_threshold`):** Click **Create Direct PO (Below RFQ Threshold)** to create a draft Purchase Order directly.
   - **At or Above RFQ Threshold:**
     - Click **Send RFQ to Vendors (Portal)** to invite vendors directly from the MR, and/or
     - Click **Create Comparative Statement (RFQ Matrix)** to build a 3-vendor comparison.

---

## 3. Managing the Vendor RFQ Portal

**Menu:** `Contractor ERP → Procurement & Material Control → Vendor RFQ Invitations (Portal)`

1. From an MR or Comparative Statement, click **Send RFQ to Vendors (Portal)** to launch the send wizard, select multiple vendors, set the **Submission Deadline**, and send invitation emails containing unique tokenized links (`/rfq/quote/<id>/<token>`).
2. Track invitation statuses (`Draft` → `Sent` → `Submitted` → `Approved` / `Expired`).
3. Use **Send / Resend Link** if a vendor needs the portal link resent.
4. Once a vendor submits their prices and PDF quote on the portal (`Submitted`):
   - Review quoted unit prices, delivery lead time, payment terms, and uploaded quotation PDF.
   - Click **Approve & Sync to Comparative Statement** to push the vendor's pricing into the Comparative Statement matrix.
   - If a vendor needs to correct their quote, click **Reopen for Vendor** to unlock their portal link.

---

## 4. Comparative Statements (3-Vendor RFQ Matrix)

**Menu:** `Contractor ERP → Procurement & Material Control → Comparative Statements (3-Vendor RFQ)`

1. Open the Comparative Statement linked to the Material Requisition.
2. Verify 3 vendor quotes are populated (or enter documented **Sole-Source Justification** if fewer than 3 vendors are available).
3. Select the recommended winning vendor/lines and click **Submit Evaluation Matrix**.
4. Approval routing:
   - Within PM threshold: **Project Manager Approve** (or **Manager Approve**).
   - Standard value: **Manager Approve**.
   - Exceeding PO MD Threshold: **Managing Director Approve**.
5. Once approved, click **Award & Generate Purchase Order(s)** to auto-generate draft Purchase Order(s) linked to the MR, CS, and Project.

---

## 5. Purchase Orders, Revisions & Emergency Purchases

**Menu:** `Contractor ERP → Procurement & Material Control → Purchase Orders`

### A. Project PO vs. Central Store Replenishment
- **Project Purchase (Default):** Select **Project Code** (`project_id`), **Material Requisition**, and **Comparative Statement**. Monitor the **Remaining Budget (Before PO)** and **Budget Health** banner (`Within Budget` vs `Exceeds Budget - Override Required`).
- **Central Store Replenishment:** Toggle **Central Store Replenishment (`is_central_stock_purchase`)** ON when buying bulk stock for the central warehouse without a Project Code or MR.

### B. Thresholds & Confirming Orders
1. If the PO displays the **Executive Clearance Required** banner, click **Request MD Approval** and wait for the Managing Director to click **MD Approve PO**.
2. Confirm the Purchase Order.
3. To print Maxwell's custom Purchase Order PDF, use **Print → Purchase Order** (`maxwell_custom`).

### C. Emergency Purchases
When urgent site conditions require bypassing standard MR and 3-Vendor RFQ workflows:
1. Open the **Contractor Governance & Emergency Audit** tab on the PO.
2. Enable **Emergency Purchase (`is_emergency_purchase`)**, select the **Emergency Reason Code**, and enter a detailed **Emergency Explanation**.
3. The PO value must respect the **Emergency PO Cap** and requires a Contractor Manager to click **Authorize Emergency Purchase**.
4. After confirmation, all Emergency POs enter a mandatory **Post-Facto MD Audit** queue (`Accept Emergency Audit` / `Flag Audit Exception`).

### D. Revising an Existing PO
- Because confirmed PO lines are locked against direct edits, click **Revise PO (New Version)** to record a version snapshot (`Version History`) and perform controlled revisions.

---

## 6. Masters, Transfers, Leftovers & Agency SLAs

- **Goods Receipts (GRN)** & **Warehouse Transfers:** Monitor incoming PO deliveries against ordered quantities.
- **Inter-Project Transfers (STN)** & **Leftover Material Dispositions:** Coordinate project-to-project transfers and surplus dispositions.
- **Products & Materials Master** (`Procurement & Material Control → Products & Materials Master`) and **Vendors & Suppliers** (`Procurement & Material Control → Vendors & Suppliers`): Maintain catalog SKUs, UoMs, and approved supplier profiles.
- **Project Master Budgets** (`Projects & Variations → Project Master Budgets`): Check remaining material budgets per project.
- **Manpower Supply SLAs** (`HR, Payroll & Workforce → Manpower Supply SLAs`): Review vendor/agency rate agreements for outsourced labour.

---

## 7. Procurement & Stores Analytics

**Menu:** `Contractor Analytics → Procurement & Stores`

| Report | Purpose |
|---|---|
| **Real-Time Consolidated Stock Analysis** | Live stock quantities across all warehouses and sites. |
| **Free Stock vs. Project Stock** | Separates unallocated free store stock from project-earmarked stock. |
| **Inter-Project STN Register & Cost Neutrality** | Audits inter-project transfers and cost shifts. |
| **Material Requisition Approval SLA & Ageing** | Tracks MR turnaround times and bottlenecks. |
| **Requisition Revision History & Audit Log** | Reviews MR revisions and version changes. |
| **Budget Override Register with Approver** | Lists all procurement budget overrides and justifications. |
| **3-Vendor RFQ Compliance vs Exceptions** | Measures compliance with the 3-vendor bidding policy. |
| **Sole-Source Procurements with Justification** | Audits single-vendor purchases and justifications. |
| **PO Amendments & Cancellation Register** | Tracks PO version revisions and cancellations. |
| **Goods Rejection & Return to Vendor Analysis** | Monitors rejected deliveries and vendor returns. |
| **Leftover Material Disposition Register** | Tracks surplus materials returned, transferred, or written off. |
| **Physical Stock Audit Variance Analysis** | Reviews physical stock count variances. |
| **Emergency PO Frequency / Price Variance / Vendor Conc. / Reasons / MD Review Log** | 5 dedicated reports monitoring emergency purchasing patterns and MD post-facto audit outcomes. |
