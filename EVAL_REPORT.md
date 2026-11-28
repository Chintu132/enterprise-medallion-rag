# RAGAS Evaluation Report

- **Run time (UTC):** 2026-11-28T00:46:55.441911+00:00
- **Questions evaluated:** 15
- **Qdrant collection:** `enterprise_documents`
- **Answer model:** `gpt-4o-mini`
- **RAGAS evaluator:** `gpt-4o-mini`
- **Mean query latency:** 7102.51 ms
- **Median query latency:** 6702.28 ms
- **RAGAS scoring latency:** 20.55 seconds
- **Mean faithfulness:** 0.8398
- **Mean context precision:** 0.9596
- **Query generation and embedding cost:** $0.00347495
- **RAGAS evaluation tokens:** 119,601 input + 8,980 output
- **Estimated RAGAS evaluator cost:** $0.02332815
- **Total estimated API cost:** $0.02680310

Cost is calculated from API-reported generation and RAGAS evaluator token counts using the rates in `.env`; update those rates when model pricing changes. Local feature-hashing embeddings are not used in evaluation because RAGAS requires an OpenAI key.

## Per-question results

| # | Question | Faithfulness | Context precision | Query latency (ms) | Embedding/input/output tokens | Query cost (USD) | Retrieved sources |
|---:|---|---:|---:|---:|---|---:|---|
| 1 | What payment terms are shown on the vendor agreements? | 1.0000 | 1.0000 | 9288.45 | 10/1640/51 | $0.00027680 | 0d98d1bea9803758_vendor_07_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, 6860e3bde4eb827e_vendor_03_invoice.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, 746210a8af80ced2_vendor_04_contract.pdf p.1 |
| 2 | Which purchase order identifier should appear on invoice correspondence? | 0.7500 | 1.0000 | 7078.69 | 10/1294/55 | $0.00022730 | cd7f96c57841177b_vendor_01_invoice.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.2, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.1 |
| 3 | What is required before an invoice is approved for payment? | 0.8571 | 1.0000 | 8691.17 | 11/1280/168 | $0.00029302 | 8625c96dfcfe087d_vendor_06_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, 746210a8af80ced2_vendor_04_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.2 |
| 4 | How are disputed invoice line items handled? | 1.0000 | 1.0000 | 6668.97 | 8/1657/40 | $0.00027271 | 8625c96dfcfe087d_vendor_06_contract.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, 6860e3bde4eb827e_vendor_03_invoice.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1 |
| 5 | What evidence is retained for purchase order matching? | 0.3333 | 1.0000 | 6435.32 | 9/1100/53 | $0.00019698 | 6db7e0f8f344fac5_vendor_05_invoice.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.2, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2 |
| 6 | What is the agreement's policy for delivery delays? | 1.0000 | 0.8056 | 6312.16 | 10/1640/28 | $0.00026300 | cd7f96c57841177b_vendor_01_invoice.pdf p.1, 0d98d1bea9803758_vendor_07_invoice.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, 6860e3bde4eb827e_vendor_03_invoice.pdf p.1, 746210a8af80ced2_vendor_04_contract.pdf p.1 |
| 7 | Who confirms delivered quantities before payment release? | 0.6667 | 1.0000 | 6702.28 | 8/1021/41 | $0.00017791 | a422d41dd11d6d6c_vendor_02_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.2, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2, 0d98d1bea9803758_vendor_07_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.2 |
| 8 | What approval is required to change contract rates or scope? | 1.0000 | 1.0000 | 6394.04 | 11/1021/41 | $0.00017797 | cd7f96c57841177b_vendor_01_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.2, b472df10e2efb9bd_vendor_08_contract.pdf p.2, 746210a8af80ced2_vendor_04_contract.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.2 |
| 9 | What must the vendor include on invoice correspondence? | 1.0000 | 0.7556 | 6497.40 | 9/1301/26 | $0.00021093 | cd7f96c57841177b_vendor_01_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.1, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2 |
| 10 | How long does the agreement allow for payment after a correct invoice arrives? | 1.0000 | 1.0000 | 6121.10 | 14/1651/33 | $0.00026773 | 0d98d1bea9803758_vendor_07_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, 6860e3bde4eb827e_vendor_03_invoice.pdf p.1 |
| 11 | What is the stated data access safeguard? | 1.0000 | 1.0000 | 6111.02 | 8/1096/30 | $0.00018256 | cd7f96c57841177b_vendor_01_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.2, 0d98d1bea9803758_vendor_07_invoice.pdf p.2, b472df10e2efb9bd_vendor_08_contract.pdf p.2 |
| 12 | What should happen before a tax amount is accepted? | 0.3333 | 1.0000 | 6713.10 | 10/1090/41 | $0.00018830 | 746210a8af80ced2_vendor_04_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.2, 8625c96dfcfe087d_vendor_06_contract.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.2, 0d98d1bea9803758_vendor_07_invoice.pdf p.2 |
| 13 | What records should the organization retain? | 0.8571 | 1.0000 | 7825.22 | 7/1022/73 | $0.00019724 | a422d41dd11d6d6c_vendor_02_contract.pdf p.2, cd7f96c57841177b_vendor_01_invoice.pdf p.2, 6860e3bde4eb827e_vendor_03_invoice.pdf p.2, b472df10e2efb9bd_vendor_08_contract.pdf p.2, 6db7e0f8f344fac5_vendor_05_invoice.pdf p.2 |
| 14 | What are the main delivery and acceptance milestones? | 1.0000 | 0.8333 | 8390.14 | 9/1149/132 | $0.00025173 | 0d98d1bea9803758_vendor_07_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, 8625c96dfcfe087d_vendor_06_contract.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.2, a422d41dd11d6d6c_vendor_02_contract.pdf p.2 |
| 15 | What must be checked when reconciling a vendor invoice? | 0.8000 | 1.0000 | 7308.60 | 11/1553/96 | $0.00029077 | 8625c96dfcfe087d_vendor_06_contract.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.1, a422d41dd11d6d6c_vendor_02_contract.pdf p.1, cd7f96c57841177b_vendor_01_invoice.pdf p.2 |

## Generated answers

### 1. What payment terms are shown on the vendor agreements?

The payment terms shown on the vendor agreements are "Net 30 days," meaning payment is due within 30 calendar days after receipt of a correct invoice [Source 1][Source 2][Source 3][Source 4][Source 5].

**Reference:** The vendor agreements state that payment is due within 30 calendar days after receipt of a correct invoice, with Net 30 terms.

### 2. Which purchase order identifier should appear on invoice correspondence?

The purchase order identifier that should appear on invoice correspondence is the purchase order number. This is explicitly stated in the source context, which mentions that the vendor must reference both the invoice number and the purchase order on correspondence [Source 1, Source 3, Source 4].

**Reference:** The agreement says invoice correspondence should reference the invoice number and the purchase order.

### 3. What is required before an invoice is approved for payment?

Before an invoice is approved for payment, the following requirements must be met:  1. **Verification of Quantities and Rates**: The customer must verify quantities, service hours, and contract rates against its purchase order and receiving records [Source 1]. 2. **Invoice and Purchase Order Match**: Invoice lines must match the approved purchase order [Source 1]. 3. **Tax Review**: The tax must be calculated using the applicable jurisdiction [Source 1]. 4. **Receipt Review**: Quantities must be confirmed before payment release [Source 1]. 5. **Approval from Authorized Representatives**: Any changes to scope, rates, delivery windows, or renewal dates require written approval from an authorized customer representative [Source 1].  These controls ensure that the invoice is accurate and compliant with the agreed terms before payment is processed.

**Reference:** Operations should validate received quantities and Accounts Payable should reconcile the invoice against the approved purchase order and receiving record.

### 4. How are disputed invoice line items handled?

Disputed invoice line items may be held while the parties reconcile quantity, receipt, and pricing records [Source 1][Source 2][Source 3][Source 4][Source 5].

**Reference:** Disputed line items may be held while the parties reconcile quantity, receipt, and pricing records.

### 5. What evidence is retained for purchase order matching?

The evidence retained for purchase order matching is that "invoice lines must match approved order." This requirement is consistently noted across multiple sources, including [Source 1], [Source 2], [Source 3], [Source 4], and [Source 5].

**Reference:** The purchase order number is retained as evidence for the order match, and invoice lines must match the approved order.

### 6. What is the agreement's policy for delivery delays?

The agreement's policy for delivery delays states that the vendor will notify the customer of material delivery delays within two business days [Source 1].

**Reference:** The vendor must notify the customer of material delivery delays within two business days.

### 7. Who confirms delivered quantities before payment release?

The customer confirms delivered quantities before payment release, as they may verify quantities against purchase orders and receiving records [Source 1, Source 2, Source 3, Source 4, Source 5].

**Reference:** Operations confirms the quantities against the receiving record before payment release.

### 8. What approval is required to change contract rates or scope?

Changes to scope, rates, delivery windows, or renewal dates require written approval by an authorized customer representative [Source 1][Source 2][Source 3][Source 4][Source 5].

**Reference:** A change to scope, rates, delivery windows, or renewal dates requires written approval from an authorized customer representative.

### 9. What must the vendor include on invoice correspondence?

The vendor must include the invoice number and purchase order on invoice correspondence [Source 1][Source 3][Source 5].

**Reference:** The vendor must include the invoice number and purchase order on invoice correspondence.

### 10. How long does the agreement allow for payment after a correct invoice arrives?

The agreement allows for payment within 30 calendar days after receipt of a correct invoice [Source 1][Source 2][Source 4][Source 5].

**Reference:** Payment is due within 30 calendar days after receipt of a correct invoice.

### 11. What is the stated data access safeguard?

The stated data access safeguard is to "share business data only with authorized staff" and to maintain an "access review log" [Source 1].

**Reference:** Business data should be shared only with authorized staff, and an access review log is retained.

### 12. What should happen before a tax amount is accepted?

Before a tax amount is accepted, it must be calculated using the applicable jurisdiction, and the invoice lines must match the approved purchase order. Additionally, quantities must be confirmed before payment release [Source 1].

**Reference:** Tax is reviewed using the applicable jurisdiction and recorded as estimated tax on the invoice.

### 13. What records should the organization retain?

The organization should retain the following records:  1. Agreements 2. Invoices 3. Purchase orders 4. Receiving records 5. Approval records  These records are to be retained per policy, as indicated in the provided sources [Source 1], [Source 2], [Source 3], [Source 4], and [Source 5].

**Reference:** The agreement and invoice should be retained in the records repository according to policy.

### 14. What are the main delivery and acceptance milestones?

The main delivery and acceptance milestones are as follows:  1. **Order confirmation** - Target date: 2026-04-12, Owner: Vendor, Acceptance evidence: Acknowledgement. 2. **Shipment or service start** - Target date: 2026-04-18, Owner: Vendor, Acceptance evidence: Dispatch / work log. 3. **Receipt validation** - Target date: 2026-04-24, Owner: Operations, Acceptance evidence: Receipt record. 4. **Invoice reconciliation** - Target date: 2026-05-10, Owner: Accounts payable, Acceptance evidence: Approved match [Source 1].

**Reference:** The schedule includes order confirmation, shipment or service start, receipt validation, and invoice reconciliation.

### 15. What must be checked when reconciling a vendor invoice?

When reconciling a vendor invoice, the following must be checked:  1. **Quantity**: Verify that the quantities billed match the quantities received. 2. **Receipt**: Confirm that the receipt records align with the invoice. 3. **Pricing**: Ensure that the pricing on the invoice matches the agreed-upon rates in the purchase order.  Disputed line items may be held while these records are reconciled [Source 1][Source 2][Source 4].

**Reference:** The customer checks invoice quantities, service hours, and contract rates against the purchase order and receiving records.
