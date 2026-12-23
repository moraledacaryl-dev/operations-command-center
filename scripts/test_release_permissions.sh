#!/usr/bin/env bash
# Root-only synthetic regression. No application services or DB are changed.
set -euo pipefail
[[ $EUID -eq 0 ]] || { echo "Run synthetic test as root"; exit 1; }
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/deploy_preflight.sh"
node="${1:-$(command -v node)}"
getent passwd nobody >/dev/null
root="$(mktemp -d /tmp/operations-permission-test.XXXXXX)"
trap 'rm -rf -- "$root"' EXIT
chmod 0755 "$root"
umask 077
mkdir "$root/private"
printf 'private\n' > "$root/private/backup"
mkdir "$root/old"
chmod a-w "$root/old"
if runuser -u nobody -- test -x "$root/old"; then
  echo "Original restrictive release mode unexpectedly readable" >&2
  exit 1
fi
operations_release_material_umask
release="$root/new"
mkdir -p "$release/backend/.venv/bin" "$release/backend/app" "$release/frontend/.next/standalone/.next/static" "$release/frontend/.next/standalone/node_modules/next"
ln -s /usr/bin/python3 "$release/backend/.venv/bin/python"
cat > "$release/backend/app/main.py" <<'PY'
from types import SimpleNamespace
app = SimpleNamespace(routes=[SimpleNamespace(path="/api/livez")])
PY
printf 'console.log("fixture");\n' > "$release/frontend/.next/standalone/server.js"
printf 'export {};\n' > "$release/frontend/.next/standalone/.next/static/app.js"
printf 'module.exports={};\n' > "$release/frontend/.next/standalone/node_modules/next/index.js"
# chown the symlink itself, not its system-Python target; chmod avoids symlinks.
chown -R root:root "$release"
chmod -R a-w "$release"
operations_release_runtime_preflight "$release" nobody "$node"
test "$(stat -c %a "$root/private/backup")" = 600
if operations_release_runtime_preflight "$root/old" nobody "$node"; then
  echo "Private existing immutable candidate was incorrectly accepted" >&2
  exit 1
fi
echo "PASS | restrictive caller umask, actual nonroot code/runtime/asset probes and private backup fixture"
