# Protected scoped-integration configuration and publisher activation

This is a separate owner-authorized production configuration/release gate, not an automatic deploy step. It does not send payments or change stock. Never execute against training installations, other hosts, or an unapproved candidate.

## Exact service contracts

Canonical systemd backends on the single production host:

- Operations: /etc/hiddenoasis/operations.env, 127.0.0.1:8200, source /root/repos/operations-command-center, active /opt/operations-command-center/current.
- Inventory: /etc/hiddenoasis/inventory-backend.env, 127.0.0.1:8300, source/live /opt/inventory-procurement-online.
- Accounting: /etc/hiddenoasis/accounting-backend.env, 127.0.0.1:8000, source /opt/accounting-program-online, active /opt/accounting-current.

Distinct pair-scoped credentials, never reuse existing general integration tokens:

- OPERATIONS_DELIVERY_COMMAND_KEY, Operations and Inventory: assigned expected receipt commands only.
- INVENTORY_DELIVERY_ROSTER_KEY, Inventory and Operations: named reception roster/verification only.
- ROOM_USAGE_COMMAND_KEY, Operations and Inventory: owner-calibrated room usage only.
- INVENTORY_STAFF_PURCHASE_REVIEW_KEY, Inventory and Operations: verified owner-reviewed staff-purchase source carry-through only.
- ACCOUNTING_STAFF_PURCHASE_KEY, Operations and Accounting: only Operations owner-reviewed staff purchase reference evidence, reference_only amount 0, no account or journal. Dedicated POST /api/integration-review/service-intake/staff-purchases with X-Staff-Purchase-Api-Key; general integration credentials are not a fallback.

Trusted origins: Operations INVENTORY_EXPECTED_DELIVERY_URL and ROOM_USAGE_INVENTORY_URL = http://127.0.0.1:8300; Inventory OPERATIONS_DELIVERY_URL = http://127.0.0.1:8200; Operations ACCOUNTING_STAFF_PURCHASE_URL = http://127.0.0.1:8000. No public URLs or redirects.

## Step 1 – certify and provision prior to Accounting preparation

Confirm all three exact current main commits have their relevant required CI, PostgreSQL and browser gates approved. Use GitHub’s certified exact main release SHAs, not HEAD guesses. The helper verifies current remote main SHA (no stale refs), local authorized object, service contracts, exact route/key contracts and its own bytes in the approved Operations commit. Invoke from an exact authorized source copy; it never pulls code, changes Git refs or activates a release.

As production root, run the certified Operations script, supplying only SHA arguments:

    python3 /path/from/exact/approved/operations/scripts/provision_scoped_integrations.py       --operations-sha <certified-ops-sha>       --inventory-sha <certified-inventory-sha>       --accounting-sha <certified-accounting-sha>

Default mode is read-only: JSON booleans only; no secrets or hashes are printed, no locks/backups created. A missing credential results in configured=false. A source, manifest, permissions or conflicting-value failure is a hard stop. Do not copy values into chat, CLI arguments, logs or commits.

Only after the separate protected configuration approval, rerun the same command with --apply. It acquires the three canonical deploy locks and its own lock (nonblocking), validates all scoped keys and origins before any edit, uses secure random keys only for entirely absent pairs, fills the counterpart of a valid single existing peer, rejects blank/placeholder/mismatched or reused keys, duplicate assignments and noncanonical origins. It only appends missing settings. Existing private root-owned 0600/0640 env files are replaced individually with atomic rename, preserving mode/ownership and unchanged unrelated bytes. Before replacement all changed files are backed up under a root-only 0700 directory in /var/backups/hiddenoasis/scoped-integrations, files 0600. Nothing starts/restarts, and no DB is accessed. Cross-file atomicity is not possible with ordinary files: an interrupted apply reports partial_retry_required, leaves complete individual files, and the next authorized retry fills absent peers using the exact surviving key. Rerun read-only check until all booleans true.

**Manifest protection:** do this BEFORE preparing the new Accounting release. Accounting immutable release verification hashes the backend env file. The helper refuses an existing exact target release directory if its backend env hash would change, is missing, or differs from the current contents. Never overwrite/rebuild that immutable directory or edit its manifest to match a new env. If a target release was already prepared under the old configuration, stop and follow the separately authorized release recovery process (new certified release or explicit preservation/reprepare decision), not ad hoc edits. Appending config changes the old active release's env hash too; no service is restarted by the helper. Retain private backups and plan release order with that fact.

## Step 2 – protected canonical releases

Use each app's established independently authorized release workflow, exact SHA and verified backups. Accounting scoped intake must be active/healthy before any automated staff-purchase publishing. All paired env settings must be provisioned before the respective releases load them. Do not restart unrelated services as a shortcut. Do not enable staff purchase timer or marker during normal unrelated Ops deployment. Confirm each app's exact release and readiness by canonical smoke checks; confirm Inventory owner physically calibrated correct room supply location/items separately with the owner.

## Step 3 – separate gated worker installation and activation

The canonical Ops release includes two unit files but does not automatically install/enable the staff publisher on an unrelated release. Existing Staff Guide timer is untouched. The staff worker selects only pending Accounting outbox events with source event type procurement.staff_purchase.owner_reviewed; payload is strictly Operations staff supply purchase, reference_only amount zero with no proposed account/journal. Transport acknowledgement only, no payment or financial posting. Source worker retries the immutable event/key.

After all active counterparts are confirmed, request separate approval for automated publisher activation. The following command installs only absent exact source unit files from the active immutable Ops release, and refuses conflicting installed unit bytes. It does not reload/enable/start/restart any service:

    python3 /opt/operations-command-center/current/scripts/authorize_staff_purchase_publisher.py       --operations-sha <certified-ops-sha>       --inventory-sha <certified-inventory-sha>       --accounting-sha <certified-accounting-sha>       --install-units

The installer revalidates source/config/active release paths (including Ops release.env SHA), exact source bytes, Accounting prepared hash, disabled/not-found timer and read-only local health (matching Ops ready SHA, Inventory DB ready, Accounting health). Only after units_installed=true and separate authorized activation, daemon-reload (no service restart), then run the same exact command with --authorize instead of --install-units. The authorizer requires timer disabled, current exact installed unit bytes and counterpart health, then atomically creates the root-owned nonsecret 0644 activation stamp /etc/hiddenoasis/operations-staff-purchase-publisher.enabled. It never overwrites a stamp and never enables or starts a service.

Only after marker_created=true, do the explicitly approved worker smoke and enable steps:

    systemctl start operations-staff-purchase-publisher.service
    systemctl status operations-staff-purchase-publisher.service --no-pager
    systemctl enable --now operations-staff-purchase-publisher.timer
    systemctl is-active --quiet operations-staff-purchase-publisher.timer

The oneshot has network access restricted to localhost, private credential environment, no elevated capability, total runtime bounded to 150s, at most 8 reference events per invocation. The timer checks every 2min with jitter. Marker contains only Ops and Accounting approved active SHAs. The wrapper checks marker ownership/mode, exact active symlink targets, exact loopback and distinct key before importing the DB or publisher. On a future release SHA change the systemd ExecCondition skips the worker, without opening its DB, until a new separate activation authorization is approved; it does not silently run against a mismatched counterpart. Healthy/empty queue is a normal no-op; inspect existing owner review status and transport acknowledgement through authorized app workflows rather than exposing private payload or key in logs.

## Rollback / failed configuration

First disable/stop just this timer and stop the oneshot if applicable; remove or archive the nonsecret marker **only under separately approved rollback**. Preserve outbox records and acknowledgements. No pending events are deleted and no posted stock is reversed by these scripts.

Environment backups are for authorized recovery **only**: restore an exact preconfiguration set only if no new dependent workflow has activated/posted and the owner has approved the coordinated rollback. Never blindly restore one peer's key after a new release or workflow has activated; that can break the counterpart and invalidate Accounting's manifest. Preserve the old immutable release manifests and respect canonical release rollback verification. Use forward fix if data or new integrations are live. No automatic DB downgrade, no editing a release manifest, no restoring secrets into logs or chat.
