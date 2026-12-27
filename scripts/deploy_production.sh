#!/usr/bin/env bash
set -Eeuo pipefail

REPO_ROOT="${REPO_ROOT:-/root/repos/operations-command-center}"
APP_ROOT="${APP_ROOT:-/opt/operations-command-center}"
BACKEND_ENV="${BACKEND_ENV:-/etc/hiddenoasis/operations.env}"
BACKEND_SERVICE="${BACKEND_SERVICE:-operations-backend}"
FRONTEND_SERVICE="${FRONTEND_SERVICE:-operations-frontend}"
PUBLIC_URL="${PUBLIC_URL:-https://operations.hiddenoasis.app}"
BACKUP_DIR="${BACKUP_DIR:-/root/backups/operations-command-center}"
EXPECTED_SHA="${1:-}"
DEPLOY_LOCK_FILE="${DEPLOY_LOCK_FILE:-/run/operations-command-center.deploy.lock}"
DEPLOY_MIN_FREE_MB="${DEPLOY_MIN_FREE_MB:-2048}"

if [[ ${EUID:-$(id -u)} -ne 0 ]]; then
  echo "ERROR | run this deployment as root" >&2
  exit 1
fi
if [[ ! -f "$BACKEND_ENV" ]]; then
  echo "ERROR | environment file missing: $BACKEND_ENV" >&2
  exit 1
fi

# Serialize the entire procedure, including backup, activation and rollback.
# /run is root-owned; the default lock cannot be replaced by the app account.
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/deploy_preflight.sh"
operations_deploy_lock "$DEPLOY_LOCK_FILE"
operations_deploy_disk_preflight "$DEPLOY_MIN_FREE_MB" "$APP_ROOT" "$BACKUP_DIR"
RECEPTION_BUILD_FLAGS="$(operations_reception_build_flags "$BACKEND_ENV")"
mapfile -t RECEPTION_BUILD_ENV <<< "$RECEPTION_BUILD_FLAGS"

git -C "$REPO_ROOT" fetch --prune origin
CANDIDATE_SHA="$(git -C "$REPO_ROOT" rev-parse origin/main)"
if [[ -n "$EXPECTED_SHA" && "$CANDIDATE_SHA" != "$EXPECTED_SHA" ]]; then
  echo "ERROR | origin/main $CANDIDATE_SHA does not match expected $EXPECTED_SHA" >&2
  exit 1
fi

RELEASES_DIR="$APP_ROOT/releases"
RELEASE="$RELEASES_DIR/$CANDIDATE_SHA"
STAGING_RELEASE="$RELEASES_DIR/.staging-$CANDIDATE_SHA-$$"
CURRENT="$APP_ROOT/current"
PREVIOUS_RELEASE=""
if [[ -L "$CURRENT" ]]; then
  PREVIOUS_RELEASE="$(readlink -f "$CURRENT" 2>/dev/null || true)"
fi
ACTIVATED=false
BACKUP_FILE=""

cleanup_staging() {
  if [[ -d "$STAGING_RELEASE" ]]; then
    rm -rf -- "$STAGING_RELEASE"
  fi
}

rollback_application() {
  local exit_code=$?
  trap - ERR
  set +e
  cleanup_staging
  if [[ "$ACTIVATED" == true && -n "$PREVIOUS_RELEASE" && -d "$PREVIOUS_RELEASE" ]]; then
    echo "ERROR | post-activation check failed; restoring $PREVIOUS_RELEASE" >&2
    ln -sfn "$PREVIOUS_RELEASE" "$CURRENT"
    systemctl restart "$BACKEND_SERVICE" "$FRONTEND_SERVICE" || true
    echo "WARN | application release rolled back; database was not downgraded; backup: $BACKUP_FILE" >&2
  elif [[ "$ACTIVATED" == true ]]; then
    echo "ERROR | first release failed after activation; removing the active link" >&2
    rm -f -- "$CURRENT"
    systemctl stop "$BACKEND_SERVICE" "$FRONTEND_SERVICE" || true
    echo "WARN | services stopped; database was not downgraded; backup: $BACKUP_FILE" >&2
  fi
  exit "$exit_code"
}
trap rollback_application ERR

wait_for_url() {
  local url="$1"
  local body=""
  for _attempt in $(seq 1 30); do
    if body="$(curl -fsS --max-time 5 "$url" 2>/dev/null)"; then
      printf '%s' "$body"
      return 0
    fi
    sleep 1
  done
  echo "ERROR | timed out waiting for $url" >&2
  return 1
}

# An inherited private mask is appropriate for the SSH wrapper, but silently makes
# generated code and venv/npm directories inaccessible to the service user.
# Keep backup creation private; reset only the code-material umask here.
operations_private_backup_dir "$BACKUP_DIR"
operations_release_material_umask
mkdir -p "$RELEASES_DIR"
getent group operations >/dev/null || groupadd --system operations
id operations >/dev/null 2>&1 || useradd --system --gid operations --home-dir /var/lib/operations-command-center --shell /usr/sbin/nologin operations
install -d -o operations -g operations -m 0750 /var/lib/operations-command-center/uploads /var/cache/operations-command-center/frontend
# Never reuse an inaccessible exact immutable release, and never chmod an older
# failed candidate into service. A changed, certified release uses a fresh path.
if [[ -d "$RELEASE" ]]; then
  # The same SHA cannot silently reuse a frontend built with different switches.
  if ! cmp -s "$RELEASE/reception-build-flags.env" <(printf '%s\n' "$RECEPTION_BUILD_FLAGS"); then
    echo "ERROR | immutable release Reception build flags differ or are missing; use a newly certified release" >&2
    exit 1
  fi
  operations_release_runtime_preflight "$RELEASE"
fi
cleanup_staging
mkdir -p "$STAGING_RELEASE"
git -C "$REPO_ROOT" archive "$CANDIDATE_SHA" | tar -x -C "$STAGING_RELEASE"
echo "PASS | exported immutable candidate $CANDIDATE_SHA"

/usr/bin/python3 -m venv "$STAGING_RELEASE/backend/.venv"
"$STAGING_RELEASE/backend/.venv/bin/python" -m pip install -r "$STAGING_RELEASE/backend/requirements-test.txt"

TEST_DB="$(mktemp /tmp/operations-deploy-tests.XXXXXX.db)"
(
  cd "$STAGING_RELEASE/backend"
  env \
    -u SESSION_SECRET \
    -u INTEGRATION_API_KEY \
    -u BOOTSTRAP_OWNER_PASSWORD \
    -u BOOTSTRAP_OWNER_EMAIL \
    -u ALLOW_DEFAULT_ADMIN_BOOTSTRAP \
    ENVIRONMENT=local \
    DATABASE_URL="sqlite:///$TEST_DB" \
    PYTHONPATH=. \
    .venv/bin/python -m pytest tests -q
)
rm -f -- "$TEST_DB"
echo "PASS | backend tests"

(
  cd "$STAGING_RELEASE/frontend"
  npm ci
  env "${RECEPTION_BUILD_ENV[@]}" npm run verify
  test -f .next/standalone/server.js
  test -d .next/standalone/.next/static
)
printf '%s\n' "$RECEPTION_BUILD_FLAGS" > "$STAGING_RELEASE/reception-build-flags.env"
echo "PASS | frontend lint, typecheck, build and standalone package"

set -a
# shellcheck disable=SC1090
source "$BACKEND_ENV"
set +a

# Check v2 source credentials before backups, migrations or activation.
# The same runtime validator enforces distinct nonempty source keys, while
# this gate deliberately never prints credential values.
if [[ -n "${INTEGRATION_API_KEYS_JSON:-}" ]]; then
  (
    cd "$STAGING_RELEASE/backend"
    PYTHONPATH=. .venv/bin/python - <<'PY'
from fastapi import HTTPException
from app.routers.integrations_v2 import _source_keys

try:
    sources = _source_keys()
except HTTPException as exc:
    raise SystemExit(f"ERROR | v2 integration credential preflight: {exc.detail}")
print(f"PASS | v2 integration credential isolation: {len(sources)} configured source(s)")
PY
  )
else
  echo "WARN | v2 source credentials not configured; check legacy integration routing before migration"
fi

BACKUP_STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
# A deployment backup precedes migrations. Record its actual schema separately
# from the application migration head written after upgrade.
BACKUP_MIGRATION_HEAD="$(cd "$STAGING_RELEASE/backend" && PYTHONPATH=. .venv/bin/python scripts/database_revision.py)"
BACKUP_FILE="$BACKUP_DIR/database-$CANDIDATE_SHA-$BACKUP_STAMP.dump"
UPLOAD_PATH="${UPLOAD_DIR:-/var/lib/operations-command-center/uploads}"
UPLOAD_BACKUP="$BACKUP_DIR/uploads-$CANDIDATE_SHA-$BACKUP_STAMP.tar.gz"
# Restrict backup files and checksums without tightening release-directory modes.
(
  umask 077
  # Keep DATABASE_URL credentials out of pg_dump process arguments.
  # The helper uses a private temporary file and publishes only a complete dump.
  "$STAGING_RELEASE/backend/.venv/bin/python" \
    "$STAGING_RELEASE/backend/scripts/backup_postgres.py" "$BACKUP_FILE"
  test -s "$BACKUP_FILE"
  # This validates pg_dump's archive index; it is not a substitute for a restore drill.
  pg_restore --list "$BACKUP_FILE" >/dev/null
  sha256sum "$BACKUP_FILE" > "$BACKUP_FILE.sha256"
  
  # Never silently substitute an empty uploads directory for the configured source.
  # Build and validate the archive before publishing the final filename.
  bash "$STAGING_RELEASE/scripts/backup_uploads.sh" "$UPLOAD_PATH" "$UPLOAD_BACKUP"
  test -s "$UPLOAD_BACKUP"
  sha256sum "$UPLOAD_BACKUP" > "$UPLOAD_BACKUP.sha256"
)
echo "PASS | private database/upload backups validated and checksummed"

(
  cd "$STAGING_RELEASE/backend"
  PYTHONPATH=. .venv/bin/python -m alembic upgrade head
)
MIGRATION_HEAD="$(cd "$STAGING_RELEASE/backend" && PYTHONPATH=. .venv/bin/python -m alembic heads | awk '{print $1}' | paste -sd, -)"

cat > "$STAGING_RELEASE/release.env" <<EOF
RELEASE_SHA=$CANDIDATE_SHA
EOF
cat > "$STAGING_RELEASE/release-manifest.json" <<EOF
{"release_sha":"$CANDIDATE_SHA","built_at":"$(date -u +%Y-%m-%dT%H:%M:%SZ)","migration_head":"$MIGRATION_HEAD","database_backup_migration_head":"$BACKUP_MIGRATION_HEAD","database_backup":"$BACKUP_FILE","uploads_backup":"$UPLOAD_BACKUP","package_lock_sha256":"$(sha256sum "$STAGING_RELEASE/frontend/package-lock.json" | awk '{print $1}')","requirements_sha256":"$(sha256sum "$STAGING_RELEASE/backend/requirements.txt" | awk '{print $1}')"}
EOF
rm -rf -- "$STAGING_RELEASE/frontend/.next/standalone/.next/cache"
ln -s /var/cache/operations-command-center/frontend "$STAGING_RELEASE/frontend/.next/standalone/.next/cache"

if [[ -d "$RELEASE" ]]; then
  rm -rf -- "$STAGING_RELEASE"
  echo "PASS | immutable release already exists; reusing $RELEASE"
else
  mv "$STAGING_RELEASE" "$RELEASE"
fi
chown -R root:root "$RELEASE"
chmod -R a-w "$RELEASE"
operations_release_runtime_preflight "$RELEASE"

# Console-script shebangs retain their staging path after an immutable release
# is moved. Production commands therefore use `python -m`, and activation must
# prove the relocated interpreter can still inspect the migration state.
(
  cd "$RELEASE/backend"
  PYTHONPATH=. .venv/bin/python -m alembic current >/dev/null
)

install -m 0644 "$RELEASE/deployment/systemd/operations-backend.service" /etc/systemd/system/operations-backend.service
install -m 0644 "$RELEASE/deployment/systemd/operations-frontend.service" /etc/systemd/system/operations-frontend.service
install -m 0644 "$RELEASE/deployment/systemd/operations-guide-reminders.service" /etc/systemd/system/operations-guide-reminders.service
install -m 0644 "$RELEASE/deployment/systemd/operations-guide-reminders.timer" /etc/systemd/system/operations-guide-reminders.timer
ln -sfn "$RELEASE" "$CURRENT"
ACTIVATED=true
systemctl daemon-reload
systemctl enable "$BACKEND_SERVICE" "$FRONTEND_SERVICE"
systemctl enable --now operations-guide-reminders.timer
systemctl is-active --quiet operations-guide-reminders.timer
systemctl restart "$BACKEND_SERVICE" "$FRONTEND_SERVICE"
systemctl is-active --quiet "$BACKEND_SERVICE"
systemctl is-active --quiet "$FRONTEND_SERVICE"

LIVE_JSON="$(wait_for_url "$PUBLIC_URL/api/livez")"
READY_JSON="$(wait_for_url "$PUBLIC_URL/api/readyz")"
"$RELEASE/backend/.venv/bin/python" - "$CANDIDATE_SHA" "$LIVE_JSON" "$READY_JSON" <<'PY'
import json
import sys

expected, live_raw, ready_raw = sys.argv[1:]
live = json.loads(live_raw)
ready = json.loads(ready_raw)
if live.get("release_sha") != expected or ready.get("release_sha") != expected:
    raise SystemExit(f"release SHA mismatch: expected={expected} live={live} ready={ready}")
if ready.get("ready") is not True:
    raise SystemExit(f"readiness failed: {ready}")
PY

HTML="$(wait_for_url "$PUBLIC_URL/login")"
mapfile -t ASSET_PATHS < <(printf '%s' "$HTML" | grep -oE '/_next/static/[^" ]+\.(css|js)' | sort -u)
test "${#ASSET_PATHS[@]}" -gt 0
for ASSET_PATH in "${ASSET_PATHS[@]}"; do
  curl -fsS --max-time 15 -o /dev/null "$PUBLIC_URL$ASSET_PATH"
done

OPERATIONS_SMOKE_BASE="$PUBLIC_URL/api" \
OPERATIONS_PUBLIC_ORIGIN="$PUBLIC_URL" \
OPERATIONS_REQUIRE_LOGIN_SMOKE=true \
OPERATIONS_EXPECTED_SHA="$CANDIDATE_SHA" \
PYTHONPATH="$RELEASE/backend" \
"$RELEASE/backend/.venv/bin/python" "$RELEASE/backend/scripts/release_smoke.py"

ACTIVE_BACKEND_DIR="$(systemctl show "$BACKEND_SERVICE" --property=WorkingDirectory --value)"
ACTIVE_FRONTEND_DIR="$(systemctl show "$FRONTEND_SERVICE" --property=WorkingDirectory --value)"
[[ "$ACTIVE_BACKEND_DIR" == "$CURRENT/backend" ]]
[[ "$ACTIVE_FRONTEND_DIR" == "$CURRENT/frontend/.next/standalone" ]]

ACTIVATED=false
trap - ERR
echo "DEPLOYMENT GATE: PASS | $CANDIDATE_SHA | migration $MIGRATION_HEAD | backup $BACKUP_FILE"
