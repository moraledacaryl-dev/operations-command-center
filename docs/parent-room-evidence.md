# Parent room figures for property 253718

Accounting at `73fdeac5183800594ef375a918af65d566141c0d` supplies two separate kinds of evidence.

* `reception_room_catalog.project_catalog` checks a one-unit product, per-booking allocation, local mappings and approved dependencies. The eight physical rooms form the room list. The combined listing adds no room.
* `parent_room_registry._booked_subset` selects positive mirror evidence for the Manila night (arrival inclusive, departure exclusive). It expands a combined booking to its reviewed physical components and counts each room once. It can skip records. The oldest included sync may be from the previous calendar day within the 24-hour limit. Neither a missing subset nor an omitted room establishes vacancy.

Operations at `c75cef30c66bed932df0d2c8bd1099df82909326` checks the dated registry envelope in `parent_resort_overview._registry_projection`. A fresh envelope does not refresh the underlying bookings. Keep the private aggregate route and viewer permissions unchanged.

## Evidence needed before adding counts

The official Beds24 API v2 documentation and wiki were unreachable from the review workspace (HTTP 403 from the network proxy). No provider availability endpoint, field meaning or scope is certified by this review.

1. Obtain the official read contract and a redacted, dated example covering all eight physical units and the combined product. Confirm property timezone, night boundaries, pagination/completeness, collection time, and whether the result already applies dependency rules. Compare with the owner's calendar for a known open unit, a closure and a combined stay. Include any sell restrictions such as minimum stay or no arrivals. A room type total is usable only with proven one-to-one mapping and documented sellability for the requested night.
2. Require explicit block evidence to count blocked units. A zero sale offer alone cannot distinguish a reservation, a closure, a dependency or a restriction. Reject partial, duplicate, stale, wrong-day and conflicting evidence. Show zero only from a complete verified census.
3. For current occupancy identify a separate, complete, time-stamped per-unit record of actual arrivals, moves and departures. For readiness require a current housekeeping inspection after turnover. Neither a scheduled stay nor a sale offer proves either condition.

Keep identifiers and raw provider evidence inside Accounting. Only approved room labels, aggregate counts, freshness and coverage belong in the parent response. No credentials or guest records are needed for the review.
