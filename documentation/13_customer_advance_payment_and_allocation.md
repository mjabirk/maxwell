# 13 — Customer Advance Payment & Allocation User Guide

This guide explains how to record a **Customer Advance Payment** and allocate (recover) it against subsequent **Customer Invoices**, including credit notes, reversals, and validation rules.

---

## Overview

```mermaid
flowchart LR
    A["1. Create Customer Invoice\nTick 'Is Advance'"] --> B["2. Confirm & Collect Payment\n(Credits Unearned Revenue)"]
    B --> C["3. Create Progress Invoice\nTick 'Allocate Advance'"]
    C --> D["4. Enter % or Fixed Amount\nReview 'Net Payable / Due'"]
    D --> E["5. Confirm Invoice\nAuto-posts & Reconciles\nAdvance Recovery JE"]
```

> **Scope Rule (Important):**  
> Advance balances are tracked per **Company + Customer (Commercial Partner) + Currency + Project**.  
> Always select the **same Customer, Currency, and Project** on both the Advance Invoice and the subsequent Customer Invoices so the available advance balance appears automatically.

---

## 1. Recording a Customer Advance Payment

**Menu:** `Contractor ERP → Finance & Accounting Governance → Customer Invoices (AR)` *(or `Accounting → Customers → Invoices`)*

1. Click **New** to create a Customer Invoice.
2. Fill in the header details:
   - **Customer**
   - **Invoice Date**
   - **Currency**
   - **Project** *(must match the project of future progress invoices)*
3. In the left header section, tick **Is Advance**.
   - The system automatically populates the **Advance Payment** invoice line with the **Unearned Revenue** account.
   - **Allocate Advance** and **Retention Withholding** are automatically hidden because an Advance Invoice cannot allocate an advance or withhold retention.
4. On the auto-populated invoice line, enter the **Price** (and **Quantity** / **Taxes**, if applicable).
   - *Note:* The advance pool tracks the **untaxed** advance amount.
5. Click **Confirm** to post the Advance Invoice.
   - **Accounting entry posted:**
     - **Debit:** Trade Receivable
     - **Credit:** Unearned Revenue *(liability — revenue is not recognized yet)*
6. Click **Register Payment** when funds are received from the customer to record and reconcile the collection.
   - *Note:* If your company requires advances to be paid before recovery, the advance amount becomes available in the pool as customer payments are reconciled (partial payments make the corresponding paid proportion available).

---

## 2. Allocating (Recovering) Advance on a Customer Invoice

**Menu:** `Contractor ERP → Finance & Accounting Governance → Customer Invoices (AR)`

1. Click **New** to create a regular Customer Invoice (progress/milestone billing) with the **same Customer, Currency, and Project** as the Advance Invoice.
2. Add your regular billable invoice lines (and enable **Retention Withholding** if applicable — Retention and Advance Allocation can be combined on the same progress invoice).
3. In the left header section, tick **Allocate Advance**.
   - The system displays the live advance balances for this Customer + Project + Currency:
     - **Total Advance Collected:** Total advance pool collected (net of any advance credit notes).
     - **Remaining Advance:** Unallocated advance balance still available to deduct.
4. Select the **Allocation Type**:
   - **Percentage:** Enter **Advance %**.
     - Calculated as: `Advance Allocated = Total Advance Collected × Advance % ÷ 100`.
     - *Note:* The percentage is applied to **Total Advance Collected**, not the current invoice total. Modifying invoice line amounts will not alter the allocated advance.
   - **Fixed Amount:** Enter the exact amount directly in **Advance Allocated**.
     - The system automatically computes the corresponding **Advance %** for reference.
5. Review **Net Payable / Due**, calculated as:
   - `Net Payable / Due = Invoice Total − Retention Amount (if any) − Advance Allocated`
6. Click **Confirm** to post the invoice.

### What Happens Automatically on Confirmation
1. **Advance Recovery Journal Entry:** The system automatically creates and posts a General Journal entry:
   - **Debit:** Unearned Revenue *(reduces the advance liability)*
   - **Credit:** Trade Receivable *(reduces the receivable on this invoice)*
2. **Automatic Reconciliation:** The recovery entry's Trade Receivable line is automatically reconciled against the invoice, reducing the invoice's open **Amount Due** to the net payable balance.
3. **Audit Trail & Navigation:**
   - An **Advance Recovery JE** smart button appears at the top of the invoice (and the entry is linked in the **Advance Recovery Journal Entry** field).
   - A chatter note records the allocated amount and journal entry reference.
4. **Invoice PDF (`Print → Invoices`):** Automatically prints **Gross Certified Total**, **Less: Retention Withheld** (if any), **Less: Advance Payment Allocated**, **Net Amount Due / Payable**, and **Remaining Unallocated Advance Balance**.

---

## 3. Worked Example

Assume Project **P-001** has a **100,000** customer advance recorded and paid:

| Step | Document | Gross Total | Retention (10%) | Advance Allocation | Net Payable / Due | Remaining Advance After |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| 1 | Advance Invoice (`Is Advance`) | 100,000 | — | — | 100,000 *(collected)* | **100,000** |
| 2 | Progress Invoice #1 (`Allocate Advance`, `40%`) | 200,000 | 20,000 | **40,000** *(40% of 100,000)* | **140,000** | **60,000** |
| 3 | Progress Invoice #2 (`Allocate Advance`, Fixed `60,000`) | 150,000 | 15,000 | **60,000** | **75,000** | **0** |

---

## 4. Credit Notes, Reset to Draft & Cancellations

### Credit Note Against an Invoice with Advance Allocation
1. Open the posted Customer Invoice and click **Credit Note**.
2. Review and click **Confirm** on the Credit Note.
3. The system automatically reverses the advance recovery proportionally (`Credit Note Untaxed ÷ Original Invoice Untaxed`, or your specified allocation amount, capped at the remaining reversible amount):
   - Posts a reversal JE: **Debit Trade Receivable / Credit Unearned Revenue**.
   - Reconciles it against the credit note and **restores** the reversed amount back into **Remaining Advance**.

### Credit Note Against an Advance Invoice
- Creating a Credit Note from an Advance Invoice automatically marks the credit note as **Is Advance**.
- Posting it reduces **Total Advance Collected** and **Remaining Advance** accordingly.

### Resetting to Draft or Cancelling
- **Invoice with Advance Allocation:** Clicking **Reset to Draft** or **Cancel** automatically unreconciles and reverses the linked **Advance Recovery Journal Entry**, returning the amount to **Remaining Advance**.
- **Advance Invoice:** Resetting to draft or cancelling is **blocked** if any portion of that advance has already been allocated on posted customer invoices. Reset or issue credit notes for those invoices first.

---

## 5. Validation Rules & Restrictions

| Rule | System Behavior |
| :--- | :--- |
| **Document type** | `Is Advance` and `Allocate Advance` apply only to Customer Invoices and Customer Credit Notes. |
| **Mutually exclusive flags** | An invoice cannot have both **Is Advance** and **Allocate Advance** checked. |
| **Retention compatibility** | **Advance Invoices** cannot have Retention Withholding. **Progress Invoices** can combine Retention Withholding and **Allocate Advance**. **Retention Release Claims** cannot use either advance option. |
| **Positive allocation** | When **Allocate Advance** is ticked, **Advance Allocated** must be greater than `0`. |
| **Available balance cap** | **Advance Allocated** cannot exceed **Remaining Advance** for the Customer + Project + Currency. |
| **Payable balance cap** | **Advance Allocated** cannot exceed `Invoice Total − Retention Amount`. |
