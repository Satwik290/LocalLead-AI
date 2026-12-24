import pytest

from tests.conftest import PASSWORD, register


def refresh(client, token):
    client.cookies.clear()
    return client.post("/api/v1/auth/refresh", headers={"Cookie": f"refresh={token}"})


def login(client, email="a@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def test_register_creates_one_owned_workspace(client):
    r = register(client)
    assert r.status_code == 201 and r.json()["workspace"]["role"] == "owner"
    me = client.get("/api/v1/users/me")
    assert me.status_code == 200 and me.json()["user"]["email"] == "a@example.com"


def test_cookies_are_httponly(client):
    cookies = register(client).headers.get_list("set-cookie")
    assert len(cookies) == 2
    assert all("HttpOnly" in c and "SameSite=lax" in c for c in cookies)


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_password_length(client, password):
    assert register(client, password=password).status_code == 422


def test_email_is_taken_case_insensitively(client):
    register(client)
    assert register(client, email="A@Example.com").status_code == 409


def test_protected_route_needs_login(client):
    assert client.get("/api/v1/users/me").status_code == 401


def test_tampered_access_token_is_refused(client):
    client.cookies.set("access", "not-a-token")
    assert client.get("/api/v1/users/me").status_code == 401


def test_refresh_rotates(client):
    register(client)
    old = client.cookies["refresh"]
    r = refresh(client, old)
    assert r.status_code == 200 and r.cookies["refresh"] != old
    assert client.get("/api/v1/users/me").status_code == 200


def test_reused_refresh_token_revokes_the_family(client):
    register(client)
    old = client.cookies["refresh"]
    latest = refresh(client, old).cookies["refresh"]
    assert refresh(client, old).status_code == 401
    assert refresh(client, latest).status_code == 401


def test_logout_revokes_refresh(client):
    register(client)
    token = client.cookies["refresh"]
    assert client.post("/api/v1/auth/logout").status_code == 204
    assert refresh(client, token).status_code == 401


@pytest.mark.parametrize("headers", [{"Origin": "https://evil.example"}, {"Origin": ""}])
def test_wrong_origin_is_refused(logged_in, headers):
    assert logged_in.post("/api/v1/auth/logout", headers=headers).status_code == 403


def test_unknown_email_and_wrong_password_look_the_same(client):
    register(client)
    a = login(client, password="wrong password!")
    b = login(client, email="nobody@example.com", password="wrong password!")
    assert (a.status_code, a.json()) == (b.status_code, b.json()) and a.status_code == 401


def test_login(client):
    register(client)
    client.cookies.clear()
    assert login(client, email="A@example.com").status_code == 200
    assert client.get("/api/v1/users/me").status_code == 200


def test_eleventh_failed_login_is_blocked(client):
    register(client)
    for _ in range(10):
        assert login(client, password="wrong password!").status_code == 401
    assert login(client, password="wrong password!").status_code == 429
    assert login(client).status_code == 429


def test_rename_own_workspace_only(logged_in):
    url = f"/api/v1/workspaces/{logged_in.workspace_id}"
    r = logged_in.patch(url, json={"name": "New name"})
    assert r.status_code == 200 and r.json()["name"] == "New name"
    other = "/api/v1/workspaces/00000000-0000-0000-0000-000000000000"
    assert logged_in.patch(other, json={"name": "x"}).status_code == 404
