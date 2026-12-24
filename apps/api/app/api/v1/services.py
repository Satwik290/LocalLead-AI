import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import ServiceProfile

router = APIRouter(prefix="/service-profiles")

Words = list[str]


class ServiceIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=4000)
    target_industries: Words = Field(default=[], max_length=50)
    ideal_customer: str = Field(default="", max_length=2000)
    coverage: Words = Field(default=[], max_length=50)
    problems_solved: Words = Field(default=[], max_length=50)
    preferred_size: str = Field(default="", max_length=200)
    excluded_industries: Words = Field(default=[], max_length=50)
    pricing_range: str | None = Field(default=None, max_length=200)


class ServiceChange(ServiceIn):
    name: str = Field(default=None, min_length=1, max_length=200)
    description: str = Field(default=None, min_length=1, max_length=4000)


class ServiceOut(ServiceIn):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID


@router.post("", status_code=201)
def create(body: ServiceIn, context: Context = Depends(current_context)) -> ServiceOut:
    with workspace_session(context.workspace_id) as s:
        row = ServiceProfile(workspace_id=context.workspace_id, **body.model_dump())
        s.add(row)
        s.flush()
        return ServiceOut.model_validate(row)


@router.get("")
def read_all(context: Context = Depends(current_context)) -> list[ServiceOut]:
    with workspace_session(context.workspace_id) as s:
        rows = s.scalars(
            select(ServiceProfile)
            .where(ServiceProfile.workspace_id == context.workspace_id)
            .order_by(ServiceProfile.created_at)
        )
        return [ServiceOut.model_validate(r) for r in rows]


@router.get("/{service_id}")
def read(service_id: uuid.UUID, context: Context = Depends(current_context)) -> ServiceOut:
    with workspace_session(context.workspace_id) as s:
        row = get_owned(s, ServiceProfile, service_id, context.workspace_id)
        return ServiceOut.model_validate(row)


@router.patch("/{service_id}")
def change(
    service_id: uuid.UUID, body: ServiceChange, context: Context = Depends(current_context)
) -> ServiceOut:
    with workspace_session(context.workspace_id) as s:
        row = get_owned(s, ServiceProfile, service_id, context.workspace_id)
        for field, value in body.model_dump(exclude_unset=True).items():
            setattr(row, field, value)
        s.flush()
        return ServiceOut.model_validate(row)


@router.delete("/{service_id}", status_code=204)
def remove(service_id: uuid.UUID, context: Context = Depends(current_context)) -> None:
    try:
        with workspace_session(context.workspace_id) as s:
            s.delete(get_owned(s, ServiceProfile, service_id, context.workspace_id))
    except IntegrityError:
        raise HTTPException(409, "A campaign uses this service") from None
