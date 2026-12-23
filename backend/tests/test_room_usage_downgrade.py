import importlib.util
from pathlib import Path
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

def run_migration(connection,filename):
    path=Path(__file__).resolve().parent.parent/"alembic"/"versions"/filename
    spec=importlib.util.spec_from_file_location(filename,path);module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.context=type("Online",(),{"is_offline_mode":staticmethod(lambda:False)})
    module.op=Operations(MigrationContext.configure(connection))
    return module

def test_room_usage_downgrade_refuses_draft_and_revision_history_and_empty_succeeds():
    engine=sa.create_engine("sqlite:///:memory:")
    with engine.begin() as c:
        c.execute(sa.text("CREATE TABLE room_turnovers(id INTEGER PRIMARY KEY)"));c.execute(sa.text("CREATE TABLE users(id INTEGER PRIMARY KEY)"))
        initial=run_migration(c,"0020_room_usage.py");initial.upgrade()
        revision=run_migration(c,"0021_room_usage_revision.py");revision.upgrade()
        c.execute(sa.text("INSERT INTO room_usage_drafts(turnover_id,submitted_by_id,submitted_by_name,lines_json,status,created_at,updated_at,configuration_revision) VALUES (1,2,'Cleaner','[]','Posted',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP,1)"))
        with pytest.raises(RuntimeError,match="audit metadata"):revision.downgrade()
        assert c.scalar(sa.text("SELECT configuration_revision FROM room_usage_drafts"))==1
        c.execute(sa.text("INSERT INTO room_usage_revisions(turnover_id,revision,mode,reason,configuration_revision,submitted_by_id,submitted_by_name,lines_json,status,created_at,updated_at) VALUES (1,2,'additional','Actual usage',1,2,'Cleaner','[]','Posted',CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)"))
        with pytest.raises(RuntimeError,match="room_usage_revisions"):revision.downgrade()
        assert c.scalar(sa.text("SELECT count(*) FROM room_usage_revisions"))==1
        c.execute(sa.text("DELETE FROM room_usage_revisions"));c.execute(sa.text("UPDATE room_usage_drafts SET configuration_revision=NULL"))
        revision.downgrade()
        with pytest.raises(RuntimeError,match="room_usage_drafts"):initial.downgrade()
        assert c.scalar(sa.text("SELECT count(*) FROM room_usage_drafts"))==1
        c.execute(sa.text("DELETE FROM room_usage_drafts"));initial.downgrade()
        assert "room_usage_drafts" not in sa.inspect(c).get_table_names()
