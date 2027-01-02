# Shared Staff login preflight

[Operations PR #291](https://github.com/moraledacaryl-dev/operations-command-center/pull/291) proposed OIDC Authorization Code with PKCE. No approved issuer, client registration, credential or reviewed live staff bindings were available for this change. Operations still uses its own login, first-password-change flow and session. The other apps keep their own logins. The pilot prepares navigation only.

## Review controls

- The source launcher is a public list of app entry points. The companion change retains Operations, POS, Accounting and Staff & Payroll and adds the canonical Inventory host. [Launcher PR #292](https://github.com/moraledacaryl-dev/operations-command-center/pull/292)
- The Operations switcher is off unless the web build sets `NEXT_PUBLIC_OPERATIONS_APP_SWITCHER_ENABLED=true` and the API sets `OPERATIONS_APP_SWITCHER_ENABLED=true`. The web build hides it in training mode. The `/apps` page uses the existing session and local return allowlist. Disabling the API flag withdraws shortcut data immediately.
- The API takes the Operations account from its authenticated session. It looks up a reviewed Operations account ID → canonical Staff employee ID crosswalk, then returns only the workflow keys reviewed for that employee. Duplicate or invalid mappings fail closed. Owners and supervisors receive only individually approved shortcuts. The existing permission enforcement and editing in each destination still apply.
- The crosswalk and workflow list are server-only settings. Leave both empty until the named accounts and destination permissions are verified. Review or withdraw grants when assignments change. Never use display names or email to bind accounts. No IDs or session tokens travel in the switcher links.

Fictional configuration for local testing

```text
APP_SWITCHER_STAFF_LINKS_JSON={"701":"9701","702":"9702"}
APP_SWITCHER_WORKFLOWS_JSON=[["9701",["my_work","kitchen","recipes"]],["9702",["my_work","kitchen","cafe","cashier"]]]
```

## Tracked workflow routes

| Workflow | Existing route and boundary |
| --- | --- |
| Rooms & Guests | Operations `/reception` continues to use the property 253718 Accounting mirror. It already builds booking links from the validated Beds24 booking ID when present, with the existing console fallback. No additional booking data is fetched. The separate Accounting `/bookings` shortcut is for users whose destination account already holds `bookings.view`. |
| Stock request | Operations `/stock-requests` submits through the existing Inventory bridge and keeps its client reference and location checks. The Inventory `/stock-requests` shortcut opens the canonical queue. The switcher performs no writes. |
| Schedule, requests, attendance | Staff & Payroll `/me` exposes the signed-in employee’s published schedule, own leave requests and approved hours. Its existing sections are available as shortcuts. Team `/schedule` and `/schedule/requests` remain subject to Staff role checks for owner, payroll and supervisor. The switcher exposes no biometric log route. |
| POS tickets, recipes and cashier | `/kitchen-board`, `/kitchen?station=cafe`, `/bar`, `/recipes` and `/pos` have separate shortcut grants. The station query selects a view. POS remains responsible for station, recipe and cashier authorization. |
| Daily transaction capture | Keep the existing Reception drawer summary. Accounting’s `/cashflow/daily-cash` redirects to the wider Cash Flow workspace. Hold a capture shortcut until a Reception-scoped Accounting entry route and its destination permissions are verified. |
| Local work | Operations `/reception`, `/housekeeping` and `/my-work` remain the existing workspaces and enforce their existing restrictions. |

The audit used the tracked launcher and source snapshots for Operations `8c2dc1f`, POS `6a8e393`, Inventory `63a341a`, Accounting `3105e7a` and Staff `c8e01c6`. The public launcher returned HTTP 403 from the workspace. Live staff account bindings and link behavior are unverified. Before a pilot, verify Daryl’s Kitchen access, Kate’s and Nico’s Kitchen plus Barista/cashier access, and Roxanne’s Barista/cashier access through the apps’ current permissions.

## Before shared login

Register approved clients with the chosen provider using a maintained OIDC library. Bind the verified `(issuer, subject)` to reviewed canonical Staff IDs and active named destination accounts. Use the app’s existing first-login and MFA policy, host-only cookies, and supported session revocation and logout. Add a same-origin return allowlist per live app and preserve it through password and MFA flows. POS currently prioritizes the staff `/account` path. The Staff self-service page redirects unsigned visitors to `/login` without carrying its original destination. Inventory can validate a supplied `next` and Accounting has its own same-origin checks. Prove direct-entry, expiry and logout/account-switching behavior locally before requesting live approval.

## Focused browser checks

Run from `frontend` with the repo’s Playwright test dependency and Chromium installed. The configured server builds a local copy. All browser API data is fictional.

```sh
OPERATIONS_APP_SWITCHER_BROWSER_TEST=true RECEPTION_LOGIN_LIVE_TEST=true \
  npx playwright test app-switcher.spec.ts reception-login-return.spec.ts
```

## Source candidate on the current role Dashboard

Keep both pilot switches off. The existing private Operations session identifies the user. Individually reviewed navigation grants never sign anyone into another app. Check the displayed name in each destination on a shared PC and sign out of each separately. If it differs, stop before entering anything. The launcher sends no identity in URLs. A local account header checks only for an unexpected change of Operations user. Use the established identity provider work separately.

The switcher crosswalk must agree in both directions with the existing Reception employee crosswalk. Do not bind by email, role, display name or position in a list. A Front Desk user needs the canonical Reception mapping and current membership for planning, included sends and drawer viewing. Security needs current Security membership and explicit planning or after-hours review. Keep kitchen, café station, cashier, recipes and stock distinct. No role receives new destination privileges. Recheck the existing per-link build gates for the drawer, cashier breakfast and active ticket views. Verify every destination independently before enabling shortcuts.

| Work | Source of truth and shortest path | Failure or approval boundary |
| --- | --- | --- |
| Reception opens | Operations Dashboard → My Shift → prior handover, checklist and named work session. Count physical opening cash only if assigned. | A work session does not open the POS register. Resolve outstanding custody first. |
| Guests and rooms | Reception reads the Accounting booking mirror. Verify room moves and occupancy in Beds24. Housekeeping updates readiness in Operations. | Missing or old data is unavailable. Never infer vacancy or zero balance. |
| Breakfast | Reception or Security → Plan breakfast in Accounting (#460). Reception → Send included meals in POS (#166). Cashier → Breakfast and extras. | Only confirmed eligible rooms. Retry the original pending send and reconcile uncertain orders before any new order. Paid extras and redemption stay with the cashier. |
| Security | Apps → After-hours sales via POS (#165–167). Check name, business date, shift and approved items. | Authorized lead reconciles and closes the old drawer before opening the correct named shift. Never auto-open, transfer, collect again or override stale dates. |
| Kitchen and café | Apps → Kitchen tickets, Café tickets, Bar tickets or Recipes as assigned. Barista/cashier switches directly to Cashier only with a separate grant. | Station selection is a view. It cannot authorize checkout. |
| Requests and delivery | Reception → Request stock through the existing Operations bridge. Inventory owns the request, receiving and movements. Expected deliveries require the separate receiver grant. | Reuse the original client reference after a timeout. Never re-enter the same request from the Inventory queue. |
| Daily transactions | Reception reads the Accounting drawer summary. View drawer opens the scoped Accounting view. Keep receipt submission and owner confirmation in the separate held Accounting #453 review. | No generic cash-flow fallback. Until named receiving account access is verified, use the existing authorized Accounting process once. Evidence alone cannot post money. |
| Handover and close | Operations → Handover → end shift with the existing closing-count prompt. Supervisor follows unresolved tasks. Owner reviews physical variances against Accounting. | Reuse the same request on interrupted counts. End shift does not post a correction, release another person's cash, close a register or confirm a receipt. |

New individually reviewed keys are `breakfast_plan`, `breakfast_send`, `night_sales`, `cashier_breakfast`, `active_tickets` and `reception_drawer`. Restricted POS and Accounting links require separate verified local accounts. Open other apps in a new tab and keep Operations available. The pilot browser spec uses mocked data only. Run it in isolation using `OPERATIONS_APP_SWITCHER_BROWSER_TEST=true npx playwright test e2e/app-switcher.spec.ts` in frontend. The regular training and role suites keep the pilot off. The extra browser check uses a separate local fixture build.
