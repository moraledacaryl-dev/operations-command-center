"""Fail-closed, read-only release gate for the repository's future protected workflow."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from urllib.parse import urlencode

REPOSITORY = "moraledacaryl-dev/operations-command-center"
WORKFLOWS = {"verify.yml": "Verify", "security-audit.yml": "Security Audit"}


def validated_release(env: dict[str, str]) -> str:
    if env.get("GITHUB_REPOSITORY") != REPOSITORY or env.get("GITHUB_REF") != "refs/heads/main":
        raise ValueError("Operations production deployment requires its own main branch.")
    if env.get("OPERATIONS_PRODUCTION_DEPLOY_ENABLED") != "true":
        raise ValueError("Operations production workflow is not enabled; no deployment attempted.")
    sha = env.get("RELEASE_SHA", "")
    if re.fullmatch(r"[a-f0-9]{40}", sha) is None or env.get("GITHUB_SHA") != sha:
        raise ValueError("The dispatch must use the exact full main release SHA.")
    return sha


def certified_run(payload: dict, *, sha: str, name: str) -> int:
    runs = payload.get("workflow_runs")
    if not isinstance(runs, list):
        raise ValueError(f"{name}: invalid workflow run response.")
    exact = [
        run for run in runs if isinstance(run, dict) and run.get("name") == name
        and run.get("head_sha") == sha and run.get("head_branch") == "main"
        and run.get("event") == "push"
    ]
    if not exact:
        raise ValueError(f"{name}: no exact main-push run.")
    # A failed or in-progress newer run must not be bypassed by an old green run.
    latest = max(exact, key=lambda run: (run.get("created_at", ""), run.get("id", 0)))
    if latest.get("status") != "completed" or latest.get("conclusion") != "success":
        raise ValueError(f"{name}: latest exact run has not completed successfully.")
    run_id = latest.get("id")
    if not isinstance(run_id, int) or run_id < 1:
        raise ValueError(f"{name}: invalid run identity.")
    return run_id


def gh_api(path: str) -> dict:
    result = subprocess.run(
        ["gh", "api", path], capture_output=True, text=True, check=True,
        timeout=30,
    )
    payload = json.loads(result.stdout)
    if not isinstance(payload, dict):
        raise ValueError("Invalid GitHub certification response.")
    return payload


def certify(env: dict[str, str], api=gh_api) -> tuple[str, dict[str, int]]:
    sha = validated_release(env)
    if api(f"repos/{REPOSITORY}/commits/main").get("sha") != sha:
        raise ValueError("Operations main advanced; certify a new exact release.")
    query = urlencode({"head_sha": sha, "event": "push", "branch": "main", "per_page": 50})
    checks = {}
    for file, name in WORKFLOWS.items():
        payload = api(f"repos/{REPOSITORY}/actions/workflows/{file}/runs?{query}")
        checks[name] = certified_run(payload, sha=sha, name=name)
    return sha, checks


def main() -> int:
    try:
        sha, checks = certify(dict(os.environ))
    except (ValueError, subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        # API stderr and environment values may contain sensitive details.
        if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError):
            print(f"ERROR | {exc}", file=sys.stderr)
        else:
            print("ERROR | exact release certification API failed.", file=sys.stderr)
        return 1
    print(f"PASS | Operations exact main release {sha}; checks: {checks}")
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as stream:
        stream.write(f"release_sha={sha}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
