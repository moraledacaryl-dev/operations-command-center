# Reception shortcut verification and release gates

Observed 2026-12-27 in signed-in owner browser: Breakfast Open POS, Live Departments Open POS, Daily Transactions Open Accounting all missing. The three source cards displayed Unavailable. Front Desk live access was not tested. Source inspection identified deliberately disabled build-time link flags and separate default-off, named-user source readers; public page alone cannot identify the exact missing live configuration, scope or upstream health.

| Card | Exact target | Required named destination access |
| --- | --- | --- |
| Breakfast | POS /breakfast | orders.manage, configured breakfast source and intended Reception workflow verified |
| Live Departments | POS /kitchen?view=active | kitchen.view, active KDS view verified as appropriate for Reception |
| Daily Transactions | Accounting /reception-transactions | Dedicated browser drawer projection, owner-reviewed named Accounting ID allowlist, not generic cashflow |

Do not grant broad permissions, change accounts, enable flags, set keys or deploy for this review. Any source remains Unavailable if disabled, unscoped, stale, unreachable, invalid, or unauthorized. Confirm matching source contract and verified current local identity crosswalk first.

* Breakfast: RECEPTION_BREAKFAST_PLANS_ENABLED, RECEPTION_BREAKFAST_PLANS_USER_IDS, configured exact POS loopback summary URL/unique matching key, source breakfast plan flags.
* Live tickets: RECEPTION_POS_SUMMARY_ENABLED, RECEPTION_POS_SUMMARY_USER_IDS, exact local POS endpoint and dedicated matching key.
* Daily Transactions: RECEPTION_ACCOUNTING_DRAWER_SUMMARY_ENABLED, RECEPTION_ACCOUNTING_DRAWER_SUMMARY_USER_IDS, exact private same-host Accounting URL, matching dedicated key, verified drawer ID/code and Accounting source flag. No cash/online collections inferred from drawer movements.
* Browser Accounting: independently gated browser view, one verified drawer and explicit Accounting user IDs; no new role grants or transactions.
* All three Operations projections: verified named Operations-to-canonical Staff ID crosswalk; existing safeguards stay in force. Do not touch Staff & Payroll.

Test in isolated staging with fictional records, first owner then allowlisted named Front Desk; verify actual heading, URL, login/access-denied behavior, original Reception tab remains open, revocation and no financial writes. Report owner and Front Desk separately. Production activation requires protected review and separate authorization.

## Protected release wiring

The production script previously sourced the service environment only after the frontend build. Its candidate fix reads only the three public literal boolean Reception switches before building, without sourcing or executing the service environment at this stage, keeps all unset values false, rejects invalid values, and passes the explicit public assignments to the frontend verification/build process. No service credential is added to that process. The effective public switches are saved inside the immutable release artifact. A same-SHA release with a missing or different switch manifest is rejected before rebuilding or activation; use a new certified release to change flags. This is release-script code only, not permission to run it or enable anything. Continue to verify named accounts, scoped source access and the companion Accounting release first.
