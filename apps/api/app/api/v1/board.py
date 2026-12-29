"""Moving a lead between stages, and the notes and history kept on it."""

import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import Activity, Lead, Note
from app.modules.leads.stages import STAGES

router = APIRouter()

NOTE_CHARS = 2000


class StageIn(BaseModel):
    stage: Literal[STAGES]


class NoteIn(BaseModel):
    body: str = Field(max_length=NOTE_CHARS)


class EntryOut(BaseModel):
    id: uuid.UUID
    kind: str
    text: str
    created_at: datetime


def _locked(s: Session, lead_id: uuid.UUID, workspace_id: uuid.UUID) -> Lead:
    """Wait for a merge in progress; a lead it removed is simply not there."""
    lead = s.scalars(
        select(Lead).where(Lead.id == lead_id, Lead.workspace_id == workspace_id).with_for_update()
    ).first()
    if lead is None:
        raise HTTPException(404, "Not found")
    return lead


@router.put("/leads/{lead_id}/stage", status_code=204)
def move(lead_id: uuid.UUID, body: StageIn, context: Context = Depends(current_context)) -> None:
    with workspace_session(context.workspace_id) as s:
        lead = _locked(s, lead_id, context.workspace_id)
        if lead.status == body.stage:
            return
        s.add(
            Activity(
                workspace_id=context.workspace_id,
                lead_id=lead_id,
                kind="stage",
                created_at=func.clock_timestamp(),  # in the order the moves were saved
                detail=f"{lead.status} → {body.stage}",
            )
        )
        lead.status = body.stage


@router.post("/leads/{lead_id}/notes", status_code=201)
def add_note(
    lead_id: uuid.UUID, body: NoteIn, context: Context = Depends(current_context)
) -> EntryOut:
    text = body.body.strip()
    if not text:
        raise HTTPException(422, "The note is empty")
    if "\x00" in text:
        raise HTTPException(422, "The note holds a character that cannot be saved")
    with workspace_session(context.workspace_id) as s:
        _locked(s, lead_id, context.workspace_id)
        note = Note(
            workspace_id=context.workspace_id,
            lead_id=lead_id,
            body=text,
            author_id=context.user_id,
        )
        s.add(note)
        s.flush()
        s.refresh(note)
        return EntryOut(id=note.id, kind="note", text=note.body, created_at=note.created_at)


@router.get("/leads/{lead_id}/timeline")
def timeline(lead_id: uuid.UUID, context: Context = Depends(current_context)) -> list[EntryOut]:
    """Notes and what happened to the lead, newest first."""
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Lead, lead_id, context.workspace_id)
        notes = s.scalars(select(Note).where(Note.lead_id == lead_id))
        entries = [
            EntryOut(id=n.id, kind="note", text=n.body, created_at=n.created_at) for n in notes
        ]
        for a in s.scalars(select(Activity).where(Activity.lead_id == lead_id)):
            text = a.detail or "Simulated send recorded"
            entries.append(EntryOut(id=a.id, kind=a.kind, text=text, created_at=a.created_at))
        return sorted(entries, key=lambda e: e.created_at, reverse=True)
