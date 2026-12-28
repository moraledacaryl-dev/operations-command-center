# Pool admissions: independent counts and payment reconciliation

Status: source-only pilot foundation. Nothing is routed, mounted, deployed, or
enabled. Do not display a live reconciliation until the source and role gates
below are independently verified. The module never creates sales, cash
movements, financial journals, refunds, or stock changes.

## Staff path

Use a small Pool Count workspace with two independently authorized views.

- Security taps **Adult**, **Child**, another reviewed chargeable tier, **Hotel
  guest**, **Complimentary**, **Re-entry**, **Non-chargeable visitor**, or
  **Unsure** as people physically enter. Chargeable means an entrance normally
  requiring payment, not that Security verified money. A guard may correct a
  mistap with a reason before submitting; the original event remains recorded.
  Security cannot see Reception's tally, receipt counts, prices or amounts, even
  after submission.
- Reception records the actual pool payment once in the existing authorized cash
  or sales workflow, with the receipt reference and explicit admission quantity
  and class. Reception separately counts the entrance/admission issued, without
  seeing the Security tally. Avoid duplicate manual financial capture. If a
  trusted receipt-based class counter replaces a separate Reception entry, make
  that visible as a receipt-derived count, not an independent physical count.
- For group arrivals, a quantity control beside the same category avoids repeated
  taps. Re-entry, room-included guests, explicitly approved no-charge admission,
  and non-chargeable visitors must not inflate paid admissions. Unsure is not an
  assumed exemption: the owner resolves it.
- At the end of the approved pool operating window, each side submits its own
  tally. The original count is locked. A named owner reviews discrepancies;
  corrections are new signed events with a required reason. Do not automatically
  charge a customer, post a cash variance, penalize an employee or mark theft.
- The owner-only comparison displays original and reviewed count by category,
  Security minus Reception, Security minus confirmed paid admissions, and
  Reception minus confirmed paid admissions. Show net pool cash and online
  payments from verified receipt evidence, separately identifying refunds. A
  difference is a review item, not a conclusion about wrongdoing or missing
  money. Without payment proof, show "Payments unavailable" alongside the two
  independent submitted counts and never assume zero.

The visual design should stay consistent with the current command center:
one count grid, one final **Submit count** action, a compact owner compare
table. A clear name, role and reviewed window are always shown. Staff must
never receive owner or counterparty data in the API response.

## Existing sources audited (not live permission claims)

| Source | Proven source contract | Gap |
|---|---|---|
| Operations 31b28e00047484a08f841ec8ace617025dfa9a5f | Existing named Reception work-session, physical drawer custody and closure controls use explicit identity and idempotency. | These are not pool admission counts; Security does not acquire Front Desk or drawer authority. |
| Accounting 9f14d482c85d0ebc9c8986726931a793bcc0e089 | MoneyTransaction has category, subcategory, level3, payment method, reference, amount, direction, status, external ID and reversal linkage. Reception drawer projection explicitly reports ledger effects, not pool revenue or entrance quantity. | The model lacks structured admission quantity/class. The drawer view includes transfers and is not admission evidence. |
| POS 0a71f29c2d9caa5981664a4b8219307a14ce59a9 | Catalog item/order-line identity, quantity, order status, actual applied payments and refund lines are available. | No approved current pool SKU/rate or mapping to the pool service/admission date was established. Mixed-item tenders need an explicit authoritative allocation. |
| Existing Daily Cash Management Master Log | Pool Money and Sales (Pool) entries exist, with credit amount and historical text notes containing entrance quantities. | Neither free-text note nor amount proves quantity or posting; transfers, payments and reconciliation adjustments may coexist. Do not infer an adult or child count from a peso total or notes. |

Read references: `backend/app/services/reception_work_sessions.py`,
Accounting `backend/app/models/entities.py` MoneyTransaction,
`backend/app/api/reception_cash.py`, POS `backend/app/models/entities.py`
PosOrder/PosOrderLine/PosOrderPayment/Refund/RefundLine/RefundPayment.
No actual user records or credentials were read or changed.

## Authoritative receipt adapter (release gate)

Use exactly one approved canonical admission receipt source per reviewed window.
If POS becomes the confirmed source, project the pool-only mapped SKU lines from
finalized/paid orders, distinct receipt and line identifiers, explicit integral
quantity, original allocated settled amount and actual tender applied, discounts,
unused refunds confirmed before entry, and other refunds separately. If Accounting
becomes the source, add structured class/quantity and immutable unique admission
receipt linkage first; current category + amount fields alone are insufficient.
The owner should approve exact admission item/class/financial account mapping,
actual valid-from pricing/effective dates (including children and promos), and
pool-only cash/online tender classification. No rate is hardcoded.

The source adapter must:

1. Authenticate with a dedicated least-privilege private read scope; do not reuse
   broad financial user permission, send guest PII, or expose payment information
   to either staff counter. Keep it disabled until verified.
2. Attribute each entitlement to the same approved admission window as the gate.
   Payment timestamp alone is insufficient for prepaid, delayed, group, room,
   split, or transfer cases. Unresolved attribution is held.
3. Provide a complete, coherent receipt projection for that window, with exact
   source IDs, current mapping revision and authoritative fetched timestamp.
   Stale, partial, duplicate, missing, mixed-tender-unallocated or ambiguous rows
   are held. A complete verified empty set is different from an unavailable
   source. Never combine mirrored Accounting and original POS receipts.
4. Reconcile quantities from explicit mapped receipt lines, not division by a
   sample price or text extraction; cash + online totals must balance allocated
   gross less actual discounts. A verified unused refunded admission reduces
   valid quantity. A refund after physical use does not remove observed gate
   attendance; show both money and refund quantities. Room charges or other
   unresolved tenders remain a hold rather than a cash receipt.
5. Keep the amount projection read-only; it is not a physical cash count or
   drawer closure. Existing Accounting cash reconciliation remains authoritative.
   The owner must check a suspected cash variance against actual receipt and
   drawer evidence independently.

## Persistence and authorization before exposing UI

The pure domain contract in `backend/app/services/pool_admissions.py` is not a
database, endpoint or authentication mechanism. Add dedicated ledger and event
tables in a separate migration with unique (window key, side, revision), global
request UUID and immutable named actor+role+staff identity, timestamp, original
payload and append-only correction reason. Persist each new event in one database
transaction with compare-and-swap on expected revision and unique request UUID;
on exact retry return the existing result. Reject reused UUIDs across another
actor, period, role or payload, stale revision and after-window taps. Do not
persist totals by mutating old rows. Concurrency must be tested on PostgreSQL
and SQLite independently. Never rely only on browser state.

Resolve the actor on every request from the existing authenticated Operations
session, current canonical named identity and reviewed current role assignment;
server derives side. Neither the caller's side, role, staff ID, shift ID, nor
payment proof is authoritative input. Use a default-off flag and explicit
owner-reviewed account binding; require current authenticated owner access for
comparison and corrections, not merely manager visibility. Disallow a canonical
Staff ID or local login from counting on both sides in the same window. Staff
must not receive owner-adjustment history, opponent revisions or source payment
data, and shared-PC stale account writes must be rejected. The server must also
verify first-login password policy and current membership. Include consistent
no-store, CSRF and session lifecycle handling.

Pool operating windows must be owner-reviewed and non-overlapping in Manila,
including actual shift handover and midnight rules. Do not equate Reception
work sessions, payroll attendance, pool admission windows or POS drawer sessions.
The contract uses explicit start/end instants and a bounded post-window submit
period; real operating times and allowed closing grace still need owner approval.
No staff count can be fabricated for a missed period. Document actual Security
and Reception handover procedure before adding this shortcut. Integrate the
owner comparison with existing review workflow, without enabling existing
financial flags or automatically treating a discrepancy as a disciplinary event.

## Fictional acceptance

Run `python -m unittest discover -s backend/tests -p test_pool_admissions.py`
with `backend` on PYTHONPATH, or the normal backend test runner. Test:
- three adult/two child receipts, two hotel guests, one free admission,
  one re-entry, one visitor; separate cash and online amounts, no fabricated
  rates; owner sees matching paid admissions.
- Security records five adult entrances where Reception and canonical receipts
  show three: owner sees +2 and only confirmed receipt amounts, not guessed loss.
- Explicit no-charge/unknown, mixed receipts, zero vs absent source, stale
  or mismatched window, duplicate receipt, refund before/after admission.
- Wrong recipient, role or account, stale revision, retry after submission,
  original tally unchanged after an owner correction, same employee in both
  count streams rejected for reconciliation.

Before production, exercise role-specific UI and real endpoint with fictional
data, including account switching/permissions, concurrent submits and retries,
mobile/desktop scaling, exact service windows and native transaction link, and
actual named role checks in the protected rollout. Neither this source candidate
nor its tests establish current admission mapping, source completeness, or
production readiness.
