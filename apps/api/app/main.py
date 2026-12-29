from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse
from sqlalchemy import text

from app.api.v1 import (
    auth,
    board,
    campaigns,
    dashboard,
    drafts,
    executions,
    leads,
    research,
    services,
)
from app.core.config import get_settings
from app.core.database import engine

health = APIRouter()

# Neither of these writes anything for a guest.
DEMO_WRITES = ("/api/v1/auth/demo", "/api/v1/auth/logout")


@health.get("/health")
def read_health():
    with engine().connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}


def create_app() -> FastAPI:
    app = FastAPI(title="LocalLead AI")

    @app.middleware("http")
    async def same_origin_only(request: Request, call_next):
        # Cookies are sent automatically, so changes must come from our own web app.
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            if request.headers.get("origin") != get_settings().web_origin:
                return JSONResponse({"detail": "Wrong origin"}, status_code=403)
            if get_settings().demo_mode and request.url.path not in DEMO_WRITES:
                detail = "This is a read-only demo. Run it yourself to make changes"
                return JSONResponse({"detail": detail}, status_code=403)
        return await call_next(request)

    routers = (auth, services, campaigns, leads, research, executions, dashboard, drafts, board)
    for router in (health, *(module.router for module in routers)):
        app.include_router(router, prefix="/api/v1")
    return app
