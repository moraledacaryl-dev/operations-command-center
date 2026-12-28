#!/usr/bin/env python3
"""Real Mac packaged-app smoke: synthetic migration, restart, proxy and scoped logins."""
from __future__ import annotations

import json
import sqlite3
from http.cookies import SimpleCookie
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def wait_ready(url: str, timeout: int = 100) -> dict:
    end = time.monotonic() + timeout
    last_error = None
    while time.monotonic() < end:
        try:
            with urllib.request.urlopen(url, timeout=3) as response:
                result = json.loads(response.read())
                if response.status == 200 and result.get("ready") is True:
                    return result
                last_error = result
        except (OSError, ValueError, urllib.error.HTTPError) as error:
            last_error = error
        time.sleep(1)
    raise RuntimeError(f"Training readiness timeout: {last_error}")


def login(base: str, email: str, password: str) -> dict:
    request = urllib.request.Request(
        base + "/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        if response.status != 200:
            raise RuntimeError(f"Demo login HTTP {response.status}")
        return json.load(response)



def login_with_cookie(base: str, email: str, password: str) -> tuple[dict, str]:
    """Exercise the actual HTTP-only local cookie session (not a browser mock)."""
    request = urllib.request.Request(
        base + "/api/auth/login",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        payload = json.load(response)
        cookies = SimpleCookie()
        cookies.load(response.headers.get("Set-Cookie") or "")
        token = cookies.get("operations_session")
        assert token is not None and token.value, "Local login did not issue its secure session cookie"
        assert "token" not in payload, "Session bearer leaked into browser response JSON"
        return payload, f"operations_session={token.value}"


def actual_api(base: str, path: str, cookie: str, data: dict | None = None) -> dict:
    headers = {"Cookie": cookie, "Origin": base, "Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base + "/api" + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers=headers,
        method="POST" if data is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        assert 200 <= response.status < 300, f"{path}: HTTP {response.status}"
        return json.load(response)


def exercise_staff_read_only_investigations(base: str, accounts: dict) -> None:
    """Exercise all four reading drills against the real packaged local API.

    Uses randomly generated first-launch credentials for two ordinary staff
    accounts. No mocked routes and no business-record writes.
    """
    front = accounts["reception-am@training.invalid"]
    maintenance = accounts["technician@training.invalid"]
    front_user, front_cookie = login_with_cookie(base, front["email"], front["password"])
    maint_user, maint_cookie = login_with_cookie(base, maintenance["email"], maintenance["password"])
    front_id = next(int(item["id"]) for item in front_user["departments"]
                    if item["name"] == "Front Desk")
    maint_id = next(int(item["id"]) for item in maint_user["departments"]
                    if item["name"] == "Maintenance")

    examples = [
        ("tasks", "priority", front_id, front_cookie, {"To Do", "Doing", "Review", "Done"}),
        ("shift-notes", "urgency", front_id, front_cookie, {"New", "Seen", "Follow", "Done"}),
        ("guests", "urgency", front_id, front_cookie, {"Open", "Follow", "Done"}),
        ("fixes", "urgency", maint_id, maint_cookie, {"Open", "Working", "Done", "Verified"}),
    ]
    saved_examples = {}
    for resource, field, dept_id, cookie, valid_statuses in examples:
        rows = actual_api(base, f"/{resource}?department_id={dept_id}&active=true", cookie)
        assert isinstance(rows, list), f"{resource} must provide an accessible staff list"
        sample = next((row for row in rows if
                       isinstance(row.get("title"), str)
                       and row["title"].startswith("[TRAINING] ")
                       and int(row.get("department_id") or 0) == dept_id
                       and row.get("status") in valid_statuses
                       and row.get(field) in {"Low", "Normal", "High", "Urgent"}), None)
        assert sample is not None, f"{resource}: no fictional readable staff practice example"
        detail = actual_api(base, f"/{resource}/{sample['id']}", cookie)
        assert detail["id"] == sample["id"]
        assert detail["title"] == sample["title"]
        assert detail["status"] == sample["status"]
        assert detail[field] == sample[field]
        assert int(detail["department_id"]) == dept_id
        saved_examples[resource] = detail

    # Department isolation must also hold on direct record access, not merely
    # when an employee applies the correct filter in the training UI.
    for resource, record_id, cookie in (
        ("fixes", saved_examples["fixes"]["id"], front_cookie),
        ("guests", saved_examples["guests"]["id"], maint_cookie),
    ):
        try:
            actual_api(base, f"/{resource}/{record_id}", cookie)
        except urllib.error.HTTPError as error:
            assert error.code == 403, (resource, error.code)
        else:
            raise AssertionError(f"Cross-department staff read unexpectedly succeeded: {resource}")

    try:
        actual_api(base, f"/tasks?department_id={maint_id}", front_cookie)
    except urllib.error.HTTPError as error:
        assert error.code == 403, ("department list leak", error.code)
    else:
        raise AssertionError("Staff unexpectedly listed another department's training tasks")
    print("PASS: packaged real HTTP staff Task/Handover/Guest/Fix reads, saved status/urgency and cross-department 403")


def exercise_all_training_roles(base: str, roster: dict) -> None:
    """Real packaged HTTP authorization smoke for every fictional trainee role."""
    rows = roster["accounts"]
    assert len(rows) == 22 and len({row["email"] for row in rows}) == 22
    manager = next(row for row in rows if row["email"] == "manager@training.invalid")
    manager_user, _ = login_with_cookie(base, manager["email"], manager["password"])
    departments = {item["name"]: int(item["id"]) for item in manager_user["departments"]}
    assert {"Front Desk", "Housekeeping", "Café", "Kitchen", "Maintenance", "Security", "Marketing", "Management", "Admin"} <= set(departments)

    for assigned in rows:
        trainee, cookie = login_with_cookie(base, assigned["email"], assigned["password"])
        assert trainee["email"] == assigned["email"], "Fictional login returned the wrong identity"
        assert trainee["role"] == assigned["role"], "Fictional login returned the wrong role"
        member_ids = {int(item["id"]) for item in trainee["departments"]}
        department_id = departments[assigned["department"]]
        assert department_id in member_ids, "Fictional account is missing its assigned department"
        owned = actual_api(base, f"/tasks?department_id={department_id}&active=true", cookie)
        assert isinstance(owned, list), "Assigned department tasks should be readable"
        assert all(int(item["department_id"]) == department_id for item in owned), "Task list leaked another department"

        notices = actual_api(base, "/notifications?limit=100", cookie)
        own_drills = [item for item in notices["items"] if item.get("kind") == "training_practice_read"]
        assert len(own_drills) >= 2, "Every fictional role needs personal read-status practice"
        assert all(str(item["title"]).startswith("[TRAINING] ") for item in own_drills)

        # Owner/Manager/Admin may have broader visibility. Leads, supervisors,
        # and staff must never read a department they do not belong to.
        if assigned["role"] in {"staff", "lead", "supervisor"}:
            foreign_ids = set(departments.values()) - member_ids
            assert foreign_ids, "Role test needs a department without membership"
            foreign_id = min(foreign_ids)
            try:
                actual_api(base, f"/tasks?department_id={foreign_id}&active=true", cookie)
            except urllib.error.HTTPError as error:
                assert error.code == 403, (assigned["email"], "unexpected cross-department status", error.code)
            else:
                raise AssertionError(f"Cross-department task read succeeded for {assigned['email']}")
    print("PASS: all 22 fictional roles authenticate; own task/notice scope and denied foreign department reads")


def exercise_real_local_workflows(base: str, roster: dict) -> None:
    """Smoke the packaged backend with actual authenticated HTTP and SQLite."""
    accounts = {row["email"]: row for row in roster["accounts"]}
    exercise_all_training_roles(base, roster)
    manager = accounts["manager@training.invalid"]
    actor, manager_cookie = login_with_cookie(base, manager["email"], manager["password"])
    front = next(dept for dept in actor["departments"] if dept["name"] == "Front Desk")
    front_id = int(front["id"])
    exercise_staff_read_only_investigations(base, accounts)
    guest = actual_api(base, "/guests", manager_cookie, {
        "title": "TRAINING SMOKE Room 210 shower no hot water TRN-LINK-MACSMOKE",
        "department_id": front_id, "status": "Open",
        "issue_type": "Room", "urgency": "High",
        "note": "Shower cold. Maintenance inspection then Front Desk guest callback.",
    })
    guest_id = int(guest["id"])
    staff = accounts["reception-am@training.invalid"]
    _, staff_cookie = login_with_cookie(base, staff["email"], staff["password"])
    notices = actual_api(base, "/notifications?limit=100", staff_cookie)
    candidate = next((
        item for item in notices["items"]
        if item.get("kind") == "training_practice_read"
        and item.get("title", "").startswith("[TRAINING] Daily notice practice")
        and not item.get("read_at")
    ), None)
    assert candidate is not None, "Staff should see their own unread fictional training notice"
    before_unread = int(notices["unread_count"])
    read = actual_api(base, f"/notifications/{candidate['id']}/read", staff_cookie, {})
    assert read.get("read_at"), "Staff must be able to acknowledge their own notification"
    updated = actual_api(base, "/notifications?limit=100", staff_cookie)
    saved = next((row for row in updated["items"] if row["id"] == candidate["id"]), None)
    assert saved is not None and saved.get("read_at"), "Read status must persist in the packaged backend"
    assert int(updated["unread_count"]) == before_unread - 1, "Unread count must update"
    print("PASS: ordinary staff can read and acknowledge a persisted, personally scoped notice")
    try:
        actual_api(base, f"/workflow/guests/{guest_id}/create-fix", staff_cookie, {
            "department_id": front_id, "note": "Unauthorized fictional repair request",
        })
    except urllib.error.HTTPError as error:
        assert error.code == 403, f"Staff should be denied, got {error.code}"
    else:
        raise AssertionError("Staff unexpectedly created a protected Fix")

    result = actual_api(base, f"/workflow/guests/{guest_id}/create-fix", manager_cookie, {
        "department_id": front_id, "note": "Fictional shower inspection and repair",
    })
    fix_id = int(result["fix"]["id"])
    assert result["guest"]["status"] == "Follow"
    assert result["guest"]["linked_fix_id"] == fix_id
    assert result["fix"]["linked_guest_note_id"] == guest_id
    assert result["fix"]["department_id"] == front_id
    for action, expected in (("start", "Working"), ("done", "Done"),
                             ("verify", "Verified")):
        payload = {"note": "Fictional water supply and temperature verified"} if action == "verify" else {}
        fixed = actual_api(base, f"/workflow/fixes/{fix_id}/{action}", manager_cookie, payload)
        assert fixed["status"] == expected, (action, fixed)
    closed_guest = actual_api(base, f"/guests/{guest_id}", manager_cookie)
    assert closed_guest["status"] == "Done", "Real backend must close linked Guest on Fix verification"
    assert closed_guest["linked_fix_id"] == fix_id

    req = actual_api(base, "/requests", manager_cookie, {
        "title": "Training equipment request TRN-REQ-MACSMOKE",
        "department_id": front_id, "request_type": "Equipment",
        "urgency": "Urgent",
        "reason": "Necessary for service; budget cost PHP 12000, quotation pending.",
    })
    submitted = actual_api(base, f"/workflow/requests/{req['id']}/submit-approval", manager_cookie, {})
    approval = submitted["approval"]
    assert submitted["request"]["status"] == "Review"
    assert approval["status"] == "Pending"
    assert approval["source_type"] == "ops_need"
    assert approval["source_id"] == req["id"]
    assert approval["department_id"] == front_id
    # Complete two additional real-API lessons. A mock route alone cannot
    # establish that bundled Tasks and Shift Handover agree with the live UI.
    task = actual_api(base, "/tasks", manager_cookie, {
        "title": "Training follow-up task TRN-TASK-MACSMOKE",
        "department_id": front_id, "status": "To Do",
        "priority": "High", "assigned_to_id": int(actor["id"]),
    })
    task_id = int(task["id"])
    assert task["status"] == "To Do" and task["priority"] == "High"
    for action, expected in (("start", "Doing"), ("submit-review", "Review")):
        moved = actual_api(base, f"/workflow/tasks/{task_id}/{action}", manager_cookie, {})
        assert moved["id"] == task_id and moved["status"] == expected
    verified_task = actual_api(base, f"/tasks/{task_id}", manager_cookie)
    assert verified_task["status"] == "Review" and int(verified_task["assigned_to_id"]) == int(actor["id"])

    handover = actual_api(base, "/shift-notes", manager_cookie, {
        "title": "Training pending callback TRN-SHIFT-MACSMOKE",
        "department_id": front_id, "shift": "AM",
        "category": "Guest", "urgency": "Urgent", "status": "New",
        "note": "Fictional guest follow-up assigned to Front Desk manager with a documented callback.",
    })
    shift_id = int(handover["id"])
    assert handover["status"] == "New"
    carried = actual_api(base, f"/workflow/shift-notes/{shift_id}/follow-up-new", manager_cookie, {})
    assert carried["id"] == shift_id and carried["status"] == "Follow"
    saved_handover = actual_api(base, f"/shift-notes/{shift_id}", manager_cookie)
    assert saved_handover["status"] == "Follow" and saved_handover["urgency"] == "Urgent"

    for resource, record_id, action in (("tasks", task_id, "complete"), ("shift-notes", shift_id, "resolve-follow")):
        try:
            actual_api(base, f"/workflow/{resource}/{record_id}/{action}", staff_cookie, {})
        except urllib.error.HTTPError as error:
            assert error.code == 403, (resource, error.code)
        else:
            raise AssertionError("Ordinary staff unexpectedly mutated " + resource)

    print("PASS: packaged local HTTP, all 20 scoped roles, staff 403, real Task/Shift transitions, Guest↔Fix, auto-close and linked Pending Approval")


def exercise_complete_training_copy(base: str, roster: dict, session_file: Path | None = None) -> str:
    """Exercise authenticated encryption and staged import in the frozen API."""
    account = next(row for row in roster['accounts'] if row['email']=='owner@training.invalid')
    user,cookie=login_with_cookie(base,account['email'],account['password'])
    key='ho-ops-structured-course-v2:'+str(user['id'])
    progress={key:json.dumps({'stage':'work','reference':'TRN-PROJECT-COPY12345'})}
    password='native-smoke-private-copy-password'
    request=urllib.request.Request(base+'/api/training-transfer/export',data=json.dumps({'password':password,'learning_state':progress}).encode(),headers={'Cookie':cookie,'Origin':base,'Content-Type':'application/json'},method='POST')
    with urllib.request.urlopen(request,timeout=30) as response:encrypted=response.read()
    assert encrypted.startswith(b'HIDDEN-OASIS-OPS-TRAINING-COPY\x00V1\x00') and b'COPY12345' not in encrypted
    def upload(secret):
        boundary='hidden-oasis-native-copy-smoke-20261127'
        fields={'password':secret,'previous_learning':json.dumps(progress)}
        body=b''
        for name,value in fields.items():body+=f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode()
        body+=f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="Practice.hotraining"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+encrypted+f'\r\n--{boundary}--\r\n'.encode()
        request=urllib.request.Request(base+'/api/training-transfer/import',data=body,headers={'Cookie':cookie,'Origin':base,'Content-Type':'multipart/form-data; boundary='+boundary},method='POST')
        with urllib.request.urlopen(request,timeout=30) as response:return json.load(response)
    try:upload('wrong-copy-password')
    except urllib.error.HTTPError as error:assert error.code==400
    else:raise AssertionError('A wrong copy password was accepted')
    assert upload(password)['ready'] is True
    assert not actual_api(base,'/training-transfer/profile',cookie).get('restore_id'), 'Import replaced the active profile before shutdown'
    print('PASS: frozen training API encrypted copy and safe staged import')
    if session_file is not None:
        fd=os.open(session_file,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'w') as stream:stream.write(cookie)
    return cookie


def verify_restored_training_copy(state: Path, database_name: str) -> None:
    """After the frozen initializer restarts, both complete profiles must exist."""
    from contextlib import closing
    profile=json.loads((state/'private/training-profile.json').read_text())
    restored=json.loads((state/'private/restored-learning-state.json').read_text())
    assert profile['restore_id']==restored['restore_id'] and restored['storage']
    archives=list(state.parent.glob(state.name+'-previous-*'));assert len(archives)==1
    archive=archives[0]
    assert (archive/'private/before-transfer-learning-state.json').is_file()
    assert (state/'private/accounts/PRIVATE_training_accounts.json').read_bytes()==(archive/'private/accounts/PRIVATE_training_accounts.json').read_bytes()
    with closing(sqlite3.connect(state/'data'/database_name)) as current,closing(sqlite3.connect(archive/'data'/database_name)) as earlier:
        for table in ['users','tasks','guest_notes','fixes','projects','comments','requests','approvals']:
            assert current.execute(f'SELECT * FROM {table} ORDER BY id').fetchall()==earlier.execute(f'SELECT * FROM {table} ORDER BY id').fetchall(),table
        assert current.execute('PRAGMA foreign_key_check').fetchone() is None
    print('PASS: frozen initializer restored saved work, original accounts and browser progress; earlier profile retained')


def verify_restored_training_sign_in(base: str, roster: dict, old_cookie: str) -> None:
    request=urllib.request.Request(base+'/api/auth/me',headers={'Cookie':old_cookie,'Origin':'http://127.0.0.1:3401'})
    try:urllib.request.urlopen(request,timeout=10)
    except urllib.error.HTTPError as error:assert error.code==401
    else:raise AssertionError('The previous destination sign-in survived opening a copied profile')
    account=next(row for row in roster['accounts'] if row['email']=='owner@training.invalid')
    user,new_cookie=login_with_cookie(base,account['email'],account['password'])
    request=urllib.request.Request(base+'/api/training-transfer/profile',headers={'Cookie':new_cookie,'Origin':'http://127.0.0.1:3401'})
    with urllib.request.urlopen(request,timeout=10) as response:copied=json.load(response)
    assert copied['restore_id'] and copied['storage']
    assert all(key.endswith(':'+str(user['id'])) or ':'+str(user['id'])+':' in key for key in copied['storage'])
    print('PASS: old destination cookie refused; copied credentials reopen only their own restored learning state')


def main() -> None:
    bundle = Path(sys.argv[1]).resolve()
    resources = bundle / "Contents" / "Resources"
    backend = resources / "backend" / "training-api" / "training-api"
    frontend = resources / "frontend" / "standalone"
    node = resources / "runtime" / "node"
    executable = bundle / "Contents" / "MacOS" / "HiddenOasisTraining"
    for path in (backend, frontend / "server.js", frontend / ".next" / "static", node, executable):
        assert path.exists(), f"Missing bundled executable or asset: {path}"

    with tempfile.TemporaryDirectory(prefix="hidden-oasis-mac-test-") as temp:
        home = Path(temp) / "home"
        home.mkdir()
        state = home / "Library" / "Application Support" / "HiddenOasis" / "OperationsTraining"
        for part in ("private", "data", "uploads"):
            (state / part).mkdir(parents=True)
        db = (state / "data" / "operations_training_demo_macdesktop.sqlite").resolve()
        env = {
            "HOME": str(home), "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
            "TMPDIR": "/tmp", "LANG": "en_US.UTF-8",
            "ENVIRONMENT": "local",
            "ALLOW_DEMO_SEED": "false",
            "ALLOW_DEFAULT_ADMIN_BOOTSTRAP": "false",
            "TRAINING_STATE_DIR": str(state),
            "DATABASE_URL": "sqlite:///" + str(db),
            "UPLOAD_DIR": str(state / "uploads"),
            "SESSION_SECRET": "ci-test-mac-native-training-session-secret-not-production-abcde-1234",
            "INTEGRATION_API_KEY": "ci-test-mac-native-training-key-not-production-abcde-1234",
            "ALLOWED_HOSTS": "127.0.0.1,localhost",
            "ALLOWED_ORIGINS": "http://127.0.0.1:3401",
            "FORCE_HTTPS": "false", "EXPOSE_API_DOCS": "false",
            "TRUST_PROXY_HEADERS": "false",
            "HOSTNAME": "127.0.0.1", "PORT": "3401", "NODE_ENV": "production",
            "NEXT_PUBLIC_TRAINING_MODE": "true", "NEXT_TELEMETRY_DISABLED": "1",
        }
        try:
            # Failure injection against the FROZEN packaged initializer, not
            # just a Python unit test: a cancelled first boot leaves a journal,
            # partial migration and private credentials that must be archived.
            (state / "data" / ".first_launch_pending").write_text(
                "HIDDEN_OASIS_FICTIONAL_TRAINING_FIRST_LAUNCH_V1\n",
                encoding="utf-8",
            )
            with sqlite3.connect(db) as interrupted:
                interrupted.execute("CREATE TABLE interrupted_migration (value TEXT)")
                interrupted.execute("INSERT INTO interrupted_migration VALUES ('keep me')")
            interrupted.close()
            accounts_dir = state / "private" / "accounts"
            accounts_dir.mkdir(parents=True)
            (accounts_dir / "PRIVATE_training_accounts.json").write_text(
                '{"interrupted":true}', encoding="utf-8"
            )
            for i in range(2):
                subprocess.run([str(backend), "init"], env=env, cwd=backend.parent, check=True, timeout=80)
                if i == 0:
                    backups = list((state / "recovery").glob(
                        "*/data/operations_training_demo_macdesktop.sqlite"
                    ))
                    assert len(backups) == 1, "Packaged recovery must retain the prior SQLite file"
                    with sqlite3.connect(backups[0]) as interrupted:
                        assert interrupted.execute(
                            "SELECT value FROM interrupted_migration"
                        ).fetchone()[0] == "keep me"
                    interrupted.close()
                    assert list((state / "recovery").glob(
                        "*/private/accounts/PRIVATE_training_accounts.json"
                    )), "Private interrupted roster was not preserved"
                    assert not (state / "data" / ".first_launch_pending").exists()
                
                tables_added_after_0016 = (
                    "pool_admission_events",
                    "pool_admission_windows",
                    "reception_cash_observations",
                    "reception_cash_custody",
                    "reception_work_sessions",
                    "owner_notice_recipients",
                    "owner_notices",
                    "room_usage_revisions",
                    "room_usage_drafts",
                    "staff_supply_purchases",
                    "delivery_receiver_grant_audit",
                    "delivery_receiver_grants",
                )
                with sqlite3.connect(db) as conn:
                    count = conn.execute(
                        "SELECT COUNT(*) FROM notifications WHERE kind='training_practice_read'"
                    ).fetchone()[0]
                    assert count == 44, f"Each of the 22 fictional roles needs two visible notices: {count}"
                    if i == 0:
                        # Simulate an existing installed training DB with a
                        # missing sample. Initialization must repair it without
                        # resetting user data or credentials.
                        conn.execute(
                            "DELETE FROM notifications WHERE id=(SELECT MIN(id) FROM notifications WHERE kind='training_practice_read')"
                        )
                        # Reproduce the installed 0016 schema, which does not yet
                        # have the password-change column. Restart must validate
                        # the old identities before migrating without resetting data.
                        before_upgrade = conn.execute("SELECT email, password_hash FROM users ORDER BY email").fetchall()
                        installed_head=conn.execute("SELECT version_num FROM alembic_version").fetchone()[0]
                        assert installed_head != '0016_staff_guide' and installed_head != '0017_password_change_required'
                        for new_table in tables_added_after_0016:
                            assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(new_table,)).fetchone(), new_table
                            conn.execute(f'DROP TABLE {new_table}')
                        conn.execute("ALTER TABLE users DROP COLUMN must_change_password")
                        conn.execute("UPDATE alembic_version SET version_num='0016_staff_guide'")
                        conn.commit()
                    else:
                        assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == installed_head
                        for new_table in tables_added_after_0016:
                            assert conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",(new_table,)).fetchone(), new_table
                        assert conn.execute("SELECT email, password_hash FROM users ORDER BY email").fetchall() == before_upgrade
            roster = json.loads((state / "private" / "accounts" / "PRIVATE_training_accounts.json").read_text())
            assert len(roster["accounts"]) == 22
            guide = state / "private" / "accounts" / "PRIVATE_TRAINER_ACCOUNTS.txt"
            assert guide.is_file(), "Trainer's human-readable accounts guide was not generated"
            assert guide.stat().st_mode & 0o077 == 0, "Trainer guide must be private (0600)"
            guide_text = guide.read_text(encoding="utf-8")
            assert "TRAINER ONLY" in guide_text and "=== FRONT DESK ===" in guide_text
            for account in roster["accounts"]:
                assert account["email"] in guide_text
                assert account["password"] in guide_text
            assert db.is_file()

            with (Path(temp) / "api.log").open("w+") as alog, (Path(temp) / "ui.log").open("w+") as ulog:
                api = subprocess.Popen([str(backend), "serve"], env=env, cwd=backend.parent,
                                       stdout=alog, stderr=subprocess.STDOUT)
                ui = subprocess.Popen([str(node), "server.js"], env=env, cwd=frontend,
                                      stdout=ulog, stderr=subprocess.STDOUT)
                try:
                    wait_ready("http://127.0.0.1:8401/api/readyz")
                    wait_ready("http://127.0.0.1:3401/api/readyz")
                    with urllib.request.urlopen("http://127.0.0.1:3401/login", timeout=10) as response:
                        assert "TRAINING ONLY" in response.read().decode(), "Training-only banner missing"
                    for email, role in (
                        ("manager@training.invalid", "manager"),
                        ("reception-am@training.invalid", "staff"),
                    ):
                        account = next(row for row in roster["accounts"] if row["email"] == email)
                        result = login("http://127.0.0.1:3401", email, account["password"])
                        assert result["role"] == role, (email, result.get("role"))
                    exercise_real_local_workflows("http://127.0.0.1:3401", roster)
                    before_copy_cookie=exercise_complete_training_copy("http://127.0.0.1:3401", roster)
                    print("PASS: native Mac app bundle, synthetic SQLite + 22 demo accounts, real manager/staff logins")
                finally:
                    for p in (ui, api):
                        if p.poll() is None:
                            p.terminate()
                            try: p.wait(timeout=8)
                            except subprocess.TimeoutExpired: p.kill()
                    alog.flush()
                    ulog.flush()
            subprocess.run([str(backend), "init"], env=env, cwd=backend.parent, check=True, timeout=80)
            verify_restored_training_copy(state, db.name)
            with (Path(temp)/'restored-api.log').open('w') as restored_log:
                restored_api=subprocess.Popen([str(backend),'serve'],env=env,cwd=backend.parent,stdout=restored_log,stderr=subprocess.STDOUT)
                try:
                    wait_ready('http://127.0.0.1:8401/api/readyz')
                    verify_restored_training_sign_in('http://127.0.0.1:8401',roster,before_copy_cookie)
                finally:
                    restored_api.terminate()
                    try:restored_api.wait(timeout=8)
                    except subprocess.TimeoutExpired:restored_api.kill()
        except Exception:
            for name in ("api.log", "ui.log"):
                logfile = Path(temp) / name
                if logfile.exists():
                    print("=== " + name + " ===", file=sys.stderr)
                    print(logfile.read_text(errors="replace")[-9000:], file=sys.stderr)
            raise


if __name__ == "__main__":
    main()
