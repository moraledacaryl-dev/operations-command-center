# Parents' Resort overview (source-only draft)

One screen for Caryl's parents: rooms, independent Security pool admissions,
Reception's actual submitted vs independently verified pool receipts (Cash,
GCash, Bank and Other kept separate), Chiller and Ice Cream confirmed sales.
Pending receipt/record counts and data times are explicit. Verified is a subset
of submitted; these are never added. No rate × admission estimates (discounted
passes are possible). No drill-down or edit controls.

## Existing source audit

- Accounting's current property 253718 booking mirror reports only the linked
  rows, explicitly partial without a complete manifest. It cannot establish
  physical-room inventory, confirmed occupancy or complete departure counts.
  Treat returned scheduled arrivals/departures as **reported booking groups**.
  The existing Reception-specific allowlist must never be expanded to give
  parents the detailed mirror. Reuse a private server-side aggregate adapter
  using the same validated source; no new Beds24 credentials or writeback.
- Operations #301 supplies independent Security inputs. A separate disabled
  adapter reads only the existing validated, immutable original Security ledger
  and only submitted windows for the same Manila business date. It requires
  PARENT_RESORT_OVERVIEW_POOL_COUNT_SOURCE_ENABLED, POOL_ADMISSIONS_ENABLED,
  exact approved property 253718 and the already-reviewed window configuration.
  It reports the original Security adult and kid chargeable categories separately,
  other chargeable, included hotel guests, complimentary, re-entry, non-chargeable
  visitors and unresolved categories, and a first-entry total excluding re-entry,
  visitors and unresolved categories. No price or receipt count is inferred. Partial window coverage is marked explicitly; no unsubmitted count,
  owner adjustments, staff identity, Reception count or money is read back to the viewer.
- The existing POS station summary is active kitchen/drink ticket counts, not
  completed sales. Do not infer Chiller/Ice Cream sales or money from it.
- Accounting cash/drawer summaries are balances, not verified daily pool
  receipts. Use the separate pending/confirmed receipt evidence port after
  classification/custody verification, with source coverage and exact category
  identifiers. Never expose individual transaction or payment recipient details.
  Pool Money is an independent physical box; do not map generic Pool Café.

## Release gates (all activation held)

The stacked isolation candidate adds the single page, an independent exact role and named-ID check, and the server endpoint behind the default-off grant. A separate exact-property room-source flag allows reusing the existing private mirror adapter without granting Reception or owner access. No account, grant, production flag, live source call or deployment was performed. Pool payment and sales sources remain unavailable pending independently verified contracts. The Security count source is separately disabled until approval and source/role certification. Before making this available:

1. Certify the dedicated `resort_viewer` role with isolated per-account access,
   explicit owner-approved IDs and a default-off flag. The projection gate is
   not a replacement for comprehensive server/API authorization. Deny all
   other private read and write routes for this role (except exact narrowly
   required auth, password and sign-out endpoints); no staff or owner
   permission borrowing. Apply password-change and session freshness rules.
2. Verify the single page outside the normal employee navigation (no extra
   app links); direct-login return restricted to the exact page. Serve
   authenticated aggregate data with private/no-store and reload/clear on
   session changes, sign out, permission revocation, page restore, stale/day
   change. No cached financial data on a shared device.
3. Certify separate aggregate sources and explicit coverage for each field,
   with server-only credentials and exact property, business date, scope and
   classification. Missing/stale/partial information is not zero. Only verified
   zero from covered sources is zero. Send only the allowlisted response.
4. Verify with fictional browser fixtures on desktop and tablet, accessibility,
   permission bypass, account switch, last sync, missing/partial/stale/zero,
   payment method separation and pending/verified duplicate prevention.
5. Get owner approval for named parent identities, exact data scope, protected
   deployment and activation. No credentials/accounts are created by this PR.

The Python projection and fixture component may be adapted after the source
contracts from the independent pool receipt and pool count PRs are finalized.

Optional parent receipt evidence amounts and explicitly typed adult/kid quantities may be projected per tender only with a complete independently certified source; verified quantities must be subsets of submitted quantities. Until then no payment counts or amounts are fabricated.


## Room master and named parent activity follow-up

A separately disabled same-host Accounting room registry source uses the existing
protected 24h catalog proof and exact approved property. Old evidence can show
only verified mapped physical rooms, not a complete total. Names are current
active local Room master labels, never guest/booking/folio/occupancy data.
Combined products are excluded. Complete total requires a newly protected
complete source cardinality and all products certified; missing/out-of-date
evidence remains unavailable. Separate source key and explicit activation are
required; no provider requests or credentials at dashboard reads.

People & Access already shows last successful account login. The owner-only
parent viewer activity endpoint adds a separate last overview-opened timestamp
from a minimal ActivityLog event for the exact approved named viewer only. An
authorized initial/visible-return page request marks an opening; automatic
minute polling and account-change refresh do not log. Duplicate opens within
two minutes are throttled. No IP/device, screen, guest, financial or personal
detail is recorded, and no access to other staff activity is expanded. The
last-opened line is available only to the current owner; a missing event does
not mean a missed shift or otherwise infer presence.

Initial presentation is room-only when none of the other parent source switches are opted in. The server supplies presentation booleans; an enabled but stale/unavailable Pool, Chiller or Ice Cream card remains visible with honest unavailable status. Payment/sales source switches reserve the exact future integration intent; they do not activate any source or invent data. Existing source permissions remain independent.

The first room metric is reported in-house booking groups from the existing linked Accounting mirror. It follows Accounting's guest-movement list predicate within this partial date-bounded mirror: checked-in records or confirmed today's arrival/overnight records. Local canonical booking reference is used only internally for uniqueness; duplicated references are held and missing status/reference cannot contribute. This is not the Accounting checked-in summary, a complete property manifest, or actual occupancy. No reference, individual status or guest data reaches the browser.
