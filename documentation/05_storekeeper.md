# 05 — Storekeeper User Manual

**Role Group:** `Storekeeper` (`contractor_core.group_contractor_storekeeper`)  
**Main Workspace:** **Contractor ERP** → **Procurement & Material Control**, **Site Operations & Daily Costs** (`Site Material Consumption`), **HR, Payroll & Workforce** (`Tool Custody` & `Bulk Tool Issue / Return`); **Contractor Analytics** → **Procurement & Stores**.

---

## 1. Role Overview & Responsibilities

As **Storekeeper**, you safeguard physical inventory across the Central Warehouse and project sites: receiving vendor deliveries (GRN) with over-delivery controls, segregating Central Free Stock vs. Project Stock, executing Inter-Project Stock Transfer Notes (STN), reconciling daily Site Material Consumption, managing Leftover Material Dispositions, conducting Physical Stock Audits (SAN), and tracking Hand & Power Tool Custody.

---

## 2. Goods Receipts (GRN) & Over-Delivery Controls

**Menu:** `Contractor ERP → Procurement & Material Control → Goods Receipts (GRN)`

1. Open the incoming receipt linked to a confirmed Purchase Order.
2. Verify physical quantities delivered against the PO and inspect material quality.
   - **Over-Delivery Hard-Stop:** If received quantity exceeds ordered quantity beyond the company's **Over-Delivery Tolerance (%)**, validation is blocked until a Contractor Manager clicks **Authorize Excess Delivery**.
   - **Goods Rejection / Returns:** For damaged or non-conforming materials, process a return to vendor (`Return`) and record the rejection reason for audit reporting.
3. Validate the GRN to book stock into the Project location (for Project POs) or Central Store (for Central Store Replenishment POs).

**Menu:** `Contractor ERP → Procurement & Material Control → Warehouse Transfers`  
Manage internal warehouse putaways, deliveries, and store issuances to project sites.

---

## 3. Stock Availability & Inter-Project Transfers (STN)

### A. Consolidated Stock Availability
**Menu:** `Contractor ERP → Procurement & Material Control → Consolidated Stock Availability`  
Check real-time stock balances across Central Store and every project site location, or create an STN directly from available surplus.

### B. Executing Inter-Project Stock Transfer Notes (STN)
**Menu:** `Contractor ERP → Procurement & Material Control → Inter-Project Transfers (STN)`

1. Review STNs approved by the Donor Engineer and Contractor Manager.
2. Physically dispatch/receive the materials between the donor location and receiving project location.
3. Click **Execute Transfer & Shift Cost** to complete the stock move and automatically shift material cost accounting from the donor project to the receiving project (cost-neutral transfer).

---

## 4. Reconciling Daily Site Material Consumption

**Menu:** `Contractor ERP → Site Operations & Daily Costs → Site Material Consumption`

1. Review consumption logs submitted by Site Engineers (`Submitted to Storekeeper`).
2. Compare reported **Consumed Today Qty** and **Returned Qty** against physical store issuances and site balances.
3. Click **Reconcile Store Receipts** to confirm stock quantities match store records.
   - Once reconciled, the record advances to the Project Manager for **PM Approve & Cost**.

---

## 5. Leftover Material Dispositions

**Menu:** `Contractor ERP → Procurement & Material Control → Leftover Material Dispositions`

When materials remain unused after completing a work package or project:

1. Click **New**, select the **Source Project**, **Disposition Type** (`Return to Central Store`, `Transfer to Another Project`, or `Write-Off / Scrap`), and add leftover item lines with quantities and valuation.
2. Click **Submit Disposition Plan**.
3. Perform physical inspection and click **Verify Quantities & Condition**.
4. After **Manager / PM Approve** (and **Managing Director Approve** if above threshold), click **Execute Disposition & Transfer**:
   - Moves stock back to Central Store or to the Target Project and posts the corresponding GL credit/transfer entry (for returns/transfers).

---

## 6. Physical Stock Audits (SAN)

**Menu:** `Contractor ERP → Procurement & Material Control → Physical Stock Audits (SAN)`

Periodic cycle counts are governed by the company's **Physical Count Frequency** setting:

1. Create a Physical Stock Audit Note (`contractor.stock.adjustment.note`), select the warehouse/project **Location** (and **Project** if site stock), and enter theoretical vs. physically counted quantities.
2. Click **Submit for Investigation** if variances exist.
3. Have a second verifier/accountant click **Co-Verify Physical Count**.
4. After **Manager Approve** (and **Managing Director Approve** if required), click **Apply Inventory Reconciliation** to update inventory quantities and post audit variance entries.

---

## 7. Hand & Power Tool Custody

**Menu:** `Contractor ERP → HR, Payroll & Workforce → Hand & Power Tool Custody`  
**Bulk Wizard:** `Contractor ERP → HR, Payroll & Workforce → Bulk Tool Issue / Return`

1. Register tools (`contractor.tool.asset`) with asset code, serial number, replacement value, and condition.
2. **Issue Tools:** Click **Issue to Field Operative** (or use **Bulk Tool Issue / Return** to issue/return multiple tools at once) assigning the operative and **Project**.
3. **Transfer Custody:** Click **Transfer Custody** when a tool moves between operatives or project sites.
4. **Return & Damage Control:**
   - Click **Acknowledge Return to Store** when returned in good condition.
   - If a tool is lost or damaged due to negligence, click **Book Damage / Loss Deduction** to record a deduction claim against the employee's final/wage settlement.

---

## 8. Storekeeper Analytics Reports

**Menu:** `Contractor Analytics → Procurement & Stores`

- **Real-Time Consolidated Stock Analysis**
- **Free Stock vs. Project Stock**
- **Inter-Project STN Register & Cost Neutrality**
- **Goods Rejection & Return to Vendor Analysis**
- **Leftover Material Disposition Register**
- **Physical Stock Audit Variance Analysis**

*Note:* You also have read access to **Material Requisitions (MR)**, **Purchase Orders**, **Products & Materials Master**, and **Daily Site Material Consumption Variance** (`Contractor Analytics → Site Operations & HR`) to plan incoming deliveries and site issuances.
