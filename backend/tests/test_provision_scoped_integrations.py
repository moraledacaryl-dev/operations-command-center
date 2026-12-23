"""All tests use synthetic local fixtures, never production env files."""
import importlib.util
import json
import os
from pathlib import Path
import secrets
import stat
import subprocess
import sys
import pytest

source=Path(__file__).resolve().parents[2]/"scripts"/"provision_scoped_integrations.py"
spec=importlib.util.spec_from_file_location("scoped_provision",source)
m=importlib.util.module_from_spec(spec);sys.modules[spec.name]=m;spec.loader.exec_module(m)

@pytest.fixture()
def setup(tmp_path):
    env=tmp_path/"env";env.mkdir(mode=0o700)
    backup_parent=tmp_path/"backups";backup_parent.mkdir(mode=0o700)
    lock=tmp_path/"locks";lock.mkdir(mode=0o700)
    envs={a:env/(a+".env") for a in m.SERVICES}
    original=b"# existing\nGENERIC_SECRET=synthetic-existing-generic-value-for-testing-only\nUNRELATED=keep\n"
    for path in envs.values():path.write_bytes(original);path.chmod(0o600)
    return m.Paths(envs,{a:tmp_path/a for a in m.SERVICES},backup_parent/"scoped",tuple(lock/(a+".lock") for a in m.SERVICES),os.geteuid()),original

def invoke(paths,apply=False,guard=True):
    return m.run(paths,{},source,apply,guard=lambda *_:guard)

def values(paths):return {a:m.parse_env(p.read_bytes()) for a,p in paths.envs.items()}

def assert_no_secrets_in_output(result,vals):
    rendered=json.dumps(result)
    assert all(v not in rendered for app in vals.values() for k,v in app.items() if k.endswith("_KEY") and len(v)>=32)
    assert all(isinstance(v,bool) for v in result.values())

def test_check_apply_retry_and_private_backup(setup,capsys):
    paths,original=setup
    before=invoke(paths);assert before["secure_and_nonconflicting"] and not before["configured"]
    assert not paths.backup.exists() and all(p.read_bytes()==original for p in paths.envs.values())
    applied=invoke(paths,True);assert applied["configured"] and applied["applied"]
    vals=values(paths);assert_no_secrets_in_output(applied,vals)
    unique=[]
    for name,apps in m.PAIRS.values():
        a,b=apps;assert vals[a][name]==vals[b][name];assert len(vals[a][name])>=32
        unique.append(vals[a][name])
    assert len(set(unique))==len(unique)
    for (app,name),url in m.URLS.items():assert vals[app][name]==url
    for file in paths.envs.values():assert file.read_bytes().startswith(original);assert stat.S_IMODE(file.stat().st_mode)==0o600
    backup=next(paths.backup.iterdir());assert stat.S_IMODE(backup.stat().st_mode)==0o700
    assert all(f.read_bytes()==original and stat.S_IMODE(f.stat().st_mode)==0o600 for f in backup.iterdir())
    st={app:p.stat().st_mtime_ns for app,p in paths.envs.items()}
    repeat=invoke(paths,True);assert repeat["configured"] and not repeat["applied"]
    assert {app:p.stat().st_mtime_ns for app,p in paths.envs.items()}==st
    assert len(list(paths.backup.iterdir()))==1
    assert_no_secrets_in_output(invoke(paths),vals)
    assert capsys.readouterr().out=="" and capsys.readouterr().err==""

def append(paths,app,name,value):
    with paths.envs[app].open("a") as f:f.write(f"{name}={value}\n")

def test_existing_single_peer_is_reused_and_conflict_aborts(setup):
    paths,_=setup
    name,apps=m.PAIRS["delivery_commands"];secret=secrets.token_urlsafe(48)
    append(paths,apps[0],name,secret)
    assert invoke(paths,True)["configured"]
    assert values(paths)[apps[1]][name]==secret
    # Distinct existing mismatched peers: no other env replacement or backup.
    before={a:p.read_bytes() for a,p in paths.envs.items()}
    other=secrets.token_urlsafe(48)
    changed=before[apps[1]].replace(secret.encode(),other.encode())
    paths.envs[apps[1]].write_bytes(changed)
    snapshot={a:p.read_bytes() for a,p in paths.envs.items()}
    backups=len(list(paths.backup.iterdir()))
    assert not invoke(paths,True)["configured"]
    assert snapshot=={a:p.read_bytes() for a,p in paths.envs.items()}
    assert len(list(paths.backup.iterdir()))==backups

@pytest.mark.parametrize("failure",["url","reuse","duplicate","insecure","symlink","stale","blank","wrong_service"])
def test_no_writes_for_unsafe_configuration(setup,tmp_path,failure):
    paths,_=setup
    name,apps=m.PAIRS["room_usage"]
    if failure=="url":append(paths,"operations","ROOM_USAGE_INVENTORY_URL","https://unverified.invalid")
    if failure=="reuse":
        secret=secrets.token_urlsafe(48);append(paths,apps[0],name,secret);append(paths,"inventory","UNRELATED_KEY",secret)
    if failure=="duplicate":append(paths,"operations",name,secrets.token_urlsafe(48));append(paths,"operations",name,secrets.token_urlsafe(48))
    if failure=="insecure":paths.envs["operations"].chmod(0o644)
    if failure=="symlink":
        other=tmp_path/"other.env";other.write_text("PRIVATE=must-not-edit\n");paths.envs["operations"].unlink();paths.envs["operations"].symlink_to(other)
    if failure=="blank":append(paths,"operations",name,"")
    if failure=="wrong_service":append(paths,"accounting",name,secrets.token_urlsafe(48))
    snapshot={a:p.read_bytes() for a,p in paths.envs.items()}
    result=invoke(paths,True,guard=failure!="stale")
    assert not result["configured"] and not result["applied"]
    assert snapshot=={a:p.read_bytes() for a,p in paths.envs.items()} and not paths.backup.exists()

def test_partial_file_replacement_recovers_same_generated_values(setup,monkeypatch):
    paths,original=setup
    actual=m.replace_env
    calls=[]
    def fail_second(*args):
        calls.append(args[0])
        if len(calls)==2:raise OSError("synthetic file failure")
        actual(*args)
    monkeypatch.setattr(m,"replace_env",fail_second)
    interrupted=invoke(paths,True);assert interrupted["partial_retry_required"] and not interrupted["configured"]
    partial=values(paths)
    assert any(k.endswith("_KEY") for k in partial["operations"])
    assert paths.envs["inventory"].read_bytes()==original
    monkeypatch.setattr(m,"replace_env",actual)
    assert invoke(paths,True)["configured"]
    repaired=values(paths)
    assert all(repaired["operations"][k]==v for k,v in partial["operations"].items())
    for name,apps in m.PAIRS.values():assert repaired[apps[0]][name]==repaired[apps[1]][name]

def git(path,*args):
    return subprocess.check_output(["git","-C",str(path),*args],stderr=subprocess.DEVNULL).decode().strip()

def test_source_guard_matches_exact_remote_main_contract_and_helper(setup):
    paths,_=setup;expected={}
    for app,repo in paths.sources.items():
        repo.mkdir();git(repo,"init","-b","main");git(repo,"config","user.name","Synthetic Test");git(repo,"config","user.email","synthetic@example.invalid")
        for relative,required in m.CONTRACTS[app].items():
            path=repo/relative;path.parent.mkdir(parents=True,exist_ok=True);path.write_text("\n".join(required))
        if app=="operations":
            target=repo/"scripts/provision_scoped_integrations.py";target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(source.read_bytes())
        git(repo,"add",".");git(repo,"commit","-m","Synthetic authorized commit");git(repo,"remote","add","origin",str(repo))
        expected[app]=git(repo,"rev-parse","HEAD")
    assert m.source_guard(paths,expected,source)
    stale=dict(expected);stale["inventory"]="0"*40
    assert not m.source_guard(paths,stale,source)
    repo=paths.sources["operations"];git(repo,"commit","--allow-empty","-m","New main")
    assert not m.source_guard(paths,expected,source)

def test_prepared_accounting_release_hash_guard(setup,tmp_path):
    from dataclasses import replace
    import hashlib
    paths,original=setup;release_root=tmp_path/"releases";release_root.mkdir()
    paths=replace(paths,accounting_releases=release_root)
    expected={app:"a"*40 for app in m.SERVICES}
    target=release_root/expected["accounting"];target.mkdir()
    manifest=target/".release-manifest"
    manifest.write_text("backend_env_sha256="+hashlib.sha256(original).hexdigest()+"\n")
    # A matching old hash still must not be invalidated by adding the absent key.
    result=m.run(paths,expected,source,True,guard=lambda *_:True)
    assert not result["accounting_release_safe"] and not result["configured"]
    assert all(p.read_bytes()==original for p in paths.envs.values())
    # Simulate provision before release prep; prepared target with correct new hash is accepted.
    manifest.unlink();target.rmdir()
    assert m.run(paths,expected,source,True,guard=lambda *_:True)["configured"]
    target.mkdir()
    manifest.write_text("backend_env_sha256="+hashlib.sha256(paths.envs["accounting"].read_bytes()).hexdigest()+"\n")
    assert m.run(paths,expected,source,False,guard=lambda *_:True)["configured"]
    manifest.write_text("backend_env_sha256="+("0"*64)+"\n")
    result=m.run(paths,expected,source,True,guard=lambda *_:True)
    assert not result["accounting_release_safe"] and not result["configured"]
