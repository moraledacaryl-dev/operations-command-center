# Stock-request bridge — protected connection-only adapter

This is a helper-only source change. It does not change the deployed application
routes, frontend, database schema, stock posting, or accounting. The verified
active application release remains the pinned prior Ops SHA. The wrapper
certifies the new helper-only source commit and refuses any other diff.

## Owner authorization boundary
The separately approved action is the existing named Reception and
Housekeeping stock-request workflow, restricted to their assigned stores,
without purchase approval, costs, stock-count changes, or financial posting.
This adapter activates **only the private service connection**, with no grants
or new accounts. The protected release wrapper must verify the independently
approved activation request and exact source/active release pins before it can
pass the explicit apply flag. Default invocation is read-only inspection.
No one may use the CLI flag as a substitute for owner authorization.

## Connection-only operation
The code reuses the canonical scoped provisioner's secure env-file and lock
primitives. It modifies only the two existing backend environment files:
Operations and Inventory, with two independent new dedicated keys in each
and respective same-host loopback origins (Ops 8200, Inventory 8300). It never
copies an existing key, overwrites a nonempty/partial configuration, logs
values, enables the publisher, starts any new process beyond the two backend
restarts, or writes grant/user/procurement/stock/accounting records. No
third-party network destination or public bridge origin is accepted.

The exact active app releases, exact remote main source/ref, precise helper-only
diff, and executable source blobs must match. The shared connected-workflow
and two application deployment locks are held, so no overlapping release can
alter files. The immutable original private environment files and hash-only
journal are backed up before either atomic replacement. Existing file modes
and unrelated settings are retained. A matching completed configuration is an
idempotent no-op; partial/mismatched/rotation attempts stop.

Before and after, check actual local service readiness, exact existing Ops
release, zero Inventory stock-request grants, and publisher inactive.
After configuration, read-only private roster and price-free catalog probes
prove the two independently authenticated directions using a real currently
eligible account. The catalog must return no assigned locations or items.
This creates **no requisition** and never outputs a real staff name, account
ID, credential header or catalog body. If no valid eligible account is found,
stop and restore the original disabled state rather than guessing an identity.

Rollback restores only the exact original configuration under the same lock,
restarts affected backends if needed and validates old readiness. If interrupted,
the separately approved recovery library validates both private journal hashes
before restoring either file; refuses unrelated edits, never deletes database
history or downgrades migrations. Failed recovery is a blocker for manual
review; do not circumvent.

## Named staff access is separate
After successful connection, the owner can use Inventory Settings -> Staff
stock requests to inspect the authoritative actual eligible Operations roster
and exact existing store locations. Confirm each named personal account,
department and assigned store with owner. Do not infer identities from
Payroll, create new/shared accounts, widen any grant, or enable all locations.
No owner grants are performed by these scripts.
