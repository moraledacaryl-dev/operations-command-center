# Private parent Pool totals

By default the existing Accounting source requires a complete original register independently checked for the Manila business day. An approved owner can check the day in Accounting from the Operations Pool comparison. The link requires the exact owner and window configured for the receipt adapter. Accounting checks access again.

## Optional intraday reports

After verifying the existing parent source, unique keys and property 253718, allow the additional response with `PARENT_RESORT_OVERVIEW_POOL_INTRADAY_ENABLED=true`. Then enable the corresponding Accounting source with its reviewed configuration pin. Both changes require protected release approval. The adapter never calls the owner receipt endpoint for a parent.

* Submitted includes all validated reports of that method. Verified is a subset with independent receipt proof and an approved cash entry or a linked canonical GCash credit. Never add the columns.
* Pending counts Cash and GCash reports awaiting proof or linkage. Even zero pending remains provisional until Accounting revalidates the complete register. A missing method stays blank.
* A register match compares receipts with Accounting. The independent Security count remains separate. Only the authorized Operations reviewer compares both submitted counts with complete receipt evidence and records reasoned corrections. Bank transfers are outside this parent view.
* Unexpected fields, inconsistent subsets, wrong property or day, and stale data withhold amounts. A failed certified register cannot revert to provisional counts. No guest, receipt, bank or staff details are accepted.

To roll back, restore Accounting’s finalized-only mode and previous exact-day pin first, then switch off the Operations intraday flag. Preserve all other source settings and keys.
