"""Group gate around the Windows-only fictional training API, never production."""
import json
import os
from pathlib import Path
from starlette.responses import JSONResponse

GROUPS = {"staff": {"staff"}, "manager": {"manager", "supervisor", "lead"}}


def read_group(state: Path):
    marker = state / "approved-media" / "role-package.json"
    requested = os.environ.get("HO_TRAINING_ROLE_GROUP")
    if marker.parent.is_symlink() or marker.is_symlink():
        return "blocked"
    if not marker.exists():
        return "blocked" if requested else None
    try:
        obj = json.loads(marker.read_text(encoding="utf-8"))
        group = obj["group"]
        if obj != {"group": group} or group not in GROUPS or (requested and requested != group):
            return "blocked"
        return group
    except (OSError, KeyError, TypeError, ValueError):
        return "blocked"


class TrainingRoleGroupGate:
    def __init__(self, app, state, current_user_role):
        self.app = app
        self.state = state
        self.current_user_role = current_user_role
        self.startup_group = read_group(state)

    def current_group(self):
        group = read_group(self.state)
        if self.startup_group is not None and group != self.startup_group:
            return "blocked"
        return group

    async def __call__(self, scope, receive, send):
        group = self.current_group()
        if scope.get("type") != "http" or group is None:
            await self.app(scope, receive, send)
            return
        allowed = GROUPS.get(group, set())
        path = scope.get("path", "")
        method = scope.get("method", "").upper()

        async def reject():
            await JSONResponse(status_code=403, content={"detail": "Use a practice account assigned to this training package."},
                               headers={"Cache-Control":"no-store"})(scope, receive, send)

        if path == "/api/auth/login" and method == "POST":
            buffered = []
            async def capture(message):
                buffered.append(message)
            # Authenticate through the original API. A wrong-role success is
            # never delivered to the browser (including any session cookie).
            await self.app(scope, receive, capture)
            status = next((m["status"] for m in buffered if m.get("type")=="http.response.start"), 500)
            if 200 <= status < 300:
                try:
                    body = b"".join(m.get("body", b"") for m in buffered if m.get("type")=="http.response.body")
                    role = str(json.loads(body).get("role", "")).strip().lower()
                except (TypeError, ValueError, AttributeError):
                    role = ""
                if role not in allowed:
                    await reject()
                    return
            for message in buffered:
                await send(message)
            return
        if path.startswith("/api/") and path != "/api/auth/logout":
            headers = {key.decode("latin-1").lower(): value.decode("latin-1") for key,value in scope.get("headers",[])}
            # Only verified existing auth claims are used; the regular API
            # continues to validate sessions and all its existing permissions.
            role = self.current_user_role(headers)
            if role is not None and role not in allowed:
                await reject()
                return
        await self.app(scope, receive, send)
