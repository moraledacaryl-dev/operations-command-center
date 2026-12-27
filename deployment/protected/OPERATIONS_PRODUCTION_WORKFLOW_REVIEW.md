# Operations production workflow - inert owner/host-admin review

This draft is **not installed, enabled, merged, or deployed.** It is for the
Operations repository only. Neither Staff & Payroll nor any other app's
credentials, environment, users or production workflows may be used.

## Existing release and limitations

* Owner-approved release c622e59bbc09ab7976cffcabc4eb8f5b8eaacf8a has successful
  exact main push Verify (52141121218) and Security Audit (52141121220).
  Its protected canonical deploy script checks origin/main and performs
  backups, migration, rollback, health and existing credential smoke.
* Relative to previously live 8c2dc1f8408a5cfa4f64724c47a8caec210125d0,
  the release has no Alembic migration changes or role/financial write additions.
  Its three public shortcut switches default to false and remain unchanged.
* Existing Operations training environment and TRAINING_* secrets are
  isolated, not production. No Operations production SSH secret/runner is
  assumed configured. Other apps' SERVER_* names are not proof of authorization.
* Merging this workflow creates a new main commit. It cannot retrospectively
  deploy c622e59 with an exact-main-only canonical script. The approved
  c622e59 deployment must occur first through separately authorized Operations
  admin access, or the owner must approve a newly certified main SHA.

## Proposed minimum owner-approved setup (all names are proposals, not observed)

A known authorized host administrator must do this through their approved
access, not a public chat or a private-key paste.

1. Create or confirm a dedicated OS principal `operations-deploy` with
   password locked, no ordinary SSH shell, and no agent/port/X11 forwarding,
   TTY or user-rc. Require an approved, independently verified production
   host identity. Install the root-owned forced-command gate and root wrapper
   (source in this folder) only after review. Use a root-managed SSH key file,
   preferably a Match User/ForceCommand restriction in sshd plus a dedicated
   `restrict,command="..."` key, not existing broad/root or other-app keys.
   The gate accepts one literal `deploy-operations-v1 <40-lowercase-hex-SHA>`.
   Do not allow arbitrary remote shell, SCP, or shell-script transfer.
2. Grant sudo only the exact root wrapper, one 40-hex argument, no SETENV.
   On modern sudo versions validate a strict sudoers command-argument regex
   `/usr/local/sbin/operations-production-release-root ^[a-f0-9]{40}$`
   with visudo, and verify negative tests. If the installed version cannot
   enforce the desired scope, retain the block; do not grant arbitrary bash.
   Both installed scripts and their parent directories must be root-owned
   and nonwritable by the SSH principal. No root login key is required.
3. Create protected GitHub environment `operations-production` restricted
   to main, owner/independent required reviewer, no self-approval or bypass. If the
   plan cannot enforce the required production protection, keep the workflow held. Add only the dedicated Operations key and host identity
   as environment-scoped proposed secrets:
   `OPERATIONS_PRODUCTION_SSH_HOST`, `OPERATIONS_PRODUCTION_SSH_PORT`,
   `OPERATIONS_PRODUCTION_SSH_PRIVATE_KEY`, `OPERATIONS_PRODUCTION_SSH_HOST_KEY`.
   Host-key pin must be one literal independently verified known_hosts entry,
   with the exact host:port form; no ssh-keyscan trust or CA/wildcard pin.
   Keep the private key out of chat, repo, logs and workflow artifacts.
4. Only when these restrictions are verified, the owner enables the repo
   variable `OPERATIONS_PRODUCTION_DEPLOY_ENABLED=true`. No automatic
   trigger exists: dispatch from main at the exact approved SHA. Keep it
   unset/false while any prerequisite is missing. Both Verify and Security
   must be the newest exact successful main-push runs. The check reruns after
   the protected environment approval to block stale release intents.
5. Before each deployment, review schema compatibility and the rollback/restore plan. Do not approve a release with an incompatible migration without a separate reviewed recovery plan. The authorized host admin records the exact
   owner-approved SHA in a root-owned mode-0600 file named
   `/etc/hiddenoasis/operations-release-approvals/<SHA>.approved`, containing
   only the exact SHA; the directory must be root:root 0700. The forced key
   cannot create this approval or deploy a different SHA. The wrapper
   consumes the approval only after canonical release and independent
   backup certification succeed. Do not retry a failed deployment
   without investigating and confirming the approval is still valid.

## Isolation, release and evidence

Github concurrency is repository-local. The root wrapper holds
`/run/hiddenoasis-connected-workflows.release.lock` through release and evidence and
the canonical script also takes its existing Operations flock at
`/run/operations-command-center.deploy.lock`. The existing shared lock must be a root-owned regular nonsymlink,
not group/world writable; the wrapper opens it without creating it and
checks inode identity before flock. It aligns with the existing
cross-app connection/deployment and cleanup lock protocol. The release
coordinator must still sequence any non-cooperating legacy app wrappers;
identical GitHub group names do not provide cross-repo serialization. Do not
modify other repos in this task.

The wrapper uses the root-owned canonical Operations checkout, checks the
remote is that repository, fetches main read-only, checks exact SHA, exports
only the canonical deploy, preflight and backup-certification source into a
private scratch directory, and runs the canonical deployment with its
own existing environment source. Before invoking it, the wrapper checks a
prebuild available-space reserve of max(4 GiB, 10% of filesystem capacity
plus 3 GiB) for app, backup, checkout and temporary filesystems, deduplicated
by device, and passes the canonical minimum-free-space floor of 4096 MiB.
It performs no deletion. It compares the three canonical configured literal
Reception shortcuts byte-for-byte against the current immutable release's
build-flags manifest; absence, malformed values or difference block this
workflow. Separate approval and verification are needed for any flag change.
The canonical deployment already performs the exact service-user readability,
traverse, backend import, frontend runtime and static asset preactivation
checks; the wrapper does not bypass them. It retains full private root logs on the
server, emits only a sanitized stage pass/fail to GitHub, then independently
checks the immutable release/backup manifest and performs public HTTPS
live/ready/login verification from the runner. The canonical script itself
backs up the database and uploads before migration, verifies archives and
SHA256 checksums, checks production service paths and existing-login
HttpOnly cookie smoke, and restores previous application symlink on
post-activation error; it never auto-downgrades a database.
No real guest, financial, staff, task or stock transaction is part of a
deployment smoke. Check exact active release, schema, backup evidence and
named Front Desk source-account permissions separately after deployment.
Do not activate shortcut switches unless their named actual source permissions
and route mappings are independently approved and verified.

If the credential or host restriction cannot be independently verified,
stop and ask one concrete question: can the owner authorize the existing
trusted host administrator to configure this dedicated Operations-only
principal/key, protected environment and exact SHA authorization marker?
Do not substitute another app's secrets or rely on a guessed host.
