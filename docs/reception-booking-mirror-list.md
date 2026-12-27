# Reception room list from existing Accounting mirror

Default-off `RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED=true` only after explicit scope
approval and successful live validation. Requires the already enabled property-scoped booking
evidence path, existing independent key and explicit named list plus canonical Staff identity.
Use `RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL=http://127.0.0.1:8000/api/integrations/reception/booking-mirror-list`
only. Configure exact property in RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID; the source must independently return a matching property. No externally reachable or redirected personal data transport.

The card opens a read-only drawer with known reservations from today's partial mirror. No
vacancy or actual guest presence is inferred. Per-row source timestamp and unavailable markers
are shown; stale receiver responses, date changes, unauthorized user or source failure hold the
view. Existing evidence, complete-schedule and cash panels are unchanged; no payment actions.

For an explicitly verified owner account only, separately opt in with RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_ENABLED=true and RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_USER_ID (one exact positive numeric ID). Runtime rechecks active owner role; administrators/managers do not inherit access. No change to existing named Front Desk grants.
