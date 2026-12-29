import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError

from app.core import security
from app.core.config import get_settings
from app.core.database import system_session
from app.core.security import Context, current_context
from app.models import LoginAttempt, RefreshToken, User, Workspace, WorkspaceMember

router = APIRouter()

MAX_FAILURES = 10
FAILURE_WINDOW = timedelta(minutes=15)


class Registration(BaseModel):
    email: EmailStr
    password: str = Field(min_length=12, max_length=128)
    country: str = Field(pattern=r"^[A-Z]{2}$")
    workspace_name: str = Field(default="My workspace", min_length=1, max_length=100)


class Credentials(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=128)


class UserOut(BaseModel):
    id: uuid.UUID
    email: str


class WorkspaceOut(BaseModel):
    id: uuid.UUID
    name: str
    country: str
    role: str


class Session_(BaseModel):
    user: UserOut
    workspace: WorkspaceOut


class WorkspaceChange(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    country: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")


def _set_cookies(response: Response, user_id: uuid.UUID, refresh_token: str) -> None:
    secure = get_settings().app_env != "development"
    for name, value, path, lifetime in (
        ("access", security.make_access_token(user_id), "/api", security.ACCESS_LIFETIME),
        ("refresh", refresh_token, "/api/v1/auth", security.REFRESH_LIFETIME),
    ):
        response.set_cookie(
            name,
            value,
            max_age=int(lifetime.total_seconds()),
            path=path,
            httponly=True,
            samesite="lax",
            secure=secure,
        )


DEMO_EMAIL = "demo@example.com"
DEMO_LIFETIME = timedelta(hours=2)


@router.get("/demo")
def demo() -> dict[str, bool]:
    return {"demo": get_settings().demo_mode}


@router.post("/auth/demo")
def guest_login(response: Response) -> Session_:
    """A guest session with nothing stored: no refresh token, so the database is only read."""
    if not get_settings().demo_mode:
        raise HTTPException(404, "Not found")
    with system_session() as s:
        user = s.scalars(select(User).where(User.email == DEMO_EMAIL)).first()
        if user is None:
            raise HTTPException(503, "The demo has not been set up yet")
        result = _describe(s, user.id)
    response.set_cookie(
        "access",
        security.make_access_token(result.user.id, DEMO_LIFETIME),
        max_age=int(DEMO_LIFETIME.total_seconds()),
        path="/api",
        httponly=True,
        samesite="lax",
        secure=get_settings().app_env != "development",
    )
    return result


def _issue_refresh(session, user_id: uuid.UUID, family_id: uuid.UUID) -> str:
    token = security.new_refresh_token()
    session.add(
        RefreshToken(
            user_id=user_id,
            family_id=family_id,
            token_hash=security.token_hash(token),
            expires_at=datetime.now(UTC) + security.REFRESH_LIFETIME,
        )
    )
    return token


def _describe(session, user_id: uuid.UUID) -> Session_:
    user = session.get(User, user_id)
    member, workspace = session.execute(
        select(WorkspaceMember, Workspace)
        .join(Workspace, Workspace.id == WorkspaceMember.workspace_id)
        .where(WorkspaceMember.user_id == user_id)
    ).one()
    return Session_(
        user=UserOut(id=user.id, email=user.email),
        workspace=WorkspaceOut(
            id=workspace.id, name=workspace.name, country=workspace.country, role=member.role
        ),
    )


@router.post("/auth/register", status_code=201)
def register(body: Registration, response: Response) -> Session_:
    email = body.email.lower()
    password_hash = security.hash_password(body.password)
    try:
        with system_session() as s:
            user = User(email=email, password_hash=password_hash)
            workspace = Workspace(name=body.workspace_name, country=body.country)
            s.add_all([user, workspace])
            s.flush()
            s.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner"))
            token = _issue_refresh(s, user.id, uuid.uuid4())
            s.flush()
            result = _describe(s, user.id)
    except IntegrityError:
        raise HTTPException(409, "That email is already registered") from None
    _set_cookies(response, result.user.id, token)
    return result


@router.post("/auth/login")
def login(body: Credentials, response: Response) -> Session_:
    email = body.email.lower()
    with system_session() as s:
        since = datetime.now(UTC) - FAILURE_WINDOW
        failures = s.scalar(
            select(func.count())
            .select_from(LoginAttempt)
            .where(LoginAttempt.email == email, LoginAttempt.created_at > since)
        )
    # ponytail: parallel guesses can exceed the limit by a few; lock per email if that matters.
    if failures >= MAX_FAILURES:
        raise HTTPException(429, "Too many failed logins. Try again in 15 minutes")
    with system_session() as s:
        user = s.scalars(select(User).where(User.email == email)).first()
        ok = security.password_matches(body.password, user.password_hash if user else None)
        if ok:
            s.execute(delete(LoginAttempt).where(LoginAttempt.email == email))
            token = _issue_refresh(s, user.id, uuid.uuid4())
            result = _describe(s, user.id)
        else:
            s.add(LoginAttempt(email=email))
    if not ok:
        raise HTTPException(401, "Email or password is wrong")
    _set_cookies(response, result.user.id, token)
    return result


@router.post("/auth/refresh")
def refresh(request: Request, response: Response) -> Session_:
    presented = security.token_hash(request.cookies.get("refresh", ""))
    result = None
    with system_session() as s:
        row = s.scalars(
            select(RefreshToken).where(RefreshToken.token_hash == presented).with_for_update()
        ).first()
        now = datetime.now(UTC)
        if row is not None and row.used_at is not None:
            # A used token came back: someone else holds a copy. End the whole login.
            s.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == row.family_id)
                .values(revoked_at=now)
            )
        elif row is not None and row.revoked_at is None and row.expires_at > now:
            row.used_at = now
            token = _issue_refresh(s, row.user_id, row.family_id)
            result = _describe(s, row.user_id)
    if result is None:
        raise HTTPException(401, "Please log in")
    _set_cookies(response, result.user.id, token)
    return result


@router.post("/auth/logout", status_code=204)
def logout(request: Request, response: Response) -> None:
    presented = security.token_hash(request.cookies.get("refresh", ""))
    with system_session() as s:
        row = s.scalars(select(RefreshToken).where(RefreshToken.token_hash == presented)).first()
        if row is not None:
            s.execute(
                update(RefreshToken)
                .where(RefreshToken.family_id == row.family_id)
                .values(revoked_at=datetime.now(UTC))
            )
    response.delete_cookie("access", path="/api")
    response.delete_cookie("refresh", path="/api/v1/auth")


@router.get("/users/me")
def me(context: Context = Depends(current_context)) -> Session_:
    with system_session() as s:
        return _describe(s, context.user_id)


@router.patch("/workspaces/{workspace_id}")
def change_workspace(
    workspace_id: uuid.UUID,
    body: WorkspaceChange,
    context: Context = Depends(current_context),
) -> WorkspaceOut:
    if workspace_id != context.workspace_id:
        raise HTTPException(404, "Not found")
    with system_session() as s:
        workspace = s.get(Workspace, workspace_id)
        for field, value in body.model_dump(exclude_none=True).items():
            setattr(workspace, field, value)
        s.flush()
        return _describe(s, context.user_id).workspace
