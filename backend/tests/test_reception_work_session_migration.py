"""Exercise the actual migration, one-open-session constraint and audit-safe downgrade."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_reception_work_session_migration_protects_history_and_open_uniqueness():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0023_reception_work_sessions.py"
    spec = importlib.util.spec_from_file_location("work_sessions_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.context = type("Online", (), {"is_offline_mode": staticmethod(lambda: False)})
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as c:
        for table in ("users", "departments", "shift_notes"):
            c.execute(sa.text(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY)"))
        module.op = Operations(MigrationContext.configure(c))
        module.upgrade()
        insert = sa.text(
            "INSERT INTO reception_work_sessions "
            "(user_id, employee_name, department_id, start_request_id, started_at) "
            "VALUES (1,'Fictional',2,:request,'2026-12-26 00:00:00')"
        )
        c.execute(insert, {"request": "key-1"})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(insert, {"request": "key-2"})
        c.execute(sa.text("UPDATE reception_work_sessions SET ended_at='2026-12-26 08:00:00'"))
        c.execute(insert, {"request": "key-2"})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(insert, {"request": "key-1"})
        with pytest.raises(RuntimeError, match="history exists"):
            module.downgrade()
        assert c.scalar(sa.text("SELECT count(*) FROM reception_work_sessions")) == 2
        c.execute(sa.text("DELETE FROM reception_work_sessions"))
        module.downgrade()
        assert "reception_work_sessions" not in sa.inspect(c).get_table_names()
    engine.dispose()
