from fastapi import APIRouter, FastAPI
from sqlalchemy import text

from app.core.database import engine

health = APIRouter()


@health.get("/health")
def read_health():
    with engine().connect() as c:
        c.execute(text("select 1"))
    return {"status": "ok", "database": "ok"}


def create_app() -> FastAPI:
    app = FastAPI(title="LocalLead AI")
    app.include_router(health, prefix="/api/v1")
    return app
