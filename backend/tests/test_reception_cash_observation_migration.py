"""The actual migration enforces exclusive drawers and preserves observation history."""
import importlib.util
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


def test_migration_protects_observations_and_drawer_custody():
    path = Path(__file__).resolve().parents[1] / "alembic/versions/0024_reception_cash_observation.py"
    spec = importlib.util.spec_from_file_location("cash_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.context = type("Online", (), {"is_offline_mode": staticmethod(lambda: False)})
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as c:
        for table in ("users", "reception_work_sessions"):
            c.execute(sa.text(f"CREATE TABLE {table}(id INTEGER PRIMARY KEY)"))
        module.op = Operations(MigrationContext.configure(c))
        module.upgrade()
        claim = sa.text("INSERT INTO reception_cash_custody (session_id,drawer_code,drawer_label,user_id,employee_name,staff_source_id,claimed_at) VALUES (:session,'DRAWER','Drawer',1,'Fictional','1001','2026-12-26 00:00:00')")
        c.execute(claim, {"session": 1})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(claim, {"session": 2})
        observation = sa.text("INSERT INTO reception_cash_observations (custody_id,kind,request_id,payload_sha256,amount_centavos,currency,property_day,recorded_at) VALUES (1,:kind,:request,'sha',:cents,'PHP','2026-12-26','2026-12-26 00:00:00')")
        c.execute(observation, {"kind":"opening", "request":"r1", "cents":0})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(observation, {"kind":"opening", "request":"r2", "cents":0})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(observation, {"kind":"closing", "request":"r2", "cents":-1})
        with pytest.raises(sa.exc.IntegrityError):
            c.execute(observation, {"kind":"closing", "request":"r1", "cents":0})
        c.execute(observation, {"kind":"closing", "request":"r2", "cents":100})
        c.execute(sa.text("UPDATE reception_cash_custody SET released_at='2026-12-26 01:00:00'"))
        c.execute(claim, {"session":2})
        with pytest.raises(RuntimeError, match="history exists"):
            module.downgrade()
        assert c.scalar(sa.text("SELECT count(*) FROM reception_cash_observations")) == 2
        c.execute(sa.text("DELETE FROM reception_cash_observations"))
        c.execute(sa.text("DELETE FROM reception_cash_custody"))
        module.downgrade()
        assert "reception_cash_observations" not in sa.inspect(c).get_table_names()
        assert "reception_cash_custody" not in sa.inspect(c).get_table_names()
    engine.dispose()
