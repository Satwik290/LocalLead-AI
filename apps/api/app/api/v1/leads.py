import json
import uuid
from dataclasses import asdict
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import (
    Business,
    Campaign,
    CampaignLead,
    DuplicateFlag,
    Lead,
    LeadScore,
    Workspace,
)
from app.modules.discovery.add import discover
from app.modules.leads import importer

router = APIRouter()

MAX_BYTES = 1_000_000


class LeadOut(BaseModel):
    id: uuid.UUID
    name: str
    city: str
    website: str | None
    website_kind: str
    phone: str | None
    email: str | None
    category: str | None
    address: str | None
    size: str | None
    status: str
    qualification: str
    created_at: datetime
    score: float | None = None


class RowError(BaseModel):
    row: int
    field: str
    message: str


class ImportOut(BaseModel):
    created: int
    merged: int
    flagged: int
    errors: list[RowError]
    leads: list[LeadOut]


class PreviewOut(BaseModel):
    columns: list[str]
    mapping: dict[str, str]
    rows: list[dict[str, str]]
    total: int


class ManualLead(BaseModel):
    campaign_id: uuid.UUID
    name: str
    city: str
    website: str = ""
    phone: str = ""
    email: str = ""
    category: str = ""
    address: str = ""
    size: str = ""


class AddOut(BaseModel):
    lead_id: uuid.UUID
    outcome: str


class DiscoverOut(BaseModel):
    found: int
    added: int
    merged: int
    flagged: int
    full: bool


class DuplicateOut(BaseModel):
    id: uuid.UUID
    lead: LeadOut
    other: LeadOut


class Resolution(BaseModel):
    action: Literal["merge", "keep"]


def lead_out(session: Session, lead: Lead, campaign_id: uuid.UUID | None = None) -> LeadOut:
    business = session.get(Business, lead.business_id)
    scores = select(LeadScore.total, LeadScore.status).where(LeadScore.lead_id == lead.id)
    if campaign_id:
        scores = scores.where(LeadScore.campaign_id == campaign_id)
    newest = session.execute(
        scores.order_by(LeadScore.created_at.desc(), LeadScore.revision.desc()).limit(1)
    ).first()
    score, status = newest if newest else (None, None)
    if campaign_id:
        qualification = status or "UNREVIEWED"
    else:
        qualification = lead.qualification
    return LeadOut(
        id=lead.id,
        name=business.name,
        city=business.city,
        website=business.website,
        website_kind=lead.website_kind,
        phone=business.phone,
        email=lead.email,
        category=lead.category,
        address=lead.address,
        size=lead.size,
        status=lead.status,
        qualification=qualification,
        created_at=lead.created_at,
        score=score,
    )


def _read(file: UploadFile) -> tuple[list[str], list[dict[str, str]]]:
    raw = file.file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise HTTPException(413, "Maximum file size is 1 MB")
    try:
        return importer.read_csv(raw)
    except importer.BadFile as e:
        raise HTTPException(422, str(e)) from None


def _mapping(given: str | None, columns: list[str]) -> dict[str, str]:
    if not given:
        mapping = importer.suggest_mapping(columns)
    else:
        try:
            mapping = {k: v for k, v in json.loads(given).items() if v}
        except (ValueError, AttributeError):
            raise HTTPException(422, "Column mapping is not valid") from None
        if set(mapping) - set(importer.FIELDS) or set(mapping.values()) - set(columns):
            raise HTTPException(422, "Column mapping names an unknown column")
    missing = [f for f in ("name", "city") if f not in mapping]
    if missing:
        raise HTTPException(422, f"Choose a column for: {', '.join(missing)}")
    return mapping


@router.post("/leads/import/preview")
def preview(file: UploadFile = File(), _: Context = Depends(current_context)) -> PreviewOut:
    columns, rows = _read(file)
    return PreviewOut(
        columns=columns,
        mapping=importer.suggest_mapping(columns),
        rows=rows[:5],
        total=len(rows),
    )


@router.post("/leads/import")
def import_file(
    file: UploadFile = File(),
    campaign_id: uuid.UUID = Form(),
    mapping: str | None = Form(default=None),
    context: Context = Depends(current_context),
) -> ImportOut:
    columns, rows = _read(file)
    chosen = _mapping(mapping, columns)
    counts = {"created": 0, "merged": 0, "flagged": 0}
    errors: list[RowError] = []
    lead_ids: dict[uuid.UUID, None] = {}
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Campaign, campaign_id, context.workspace_id)
        country = s.get(Workspace, context.workspace_id).country
        # Row 1 is the header, so the first record is row 2, as a spreadsheet shows it.
        for number, record in enumerate(rows, start=2):
            if not any(record.values()):
                continue
            row = importer.LeadRow(**{f: record.get(c, "") for f, c in chosen.items()})
            problem = importer.check_row(row, country)
            if problem:
                errors.append(RowError(row=number, field=problem[0], message=problem[1]))
                continue
            result = importer.add_lead(s, campaign_id, row, "csv")
            counts[result.outcome] += 1
            lead_ids[result.lead_id] = None
        leads = [lead_out(s, s.get(Lead, i)) for i in lead_ids]
    return ImportOut(errors=errors, leads=leads, **counts)


@router.post("/leads", status_code=201)
def add_one(body: ManualLead, context: Context = Depends(current_context)) -> AddOut:
    row = importer.LeadRow(**body.model_dump(exclude={"campaign_id"}))
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Campaign, body.campaign_id, context.workspace_id)
        problem = importer.check_row(row, s.get(Workspace, context.workspace_id).country)
        if problem:
            raise HTTPException(422, problem[1])
        return AddOut(**asdict(importer.add_lead(s, body.campaign_id, row, "manual")))


@router.post("/campaigns/{campaign_id}/discover")
def discover_places(
    campaign_id: uuid.UUID, context: Context = Depends(current_context)
) -> DiscoverOut:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Campaign, campaign_id, context.workspace_id)
        return DiscoverOut(**discover(s, campaign_id))


@router.get("/leads")
def read_all(
    campaign_id: uuid.UUID | None = None, context: Context = Depends(current_context)
) -> list[LeadOut]:
    query = select(Lead).where(Lead.workspace_id == context.workspace_id)
    if campaign_id:
        query = query.join(CampaignLead, CampaignLead.lead_id == Lead.id).where(
            CampaignLead.campaign_id == campaign_id
        )
    with workspace_session(context.workspace_id) as s:
        found = s.scalars(query.order_by(Lead.created_at, Lead.id))
        rows = [lead_out(s, lead, campaign_id) for lead in found]
    return sorted(rows, key=lambda r: -1 if r.score is None else r.score, reverse=True)


@router.get("/leads/{lead_id}")
def read(lead_id: uuid.UUID, context: Context = Depends(current_context)) -> LeadOut:
    with workspace_session(context.workspace_id) as s:
        return lead_out(s, get_owned(s, Lead, lead_id, context.workspace_id))


@router.get("/duplicates")
def duplicates(context: Context = Depends(current_context)) -> list[DuplicateOut]:
    with workspace_session(context.workspace_id) as s:
        flags = s.scalars(
            select(DuplicateFlag)
            .where(
                DuplicateFlag.workspace_id == context.workspace_id, DuplicateFlag.status == "open"
            )
            .order_by(DuplicateFlag.created_at, DuplicateFlag.id)
        )
        return [
            DuplicateOut(
                id=f.id,
                lead=lead_out(s, s.get(Lead, f.lead_id)),
                other=lead_out(s, s.get(Lead, f.other_lead_id)),
            )
            for f in flags
        ]


@router.post("/duplicates/{flag_id}/resolve", status_code=204)
def resolve(
    flag_id: uuid.UUID, body: Resolution, context: Context = Depends(current_context)
) -> None:
    with workspace_session(context.workspace_id) as s:
        flag = get_owned(s, DuplicateFlag, flag_id, context.workspace_id)
        if flag.status != "open":
            raise HTTPException(409, "Already resolved")
        if body.action == "keep":
            flag.status = "kept"
            return
        try:
            importer.merge_leads(s, s.get(Lead, flag.other_lead_id), s.get(Lead, flag.lead_id))
        except importer.ResearchRunning as e:
            raise HTTPException(409, str(e)) from None
