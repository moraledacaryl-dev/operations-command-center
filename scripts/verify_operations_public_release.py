"""Public, read-only release-identity and sign-in page check from the runner."""
from __future__ import annotations

import json
import os
import re
import urllib.request

BASE = "https://operations.hiddenoasis.app"


def get(path: str) -> bytes:
    with urllib.request.urlopen(BASE + path, timeout=15) as response:
        if response.status != 200 or response.geturl() != BASE + path:
            raise ValueError("Unexpected Operations public destination/status.")
        return response.read()


def verify(sha: str, getter=get) -> None:
    if re.fullmatch(r"[a-f0-9]{40}", sha) is None:
        raise ValueError("Invalid exact Operations SHA.")
    for path in ("/api/livez", "/api/readyz"):
        data = json.loads(getter(path))
        if not isinstance(data, dict) or data.get("release_sha") != sha:
            raise ValueError("Operations public release identity mismatch.")
        if path.endswith("readyz") and data.get("ready") is not True:
            raise ValueError("Operations readiness failed.")
    html = getter("/login")
    if not re.search(rb'/_next/static/[^" ]+\.(?:css|js)', html):
        raise ValueError("Operations sign-in page assets missing.")


def main() -> int:
    sha = os.environ.get("RELEASE_SHA", "")
    verify(sha)
    print(f"PASS | public Operations exact live/ready SHA and login surface: {sha}")
    print("Named Front Desk sign-in and shortcut destination verification remain a separate approved check.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
