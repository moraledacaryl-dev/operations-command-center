#!/usr/bin/env bash
# Proposed root-owned, fixed-path command. Never run/install during source review.
set -Eeuo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 077
[[ $EUID -eq 0 && $# -eq 1 && "$1" =~ ^[a-f0-9]{40}$ ]] || exit 64
sha="$1"
repo=/root/repos/operations-command-center
approval_dir=/etc/hiddenoasis/operations-release-approvals
approval="$approval_dir/$sha.approved"
used="$approval_dir/$sha.used"
lock=/run/hiddenoasis-connected-workflows.release.lock
logs=/var/log/hiddenoasis/operations-releases
# Reuse the existing shared connected-workflows lock; never create a second
# lock or follow a symlink. Check inode identity and owner after opening it.
# /run is controlled by root; no group/world-writable lock is acceptable.
[[ -f "$lock" && ! -L "$lock" && "$(stat -c '%u:%g' "$lock")" == 0:0 ]] || exit 77
[[ $(( 8#$(stat -c '%a' "$lock") & 8#022 )) -eq 0 ]] || exit 77
exec 8<"$lock"
[[ "$(stat -Lc '%d:%i:%u:%g' /proc/self/fd/8)" == "$(stat -c '%d:%i:%u:%g' "$lock")" && ! -L "$lock" ]] || exit 77
flock -n 8 || { echo "Shared host production release lock is held; retry only after it clears." >&2; exit 75; }
# A compromised deployment key cannot choose unapproved main source.
[[ -d "$approval_dir" && ! -L "$approval_dir" && "$(stat -c '%u:%a' "$approval_dir")" == 0:700 ]] || exit 77
[[ -f "$approval" && ! -L "$approval" && "$(stat -c '%u:%a' "$approval")" == 0:600 ]] || { echo "Exact Operations release requires host-admin authorization." >&2; exit 77; }
[[ "$(cat "$approval")" == "$sha" && ! -e "$used" && ! -L "$used" ]] || exit 77
[[ -d "$repo/.git" && ! -L "$repo" && ! -L "$repo/.git" && "$(stat -c '%u' "$repo")" == 0 && "$(stat -c '%u' "$repo/.git")" == 0 ]] || exit 77
root_git() { env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 /usr/bin/git -C "$repo" "$@"; }
# Do not expose a remote URL that could contain credentials.
case "$(root_git remote get-url origin)" in
  https://github.com/moraledacaryl-dev/operations-command-center.git|https://github.com/moraledacaryl-dev/operations-command-center|git@github.com:moraledacaryl-dev/operations-command-center.git|git@github.com:moraledacaryl-dev/operations-command-center|ssh://git@github.com/moraledacaryl-dev/operations-command-center.git) ;;
  *) echo "Configured root Operations source is not the expected repository." >&2; exit 77;;
esac
[[ ! -L "$logs" ]] || exit 77
install -d -m 0700 -o root -g root "$logs"
[[ ! -L "$logs" && "$(stat -c '%u:%a' "$logs")" == 0:700 ]] || exit 77
log="$(mktemp "$logs/$sha.XXXXXX.log")"
scratch="$(mktemp -d /run/operations-production-release.XXXXXX)"
trap 'rm -rf -- "$scratch"' EXIT
stage="source certification"
trap 'code=$?; echo "FAIL | Operations $sha | $stage | private host log retained for authorized review" >&2; exit "$code"' ERR
exec 7>>"$log"
# Root checkout credentials stay on the server. Canonical script rechecks main.
root_git fetch --prune origin main >&7 2>&1
[[ "$(root_git rev-parse origin/main)" == "$sha" ]]
for name in deploy_production.sh deploy_preflight.sh certify_release_backup_readonly.py; do
  root_git show "$sha:scripts/$name" > "$scratch/$name" 2>&7
  test -s "$scratch/$name"
done
stage="host storage and unchanged Reception shortcut switches"
# Reserve 10% of each applicable filesystem plus 3 GiB for the build,
# with an absolute 4 GiB minimum. Deduplicate mount devices. No cleanup.
env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 /usr/bin/python3 - <<'PYSPACE' >&7 2>&1
import pathlib
import shutil
import sys

gib = 1024 ** 3
devices = set()
for raw in ("/opt/operations-command-center", "/root/backups/operations-command-center",
            "/root/repos/operations-command-center", "/tmp"):
    path = pathlib.Path(raw).resolve()
    while not path.exists():
        path = path.parent
    device = path.stat().st_dev
    if device in devices:
        continue
    devices.add(device)
    capacity = shutil.disk_usage(path)
    if capacity.free < max(4 * gib, (capacity.total + 9) // 10 + 3 * gib):
        sys.exit("ERROR | insufficient prebuild reserve; current and rollback releases remain untouched")
print("PASS | production filesystems meet required prebuild reserve")
PYSPACE
# Parse the candidate's exact canonical three-literal allowlist, compare it
# with the running immutable release manifest, and fail closed on absence.
# No secret-bearing environment output or flag mutation.
current=/opt/operations-command-center/current
[[ -L "$current" && "$(readlink -f "$current")" =~ ^/opt/operations-command-center/releases/[a-f0-9]{40}$ ]]
active_flags="$current/reception-build-flags.env"
[[ -f "$active_flags" && ! -L "$active_flags" && "$(stat -c '%u' "$active_flags")" == 0 ]]
# The live build manifest is exactly three canonical boolean lines; comparing
# bytes rejects malformed, extra, mismatched or missing lines without logging.
(
  source "$scratch/deploy_preflight.sh"
  operations_reception_build_flags /etc/hiddenoasis/operations.env
) > "$scratch/candidate-flags" 2>&7
cmp -s "$active_flags" "$scratch/candidate-flags"
stage="canonical deploy, backup, migration, rollback and smoke"
# Only the canonical source receives server-local runtime configuration.
# The app's separate deploy-preflight lock is taken inside this script.
env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 DEPLOY_MIN_FREE_MB=4096 /bin/bash "$scratch/deploy_production.sh" "$sha" >&7 2>&1
stage="read-only release and backup evidence"
env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 /usr/bin/python3 "$scratch/certify_release_backup_readonly.py" --expected-sha "$sha" >&7 2>&1
stage="single exact authorization receipt"
mv -n -- "$approval" "$used"
[[ ! -e "$approval" && -f "$used" ]]
trap - ERR
echo "PASS | Operations $sha | canonical deployment, backup evidence and smoke certified"
