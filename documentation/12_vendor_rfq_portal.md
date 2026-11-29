# 12 — External Vendor RFQ Portal User Manual

**Access Method:** Zero-Login Tokenized Portal Link (`/rfq/quote/<id>/<token>`)  
**Target Users:** External Suppliers & Vendors invited by Maxwell Trading & Contracting W.L.L Procurement (no Odoo username or password required).

---

## 1. Opening Your RFQ Invitation

1. You will receive an invitation email (or direct link) from Maxwell Procurement containing your unique, secure portal URL:
   - Format: `https://<erp-domain>/rfq/quote/<invitation_id>/<access_token>`
2. Click the link to open the **Maxwell Trading & Contracting W.L.L — Supplier RFQ Portal** in any desktop or mobile browser.
3. At the top of the page, verify:
   - **Request for Quotation Reference** (e.g., `RFQ-INV-2026-0001`) and **MR Ref**
   - **Project** (if project-specific)
   - **Invited Vendor** name and email
   - **Submission Deadline** and **Currency**
   - **Invitation Status** (`Open for Quotation` when active)

---

## 2. Entering Pricing & Commercial Terms

### Step 1: Itemized Pricing Schedule
1. Review each requested line item (**Product / Material**, **Description**, **Qty**, **UoM**).
2. Enter your **Unit Price** (`step="0.01"`) for each item.
   - Each line **Subtotal** and the **Grand Total Quoted Value** at the bottom recalculate automatically as you type.
3. Optionally enter a **Brand / Spec Note** (brand, country of origin, or technical remark) per item.

### Step 2: Commercial Terms & Signed Quotation Attachment
1. **Vendor Quote Ref No.:** Enter your internal quotation number (e.g., `QTN-2026-089`).
2. **Delivery Lead Time (Days) *:** Enter the number of calendar days required for delivery after PO award (mandatory).
3. **Payment Terms *:** Enter your offered payment terms (mandatory).
4. **Vendor Commercial Remarks / Validity:** Specify quotation validity period, warranty, or delivery conditions.
5. **Attach Signed & Stamped Official Quotation *:** Upload one or more signed/stamped files (`.pdf`, image, `.xlsx`/`.xls`, `.doc`/`.docx`). This attachment is **mandatory** before submission.

---

## 3. Submitting & Revising Your Quotation

1. Click **Submit Official Quotation**.
2. Once submitted:
   - **Invitation Status** changes to **Quotation Received** (`Submitted`).
   - The form locks into read-only **Submitted Quotation Summary** mode displaying your submitted unit prices, grand total, terms, and downloadable attached files.
3. **Need to Revise After Submission?**
   - Contact the Procurement Officer who issued the RFQ.
   - Once Procurement clicks **Reopen for Vendor** on their end, refresh the same portal URL to unlock the form and submit updated pricing/attachments.
4. If the deadline passes or Procurement closes the invitation, the status changes to **Closed / Expired** and submissions are no longer accepted.
