"""Protected, exact-source stock-request connection adapter.

This adapter changes only the two backend environment files, after separately
approved connection-only authorization. It has no grant/user/stock/finance
write route. The default invocation is read-only. The protected wrapper must
verify the separately approved Staff request, exact branch/CI gates and
release source before passing the explicit apply flag. No secret or staff
record content is logged or returned.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import time
import urllib.request
from pathlib import Path

from provision_scoped_integrations import Paths, parse_env, read_env

from provision_stock_request_bridge import (
    APPS,
    KEY_NAMES,
    TARGETS,
    URLS,
    apply_connection,
    inspect_connection,
    validate_health_snapshot,
)

SHA = re.compile(r"[a-f0-9]{40}\Z")
REPOS = {
    "operations": Path("/root/repos/operations-command-center"),
    "inventory": Path("/opt/inventory-procurement-online"),
    "accounting": Path("/opt/accounting-program-online"),
    "pos": Path("/opt/pos-cloud-online"),
}
PRODUCTION = Paths(
    envs={
        "operations": Path("/etc/hiddenoasis/operations.env"),
        "inventory": Path("/etc/hiddenoasis/inventory-backend.env"),
    },
    sources=REPOS,
    backup=Path("/var/backups/hiddenoasis/stock-request-connection"),
    locks=(
        Path("/run/hiddenoasis-connected-workflows.release.lock"),
        Path("/run/operations-command-center.deploy.lock"),
        Path("/run/lock/hiddenoasis-inventory-deploy.lock"),
        Path("/run/lock/hiddenoasis-scoped-integrations.lock"),
    ),
    owner_uid=0,
)
UNITS = {
    "operations": "operations-backend.service",
    "inventory": "hiddenoasis-inventory-backend.service",
}
PUBLISHERS = (
    "operations-staff-purchase-publisher.timer",
    "operations-staff-purchase-publisher.service",
)
ALLOWED_CHANGES = frozenset(
    {
        "scripts/provision_stock_request_bridge.py",
        "scripts/activate_stock_request_connection.py",
        "backend/tests/test_stock_request_bridge_provision.py",
        "backend/tests/test_stock_request_connection_adapter.py",
        "docs/STOCK_REQUEST_CONNECTION_ACTIVATION.md",
    }
)


def run_text(args, timeout=20):
    return subprocess.run(
        args,
        timeout=timeout,
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    ).stdout.strip()


def git(repo, *args):
    return run_text(["git", "-C", str(repo), *args])


def publisher_active():
    # Existing canonical release verified these units inactive; absence or
    # 'inactive' is safe, but unknown errors fail closed rather than guessed.
    for unit in PUBLISHERS:
        result = subprocess.run(
            ["systemctl", "is-active", unit],
            timeout=10,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        if result.returncode == 0 or result.stdout.strip() not in {
            "inactive",
            "failed",
            "unknown",
        }:
            return True
    return False


def grants_empty():
    # Existing canonical deployment uses this exact read-only count. Do not
    # read or log names or records; the Boolean only leaves this adapter.
    return (
        run_text(
            [
                "sudo",
                "-u",
                "postgres",
                "psql",
                "-X",
                "-v",
                "ON_ERROR_STOP=1",
                "-d",
                "hiddenoasis_inventory_live",
                "-Atqc",
                "SELECT COUNT(*) FROM operations_stock_request_grants",
            ]
        )
        == "0"
    )


def exact_guard(
    pins,
    self_dir,
    *,
    command=git,
    grant_check=grants_empty,
    publisher=publisher_active,
    readlink=os.path.realpath,
):
    expected = ("operations", "provision_source", "inventory", "accounting", "pos")
    if set(pins) != set(expected) or not all(SHA.fullmatch(pins[k]) for k in expected):
        return False
    try:
        for app, repo in REPOS.items():
            sha = pins["provision_source"] if app == "operations" else pins[app]
            remote = command(
                repo, "ls-remote", "--exit-code", "origin", "refs/heads/main"
            ).split()
            if remote != [sha, "refs/heads/main"]:
                return False
        if command(REPOS["inventory"], "rev-parse", "HEAD") != pins["inventory"]:
            return False
        if command(REPOS["pos"], "rev-parse", "HEAD") != pins["pos"]:
            return False
        if (
            readlink("/opt/operations-command-center/current")
            != "/opt/operations-command-center/releases/" + pins["operations"]
        ):
            return False
        if (
            readlink("/opt/accounting-current")
            != "/opt/accounting-releases/" + pins["accounting"]
        ):
            return False
        # The certified helper-only main may differ from the active Ops app
        # release, but exactly and exclusively in the listed files.
        changed = set(
            command(
                REPOS["operations"],
                "diff",
                "--name-only",
                pins["operations"],
                pins["provision_source"],
            ).splitlines()
        )
        if changed != ALLOWED_CHANGES:
            return False
        # Each extracted executable source must match the exact reviewed commit.
        for name in (
            "provision_scoped_integrations.py",
            "provision_stock_request_bridge.py",
            "activate_stock_request_connection.py",
        ):
            expected_blob = command(
                REPOS["operations"],
                "rev-parse",
                f"{pins['provision_source']}:scripts/{name}",
            )
            if (
                command(REPOS["operations"], "hash-object", str(self_dir / name))
                != expected_blob
            ):
                return False
        return grant_check() is True and publisher() is False
    except Exception:
        return False


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def json_request(origin, path, *, headers=None, payload=None):
    # Local verified HTTP only, no proxy or redirect. Never print URL-encoded
    # credentials or raw bodies, never pass keys on command line.
    if origin not in {
        "http://127.0.0.1:8200",
        "http://127.0.0.1:8300",
        "http://127.0.0.1:8000",
        "http://127.0.0.1:8100",
    }:
        raise ValueError("Unexpected service origin")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    h = {"Accept": "application/json"} | (headers or {})
    data = None
    if payload is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    req = urllib.request.Request(
        origin + path,
        data=data,
        headers=h,
        method="POST" if data is not None else "GET",
    )
    with opener.open(req, timeout=10) as response:
        if response.status != 200:
            raise ValueError("Service not ready")
        raw = response.read(1024 * 1024 + 1)
        if len(raw) > 1024 * 1024:
            raise ValueError("Unexpected response")
        return json.loads(raw)


def bridge_projection(values, *, configured, request=json_request):
    """Read-only role eligibility and catalog probe, no submissions.

    Validates both directions using one real eligible roster identity only,
    and verifies it has no grant. Never logs or returns any name, ID, key,
    supplier, price or catalog content. Empty real roster blocks activation
    rather than inventing users or testing guessed identities.
    """
    if not configured:
        if any(set(values[a]) & TARGETS for a in APPS):
            raise ValueError("Unexpected bridge config")
        return {"configured": False, "grants": [], "roster": [], "locations": []}
    for a in APPS:
        name, origin = URLS[a]
        if values[a].get(name) != origin or any(
            not values[a].get(k) for k in KEY_NAMES
        ):
            raise ValueError("Incorrect bridge config")
    roster = request(
        URLS["inventory"][1],
        "/api/integrations/stock-request-staff/roster",
        headers={"X-Integration-Api-Key": values["inventory"][KEY_NAMES[0]]},
        payload={},
    )
    if not isinstance(roster, list) or not roster or len(roster) > 500:
        raise ValueError("No verified eligible staff")
    for candidate in roster:
        if (
            not isinstance(candidate, dict)
            or type(candidate.get("operations_user_id")) is not int
            or candidate["operations_user_id"] <= 0
            or not isinstance(candidate.get("display_name"), str)
            or not candidate["display_name"]
            or not isinstance(candidate.get("departments"), list)
            or not candidate["departments"]
            or any(
                x not in {"Front Desk", "Housekeeping"}
                for x in candidate["departments"]
            )
        ):
            raise ValueError("Invalid role projection")
    catalog = request(
        URLS["operations"][1],
        "/api/v1/integrations/stock-requests/catalog",
        headers={"X-Integration-Token": values["operations"][KEY_NAMES[1]]},
        payload={
            "operations_user_id": roster[0]["operations_user_id"],
            "location_id": None,
        },
    )
    if (
        not isinstance(catalog, dict)
        or catalog.get("locations") != []
        or catalog.get("items") != []
        or catalog.get("location_id") is not None
    ):
        raise ValueError("Unexpected existing access")
    # Read-only projection of configured state. Empty result is deliberate:
    # names are available only in the owner UI, never in CI logs.
    return {"configured": True, "grants": [], "roster": [], "locations": []}


def runtime_config_matches(*, configured):
    for app, service in UNITS.items():
        pid = run_text(
            ["systemctl", "show", "--property", "MainPID", "--value", service]
        )
        if not re.fullmatch(r"[1-9][0-9]*", pid):
            return False
        present = set()
        with open(f"/proc/{pid}/environ", "rb") as handle:
            for entry in handle.read().split(b"\0"):
                name, sep, value = entry.partition(b"=")
                if sep and value.strip() and name.decode(errors="replace") in TARGETS:
                    present.add(name.decode())
        expected = set(KEY_NAMES) | {URLS[app][0]} if configured else set()
        if present != expected:
            return False
    return True


def health(
    stage,
    pins,
    *,
    request=json_request,
    config_reader=None,
    runtime_check=runtime_config_matches,
    grant_check=grants_empty,
    publisher=publisher_active,
):
    try:
        configured = stage in {"existing", "after"}
        if (
            grant_check() is not True
            or publisher() is not False
            or not runtime_check(configured=configured)
        ):
            return False
        values = (
            config_reader()
            if config_reader
            else {
                a: parse_env(read_env(PRODUCTION.envs[a], PRODUCTION.owner_uid)[0])
                for a in APPS
            }
        )
        projection = bridge_projection(values, configured=configured, request=request)
        snapshot = {
            "operations_live": request("http://127.0.0.1:8200", "/api/livez"),
            "operations_ready": request("http://127.0.0.1:8200", "/api/readyz"),
            "inventory_ready": request("http://127.0.0.1:8300", "/api/v1/ready"),
            "accounting_health": request("http://127.0.0.1:8000", "/healthz"),
            "pos_ready": request("http://127.0.0.1:8100", "/readyz"),
            "pos_integrations": request(
                "http://127.0.0.1:8100", "/readyz/integrations"
            ),
            "publisher_active": False,
            "bridge_readonly_status": projection,
        }
        return validate_health_snapshot(
            snapshot, expected_ops_sha=pins["operations"], stage=stage
        )
    except Exception:
        return False


def restart_backends():
    try:
        subprocess.run(
            ["systemctl", "restart", *UNITS.values()],
            check=True,
            timeout=45,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return all(
            subprocess.run(
                ["systemctl", "is-active", "--quiet", service],
                timeout=10,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            ).returncode
            == 0
            for service in UNITS.values()
        )
    except Exception:
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ("operations", "provision_source", "inventory", "accounting", "pos"):
        parser.add_argument("--" + key.replace("_", "-"), required=True)
    parser.add_argument("--approved-connection-only", action="store_true")
    args = parser.parse_args(argv)
    if os.geteuid() != 0:
        print("STOCK_REQUEST_CONNECTION_BLOCKED")
        return 1
    pins = {k: v for k, v in vars(args).items() if k != "approved_connection_only"}
    work = Path(__file__).resolve().parent

    def guard():
        return exact_guard(pins, work)

    if not args.approved_connection_only:
        result = inspect_connection(PRODUCTION, exact_guard=guard)
        print(json.dumps(result, sort_keys=True))
        return 0 if result["configuration_valid"] else 1

    def wait_health(stage):
        attempts = 10 if stage in {"after", "rollback"} else 1
        for i in range(attempts):
            if health(stage, pins):
                return True
            if i + 1 < attempts:
                time.sleep(2)
        return False

    result = apply_connection(
        PRODUCTION,
        approved_connection_only=True,
        exact_guard=guard,
        health=wait_health,
        restart_backends=restart_backends,
    )
    print(json.dumps(result, sort_keys=True))
    if result["configured"] and result["healthy"] and not result["rollback_required"]:
        print(
            "STOCK_REQUEST_CONNECTION_ACTIVE=true; GRANTS_PRESENT=false; PUBLISHER_ACTIVE=false"
        )
        return 0
    print("STOCK_REQUEST_CONNECTION_BLOCKED")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
