"""No actual user or business data: test role group wrapper with fake sessions."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from starlette.applications import Starlette
from starlette.testclient import TestClient
from starlette.responses import JSONResponse
from starlette.routing import Route
from training_role_group import TrainingRoleGroupGate

async def login(request):
    role=(await request.json())["role"]
    response=JSONResponse({"role":role})
    response.set_cookie("fictional_session",role)
    return response

async def current(request):
    return JSONResponse({"fictional":True})


def run():
    app=Starlette(routes=[Route("/api/auth/login",login,methods=["POST"]),Route("/api/auth/me",current)])
    with TemporaryDirectory() as tmp:
        root=Path(tmp)
        folder=root/"approved-media"
        folder.mkdir()
        marker=folder/"role-package.json"
        gate=TrainingRoleGroupGate(app,root,lambda h:h.get("authorization"))
        with TestClient(gate) as client:
            assert client.post("/api/auth/login",json={"role":"owner"}).status_code==200
            marker.write_text(json.dumps({"group":"staff"}))
            bad=client.post("/api/auth/login",json={"role":"manager"})
            assert bad.status_code==403 and "set-cookie" not in bad.headers
            assert client.post("/api/auth/login",json={"role":"owner"}).status_code==403
            assert client.post("/api/auth/login",json={"role":"staff"}).status_code==200
            assert client.get("/api/auth/me",headers={"authorization":"owner"}).status_code==403
            assert client.get("/api/auth/me",headers={"authorization":"staff"}).status_code==200
        marker.write_text(json.dumps({"group":"manager"}))
        with TestClient(TrainingRoleGroupGate(app,root,lambda h:h.get("authorization"))) as client:
            assert client.post("/api/auth/login",json={"role":"manager"}).status_code==200
            assert client.post("/api/auth/login",json={"role":"lead"}).status_code==200
            assert client.post("/api/auth/login",json={"role":"supervisor"}).status_code==200
            assert client.post("/api/auth/login",json={"role":"owner"}).status_code==403
            assert client.post("/api/auth/login",json={"role":"admin"}).status_code==403
            assert client.post("/api/auth/login",json={"role":"staff"}).status_code==403
            marker.write_text(json.dumps({"group":"staff"}))
            assert client.post("/api/auth/login",json={"role":"staff"}).status_code==403
    print("PASS: staff/manager role gate, original auth response, cookie denial, old identity restriction and blocked group switch")

if __name__=="__main__":run()
