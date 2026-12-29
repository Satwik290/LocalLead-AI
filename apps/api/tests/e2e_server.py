"""API and worker for the browser tests: the _test database, emptied, and no outside calls.

Run from apps/api:  python -m tests.e2e_server
"""

import os
import threading
import time
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.modules.discovery.osm import load

PORT = 8001


def use_test_database() -> None:
    base = get_settings()
    for name in ("database_url", "worker_database_url", "migration_database_url"):
        url = getattr(base, name)
        os.environ[name.upper()] = url if url.endswith("_test") else url + "_test"
    os.environ["WEB_ORIGIN"] = "http://localhost:3100"
    os.environ["APP_ENV"] = "development"
    get_settings.cache_clear()


def reset() -> None:
    command.upgrade(Config(str(Path(__file__).parents[1] / "alembic.ini")), "head")
    engine = create_engine(get_settings().migration_database_url)
    with engine.begin() as c:
        names = c.execute(
            text(
                "select string_agg(format('%I', tablename), ',') from pg_tables "
                "where schemaname = 'public' and tablename <> 'alembic_version'"
            )
        ).scalar()
        c.execute(text(f"truncate {names} restart identity cascade"))
    with Session(engine) as s, s.begin():
        load(s, Path(__file__).parent / "fixtures" / "puri.osm", "IN")
    engine.dispose()


def work() -> None:
    from app.integrations.llm.demo import DemoLLM
    from app.modules.research.fetcher import FixtureFetcher
    from app.workers.worker import run_once
    from app.workflows.lead_workflow import Deps

    deps = Deps(llm=DemoLLM(), fetcher=FixtureFetcher(Path(__file__).parent / "fixtures" / "sites"))
    while True:
        if not run_once(deps, "e2e"):
            time.sleep(0.5)


if __name__ == "__main__":
    import uvicorn

    use_test_database()
    reset()
    threading.Thread(target=work, daemon=True).start()
    from app.api.v1.drafts import get_llm
    from app.integrations.llm.demo import DemoLLM
    from app.main import create_app

    app = create_app()
    app.dependency_overrides[get_llm] = DemoLLM
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="warning")
