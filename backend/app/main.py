import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.httpsredirect import HTTPSRedirectMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware

from . import integration_models  # noqa: F401 - register integration tables with SQLAlchemy
from . import staff_guide_models  # noqa: F401 - register controlled guide models
from .api_read_boundary import ApiReadBoundaryMiddleware
from .authorization_freshness import AuthorizationFreshnessMiddleware
from .csrf_protection import CsrfProtectionMiddleware
from .database import SessionLocal
from .decision_boundary import DecisionBoundaryMiddleware
from .http_protection import enforce_request_boundary, request_id
from .identity_boundary import IdentityBoundaryMiddleware
from .internal_read_boundary import InternalReadBoundaryMiddleware
from .login_rate_limit import LoginRateLimitMiddleware
from .observability import RequestObservabilityMiddleware
from .readiness import router as readiness_router
from .role_boundary import RoleBoundaryMiddleware
from .routers.api import router
from .routers.authorized_crud import router as authorized_crud_router
from .routers.integrations_v2 import router as integrations_v2_router
from .routers.housekeeping import router as housekeeping_router
from .routers.delivery_receiver_grants import router as delivery_receiver_grants_router
from .routers.project_workspace import router as project_workspace_router
from .routers.my_work import router as my_work_router
from .routers.reception import router as reception_router
from .routers.parent_resort_overview import router as parent_overview_router
from .routers.owner_notices import router as owner_notices_router
from .routers.notifications import router as notifications_router
from .routers.marketing import router as marketing_router
from .routers.bar import router as bar_router
from .routers.staff_guide import router as staff_guide_router
from .routers.marketing_assets import router as marketing_assets_router
from .routers.operational_meta import router as operational_meta_router
from .routers.observability import router as observability_router
from .routers.privacy import router as privacy_router
from .routers.app_switcher import router as app_switcher_router
from .routers.property_media import router as property_media_router
from .routers.review import router as review_router
from .routers.uploads_hardened import router as uploads_hardened_router
from .routers.workflow import router as workflow_router
from .routers.training_practice import router as training_practice_router
from .routers.training_transfer import router as training_transfer_router
from .security import load_security_settings, validate_security_settings
from .security_audit import SecurityAuditMiddleware
from .seed import backfill_local_user_passwords, ensure_bootstrap_owner, seed_if_empty
from .session_lifecycle import SessionLifecycleMiddleware
from .upload_access import UploadAccessMiddleware
from .write_contract import WriteContractMiddleware

logger = logging.getLogger(__name__)
security = load_security_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    validate_security_settings(security)
    try:
        with SessionLocal() as db:
            seed_if_empty(db)
            ensure_bootstrap_owner(db)
            backfill_local_user_passwords(db)
    except Exception:
        logger.exception("Database bootstrap unavailable during startup; readiness will remain false until dependencies recover.")
    yield


app = FastAPI(
    title="Manager Operations Command Center",
    version="3.23.0",
    lifespan=lifespan,
    docs_url="/docs" if security.expose_api_docs else None,
    redoc_url="/redoc" if security.expose_api_docs else None,
    openapi_url="/openapi.json" if security.expose_api_docs else None,
)

app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(security.allowed_hosts))
if security.force_https:
    app.add_middleware(HTTPSRedirectMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=list(security.allowed_origins),
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Integration-Api-Key", "X-Request-Id"],
    expose_headers=["Content-Disposition", "X-Request-Id"],
    max_age=600,
)
app.add_middleware(IdentityBoundaryMiddleware)
app.add_middleware(RoleBoundaryMiddleware)
app.add_middleware(DecisionBoundaryMiddleware)
app.add_middleware(UploadAccessMiddleware)
app.add_middleware(SessionLifecycleMiddleware)
app.add_middleware(LoginRateLimitMiddleware)
app.add_middleware(AuthorizationFreshnessMiddleware)
app.add_middleware(InternalReadBoundaryMiddleware)
app.add_middleware(ApiReadBoundaryMiddleware)
app.add_middleware(CsrfProtectionMiddleware)
app.add_middleware(WriteContractMiddleware)
app.add_middleware(SecurityAuditMiddleware)
app.add_middleware(RequestObservabilityMiddleware)


@app.middleware("http")
async def request_boundary(request: Request, call_next):
    correlation_id = request_id(request)
    blocked = await enforce_request_boundary(request)
    if blocked is not None:
        blocked.headers["X-Request-Id"] = correlation_id
        return blocked
    response = await call_next(request)
    response.headers["X-Request-Id"] = correlation_id
    return response


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Resource-Policy", "same-site")
    response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'; base-uri 'none'")
    if security.production:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/auth"):
        response.headers["Cache-Control"] = "no-store"
    return response


app.include_router(readiness_router)
app.include_router(project_workspace_router)
app.include_router(review_router)
app.include_router(my_work_router)
app.include_router(reception_router)
app.include_router(parent_overview_router)
app.include_router(owner_notices_router)
app.include_router(notifications_router)
app.include_router(marketing_router)
app.include_router(bar_router)
app.include_router(staff_guide_router)
app.include_router(marketing_assets_router)
app.include_router(privacy_router)
app.include_router(app_switcher_router)
app.include_router(operational_meta_router)
app.include_router(observability_router)
app.include_router(property_media_router)
app.include_router(uploads_hardened_router)
app.include_router(workflow_router)
app.include_router(training_practice_router)
app.include_router(training_transfer_router)
app.include_router(housekeeping_router)
from .routers.room_usage import router as room_usage_router
app.include_router(room_usage_router)
app.include_router(delivery_receiver_grants_router)
from .routers.stock_requests import router as stock_request_router
app.include_router(stock_request_router)
from .routers.stock_request_identity import router as stock_request_identity_router
app.include_router(stock_request_identity_router)
from .routers.pool_admissions import router as pool_admission_router
app.include_router(pool_admission_router)
app.include_router(router)
app.include_router(authorized_crud_router)
app.include_router(integrations_v2_router)
