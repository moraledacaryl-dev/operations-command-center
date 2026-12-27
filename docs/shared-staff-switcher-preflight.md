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
