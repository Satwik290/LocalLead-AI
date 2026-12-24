import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200 and r.json() == {"status": "ok", "database": "ok"}


@pytest.mark.parametrize("key", ["", "short"])
def test_weak_secret_is_refused_outside_development(key):
    with pytest.raises(ValidationError):
        Settings(app_env="production", secret_key=key, _env_file=None)
