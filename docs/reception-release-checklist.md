# Reception desktop release checklist (review candidate)

Production release 230081fbea13518ba0c517e881309cb48d3c2e81 is the existing healthy dashboard. This candidate collects the independently reviewed changes; enabling any source requires an explicit release and source/access verification. All new server-side source and work-session flags default OFF.

| Workflow | Candidate evidence | Remaining release gate |
| --- | --- | --- |
| Named Operations login | Current authenticated user; a single active positive numeric Staff source mapping is required for each protected cross-app source; explicit separate local user allowlists. | Verify current employee ID and role mappings in every live app; do not create staff identities or permissions merely to test. |
| Start/end work session | Server timestamps; one open per named employee; atomic stale start prevention, request idempotency, captured exact session ID on UI, optional Front Desk handover; explicit sign out after close. | Operational record only. Do not enable until cash-required workflows are resolved; no payroll clock or Accounting reconciliation assertion. |
| Rooms and Guests | Recent booking changes and separately verified partial property-linked Accounting mirror evidence. | Full property-level read-only Beds24 schedule, complete pagination and credential scope; physical checkout and guest balances cannot be inferred. Actual input remains in Beds24. |
| Breakfast | Existing POS workflows and distinct drink-task counts only when POS source verified. | Current and tomorrow's eligible guest choices, included/extra entitlements, verified booking guest count, named Café/Barista staff, station and flags; no duplicate POS/Accounting posting. |
| Daily Transactions | Dedicated one-drawer posted movement/transfer projection, ledger opening, expected cash, distinct closed physical count/variance evidence when canonical source is valid. | No broad Accounting role; physical opening/closing count and source-level handling of approved transactions require named access, drawer and independent review. No inferred online collections, actual sales, or automatic posting. |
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

- Operations original #274, owner notices #275, Beds24 mirror evidence #276, POS/staff receivers #277, drawer #278.
- Accounting #439/#440 cash-drawer service and #441 booking evidence.
- POS #158 station summary; #159 pending eligible planned breakfast-choice candidate is not a full guest allowance/service plan.
- Staff #303 published schedule/approved attendance projection.

All candidate code is separate from live production until the release gates above pass.
