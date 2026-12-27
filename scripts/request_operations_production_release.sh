#!/usr/bin/env bash
# GitHub-hosted runner only. No shell access, forwarding, or secret-bearing logs.
set -euo pipefail
umask 077
[[ "${RELEASE_SHA:-}" =~ ^[a-f0-9]{40}$ ]] || { echo "Invalid Operations release SHA." >&2; exit 1; }
# Pinned hostname/IP; no user, whitespace, slash, option or command injection.
[[ "${OPS_HOST:-}" =~ ^[A-Za-z0-9][A-Za-z0-9.:-]{0,252}$ ]] || { echo "Missing or invalid dedicated Operations SSH host." >&2; exit 1; }
[[ "${OPS_PORT:-}" =~ ^[1-9][0-9]{0,4}$ ]] && (( OPS_PORT <= 65535 )) || { echo "Missing or invalid dedicated Operations SSH port." >&2; exit 1; }
[[ -n "${OPS_PRIVATE_KEY:-}" && -n "${OPS_HOST_KEY:-}" ]] || { echo "Dedicated Operations key/host-key pin not configured." >&2; exit 1; }
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
printf '%s\n' "$OPS_PRIVATE_KEY" > "$scratch/key"
printf '%s\n' "$OPS_HOST_KEY" > "$scratch/known_hosts"
chmod 600 "$scratch/key" "$scratch/known_hosts"
pin_host="$OPS_HOST"
if [[ "$OPS_PORT" != 22 ]]; then pin_host="[$OPS_HOST]:$OPS_PORT"; fi
# Require one literal, pinned, non-CA key for the exact destination.
python3 - "$scratch/known_hosts" "$pin_host" <<'PYHOST'
import base64
import pathlib
import sys
try:
    fields = pathlib.Path(sys.argv[1]).read_text().strip().split()
    if len(fields) != 3 or fields[0] != sys.argv[2] or fields[1] not in {
        "ssh-ed25519", "ecdsa-sha2-nistp256", "ecdsa-sha2-nistp384", "ecdsa-sha2-nistp521", "ssh-rsa"
    } or not base64.b64decode(fields[2], validate=True):
        raise ValueError()
except (ValueError, OSError):
    raise SystemExit("Dedicated Operations host pin must be one exact literal host-key entry.")
PYHOST
ssh-keygen -l -f "$scratch/known_hosts" >/dev/null
ssh-keygen -F "$pin_host" -f "$scratch/known_hosts" >/dev/null || { echo "Dedicated Operations host-key pin does not match host and port." >&2; exit 1; }
# Do not accept agent identities or a system-wide fallback host-key trust path.
unset OPS_PRIVATE_KEY OPS_HOST_KEY SSH_AUTH_SOCK
ssh -F /dev/null -i "$scratch/key" -p "$OPS_PORT" \
    -o BatchMode=yes -o IdentitiesOnly=yes -o IdentityAgent=none \
    -o StrictHostKeyChecking=yes -o UserKnownHostsFile="$scratch/known_hosts" \
    -o GlobalKnownHostsFile=/dev/null -o ConnectTimeout=15 \
    -o ForwardAgent=no -o ClearAllForwardings=yes -o RequestTTY=no -o LogLevel=ERROR \
    "operations-deploy@$OPS_HOST" "deploy-operations-v1 $RELEASE_SHA"
