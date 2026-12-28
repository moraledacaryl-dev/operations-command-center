"""Migration preserves immutable pool history and globally unique retry identities."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_pool_migration_rejects_duplicate_event_and_refuses_history_downgrade():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0025_pool_admission_counts.py"
    spec = importlib.util.spec_from_file_location("pool_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.context = type("Online", (), {"is_offline_mode": staticmethod(lambda: False)})
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as c:
        for table in ("users", "reception_work_sessions"):
            c.execute(sa.text(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY)"))
        module.op = Operations(MigrationContext.configure(c))
        module.upgrade()
        c.execute(sa.text("INSERT INTO pool_admission_windows (key,business_date,starts_at,ends_at,submit_until,security_revision,reception_revision) VALUES ('w','2026-12-28','2026-12-28 00:00:00','2026-12-28 12:00:00','2026-12-28 13:00:00',1,1)"))
        event = sa.text("INSERT INTO pool_admission_events (window_key,side,revision,request_id,actor_user_id,actor_staff_id,actor_name,action,category,delta,reason,recorded_at) VALUES ('w',:side,:revision,:request,1,'101','Fictional',:action,:category,:delta,'','2026-12-28 01:00:00')")
        parameters = {"side":"security","revision":1,"request":"uuid-1","action":"change","category":"chargeable_adult","delta":1}
        c.execute(event, parameters)
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(event, {**parameters,"side":"reception","revision":1})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(event, {**parameters,"request":"uuid-2"})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(event, {**parameters,"revision":2,"request":"uuid-3","delta":0})
        c.execute(event, {**parameters,"side":"reception","request":"uuid-4"})
        with pytest.raises(RuntimeError, match="history exists"):
            module.downgrade()
        assert c.scalar(sa.text("SELECT count(*) FROM pool_admission_events")) == 2
        c.execute(sa.text("DELETE FROM pool_admission_events"))
        c.execute(sa.text("DELETE FROM pool_admission_windows"))
        module.downgrade()
        assert not {"pool_admission_events", "pool_admission_windows"} & set(sa.inspect(c).get_table_names())
    engine.dispose()
