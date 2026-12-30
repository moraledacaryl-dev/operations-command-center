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

Operations reads the existing Accounting projection of booking change events, including Beds24 mirrors and Accounting-local bookings. It has no snapshot heartbeat, complete guest manifest, or balance fields. Reception shows recent reports for the Manila property day and the time Operations last received an Accounting booking change. The 24-hour display window limits the recency of the booking figures; the last report time is not a source-health or completeness signal. A missing figure is shown as unavailable. A combined-room booking counts once. Scheduled checkout reports do not establish actual departure. The separate Room Cleaning metrics use Operations turnover records and verified inspection.

The dashboard batches local data into one private, uncached response and refreshes once per visible minute. Inventory checks are independent and scoped to the signed-in person. External application shortcuts are held pending access verification. Sensitive journal, HR, banking and guest financial details are omitted from the Reception response.

The named-account verification still needs an authorized live read across all five apps. The previously reported 14 Inventory and 10 POS accounts were not independently counted. Verify POS coverage for Daryl (Kitchen), Kate and Nico (Kitchen + Barista), and Roxanne (Barista/cashier). Exclude Mary Grace from any enrollment. This PR performs no staff enrollment or password reset.

## From the Owner

The dashboard opens the inbox in a drawer and the Operations navigation also links to `/owner-notices`. Owner accounts publish, review, and archive there. The older department memos remain available through their existing workflow. They have no per-person audience or response history, so the owner inbox keeps those records separately without adding a task manager.

Recipient lists capture eligible active Operations accounts at publish time. For role and department audiences the server also checks current membership before delivering or accepting a response. Future staff are included in subsequent notices. The default expiry is midnight in Asia/Manila. The owner can select a later expiry at publication.

Seen and checklist completion are optional, separate records. The owner may display missing acknowledgements for all recipients or a selected subset. Responses use the authenticated user's name and Operations account ID, plus the existing Staff & Payroll identity when exactly one active mapping exists. Missing or ambiguous Staff IDs are shown as Operations accounts. An external video or link opens in its source and generates no completion record. Notice state has no effect on shift actions.

## Release and rollback

The owner panel adds migration `0022_owner_notices`. Apply it through the existing protected release process after a verified backup. Use a forward application revert that retains migration `0022_owner_notices` and the notice tables. Readiness requires the release and database heads to match. The downgrade guard preserves notice history once records exist. Existing connector provisioning stays outside this change. Live training updates remain gated on verifying the actual workflow.

## Panel shortcuts

Reception’s Handover links open the existing Shift handover page scoped to Front Desk. The page uses the department in the link and keeps the browser’s saved department selection. Operations still authorizes access to each department on the server.

Reception's Accounting, POS and Staff & Payroll shortcuts are hidden by default. After verifying the exact named accounts and destinations, enable each independent frontend build flag: `NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED` for `https://pos.hiddenoasis.app/breakfast` (requires POS orders.manage); `NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED` for `https://pos.hiddenoasis.app/kitchen?view=active` (requires kitchen.view); `NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED` for `https://accounting.hiddenoasis.app/reception-transactions` (requires the new, separately authorized browser-only drawer view). Old generic POS and Accounting destinations are never used as fallbacks. Staff & Payroll link configuration remains unchanged. The links open separate sessions in new tabs; they do not grant access or enforce destination authorization. Keep all unverified links disabled; do not add cashier/KDS privileges merely to make a link work.

These shortcuts do not change data synchronization or enable held panel metrics. Accounting's Bookings page provides a separate Beds24 shortcut; Beds24-owned booking details are edited in Beds24 under the read-only mirror workflow; Accounting-only changes remain local and are not written back.

## Optional restricted Accounting cash view

Both sides default to off. Accounting offers a read-only, minimal view of exactly one closed reconciliation for the current business date and one configured active cash drawer. It returns opening ledger balance, counted cash and variance, currency and timestamps; it is not a daily total or a live collections figure. No guest, bank, payroll, notes or automatic postings are included. Missing, open, ambiguous or invalid data is unavailable rather than zero. A negative counted cash value is invalid; zero remains valid.

Accounting server configuration: `ACCOUNTING_RECEPTION_CASH_ENABLED`, `ACCOUNTING_RECEPTION_CASH_ACCOUNT_ID`, and a dedicated `ACCOUNTING_RECEPTION_CASH_KEY`. Operations server configuration: `RECEPTION_ACCOUNTING_CASH_ENABLED`, `RECEPTION_ACCOUNTING_CASH_USER_IDS` (explicit comma-separated Operations user IDs), `RECEPTION_ACCOUNTING_CASH_URL` (trusted HTTPS endpoint ending in `/integrations/reception/daily-cash`), and the matching `RECEPTION_ACCOUNTING_CASH_KEY`. These are server-only; do not put secrets in frontend variables or version control. No values are provisioned by this change.

Operations checks Front Desk access and the explicit user list before making a bounded, no-redirect request. It validates the business date, amounts, currency and recent retrieval timestamp, drops extra fields, and sends a private no-store response. The panel labels the reconciliation and fetch time; it hides the figures after two minutes, on an invalid response or on failure. Cash and online collections remain unavailable. This path does not write to Accounting or Beds24.

Before enabling, use the protected review and release process to verify the cash drawer mapping, date and currency semantics, named-user access, HTTPS/network isolation, secret storage and rotation, and outage behavior with fictional data. Confirm agreement between the two services and review the endpoint exposure. Keep both flags off until those checks pass; turn them off to roll back the view. The shortcut flag is independent and grants no access.


### Named Operations work-session candidate (default off)

`RECEPTION_WORK_SESSIONS_ENABLED=true` enables a new, explicitly Operations-only
opening/closing checklist. The saved Operations user is the actor; a unique
active Staff Payroll identity mapping is recorded if one exists, never guessed.
One open work session per named staff login, idempotent retries, stale-tab
protection and optional existing Front Desk handover notes are recorded in the
database. The opening checklist collapses after saving, while today’s tasks and
handover remain available. No simultaneous calendar/payroll or financial writes.
Closing the work session confirms the close and prompts the same named account to explicitly sign out. Automatic logout is avoided because a delayed retry could revoke a newer work session in another tab. The checklist captures the exact session on open and rejects a changed snapshot.

This is **not yet the full end-of-shift cash close**. Cash opening/count,
Accounting balance/variance verification, role assignment, exception review
and source/access validation remain separate. Do not turn on this flag in
production until the operational and cash workflows are verified together, and
the owner has reviewed the migration, browser and PostgreSQL acceptance.
Owner notice Seen/Complete is separate and never blocks opening/closing.

## Physical cash observation candidate (held by default)

This is optional **Operations-owned actual physical count evidence**, not an Accounting
cash drawer reconciliation, cash balance, receipt, tender, payment posting, expense,
transfer or payroll record. Opening and closing observations use exact PHP cents
(including zero), the signed-in named Operations work session and canonical Staff &
Payroll ID, a server timestamp and actual Asia/Manila calendar date. An overnight
session retains the distinct opening and closing dates; it is not a daily close.
The count is immutable: a normalized identical request retry returns the same
receipt, while a changed or second count is held for owner review, not overwritten.

One explicitly approved drawer code can have only one active custodian, even if
other Front Desk staff open overlapping work sessions. The authorized person
chooses Claim drawer and count opening cash. The opening claim and observation
are atomic. Closing records the physical observation; custody is released only
when that exact operational work session ends. Non-custodian work sessions can
end normally. The owner-only read view displays named immutable observations
with `recorded_not_reconciled` status; staff see their own recorded status, not
historical monetary amounts. No correction, delete, forced release or exception
shortcut is provided; a changed mapping/configuration or interrupted custody
requires owner review and a separately designed audited recovery procedure.

**Do not enable** until the owner approves the precise physical drawer, actual
custodians, confirms that Operations is the sole capture point for this physical
count (no duplicate entry through Accounting's existing physical close workflow),
verifies the live canonical active positive numeric Staff ID mappings, and tests
opening, overlapping sessions, overnight, closing and receipt/reconciliation
handoff end-to-end using fictional data. The named work session flag must also
be enabled. The explicit capture-authority configuration is a deployment
attestation, not technical proof that Accounting is not separately collecting a
physical close:

- `RECEPTION_PHYSICAL_CASH_ENABLED=false` by default.
- `RECEPTION_PHYSICAL_CASH_CAPTURE_AUTHORITY` must be explicitly `operations_only`.
- `RECEPTION_PHYSICAL_CASH_DRAWER_CODE` must be the approved unique drawer code;
  `RECEPTION_PHYSICAL_CASH_DRAWER_LABEL` must be the owner-approved label.
- `RECEPTION_PHYSICAL_CASH_USER_IDS` must be the verified allowed positive local
  Operations user IDs, not names, shared credentials or Staff ID guesses.
- Do not disable or change drawer/custodian settings during unresolved active
  custody; close and release the initial custody first. Do not grant broad
  accounting access as a shortcut.

The existing Accounting reconciliation remains authoritative for expected
balances, variance, correction authorization and financial postings. This candidate
never sends or changes those records and adds no cross-app outbox. An audited
link or review process may be built later to use the single physical count
without making staff type it twice. The 0024 migration cannot be downgraded
once either custody or observation history exists. Use forward fixes, retaining
audit history. Reverify Linux and Mac/Windows isolated legacy training upgrades
with the default-off capture gate.
