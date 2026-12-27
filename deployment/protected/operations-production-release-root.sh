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
lock=/run/hiddenoasis-production-release.lock
logs=/var/log/hiddenoasis/operations-releases
# Root-only path under /run; competing approved wrappers must use this same lock.
[[ ! -L "$lock" ]] || exit 77
exec 8>>"$lock"
[[ "$(stat -c '%u' "$lock")" == 0 ]] || exit 77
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
stage="canonical deploy, backup, migration, rollback and smoke"
# Only the canonical source receives server-local runtime configuration.
# The app's separate deploy-preflight lock is taken inside this script.
env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 /bin/bash "$scratch/deploy_production.sh" "$sha" >&7 2>&1
stage="read-only release and backup evidence"
env -i PATH="$PATH" HOME=/root LANG=C.UTF-8 /usr/bin/python3 "$scratch/certify_release_backup_readonly.py" --expected-sha "$sha" >&7 2>&1
stage="single exact authorization receipt"
mv -n -- "$approval" "$used"
[[ ! -e "$approval" && -f "$used" ]]
trap - ERR
echo "PASS | Operations $sha | canonical deployment, backup evidence and smoke certified"
