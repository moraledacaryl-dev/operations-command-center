# Reception Rooms & Guests: partial source evidence

Candidate requires Accounting's separate draft PR #441; no merge or deploy.
Server transport is default disabled, explicit named Operations user allowlist,
unique active canonical Staff & Payroll identity link (missing/ambiguous held),
and configured exact HTTPS Accounting host and endpoint. No owner or manager
automatic bypass. Environment:
`RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_ENABLED=true`,
`RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_USER_IDS` (comma-separated authorized IDs),
`RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_URL` ending exactly
`/api/integrations/reception/booking-source-evidence`,
`RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_HOST` (verified exact hostname,
default accounting.hiddenoasis.app), and independent server-only
`RECEPTION_ACCOUNTING_BOOKINGS_EVIDENCE_KEY`. No ordinary staff browser has the key.

The result is evidence of linked existing mirror updates only, explicitly not a
complete manifest or heartbeat. Invalid/future/stale responses, mismatch,
redirects, oversized payloads, or source outages leave evidence unavailable.
Do not enable until exact property scope, service ingress, named Reception access,
clean CI and staging checks are proved. Other panel functionality remains
independent. No booking records or guest/financial details are delivered or changed.
