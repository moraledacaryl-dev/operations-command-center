"""Only synthetic adapters/states; no production HTTP, process, env or DB calls."""

import sys
from pathlib import Path

# In the Ops repository, scripts are siblings of backend; isolated QA supplies
# its own PYTHONPATH with the exact established primitive dependency.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import pytest

import activate_stock_request_connection as adapter
from provision_stock_request_bridge import APPS, KEY_NAMES, URLS

PIN = {
    k: c * 40
    for k, c in zip(
        ("operations", "provision_source", "inventory", "accounting", "pos"), "abcde"
    )
}


def fake_values():
    # Fictional data, never real credentials or records.
    return {
        a: dict(zip(KEY_NAMES, ("mock_roster_value", "mock_command_value")))
        | {URLS[a][0]: URLS[a][1]}
        for a in APPS
    }


def fake_command(repo, *args):
    app = next(k for k, v in adapter.REPOS.items() if v == repo)
    sha = PIN["provision_source"] if app == "operations" else PIN[app]
    if args[0] == "ls-remote":
        return sha + " refs/heads/main"
    if args[0] == "diff":
        return "\n".join(sorted(adapter.ALLOWED_CHANGES))
    if args[0] == "rev-parse" and args[1] != "HEAD":
        return "blob"
    if args[0] == "hash-object":
        return "blob"
    return sha


def fake_links(path):
    if "operations-command-center" in path:
        return "/opt/operations-command-center/releases/" + PIN["operations"]
    return "/opt/accounting-releases/" + PIN["accounting"]


def test_exact_guard_requires_only_allowed_source_files_and_unchanged_dependencies():
    kwargs = dict(
        grant_check=lambda: True, publisher=lambda: False, readlink=fake_links
    )
    assert adapter.exact_guard(PIN, Path("/tmp/dummy"), command=fake_command, **kwargs)

    def unreviewed(repo, *args):
        return (
            fake_command(repo, *args) + "\nbackend/app/main.py"
            if args[0] == "diff"
            else fake_command(repo, *args)
        )

    assert not adapter.exact_guard(
        PIN, Path("/tmp/dummy"), command=unreviewed, **kwargs
    )

    def wrong_blob(repo, *args):
        return "wrong" if args[0] == "hash-object" else fake_command(repo, *args)

    assert not adapter.exact_guard(
        PIN, Path("/tmp/dummy"), command=wrong_blob, **kwargs
    )
    assert not adapter.exact_guard(
        PIN,
        Path("/tmp/dummy"),
        command=fake_command,
        grant_check=lambda: False,
        publisher=lambda: False,
        readlink=fake_links,
    )


def test_private_projection_uses_actual_eligible_roster_then_catalog_only(capsys):
    called = []

    def request(origin, path, **kw):
        called.append((origin, path, kw))
        if path.endswith("/roster"):
            return [
                {
                    "operations_user_id": 7,
                    "display_name": "Fictional staff",
                    "departments": ["Front Desk"],
                }
            ]
        if path.endswith("/catalog"):
            return {"locations": [], "items": [], "location_id": None}
        pytest.fail("unexpected write route")

    result = adapter.bridge_projection(fake_values(), configured=True, request=request)
    assert result == {"configured": True, "grants": [], "roster": [], "locations": []}
    assert len(called) == 2
    assert called[0][0] == URLS["inventory"][1]
    assert called[1][0] == URLS["operations"][1]
    assert called[1][2]["payload"] == {"operations_user_id": 7, "location_id": None}
    assert "Fictional staff" not in repr(result)
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize(
    "roster",
    [
        [],
        [
            {
                "operations_user_id": 7,
                "display_name": "Manager",
                "departments": ["Management"],
            }
        ],
        [
            {
                "operations_user_id": 0,
                "display_name": "Bad",
                "departments": ["Front Desk"],
            }
        ],
    ],
)
def test_projection_fails_closed_without_eligible_person(roster):
    with pytest.raises(ValueError):
        adapter.bridge_projection(
            fake_values(), configured=True, request=lambda *a, **k: roster
        )


def test_projection_rejects_existing_access_and_wrong_origin():
    def request(origin, path, **kw):
        if path.endswith("roster"):
            return [
                {
                    "operations_user_id": 7,
                    "display_name": "Fictional staff",
                    "departments": ["Housekeeping"],
                }
            ]
        return {
            "locations": [{"id": "some-existing-grant"}],
            "items": [],
            "location_id": "some-existing-grant",
        }

    with pytest.raises(ValueError):
        adapter.bridge_projection(fake_values(), configured=True, request=request)
    wrong = fake_values()
    wrong["operations"][URLS["operations"][0]] = "http://example.invalid"
    with pytest.raises(ValueError):
        adapter.bridge_projection(
            wrong,
            configured=True,
            request=lambda *a, **k: pytest.fail("network should not run"),
        )


def test_json_request_refuses_nonloopback_before_network():
    with pytest.raises(ValueError):
        adapter.json_request("http://example.invalid", "/ignored")


def test_health_connection_only_readiness_and_grant_safety():
    def request(origin, path, **kw):
        if path == "/api/livez":
            return {"status": "ok", "release_sha": PIN["operations"]}
        if path == "/api/readyz":
            return {
                "ready": True,
                "release_sha": PIN["operations"],
                "checks": {
                    n: {"ok": True}
                    for n in ["database", "migrations", "storage", "security"]
                },
            }
        if path == "/api/v1/ready":
            return {"status": "ready", "database": "ok"}
        if path == "/healthz":
            return {"ok": True}
        if path == "/readyz":
            return {"sales_ready": True}
        if path == "/readyz/integrations":
            return {"integrations_ready": True}
        if path.endswith("roster"):
            return [
                {
                    "operations_user_id": 7,
                    "display_name": "Fictional staff",
                    "departments": ["Housekeeping"],
                }
            ]
        if path.endswith("catalog"):
            return {"locations": [], "items": [], "location_id": None}
        pytest.fail("unexpected API")

    kwargs = dict(
        request=request,
        runtime_check=lambda **_: True,
        grant_check=lambda: True,
        publisher=lambda: False,
    )
    assert adapter.health(
        "before", PIN, config_reader=lambda: {a: {} for a in APPS}, **kwargs
    )
    assert adapter.health("after", PIN, config_reader=fake_values, **kwargs)
    assert not adapter.health("before", PIN, config_reader=fake_values, **kwargs)
    kwargs["grant_check"] = lambda: False
    assert not adapter.health("after", PIN, config_reader=fake_values, **kwargs)
