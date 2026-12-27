"""Exercise real process locking and read-only capacity rejection."""

import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
HELPER = REPO / "scripts/deploy_preflight.sh"


def shell(command, *args, **kwargs):
    return subprocess.run(["bash", "-c", 'source "$1"; ' + command, "audit", str(HELPER), *map(str, args)],
                          text=True, capture_output=True, **kwargs)


def test_second_deployment_cannot_enter_until_first_exits(tmp_path):
    lock = tmp_path / "deploy.lock"
    holder = subprocess.Popen([
        "bash", "-c", 'source "$1"; operations_deploy_lock "$2" || exit; printf "locked\\n"; read -r release',
        "audit", str(HELPER), str(lock),
    ], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        assert holder.stdout.readline().strip() == "locked"
        blocked = shell('operations_deploy_lock "$2" && printf "entered"', lock)
        assert blocked.returncode != 0
        assert "entered" not in blocked.stdout
        assert "another deployment" in blocked.stderr
        holder.communicate("release\n", timeout=5)
        admitted = shell('operations_deploy_lock "$2" && printf "entered"', lock)
        assert admitted.returncode == 0
        assert admitted.stdout == "entered"
    finally:
        if holder.poll() is None:
            holder.kill(); holder.communicate(timeout=5)


def test_lock_preserves_callers_umask_and_is_private(tmp_path):
    lock = tmp_path / "deploy.lock"
    result = shell('umask 0022; operations_deploy_lock "$2"; umask', lock)
    assert result.returncode == 0
    assert result.stdout.strip() == "0022"
    assert lock.stat().st_mode & 0o777 == 0o600


def test_disk_floor_passes_without_creating_target_directories(tmp_path):
    path = tmp_path / "new-app" / "releases"
    result = shell('operations_deploy_disk_preflight 1 "$2"', path)
    assert result.returncode == 0
    assert "PASS" in result.stdout
    assert not path.parent.exists()


def test_insufficient_disk_and_invalid_floor_fail_before_writing(tmp_path):
    path = tmp_path / "never-create"
    for floor in ["999999999999999", "0", "-1", "invalid"]:
        result = shell('operations_deploy_disk_preflight "$2" "$3"', floor, path)
        assert result.returncode != 0
        assert "ERROR" in result.stderr
        assert not path.exists()


def test_guarded_deploy_locks_and_checks_capacity_before_fetch_or_mutation():
    source = (REPO / "scripts/deploy_production.sh").read_text()
    lock = source.index('operations_deploy_lock "$DEPLOY_LOCK_FILE"')
    capacity = source.index('operations_deploy_disk_preflight "$DEPLOY_MIN_FREE_MB"')
    assert lock < capacity < source.index('git -C "$REPO_ROOT" fetch')
    assert capacity < source.index('mkdir -p "$RELEASES_DIR"')


def test_release_material_uses_public_read_only_code_umask_after_private_backup(tmp_path):
    release = tmp_path / "release"
    backup = tmp_path / "backup"
    result = shell('umask 077; mkdir "$3"; printf safe > "$3/backup"; operations_release_material_umask; mkdir "$2"; printf code > "$2/code"; chmod -R a-w "$2"', release, backup)
    assert result.returncode == 0
    assert release.stat().st_mode & 0o777 == 0o555
    assert (release / "code").stat().st_mode & 0o777 == 0o444
    assert (backup / "backup").stat().st_mode & 0o777 == 0o600


def test_deploy_probes_actual_immutable_service_runtime_before_activation():
    source = (REPO / "scripts/deploy_production.sh").read_text()
    assert source.index('operations_release_material_umask') < source.index('mkdir -p "$RELEASES_DIR"')
    assert source.index('operations_private_backup_dir "$BACKUP_DIR"') < source.index('operations_release_material_umask')
    assert source.index('operations_release_runtime_preflight "$RELEASE"') < source.index('git -C "$REPO_ROOT" archive')
    assert source.index('chmod -R a-w "$RELEASE"') < source.rindex('operations_release_runtime_preflight "$RELEASE"') < source.index('ln -sfn "$RELEASE" "$CURRENT"')
    assert 'runuser -u "$runtime_user"' in HELPER.read_text()
    assert 'ENVIRONMENT=local DATABASE_URL=sqlite:///:memory:' in HELPER.read_text()


def test_reception_build_flags_are_default_off_and_do_not_export_secrets(tmp_path):
    env_file = tmp_path / "settings.env"
    env_file.write_text("SESSION_SECRET='fictional-private-value'\n")
    result = shell(
        'export NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED=true; operations_reception_build_flags "$2"',
        env_file,
    )
    assert result.returncode == 0
    assert result.stdout.splitlines() == [
        "NEXT_PUBLIC_RECEPTION_POS_BREAKFAST_LINK_ENABLED=false",
        "NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED=false",
        "NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED=false",
    ]
    assert "fictional-private-value" not in result.stdout + result.stderr
    marker = tmp_path / "must-not-execute"
    env_file.write_text(f"export SESSION_SECRET='fictional-private-value'\n: > '{marker}'\nNEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED='true' # approved fixture\n")
    result = shell('unset SESSION_SECRET; operations_reception_build_flags "$2" && test -z "${SESSION_SECRET:-}"', env_file)
    assert result.returncode == 0
    assert "NEXT_PUBLIC_RECEPTION_POS_TICKETS_LINK_ENABLED=true" in result.stdout
    assert "fictional-private-value" not in result.stdout + result.stderr
    assert not marker.exists()


def test_reception_build_flags_reject_invalid_or_missing_config(tmp_path):
    env_file = tmp_path / "settings.env"
    assert shell('operations_reception_build_flags "$2"', env_file).returncode != 0
    for value in ("yes", "", "1", "TRUE"):
        env_file.write_text(f"NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED='{value}'\n")
        result = shell('operations_reception_build_flags "$2"', env_file)
        assert result.returncode != 0
        assert "invalid boolean Reception build flag" in result.stderr
    env_file.write_text("NEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED=true\nNEXT_PUBLIC_RECEPTION_ACCOUNTING_LINK_ENABLED=false\n")
    assert shell('operations_reception_build_flags "$2"', env_file).returncode != 0


def test_reception_switches_reach_build_without_reusing_mismatched_release():
    source = (REPO / "scripts/deploy_production.sh").read_text()
    assert source.index('operations_reception_build_flags "$BACKEND_ENV"') < source.index('git -C "$REPO_ROOT" fetch')
    assert source.index('cmp -s "$RELEASE/reception-build-flags.env"') < source.index('git -C "$REPO_ROOT" archive')
    assert 'env "${RECEPTION_BUILD_ENV[@]}" npm run verify' in source
    assert 'printf \'%s\\n\' "$RECEPTION_BUILD_FLAGS" > "$STAGING_RELEASE/reception-build-flags.env"' in source
