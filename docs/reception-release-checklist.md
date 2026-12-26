# Reception desktop release checklist (review candidate)

Production release 230081fbea13518ba0c517e881309cb48d3c2e81 is the existing healthy dashboard. This candidate collects the independently reviewed changes; enabling any source requires an explicit release and source/access verification. All new server-side source and work-session flags default OFF.

| Workflow | Candidate evidence | Remaining release gate |
| --- | --- | --- |
| Named Operations login | Current named user; primary Front Desk defaults to Reception, other staff retain own workspace; safe same-tab return survives expiry and temporary-password change. A unique active canonical numeric Staff mapping and separate local allowlists guard protected sources. | Verify current employee ID and role mappings in every live app; do not create staff identities or permissions merely to test. |
| Start/end work session | Server timestamps; one open per named employee; atomic stale start prevention, request idempotency, captured exact session ID on UI, optional Front Desk handover; explicit sign out after close. | Operational record only. Do not enable until cash-required workflows are resolved; no payroll clock or Accounting reconciliation assertion. |
| Rooms and Guests | Default-off property-pinned, validated paginated Beds24 scheduled booking-group counts; explicitly partial Accounting change/mirror fallback. | Verify exact property, read-only credential, scope, timezone, coverage, shared API-credit throttling and latency. Actual physical checkout and guest balances cannot be inferred. Actual input remains in Beds24. |
| Breakfast | Separate pending eligible unreserved breakfast choice counts for today/tomorrow, drink-choice breakdown; KDS drink tasks distinct. | Guest-level entitlement, served status, included/extra charges, verified booking guest count, named Café/Barista staff, station and flags; no duplicate POS/Accounting posting. |
| Daily Transactions | Dedicated one-drawer posted movement/transfer projection and closed count/variance read; separately, default-off immutable physical opening/closing observation tied to exact named work session with exclusive drawer custody and owner-only monetary history. | Owner verifies exclusive count capture authority, actual drawer/custodians, interrupted-custody recovery and independent Accounting review/handoff; do not give broad Accounting role; source-level transaction posting requires scoped permissions. No inferred online collections, actual sales, or automatic posting. |
| Departments | Existing Operations cleaning checklist and actual clearance distinct from scheduled checkout; authorized delivery/stock requests; scoped current POS active order/line counts. | Confirm real department grant and stock classification, POS KDS station mapping, read-only service ingress and outages. |
| Staff | Published schedule records; separate approved attendance records, no physical-presence claim. | Verify current publication/timezone, cross-app named mapping, and actual staff permissions. |
| From the Owner | Active notice always visible; optional individual acknowledgment, named/time-stamped history, checklist completion distinct, expiry at Manila day end by default; owner history response refresh with account switch handling. | End-to-end test owner and named staff roles in isolated staging. No live notice/test history creation in production. |
| Desktop | Existing Chrome app URL stable; current gate checked on synthetic desktop viewport 1920×1080 and effective 1536×864 (125% scale). | Rehearse named staff login on standard Windows account, printing, outage and handover; actual web app link/permissions verified before pinning broad app views. |
| Training | Existing approved separate training packages remain available. | Update real live-app lesson videos and practice from the final verified and deployed workflow; never teach a held control as available. |

## Source and release gates

1. Review exact commits and all hosted jobs, including PostgreSQL migration/round-trip, backup/restore, security, desktop browser/accessibility and training builds; resolve failures, not just test counts.
2. Configure each service credential through approved secret handling and explicit named scope only. Verify source URLs, key uniqueness, property, drawer, currency, business day and local service ingress. No owner/password or broad integration token is reused for Reception.
3. Use isolated fictional bookings, cash counts, tickets and staffing data for end-to-end testing. Record actual access matrix without generating real transactions, staff assignments or guest records.
4. Validate no duplicated payments or stock movements on retries, stale sessions and outages; keep unverified projections unavailable, not zero.
5. Back up and certify rollback before the protected production release. Obtain owner review/approval before any production activation. No held flags are enabled solely because CI passes.

## Draft source references

- Operations original #274, owner notices #275, Beds24 mirror evidence #276, POS/staff receivers #277, drawer #278, pending breakfast #279, physical cash #280, scheduled booking counts #281 and isolated login return #282.
- Accounting #439 consolidated #440 cash-drawer, #441 booking evidence and #442 scheduled counts.
- POS #158 consolidated station summary and #159 pending eligible planned breakfast-choice candidate is not a full guest allowance/service plan.
- Staff #303 published schedule/approved attendance projection.

All candidate code is separate from live production until the release gates above pass.

### Verified Staff employee crosswalk (live account audit follow-up)
Live legacy Operations identity records may use historical login IDs rather
than Staff employee IDs; do not repoint them or infer a staff match from names.
All live/staging Reception source reads require the owner-reviewed,
server-only `RECEPTION_STAFF_EMPLOYEE_LINKS_JSON` mapping from unique active
named Operations user IDs to unique active canonical Staff employee IDs, with
both user and employee membership independently confirmed. Values are strings of
positive canonical integers. Duplicate, malformed, missing or out-of-scope
mapping fails closed; current Operations user must still be active, have a
named login and belong to Front Desk. Separate per-panel user allowlists remain
required. No credential, historical identity or other staff permission change.
Owner-approved mapping must be refreshed if named staff change. Local/test
legacy fixtures are not a live authorization path.

For same-host production, use exact private HTTP loopback Accounting
`127.0.0.1:8000` for the drawer and property-scoped mirror endpoints, with
distinct dedicated keys. The source independently rejects forwarded requests;
public proxy access is not part of this bridge. When a property-scoped
booking source is configured, suppress legacy unscoped mirror arrival and
checkout counts, even on source outage. The legacy mirror has no property ID.
