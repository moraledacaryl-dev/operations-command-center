import os
import stat
import sys
from pathlib import Path

import pytest
from provision_scoped_integrations import Paths, parse_env

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))

import provision_stock_request_bridge as bridge


@pytest.fixture
def fixture(tmp_path):
    envdir = tmp_path / "env"
    envdir.mkdir(mode=0o700)
    backup = tmp_path / "backups"
    lockdir = tmp_path / "locks"
    lockdir.mkdir(mode=0o700)
    paths = Paths(
        envs={
            "operations": envdir / "operations.env",
            "inventory": envdir / "inventory.env",
        },
        sources={},
        backup=backup,
        locks=(lockdir / "release.lock",),
        owner_uid=os.getuid(),
    )
    # Fictional env values in disposable files only; never actual credentials.
    originals = {
        "operations": b"# demo\nEXISTING_FLAG=yes\nOLD_SECRET=existing_test_value_with_48_chars_no_real_secret\nPUBLISHER_ENABLED=false\n",
        "inventory": b"# demo\nDATA_FLAG=unchanged\nAUTO_DEDUCT=false",
    }
    for app, contents in originals.items():
        p = paths.envs[app]
        p.write_bytes(contents)
        p.chmod(0o640 if app == "operations" else 0o600)
    return paths, originals


def keys():
    # Deterministic fictional values: not generated/accessed live.
    it = iter(
        (
            "Ab3cdEFghIJ4klMNoPQR5stUVwxYZ6_78a9b0CdeFghIJ",
            "Mn8oPQrstUV7wxYZaBC6deFGhiJK5lmNO4pqRS3tuVW",
        )
    )
    return lambda _: next(it)


def run(
    paths,
    *,
    health=lambda _: True,
    restart=lambda: True,
    factory=None,
    guard=lambda: True,
):
    return bridge.apply_connection(
        paths,
        approved_connection_only=True,
        exact_guard=guard,
        health=health,
        restart_backends=restart,
        key_factory=factory or keys(),
    )


def assert_original(paths, originals):
    assert {a: p.read_bytes() for a, p in paths.envs.items()} == originals


def test_default_inspection_and_unapproved_action_never_write(fixture):
    p, raw = fixture
    assert bridge.inspect_connection(p, exact_guard=lambda: True) == {
        "guard": True,
        "configuration_valid": True,
        "configured": False,
        "changed": False,
    }
    assert (
        bridge.apply_connection(
            p,
            exact_guard=lambda: True,
            health=lambda _: pytest.fail("health invoked"),
            restart_backends=lambda: pytest.fail("restart invoked"),
            key_factory=lambda _: pytest.fail("generated"),
        )["changed"]
        is False
    )
    assert_original(p, raw)
    assert not p.backup.exists()
    assert not p.locks[0].exists()


def test_exact_apply_preserves_other_settings_permissions_and_private_backup(
    fixture, capsys
):
    p, raw = fixture
    events = []

    def health(stage):
        events.append(stage)
        return True

    result = run(p, health=health, restart=lambda: events.append("restart") is None)
    assert result["configured"] and result["changed"] and result["healthy"]
    assert events == ["before", "restart", "after"]
    vals = {a: parse_env(v.read_bytes()) for a, v in p.envs.items()}
    for a in bridge.APPS:
        assert p.envs[a].read_bytes().startswith(raw[a])
        before = parse_env(raw[a])
        assert {k: vals[a][k] for k in before} == before
        assert set(vals[a]) - set(before) == set(bridge.KEY_NAMES) | {bridge.URLS[a][0]}
        assert vals[a][bridge.URLS[a][0]] == bridge.URLS[a][1]
        assert stat.S_IMODE(p.envs[a].stat().st_mode) == (
            0o640 if a == "operations" else 0o600
        )
        assert p.envs[a].stat().st_uid == os.getuid()
    assert (
        vals["operations"][bridge.KEY_NAMES[0]]
        == vals["inventory"][bridge.KEY_NAMES[0]]
    )
    assert (
        vals["operations"][bridge.KEY_NAMES[0]]
        != vals["operations"][bridge.KEY_NAMES[1]]
    )
    folders = list(p.backup.iterdir())
    assert len(folders) == 1
    assert stat.S_IMODE(folders[0].stat().st_mode) == 0o700
    for a in bridge.APPS:
        b = folders[0] / (a + ".env")
        assert b.read_bytes() == raw[a]
        assert stat.S_IMODE(b.stat().st_mode) == 0o600
    assert stat.S_IMODE((folders[0] / "journal.json").stat().st_mode) == 0o600
    assert all(
        vals[a][k].encode() not in (folders[0] / "journal.json").read_bytes()
        for a in bridge.APPS
        for k in bridge.KEY_NAMES
    )
    assert capsys.readouterr().out == ""


def test_complete_retry_does_not_rotate_or_restart(fixture):
    p, _ = fixture
    assert run(p)["configured"]
    new = {a: v.read_bytes() for a, v in p.envs.items()}
    r = run(
        p,
        factory=lambda _: pytest.fail("rotate attempted"),
        restart=lambda: pytest.fail("restart attempted"),
        health=lambda stage: stage == "existing",
    )
    assert r["configured"] and r["healthy"] and not r["changed"]
    assert_original(p, new)
    assert len(list(p.backup.iterdir())) == 1


@pytest.mark.parametrize(
    "kind",
    ["partial", "wrong_origin", "wrong_service", "mismatch", "empty", "duplicate"],
)
def test_invalid_or_partial_existing_config_fails_closed(fixture, kind):
    p, raw = fixture
    k = keys()
    a, b = k(48), k(48)

    def complete(app, vals=None):
        n, u = bridge.URLS[app]
        v = {bridge.KEY_NAMES[0]: a, bridge.KEY_NAMES[1]: b, n: u}
        if vals:
            v.update(vals)
        p.envs[app].write_bytes(
            raw[app] + b"\n" + b"".join(f"{n}={x}\n".encode() for n, x in v.items())
        )

    if kind == "partial":
        complete("operations")
    elif kind == "wrong_origin":
        complete(
            "operations", {bridge.URLS["operations"][0]: "http://example.invalid:8300"}
        )
        complete("inventory")
    elif kind == "wrong_service":
        complete(
            "operations", {bridge.URLS["inventory"][0]: bridge.URLS["inventory"][1]}
        )
        complete("inventory")
    elif kind == "mismatch":
        complete("operations")
        complete(
            "inventory",
            {bridge.KEY_NAMES[0]: "DifferentPair_x9BcdefghijkLMnoPqRstuvwxYZ0123"},
        )
    elif kind == "empty":
        complete("operations", {bridge.KEY_NAMES[0]: ""})
        complete("inventory")
    else:
        p.envs["operations"].write_bytes(raw["operations"] + b"\nEXISTING_FLAG=no\n")
    snapshot = {a: v.read_bytes() for a, v in p.envs.items()}
    assert not bridge.inspect_connection(p, exact_guard=lambda: True)[
        "configuration_valid"
    ]
    r = run(
        p,
        factory=lambda _: pytest.fail("generated"),
        restart=lambda: pytest.fail("restart"),
    )
    assert not r["configured"] and not r["changed"]
    assert_original(p, snapshot)
    assert not p.backup.exists()


def test_generated_key_collision_rejected(fixture):
    p, raw = fixture
    colliding = parse_env(raw["operations"])["OLD_SECRET"]
    r = run(p, factory=lambda _: colliding)
    assert not r["configured"] and not r["changed"]
    assert_original(p, raw)
    assert not p.backup.exists()


def test_guard_or_before_health_failure_never_writes(fixture):
    p, raw = fixture
    for kw in ({"guard": lambda: False}, {"health": lambda _: False}):
        r = run(p, **kw, factory=lambda _: pytest.fail("generate"))
        assert not r["configured"] and not r["changed"]
        assert_original(p, raw)
        assert not p.backup.exists()


@pytest.mark.parametrize("after_write", [False, True])
def test_partial_second_write_failure_restores_exact_originals(
    fixture, monkeypatch, after_write
):
    p, raw = fixture
    real = bridge._replace
    attempts = 0

    def injected(path, snap, new, uid):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            if after_write:
                real(path, snap, new, uid)
            raise OSError("synthetic write failure")
        return real(path, snap, new, uid)

    monkeypatch.setattr(bridge, "_replace", injected)
    r = run(p, restart=lambda: pytest.fail("partial apply must not restart"))
    assert r["rolled_back"] and r["healthy"] and not r["changed"]
    assert_original(p, raw)


def test_failed_restart_and_failed_after_health_restore_and_restart(fixture):
    p, raw = fixture
    stages = []
    restarts = []

    def health(stage):
        stages.append(stage)
        return stage != "after"

    def restart():
        restarts.append(1)
        return True

    r = run(p, health=health, restart=restart)
    assert r["rolled_back"] and r["healthy"] and len(restarts) == 2
    assert stages == ["before", "after", "rollback"]
    assert_original(p, raw)
    restarts.clear()
    stages.clear()

    def failing_once():
        restarts.append(1)
        return len(restarts) > 1

    r = run(p, health=lambda _: True, restart=failing_once)
    assert r["rolled_back"] and r["healthy"] and len(restarts) == 2
    assert_original(p, raw)


def test_unsafe_mode_symlink_and_alias_rejected(fixture):
    p, raw = fixture
    p.envs["operations"].chmod(0o644)
    assert not bridge.inspect_connection(p, exact_guard=lambda: True)[
        "configuration_valid"
    ]
    p.envs["operations"].chmod(0o640)
    p.envs["inventory"].unlink()
    p.envs["inventory"].symlink_to(p.envs["operations"])
    assert not bridge.inspect_connection(p, exact_guard=lambda: True)[
        "configuration_valid"
    ]


def test_crash_recovery_approved_only_and_preserves_other_edits(fixture, monkeypatch):
    p, raw = fixture
    real = bridge._replace

    class Crash(BaseException):
        pass

    attempts = 0

    def crash(path, snap, new, uid):
        nonlocal attempts
        attempts += 1
        if attempts == 2:
            raise Crash()
        return real(path, snap, new, uid)

    monkeypatch.setattr(bridge, "_replace", crash)
    with pytest.raises(Crash):
        run(p)
    assert not bridge.inspect_connection(p, exact_guard=lambda: True)[
        "configuration_valid"
    ]
    folder = next(p.backup.iterdir())
    monkeypatch.setattr(bridge, "_replace", real)
    r = bridge.recover_connection(
        p,
        folder,
        exact_guard=lambda: True,
        health=lambda _: True,
        restart_backends=lambda: pytest.fail("unapproved"),
    )
    assert not r["restored"]
    state = p.envs["operations"].read_bytes()
    p.envs["operations"].write_bytes(state + b"\nUNRELATED_EDIT=preserve\n")
    r = bridge.recover_connection(
        p,
        folder,
        approved_recovery=True,
        exact_guard=lambda: True,
        health=lambda _: True,
        restart_backends=lambda: pytest.fail("conflict"),
    )
    assert (
        r["rollback_required"]
        and b"UNRELATED_EDIT=preserve" in p.envs["operations"].read_bytes()
    )
    # Simulate owner separately resolving unrelated edit; recovery now authorized.
    p.envs["operations"].write_bytes(state)
    r = bridge.recover_connection(
        p,
        folder,
        approved_recovery=True,
        exact_guard=lambda: True,
        health=lambda s: s == "rollback",
        restart_backends=lambda: True,
    )
    assert r["restored"] and r["healthy"]
    assert_original(p, raw)


def test_guard_moves_after_prepare_restores_without_restart(fixture):
    p, raw = fixture
    calls = []

    def guard():
        calls.append(1)
        return len(calls) == 1

    r = run(
        p, guard=guard, restart=lambda: pytest.fail("moved release must not restart")
    )
    assert r["rolled_back"] and r["healthy"] and not r["changed"]
    assert_original(p, raw)


def test_new_independent_pair_cannot_copy_old_credential(fixture):
    p, raw = fixture
    copied = parse_env(raw["operations"])["OLD_SECRET"]
    other = keys()(48)
    sequence = iter((copied, other))
    result = run(p, factory=lambda _: next(sequence))
    assert not result["changed"] and not result["configured"]
    assert_original(p, raw)


def test_health_snapshot_requires_exact_readiness_and_zero_grants():
    import copy

    sha = "a" * 40
    snapshot = {
        "operations_live": {"status": "ok", "release_sha": sha},
        "operations_ready": {
            "release_sha": sha,
            "ready": True,
            "checks": {
                k: {"ok": True}
                for k in ("database", "migrations", "storage", "security")
            },
        },
        "inventory_ready": {"status": "ready", "database": "ok"},
        "accounting_health": {"ok": True},
        "pos_ready": {"sales_ready": True},
        "pos_integrations": {"integrations_ready": True},
        "publisher_active": False,
        "bridge_readonly_status": {
            "configured": False,
            "grants": [],
            "roster": [],
            "locations": [],
        },
    }

    def health(payload, stage):
        return bridge.validate_health_snapshot(
            payload, expected_ops_sha=sha, stage=stage
        )

    assert health(snapshot, "before") and health(snapshot, "rollback")
    assert not health(snapshot, "after")
    configured = copy.deepcopy(snapshot)
    configured["bridge_readonly_status"]["configured"] = True
    assert health(configured, "after") and health(configured, "existing")
    for key, value in [
        ("operations_live", {"status": "ok", "release_sha": "b" * 40}),
        (
            "operations_ready",
            {"release_sha": sha, "ready": True, "checks": {"database": {"ok": True}}},
        ),
        ("inventory_ready", {"status": "unavailable", "database": "ok"}),
        ("accounting_health", {"ok": False}),
        ("pos_ready", {"sales_ready": False}),
        ("pos_integrations", {"integrations_ready": False}),
        ("publisher_active", True),
        (
            "bridge_readonly_status",
            {
                "configured": True,
                "grants": [{"enabled": True}],
                "roster": [],
                "locations": [],
            },
        ),
    ]:
        changed = copy.deepcopy(configured)
        changed[key] = value
        assert not health(changed, "after")
