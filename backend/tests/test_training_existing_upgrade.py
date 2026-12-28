"""Existing desktop training upgrades keep private accounts and practice work."""
from pathlib import Path
import json
import os
import sqlite3
from unittest.mock import patch
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from app import models, foundation_models
from app.database import Base
from alembic.config import Config
from alembic.script import ScriptDirectory
from scripts.seed_training_demo import PEOPLE, ensure_notification_practice_data
from scripts.training_first_launch import upgrade_existing_training_database
ROOT = Path(__file__).resolve().parents[1]

def current_head():
    cfg=Config(str(ROOT/'alembic.ini'));cfg.set_main_option('script_location',str(ROOT/'alembic'));return ScriptDirectory.from_config(cfg).get_current_head()


@pytest.fixture
def old_training(tmp_path, monkeypatch):
    state = tmp_path / 'training'; (state / 'data').mkdir(parents=True); (state / 'private' / 'accounts').mkdir(parents=True); (state / 'uploads').mkdir()
    db_path = state / 'data' / 'operations_training_demo_test.sqlite'
    engine = create_engine('sqlite:///' + db_path.as_posix()); Base.metadata.create_all(engine)
    legacy = {slug + '@training.invalid' for _, _, slug, _ in PEOPLE} - {'bar-lead@training.invalid', 'bartender@training.invalid'}
    Session = sessionmaker(bind=engine)
    with Session() as db:
        for email in sorted(legacy): db.add(models.User(name='Demo', email=email, role='staff', is_active=True, password_hash='unchanged-test-hash'))
        db.commit()
    with sqlite3.connect(db_path) as con:
        # create_all uses current ORM; recreate the genuinely old installed schema.
        for table in ('pool_admission_events','pool_admission_windows','reception_cash_observations','reception_cash_custody','reception_work_sessions','owner_notice_recipients','owner_notices','room_usage_revisions','room_usage_drafts','staff_supply_purchases','delivery_receiver_grant_audit','delivery_receiver_grants'):
            con.execute(f'DROP TABLE IF EXISTS {table}')
        con.execute('CREATE TABLE alembic_version (version_num VARCHAR(32))')
        con.execute("INSERT INTO alembic_version VALUES ('0014_room_stays')")
        con.execute('CREATE TABLE saved_practice (note TEXT)')
        con.execute("INSERT INTO saved_practice VALUES ('keep this')")
    (state / 'data' / '.initialized').write_text('SYNTHETIC')
    roster = state / 'private' / 'accounts' / 'PRIVATE_training_accounts.json'
    roster.write_text(json.dumps({'synthetic': True, 'accounts': [{'email': email} for email in sorted(legacy)]}))
    monkeypatch.setenv('ENVIRONMENT','local'); monkeypatch.setenv('ALLOW_DEMO_SEED','false'); monkeypatch.setenv('ALLOW_DEFAULT_ADMIN_BOOTSTRAP','false'); monkeypatch.setenv('DATABASE_URL','sqlite:///' + db_path.as_posix())
    monkeypatch.setattr('app.database.SessionLocal', Session)
    yield state, db_path, roster
    engine.dispose()


def test_legacy_accounts_are_accepted_without_adding_users(old_training):
    state, db, roster = old_training; original = roster.read_bytes()
    assert ensure_notification_practice_data(db, state, validate_only=True) == 0
    with sqlite3.connect(db) as con: assert con.execute('SELECT count(*) FROM users').fetchone()[0] == len(PEOPLE)-2
    assert roster.read_bytes() == original
    data=json.loads(original); data['accounts'].pop(); roster.write_text(json.dumps(data))
    with pytest.raises(SystemExit, match='manifest did not match'):
        ensure_notification_practice_data(db, state, validate_only=True)


def test_upgrade_takes_private_backup_and_keeps_records(old_training):
    state, db, roster = old_training; before = roster.read_bytes()
    def fake_upgrade(config, target):
        backups=list((state/'private/backups').glob('*.sqlite')); assert len(backups)==1
        with sqlite3.connect(backups[0]) as con:
            assert con.execute('SELECT note FROM saved_practice').fetchone()[0]=='keep this'
            assert con.execute('SELECT version_num FROM alembic_version').fetchone()[0]=='0014_room_stays'
        with sqlite3.connect(db) as con: con.execute("UPDATE alembic_version SET version_num=?",(current_head(),))
    with patch('alembic.command.upgrade', side_effect=fake_upgrade):
        assert upgrade_existing_training_database(state, db, ROOT)
        assert not upgrade_existing_training_database(state, db, ROOT)
    assert roster.read_bytes()==before
    with sqlite3.connect(db) as con: assert con.execute('SELECT note FROM saved_practice').fetchone()[0]=='keep this'
    backup=next((state/'private/backups').glob('*.sqlite'))
    if os.name != 'nt': assert backup.stat().st_mode & 0o077 == 0


def test_upgrade_rejects_nonlocal_database(old_training, monkeypatch):
    state, db, _ = old_training; monkeypatch.setenv('ENVIRONMENT','production')
    with pytest.raises(RuntimeError, match='isolated local training'):
        upgrade_existing_training_database(state, db, ROOT)
    assert not (state/'private/backups').exists()


def test_failed_migration_leaves_recoverable_backup(old_training):
    state, db, roster = old_training; original = roster.read_bytes()
    with patch('alembic.command.upgrade', side_effect=RuntimeError('migration failed')):
        with pytest.raises(RuntimeError, match='migration failed'):
            upgrade_existing_training_database(state, db, ROOT)
    backup=next((state/'private/backups').glob('*.sqlite'))
    with sqlite3.connect(backup) as con:
        assert con.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
        assert con.execute('SELECT note FROM saved_practice').fetchone()[0]=='keep this'
    assert roster.read_bytes()==original


def test_existing_0016_schema_validates_and_upgrades_before_loading_new_user_fields(old_training, monkeypatch):
    state, db, roster = old_training
    original_roster = roster.read_bytes()
    monkeypatch.setattr('app.database.DATABASE_URL', 'sqlite:///' + db.as_posix())
    with sqlite3.connect(db) as con:
        con.execute('ALTER TABLE users DROP COLUMN must_change_password')
        con.execute("UPDATE alembic_version SET version_num='0016_staff_guide'")
        original_users = con.execute('SELECT email, password_hash FROM users ORDER BY email').fetchall()
    # Validation is intentionally safe before the new field exists.
    assert ensure_notification_practice_data(db, state, validate_only=True) == 0
    assert upgrade_existing_training_database(state, db, ROOT)
    assert ensure_notification_practice_data(db, state) > 0
    with sqlite3.connect(db) as con:
        assert con.execute('SELECT version_num FROM alembic_version').fetchone()[0] == current_head()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='room_usage_drafts'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='room_usage_revisions'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='owner_notice_recipients'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reception_work_sessions'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reception_cash_custody'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reception_cash_observations'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pool_admission_windows'").fetchone()
        assert con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='pool_admission_events'").fetchone()
        assert con.execute('SELECT email, password_hash FROM users ORDER BY email').fetchall() == original_users
        assert con.execute('SELECT note FROM saved_practice').fetchone()[0] == 'keep this'
    assert roster.read_bytes() == original_roster


def test_upgrade_retires_only_seeded_numbered_rooms_and_keeps_history(old_training):
    state, db_path, roster = old_training
    from app.database import SessionLocal
    with SessionLocal() as db:
        old = models.RoomArea(name='Room 201', kind='room', status='active', note='Fictional training area — not real property inventory.')
        custom = models.RoomArea(name='Room 202', kind='room', status='active', note='Staff-created room')
        db.add_all([old, custom]); db.flush()
        db.add(models.GuestNote(title='Keep this practice', room_area_id=old.id, issue_type='Room', urgency='Normal', status='Open'))
        db.commit()
        old_id, custom_id = old.id, custom.id
    ensure_notification_practice_data(db_path, state, validate_only=True)
    with SessionLocal() as db:
        assert db.get(models.RoomArea, old_id).status == 'active'
    ensure_notification_practice_data(db_path, state)
    ensure_notification_practice_data(db_path, state)
    with SessionLocal() as db:
        assert db.get(models.RoomArea, old_id).status == 'inactive'
        assert db.get(models.RoomArea, custom_id).status == 'active'
        assert db.query(models.GuestNote).filter_by(title='Keep this practice', room_area_id=old_id).count() == 1
        assert db.query(models.RoomArea).filter_by(name='Solace', status='active').count() == 1
