# Shared Hidden Oasis sign-in: isolated pilot design (held off)

Owner-approved direction: the public `hiddenoasis.app` launcher is optional. Direct Operations, POS, Inventory, Accounting, and Staff URLs remain available. Each app remains authoritative for its own records and assigned permissions. The portal and role Dashboard are navigation, not authorization.

**Status:** design and fictional-pilot contract only. No identity provider configured, no production shared-sign-in flag enabled, no employee identities enrolled, no password copied or reset, no existing session changed. The example configuration is documentation, not a runtime service configuration. A live pilot requires separate approval of provider, recovery, explicit allowed identities, and test/deployment evidence.

## Existing production boundary

| App | Existing identity/session boundary | Data authority |
|---|---|---|
| Operations | Its own signed session, account state and mandatory password change | Tasks, rooms/guest workflow, handover, owner notices and scoped links |
| Staff & Payroll | Its own signed session, session version and owner MFA | Canonical employee ID, active status, schedule/attendance/payroll under existing grants |
| POS | Separate access/refresh session and local permissions | POS sales, tickets, cashier and kitchen/barista roles |
| Inventory | Separate Inventory session and department/location grants | Item and physical stock ledger, canonical request/receipt queue |
| Accounting | Separate token/cookie and CSRF protection | Accounting records, local folio and financial roles |

All current direct URLs and account recovery continue unchanged. Canonical employee matching is not yet complete for some existing named Inventory/Accounting accounts. Exact local identity and grants must be checked before enrolling any user; do not infer a match from names or email alone. Keep existing mandatory first-login password-change obligations and legacy accounts intact unless individually authorized for migration.

## Secure design

Use a maintained standards-compliant OpenID Connect identity provider and mature client libraries. Do not implement a custom password store, custom signing protocol, or cross-app cookie. Provider choice, hosting/data residency, operational costs, backup/restore, MFA and availability are separate review items.

1. Use immutable canonical Staff employee ID and exact issuer/subject pair as the shared identity link. Each app maps it to one active local account through an owner-approved record. A duplicate, ambiguous, missing or deactivated link denies shared access; no automatic enrollment on a name match.
2. Use OIDC Authorization Code Flow with PKCE S256, per-attempt state and nonce, exact allowlisted HTTPS redirect URIs, strict issuer/audience/expiry/nonce verification and trusted JWKS rotation. Reject arbitrary return URLs, open redirects, untrusted issuers, replay and stale role links. Never put access tokens or passwords in query strings or browser local storage.
3. The requested app creates its own secure HttpOnly host-only cookie, protected by existing CSRF and session policy. A valid central IdP session can complete subsequent app sign-in without entering another password, but the app must still check its own local function grants and active staff link. A public launcher has no authenticated data.
4. Do not turn a role into an entire app grant. Each app continues to authorize actions server-side. Reception room/guest links, breakfast, stock, delivery and Accounting cash remain limited to verified named permissions and feature gates; Kitchen, Café/Barista, Bar, Housekeeping and Security retain existing appropriate queues and department scopes. The owner can edit actual role grants in existing settings, not via a token assertion. Payroll, financial data, prepaid costs and owner-only access remain separate.
5. Sign-out and revocation: use standards-based centrally revoked sessions and supported back-channel logout, plus short-lived local session validity/revalidation. Deactivating a staff identity or removing a grant must prevent further protected requests even with a stale browser token. Test per-app invalidation and shared sign-out; never assume closing a tab is sign-out.
6. Keep local owner recovery/break-glass MFA and existing app sign-in available during pilot. IdP outage must fail securely, not bypass local role/password restrictions. Local credentials remain under their current security policy, not copied or exposed. The eventual one-time central password-change experience requires its own controlled migration; it does not erase current outstanding password changes.

## Default-off pilot

The accompanying example is explicitly disabled. It is not loaded by any application. Proposed future runtime defaults remain false, and a nonempty approved identity allowlist will be required for pilot mode. The owner is the only approver of exact real accounts; a test environment uses fictional identities only.

Sequence:
- Recover and test canonical identity mapping and existing role grants first, with no credentials accessed or modified.
- Select provider and register **nonproduction** exact redirect endpoints. Test a fictional owner, Front Desk, Kitchen, Café/Barista dual-role, Bar, Housekeeping, Security, manager and a deliberately inactive/unknown identity.
- Test each direct app URL signed out; return to the exact approved internal route after secure sign-in. Test a valid central session opening another app with no second password, and a valid identity whose local function is denied. Test the optional root launcher without any identity data or automatic access.
- Test owner MFA and recovery, mandatory first-login change, local session expiry and sign-out, CSRF, replay, nonce/state mismatch, redirect allowlist, grant revocation, disabled employee, collision, IdP outage, and no credential/token/financial-data exposure in logs.
- Only after fictional gates pass, propose one explicitly named owner canary in production with rollback and local recovery. No real employee migration or new role grant until separately reviewed; no bulk reset.
- Migrate one app/role at a time using a separate approval, exact release pin, backup, rollback and real readback of permissions. Never change the underlying direct URLs. If any expected behavior fails, keep shared sign-in disabled and preserve the existing local login.

## Required acceptance evidence before enabling anything

| Scenario | Required result |
|---|---|
| Signed-out deep link | Intended app/route after successful verified authentication |
| Existing valid shared session | No second password; new app still checks its local grant |
| Incorrect issuer/audience/state/nonce, replay or expired token | Denied; no local session |
| Untrusted return target | Denied or safe default; no open redirect |
| Missing or colliding canonical mapping, inactive user | Denied; never auto-create an account |
| Valid shared identity lacking a Reception/POS/Inventory/Accounting function | Existing server-side 403/held state; no data leak |
| Kitchen + Café/Barista | Only explicitly granted local workspaces; no new stock/cash/owner grant |
| Owner MFA and fallback | Approved recovery works independently without shared passwords |
| Account first-change and session revocation | Existing obligations enforced; stale/disabled sessions cannot continue |
| Central sign-out | All participating sessions revoked; local recovery unaffected |
| Feature switch off, IdP unavailable, rollback | All existing direct app sign-ins remain available under their original policy |
| Secret and data audit | No password/hash/token exported; no raw salary, prepaid costs, guest data or financial writes |
| Browser and workflow | Existing full suite plus focused normal production/fictional pilot browser, keyboard/mobile and desktop viewport tests |

Record test counts, current app versions, exact authorized scope and any remaining gaps. Do not activate a production identity provider, change a real account, or enable an app flag based only on this design.
