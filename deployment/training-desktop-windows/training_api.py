"""Windows offline training backend shipped as a frozen PyInstaller application.

Commands:
    training-api.exe init     -> migrate a new private, fictional-only SQLite DB
    training-api.exe serve    -> localhost API only

All configuration is injected by the Windows controller; never reads production env.
"""
from __future__ import annotations
import importlib.util
import os
from pathlib import Path
import sys


def abort(message: str) -> None:
    raise SystemExit("TRAINING REFUSED: " + message)


def resources() -> Path:
    if not getattr(sys, "frozen", False):
        return Path(__file__).resolve().parents[2] / "backend"
    return Path(sys._MEIPASS)  # type: ignore[attr-defined]


def validate() -> tuple[Path, Path]:
    if os.name != "nt":
        abort("Windows-only distribution")
    if os.environ.get("ENVIRONMENT") != "local":
        abort("Environment must be local")
    if os.environ.get("ALLOW_DEMO_SEED") != "false":
        abort("Default local demos must be disabled")
    if os.environ.get("ALLOW_DEFAULT_ADMIN_BOOTSTRAP") != "false":
        abort("Default bootstrap must be disabled")
    db = os.environ.get("DATABASE_URL", "")
    if not db.startswith("sqlite:///") or not db[10:].startswith(("C:/", "D:/", "E:/")):
        abort("Training database must use a Windows absolute SQLite path")
    path = Path(db[len("sqlite:///"):])
    if not path.is_absolute() or not path.name.startswith("operations_training_demo_") or path.suffix != ".sqlite":
        abort("Unexpected training DB path")
    state = Path(os.environ.get("TRAINING_STATE_DIR", "")).resolve()
    if not state.is_absolute() or not (state / "data") == path.parent:
        abort("Database must be inside the private desktop-training data directory")
    if not (state / "private").is_dir():
        abort("Training private account directory missing")
    return path, state


def refresh_fictional_notices(path: Path, state: Path, *, validate_only: bool = False) -> None:
    # Do not reset already-created desktop training accounts or history.
    script = resources() / "scripts" / "seed_training_demo.py"
    spec = importlib.util.spec_from_file_location("training_windows_notice_upgrade", str(script))
    if not spec or not spec.loader:
        abort("Packaged training data maintenance script missing")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    count = module.ensure_notification_practice_data(path, state, validate_only=validate_only)
    if validate_only:
        return
    # Preserve older accounts and saved work; only append missing fictional drills
    # after the private DB backup and schema upgrade have completed.
    missions_added = module.ensure_training_mission_data(path, state)
    module.ensure_private_trainer_guide(state / "private" / "accounts")
    print(f"PASS: fictional notices ({count} new) and verified practice missions ({missions_added} new/updated)")


def _first_launch():
    script = resources() / "scripts" / "training_first_launch.py"
    spec = importlib.util.spec_from_file_location("isolated_training_first_launch", str(script))
    if not spec or not spec.loader:
        abort("Packaged first-launch recovery module missing")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def init() -> None:
    path, state = validate()
    from app.training_transfer import apply_pending_copy
    apply_pending_copy(state, path)
    marker = state / "data" / ".initialized"
    roster = state / "private" / "accounts" / "PRIVATE_training_accounts.json"
    first_launch = _first_launch()
    if marker.exists():
        first_launch.tidy_completed_launch(state)
        if not path.is_file() or not roster.is_file():
            abort("Incomplete initialized training database; do not clear manually")
        refresh_fictional_notices(path, state, validate_only=True)
        first_launch.upgrade_existing_training_database(state, path, resources())
        refresh_fictional_notices(path, state)
        print("PASS: existing fictional training data preserved")
        return
    # Recovery is allowed only with an interrupted first-launch journal.
    # Preserve all partial fictional data privately before a clean retry.
    first_launch.prepare_first_launch(state, path)
    if path.exists() or roster.exists():
        abort("Pre-existing incomplete DB or credentials; no changes made")
    from alembic import command
    from alembic.config import Config
    root = resources()
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "alembic"))
    command.upgrade(cfg, "head")
    target = root / "scripts" / "seed_training_demo.py"
    spec = importlib.util.spec_from_file_location("training_seed_frozen", str(target))
    if not spec or not spec.loader:
        abort("Packaged training seed script absent")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.guard()
    module.seed(path, state / "private" / "accounts")
    if not roster.is_file():
        abort("Credentials were not created")
    first_launch.mark_initialized(state, "SYNTHETIC_DESKTOP_TRAINING_ONLY\n")
    refresh_fictional_notices(path, state)
    print("PASS: independently generated, isolated fictional training data")


def serve() -> None:
    print("TRAINING API: validating local fictional database", flush=True)
    path, state = validate()
    if not (state / "data" / ".initialized").is_file() or not path.is_file():
        abort("Initialize fictional training data before serving")
    # Alembic's script_location is relative. Set the frozen code directory
    # as the working directory for readiness migration-head validation.
    os.chdir(resources())
    print("TRAINING API: loading command center modules", flush=True)
    from app.training_transfer import restored_session_secret
    os.environ['SESSION_SECRET']=restored_session_secret(state,os.environ.get('SESSION_SECRET',''))
    from app.main import app
    from app.authorization_freshness import _request_token, _verify_token
    from app.database import SessionLocal
    from app import models
    from training_role_group import TrainingRoleGroupGate

    def verified_role(headers):
        payload = _verify_token(_request_token(headers))
        if payload is None:
            return None
        try:
            user_id = int(payload.get("sub", 0))
        except (ValueError, TypeError):
            return "blocked"
        with SessionLocal() as db:
            user = db.get(models.User, user_id)
            return str(user.role or "").strip().lower() if user and user.is_active else "blocked"

    app = TrainingRoleGroupGate(app, state, verified_role)
    print("TRAINING API: loading local ASGI server", flush=True)
    import uvicorn
    print("TRAINING API: listening on localhost:8401", flush=True)
    uvicorn.run(app, host="127.0.0.1", port=8401, workers=1, access_log=False, log_level="info")


if __name__ == "__main__":
    try:
        mode = sys.argv[1] if len(sys.argv) > 1 else ""
        if mode == "init":
            init()
        elif mode == "serve":
            serve()
        else:
            abort("Choose init or serve")
    except Exception as exc:
        import traceback
        traceback.print_exc()
        raise SystemExit(1) from exc
