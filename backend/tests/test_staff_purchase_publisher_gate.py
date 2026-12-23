import importlib.util
import json
import os
from pathlib import Path

path=Path(__file__).resolve().parents[1]/"scripts"/"run_staff_purchase_publisher.py"
spec=importlib.util.spec_from_file_location("publisher_gate",path)
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)

def test_release_marker_scope_and_loopback_gate(tmp_path,monkeypatch):
    ops=tmp_path/"operations";acct=tmp_path/"accounting";ops.mkdir();acct.mkdir()
    osha="a"*40;asha="b"*40
    (ops/osha).mkdir();(acct/asha).mkdir()
    current=tmp_path/"ops-current";accounting=tmp_path/"accounting-current";current.symlink_to(ops/osha);accounting.symlink_to(acct/asha)
    marker=tmp_path/"enabled"
    def authorized():return m.authorized(marker,current,accounting,ops,acct,os.geteuid())
    assert not authorized()
    marker.write_text(json.dumps({"operations_sha":osha,"accounting_sha":asha}));marker.chmod(0o644)
    monkeypatch.setenv("ACCOUNTING_STAFF_PURCHASE_URL","http://127.0.0.1:8000")
    monkeypatch.setenv("ACCOUNTING_STAFF_PURCHASE_KEY","synthetic-dedicated-test-key-for-staff-purchases")
    assert authorized()
    monkeypatch.setenv("OPERATIONS_DELIVERY_COMMAND_KEY",os.environ["ACCOUNTING_STAFF_PURCHASE_KEY"])
    assert not authorized()
    monkeypatch.delenv("OPERATIONS_DELIVERY_COMMAND_KEY")
    monkeypatch.setenv("ACCOUNTING_STAFF_PURCHASE_URL","https://unverified.invalid")
    assert not authorized()
    monkeypatch.setenv("ACCOUNTING_STAFF_PURCHASE_URL","http://127.0.0.1:8000")
    marker.chmod(0o666);assert not authorized();marker.chmod(0o644)
    current.unlink();(ops/("c"*40)).mkdir();current.symlink_to(ops/("c"*40))
    assert not authorized()
