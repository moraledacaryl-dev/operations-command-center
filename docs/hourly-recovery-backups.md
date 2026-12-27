# Hourly recovery snapshots

The owner approved hourly private database/uploads backups on October 25, 2026,
with no automatic deletion of archives. Deployment backups and historical
evidence remain untouched. The timer is enabled separately by an operator only
after the exact release has passed CI and guarded deployment.

The snapshot service shares the deployment lock. It checks free disk capacity,
verifies the immutable release/code fingerprints, creates complete DB/uploads
archives, verifies private checksums and archive indexes, and publishes a new
snapshot directory atomically. A failed attempt does not advance `latest`.
Vendor output is suppressed so credentials, file names and payloads do not enter
the journal. A sanitized root-owned status file exposes only outcome/time/SHA.
System Health warns on a failed attempt or no success for more than 65 minutes.

No pruning or offsite upload is implemented. Without a retention decision,
snapshots accumulate; a 2 GiB free-space floor stops new snapshots and reports
failure rather than deleting evidence. The one-hour recovery-point objective is
a target, not a guarantee: failures, long jobs, lock contention and host loss can
extend it. The operator must respond to overdue/failure status. A same-host
snapshot does not protect against loss of the host or its storage.

## Activation after green CI and guarded deployment

Verify the exact active release, then install its two unit files, validate them
with `systemd-analyze verify`, and run `systemctl enable --now operations-backup.timer`.
The first automatic run is scheduled 30 seconds after activation; subsequent
runs follow the hourly calendar. `Persistent=true` catches missed calendar runs
after reboot. Inspect timer next/last trigger, service exit status and journal,
and independently inspect the newly published snapshot. Never display the
environment file or production database URL.

Units require the existing private `/root/backups/operations-command-center`
parent. Systemd creates `/var/lib/operations-command-center-backup`; its status
is readable by the backend but contains no archive paths or business records.

## Actual isolated restore

Each private snapshot contains `backups/` and `app/current`, pointing to a
recovery descriptor under `app/releases/SHA`. The descriptor includes the
original source fingerprints and manifest, not a running application or a full
source-code copy. The production release manifest is never edited.

Use the existing guarded tool with `--current SNAPSHOT/app/current`,
`--backup-dir SNAPSHOT/backups`, the recorded exact SHA, and
`--acknowledge-disposable-drill`. On an authorized staging/Mac host, securely
copy the archives and fingerprints, verify original hashes, and rewrite only
the staging descriptor/checksum paths to their local locations. Never change
the original snapshot. Restore into a newly owned local PostgreSQL container
with no network, ports or host mounts; clean its private storage afterward.

Full application-stack recovery, restored attachment usability, ongoing offsite
copies, retention policy and approved recovery-time targets remain separate
acceptance items. Synthetic CI backups do not replace an actual restore of a
verified production snapshot.

Deployment archives are taken before schema upgrades. Their manifest records
`database_backup_migration_head` separately from the application `migration_head`.
The restore tool validates the actual backed-up revision and reports whether
application migrations are still required in the isolated restored environment.
Never downgrade production to test this. Scheduled snapshots are taken after
activation and retain the current application schema revision.


## Proposed immutable uploads content reuse (disabled by default)

The ordinary hourly job still creates and validates each database dump and a fresh uploads tar.gz. An explicit operator-only `--deduplicate-upload-archives` flag can reuse exact bytes of the newly generated uploads archive after full SHA256 comparison. The installed timer/service is unchanged and this flag is **not activated** by a release. Database dumps, existing scheduled/deployment snapshots, configuration, metadata, checksum sidecars and recovery paths are never edited or pruned by this feature.

For each new content hash, two separately allocated regular-file inodes in a private, same-filesystem content store are verified. The newer scheduled snapshot retains its own original manifest, absolute upload path and checksum; only its newly generated, unpublished archive path can become a verified hardlink alias. A mismatched or missing existing replica is never overwritten: the new snapshot stays independent, then follows the normal canonical backup audit. The incomplete alias has its original inode preserved until the replacement passes checksum and pair validation. The archived file inode timestamp may be shared, while the manifest retains the distinct actual snapshot time. No historical archive aliases are introduced by this flag.

Two local inodes are **not** independent failure domains: a disk/server failure can lose both. Before activation, verify independent encrypted offsite recovery and conduct an isolated recovery drill using both local content replicas, including the ordinary offsite uploader's exact path/checksum verification. Retain the existing backup history and owner-approved hourly schedule.

### Review and rollback

- CI: synthetic identical and distinct archives; two distinct inode replicas, exact checksum and private modes, no historical edits; rejected symlinks, missing/corrupted replicas, normal default-off flow and canonical scheduled recovery audit. Inspect the full existing backup/offsite tests too.
- Production preflight (separate owner approval): ensure enough physical disk for the first second replica; match exact source/runtime pins and exclusive backup lock. Confirm origin archive immutable, verify all existing genuine recovery points and offsite recovery evidence. Enable only the optional flag through an approved unit change, not by changing retention or editing manifests.
- After first pilot snapshot: verify two independent local inodes, canonical checksum and both archive indexes, actual isolated restore and offsite independent recovery from the new snapshot. Confirm the previous snapshots and latest recovery pointer remain valid.
- Rollback: remove the optional flag and run ordinary verified hourly backups. Every existing snapshot pathname still opens its original exact bytes. Keep all content store files and links; do not prune/delete them during rollback. If independent archive materialization is separately required, copy a verified replica into a private new sibling, validate its digest and atomically replace only that path while retaining another independent copy. No automated historical migration is part of this flag.
