import os

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings

# Point every URL at the _test database before anything connects.
_base = get_settings()
for name in ("database_url", "worker_database_url", "migration_database_url"):
    url = getattr(_base, name)
    os.environ[name.upper()] = url if url.endswith("_test") else url + "_test"
get_settings.cache_clear()

ORIGIN = get_settings().web_origin


@pytest.fixture
def client():
    from app.main import create_app

    with TestClient(create_app(), headers={"Origin": ORIGIN}) as c:
        yield c
