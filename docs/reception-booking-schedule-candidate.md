# Reception direct Beds24 scheduled group counts (default-off)

Candidate dependency: Accounting #442, with server-only numeric
`property_scope_id`. No direct Beds24 credential is held by Operations. Requires
explicit flags `RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_ENABLED=true`,
`RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_USER_IDS` (named authorized Operations IDs),
`RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_PROPERTY_ID` (verified exact property),
`RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_URL` ending exactly
`/api/integrations/reception/booking-schedule`, configured exact HTTPS
`RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_HOST` (default accounting.hiddenoasis.app),
and distinct `RECEPTION_ACCOUNTING_BOOKING_SCHEDULE_KEY`. Header
`X-Reception-Schedule-Key` is server-only, never a browser value.

Requires a current named Reception-eligible account and unique active canonical
numeric Staff link (positive decimal, no leading zero, no manager bypass).
Rejects cash/mirror/POS/staff key reuse, wrong property, non-Manila or wrong day,
invalid/outdated/reversed/future read times, noninteger/negative/oversized counts
or any non-null physical actual metric. The property ID is checked server-side
and stripped before the browser. If schedule fails, only explicitly partial
Accounting booking event/mirror evidence is shown, with no fake zero or actual
guest count. The source request has a deliberately short timeout; a slow
schedule must not be treated as current or delay Reception indefinitely.
Browser also holds expired, wrong-Manila-day and old source results.

Only scheduled booking **groups** are displayed, not room totals/physical
arrivals, departures, actual guest occupancy or financial data. No bookings,
permissions, financial records, credentials or caches are modified. No live
source calls or deployment. Before enabling: exact property/timezone/source
scope and response verification, actual role/canonical identity, private
service ingress/throttling and latency review, complete fictional stage/browser
acceptance. A multi-page source that exceeds the short Ops budget remains held;
review an appropriate bounded service/read strategy rather than extending each
dashboard request indefinitely.
