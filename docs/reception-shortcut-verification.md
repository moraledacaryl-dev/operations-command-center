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