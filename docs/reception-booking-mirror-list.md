# Reception room list from existing Accounting mirror

## Front Desk quick guide

1. Sign in to Operations using your own account. Change your temporary password if asked. Front Desk opens the Dashboard. If you open another Operations page, choose **Dashboard** to return.
2. On **Rooms & Guests**, choose **View known rooms & guests**. See today's scheduled arrivals, checkouts and overnight bookings. These are booking schedules, not a live count of guests in the rooms.
3. Click the underlined guest name to open that booking directly in **Beds24** in a new tab. Use your authorized Beds24 account if asked to sign in. If the guest name is not a link, click **Find booking in Beds24 (new tab)** and search for that reservation in the Booking List.
4. The room label comes from Accounting. Check the assigned physical room in Beds24 if needed. A scheduled checkout does not mean the guest has left. Use **Room readiness** to check housekeeping.
5. **Accounting folio balance** is the amount on Accounting’s Today’s Guest Movement. It is not the Beds24 total. If a balance is unavailable, do not treat it as ₱0. Check the authorized Accounting or Beds24 workflow; do not enter the same payment twice.
6. When finished, close the Beds24 tab or the Rooms & Guests list and return to the Dashboard. Keep using My Work, Handover and the usual room-readiness screens. **From the Owner** stays visible; staff can acknowledge messages there.

## Release and access notes

Production activation for Accounting property `253718` passed on December 27, 2026. The live list remains restricted to the three approved named Front Desk logins and one exact verified owner account. Other Reception panels retain their existing permissions. Staff must finish the required first-login password change before using the room list; two approved Front Desk accounts still had that requirement at the final rollout.

The owner-approved Accounting folio details passed [protected live activation](https://github.com/moraledacaryl-dev/hidden-oasis-staff-payroll/actions/runs/52100669296) following the [initial protected activation](https://github.com/moraledacaryl-dev/hidden-oasis-staff-payroll/actions/runs/52089914041). The authorized Accounting source [booking-link release](https://github.com/moraledacaryl-dev/hidden-oasis-staff-payroll/actions/runs/52105214159) is live at `3105e7affa13779bd02200b24e73ee11228d67a6`. The protected [Operations Dashboard label and guest booking link release](https://github.com/moraledacaryl-dev/hidden-oasis-staff-payroll/actions/runs/52108829855) is live at `8c2dc1f8408a5cfa4f64724c47a8caec210125d0`, same schema `0024_reception_cash_observation`.

At rollout the 11 known mirror rows had 11 verified local PHP folio balances and 11 independently verified numeric Beds24 booking IDs; none lacked a verified direct link. The direct link opens the existing authenticated Beds24 booking view, with no new credentials or writeback. The Booking List fallback appears only where a future row lacks a verified booking ID. The deployment preserved all five existing panels, From the Owner, existing grants, and disabled features; no financial writes or staff-account changes. Physical unit assignments and actual guest arrival/departure remain unavailable where the source lacks confirmation.

Default-off `RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_ENABLED=true` only after explicit scope
approval and successful live validation. Requires the already enabled property-scoped booking
evidence path, existing independent key and explicit named list plus canonical Staff identity.
Use `RECEPTION_ACCOUNTING_BOOKING_MIRROR_LIST_URL=http://127.0.0.1:8000/api/integrations/reception/booking-mirror-list`
only. Configure exact property in RECEPTION_ACCOUNTING_BOOKING_MIRROR_PROPERTY_ID; the source must independently return a matching property. No externally reachable or redirected personal data transport.

The card opens a read-only drawer with known reservations from today's partial mirror. The verified numeric Beds24 booking ID is projected only under the existing approved folio detail scope. The guest name links to the fixed, authenticated Beds24 booking endpoint; an absent or invalid ID uses the fixed Booking List link. No vacancy or actual guest presence is inferred. Per-row source timestamp and unavailable markers
are shown; stale receiver responses, date changes, unauthorized user or source failure hold the
view. Existing evidence, complete-schedule and cash panels are unchanged; no payment actions.

For an explicitly verified owner account only, separately opt in with RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_ENABLED=true and RECEPTION_ACCOUNTING_BOOKING_MIRROR_OWNER_USER_ID (one exact positive numeric ID). Runtime rechecks active owner role; administrators/managers do not inherit access. No change to existing named Front Desk grants.

The separate `ACCOUNTING_RECEPTION_FOLIO_DETAILS_ENABLED` source flag and `RECEPTION_ACCOUNTING_FOLIO_DETAILS_ENABLED` receiver flag are enabled only after the protected owner approval and parity checks. They reuse the same private list key and scope; the Accounting folio is not the raw Beds24 balance. All other new integrations remain disabled until separately authorized.
