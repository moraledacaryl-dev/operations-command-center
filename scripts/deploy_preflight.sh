#!/usr/bin/env bash
# Sourced by the guarded deployment. Keep FD 9 open for its full lifetime.
operations_deploy_lock() {
  local lock_path="$1" previous_umask
  previous_umask="$(umask)"
  umask 077
  exec 9>"$lock_path"
  umask "$previous_umask"
  # The Python child shares the open file description with this shell, so
  # its flock remains held by FD 9 after the child exits. No extra package.
  if ! /usr/bin/python3 - <<'PY'
import fcntl
import sys
try:
    fcntl.flock(9, fcntl.LOCK_EX | fcntl.LOCK_NB)
except OSError:
    sys.exit(73)
PY
  then
    echo "ERROR | another deployment is running or the deployment lock is unavailable" >&2
    return 1
  fi
}

operations_deploy_disk_preflight() {
  /usr/bin/python3 - "$@" <<'PY'
import pathlib
import shutil
import sys

minimum = sys.argv[1]
if not minimum.isascii() or not minimum.isdecimal() or int(minimum) < 1:
    sys.exit('ERROR | DEPLOY_MIN_FREE_MB must be a positive integer')
required = int(minimum) * 1024 * 1024
try:
    for raw in sys.argv[2:]:
        path = pathlib.Path(raw).resolve()
        while not path.exists():
            path = path.parent
        available = shutil.disk_usage(path).free
        if available < required:
            sys.exit('ERROR | insufficient free disk space for deployment preflight')
except OSError:
    sys.exit('ERROR | cannot inspect deployment filesystem capacity')
print('PASS | deployment filesystems meet minimum free-space floor')
PY
}

# Code-only artifacts must be readable/traversable by the unprivileged units.
# This deliberately overrides a secure caller's umask; private backups and
# secret-bearing scratch files use their own restrictive scope.
operations_release_material_umask() {
  umask 022
}

operations_private_backup_dir() (
  umask 077
  mkdir -p "$1"
)

# Fail before activation if the exact immutable runtime cannot be consumed by
# its real systemd account. The import only creates an in-memory/configured
# engine object; it never starts lifespan or uses production credentials.
operations_release_runtime_preflight() (
  local release="$1" runtime_user="${2:-operations}" node="${3:-/usr/bin/node}"
  cd "$release" || return 1
  if ! runuser -u "$runtime_user" -- /usr/bin/test -x "$release" ||
     ! runuser -u "$runtime_user" -- /usr/bin/test -x "$release/backend/.venv/bin/python" ||
     ! runuser -u "$runtime_user" -- /usr/bin/test -r "$release/frontend/.next/standalone/server.js" ||
     ! runuser -u "$runtime_user" -- /usr/bin/test ! -w "$release"; then
    echo "ERROR | exact release is inaccessible or writable by the Operations service account; preserve it and use a new certified release" >&2
    return 1
  fi
  if ! (cd "$release/backend" && runuser -u "$runtime_user" -- env -i PATH=/usr/bin:/bin PYTHONPATH="$release/backend" ENVIRONMENT=local DATABASE_URL=sqlite:///:memory: PYTHONDONTWRITEBYTECODE=1      "$release/backend/.venv/bin/python" -B -c 'from app.main import app; assert any(getattr(r, "path", None)=="/api/livez" for r in app.routes)') ||
     ! (cd "$release/frontend/.next/standalone" && runuser -u "$runtime_user" -- env -i PATH=/usr/bin:/bin "$node" --check "$release/frontend/.next/standalone/server.js" &&
       runuser -u "$runtime_user" -- env -i PATH=/usr/bin:/bin "$node" -e 'require.resolve("next", {paths: [process.argv[1]]})' "$release/frontend/.next/standalone"); then
    echo "ERROR | exact release backend import or frontend runtime is inaccessible to the Operations service account" >&2
    return 1
  fi
  # Walk every regular packaged static asset as the service account. Refuse
  # unreadable directories, broken links, or an empty asset tree before activation.
  if ! runuser -u "$runtime_user" -- env -i PATH=/usr/bin:/bin /usr/bin/python3 -B - "$release/frontend/.next/standalone/.next/static" <<'PYASSET'
import os
import sys
from pathlib import Path
root = Path(sys.argv[1])
count = 0
def fail(error):
    raise error
for current, directories, files in os.walk(root, onerror=fail):
    if not os.access(current, os.R_OK | os.X_OK):
        raise PermissionError("static directory inaccessible")
    if any((Path(current) / name).is_symlink() for name in directories):
        raise RuntimeError("unexpected static directory symlink")
    for name in files:
        path = Path(current) / name
        if not path.is_file():
            raise RuntimeError("invalid static file")
        with path.open("rb") as asset:
            asset.read(1)
        count += 1
if count == 0:
    raise RuntimeError("static assets missing")
PYASSET
  then
    echo "ERROR | one or more exact release static assets are inaccessible to the Operations service account" >&2
    return 1
  fi
  echo "PASS | immutable release import, frontend runtime and asset readable by Operations service account"
)
