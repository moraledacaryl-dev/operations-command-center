# Hidden Oasis Reception Command Center

The review route is `/reception` in Operations. Front Desk and management accounts can open Reception from the Operations sidebar, including when returning from My Work, Handover, and Housekeeping. The server checks the current account on each snapshot request. The existing sign-in, first-login password and sign-out flows apply. The header uses the authenticated Operations identity.

## Source audit

These are the checkout revisions audited for the PR. The Cloud network returned HTTP 403 at the proxy for the five production hosts. Deployed revisions, account mappings, live flags, and production data freshness could not be verified.

| App and revision | Existing workflows and routes | Reception behavior and verification gap |
| --- | --- | --- |
| Operations `b21ea49` | `/my-work` for assigned tasks, `/shift` for handovers, `/housekeeping` for vacancy, cleaning and independent inspection, `/expected-deliveries`, `/stock-requests` | Available behind existing permissions. `/shift` stores handovers. Start/End Shift open review drawers, with recording held until the authoritative shift, cash and exception workflows can be linked safely. |
| Accounting `564c215` | Beds24 import and outbox, `/bookings`, `/room-folios`, `/journals`, `/cashflow?tab=close`, and overnight breakfast planning. The daily cash route redirects to the broader Cashflow page. | Held guest totals, booking balances, cash close and journals. Cashflow includes wider cash and bank information. Reception-specific account and data access need verification before linking or summarizing. |
| POS `bfcfc2a` | `/breakfast`, `/kitchen-board`, POS order and tender records, drink tasks, and editable Kitchen + Barista roles. Preparation uses `POS_BREAKFAST_PRESELECTION_ENABLED` and `POS_BREAKFAST_DRINK_STATION`. | Held breakfast, KDS counts, and links pending live flag and role verification. Accounting defines the ₱200 additional breakfast and ₱300 extra bed defaults. No new tender, extra posting, or stock writes. |
| Staff & Payroll `ed109c5` | `/schedule`, `/attendance`, and schedule change requests. The schedule UI loads planned and actual values separately. | Held roster, time clock, and staff-app links while the canonical Staff ID mapping and Reception-safe attendance scope are unverified. The Operations user ID serves only as a local session identifier. |
| Inventory `63a341a` | Existing receipt and scoped stock request workflows. Operations uses the Inventory receiver grant and catalog grants. The Operations delivery view allowlists item, quantity, destination and separately authorized COD data. | Only eligible accounts see the Operations links. A delivery outage leaves other cards available. The display contains only a delivery count. Reception supply coverage depends on approved Inventory grants. |

## Booking freshness and permissions

Operations reads the existing Accounting projection of Beds24 change events. It has no snapshot heartbeat, complete guest manifest, or balance fields. Reception shows recent reports for the Manila property day and the time Operations last received a Beds24-derived change. The 24-hour display window limits the recency of the booking figures. A missing figure is shown as unavailable. A combined-room booking counts once. Scheduled checkout reports do not establish actual departure. The separate Room Cleaning metrics use Operations turnover records and verified inspection.

The dashboard batches local data into one private, uncached response and refreshes once per visible minute. Inventory checks are independent and scoped to the signed-in person. External application shortcuts are held pending access verification. Sensitive journal, HR, banking and guest financial details are omitted from the Reception response.

The named-account verification still needs an authorized live read across all five apps. The previously reported 14 Inventory and 10 POS accounts were not independently counted. Verify POS coverage for Daryl (Kitchen), Kate and Nico (Kitchen + Barista), and Roxanne (Barista/cashier). Exclude Mary Grace from any enrollment. This PR performs no staff enrollment or password reset.

## Release and rollback

This change needs no schema migration, connector provisioning, or data conversion. Existing deployment and backup workflows are reused. Keep the current release and verify standard protected release checks before any later deployment. A code revert removes the dashboard with no data rollback. Live training updates remain gated on verifying the actual workflow.
