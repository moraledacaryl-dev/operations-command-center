#!/usr/bin/env bash
# Install only after host access and dedicated OS principal have owner approval.
set -euo pipefail
[[ "$(id -un)" == "operations-deploy" ]] || exit 77
if [[ "${SSH_ORIGINAL_COMMAND:-}" =~ ^deploy-operations-v1\ ([a-f0-9]{40})$ ]]; then
    exec /usr/bin/sudo -n -- /usr/local/sbin/operations-production-release-root "${BASH_REMATCH[1]}"
fi
echo "Only an exact Operations release request is permitted." >&2
exit 64
