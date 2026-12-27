# Reception room list from existing Accounting mirror

## Front Desk quick guide

1. Sign in to Operations with your own account. If prompted, change your temporary password and sign in again. Front Desk opens the Reception dashboard.
2. On **Rooms & Guests**, choose **View known rooms & guests**. The list opens on the dashboard and shows booked guest counts, scheduled arrivals and departures, overnight stays, and the sync time for each booking.
3. Use the list as a partial schedule. A room label may be a room type. An unconfirmed unit or unavailable balance should be checked in the booking system. Scheduled checkout does not mean the guest has left, and missing bookings do not mean rooms are vacant.

Close the list to return to the same dashboard. Keep using the existing housekeeping, My Work, and Handover screens. From the Owner stays visible for announcements and optional acknowledgement.

## Release and access notes

Production activation for Accounting property `253718` passed on December 27, 2026. The live list is restricted to the three approved named Front Desk logins and one verified owner account. The existing access to other Reception panels continues to use its original permissions. The room list opens only after the account completes any required password change. [Protected activation verification](https://github.com/moraledacaryl-dev/hidden-oasis-staff-payroll/actions/runs/52089914041)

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
