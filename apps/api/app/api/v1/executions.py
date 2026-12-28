import json
import time
import uuid
from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.common import get_owned
from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import Campaign, Execution, RunEvent
from app.modules import runs

router = APIRouter()

KEEP_ALIVE_SECONDS = 15
POLL_SECONDS = 1


class ExecutionOut(BaseModel):
    id: uuid.UUID
    campaign_id: uuid.UUID
    status: str
    pause_reason: str | None
    total: int
    done: int
    failed: int
    cancelled: int
    spent_usd: Decimal
    created_at: datetime
    completed_at: datetime | None


def _out(session, run: Execution) -> ExecutionOut:
    counts = runs.job_counts(session, run.id)
    session.refresh(run)
    return ExecutionOut(
        id=run.id,
        campaign_id=run.campaign_id,
        status=run.status,
        pause_reason=run.pause_reason,
        total=run.total,
        done=counts.get("DONE", 0),
        failed=counts.get("FAILED", 0),
        cancelled=counts.get("CANCELLED", 0),
        spent_usd=run.spent_usd,
        created_at=run.created_at,
        completed_at=run.completed_at,
    )


@router.post("/campaigns/{campaign_id}/execute", status_code=201)
def execute(
    campaign_id: uuid.UUID, response: Response, context: Context = Depends(current_context)
) -> ExecutionOut:
    """Start a run. Starting again while one is active returns that one."""
    for attempt in range(2):
        try:
            with workspace_session(context.workspace_id) as s:
                campaign = get_owned(s, Campaign, campaign_id, context.workspace_id)
                run = runs.active_run(s, campaign.id)
                if run is not None:
                    response.status_code = 200
                else:
                    run = runs.start_run(s, campaign)
                return _out(s, run)
        except runs.NothingToDo as e:
            raise HTTPException(409, str(e)) from None
        except IntegrityError:  # another request started it a moment ago
            if attempt:
                raise


def _act(action, campaign_id: uuid.UUID, context: Context) -> ExecutionOut:
    with workspace_session(context.workspace_id) as s:
        campaign = get_owned(s, Campaign, campaign_id, context.workspace_id)
        try:
            return _out(s, action(s, campaign))
        except runs.NothingToDo as e:
            raise HTTPException(409, str(e)) from None


@router.post("/campaigns/{campaign_id}/pause")
def pause(campaign_id: uuid.UUID, context: Context = Depends(current_context)) -> ExecutionOut:
    return _act(runs.pause_by_user, campaign_id, context)


@router.post("/campaigns/{campaign_id}/resume")
def resume(campaign_id: uuid.UUID, context: Context = Depends(current_context)) -> ExecutionOut:
    return _act(runs.resume, campaign_id, context)


@router.post("/campaigns/{campaign_id}/cancel")
def cancel(campaign_id: uuid.UUID, context: Context = Depends(current_context)) -> ExecutionOut:
    return _act(runs.cancel, campaign_id, context)


@router.get("/executions")
def read_all(
    campaign_id: uuid.UUID | None = None, context: Context = Depends(current_context)
) -> list[ExecutionOut]:
    query = select(Execution).where(Execution.workspace_id == context.workspace_id)
    if campaign_id:
        query = query.where(Execution.campaign_id == campaign_id)
    with workspace_session(context.workspace_id) as s:
        return [_out(s, r) for r in s.scalars(query.order_by(Execution.created_at.desc())).all()]


@router.get("/executions/{execution_id}")
def read(execution_id: uuid.UUID, context: Context = Depends(current_context)) -> ExecutionOut:
    with workspace_session(context.workspace_id) as s:
        return _out(s, get_owned(s, Execution, execution_id, context.workspace_id))


def _stream(workspace_id: uuid.UUID, execution_id: uuid.UUID, last: int):
    quiet_since = time.monotonic()
    while True:
        with workspace_session(workspace_id) as s:
            # Read the status first: if it has ended, the query below sees every event.
            status = s.get(Execution, execution_id).status
            found = s.scalars(
                select(RunEvent)
                .where(RunEvent.execution_id == execution_id, RunEvent.seq > last)
                .order_by(RunEvent.seq)
            ).all()
        for event in found:
            last = event.seq
            data = {"lead_id": str(event.lead_id) if event.lead_id else None, **event.data}
            yield f"id: {event.seq}\nevent: {event.type}\ndata: {json.dumps(data)}\n\n"
        if status not in ("QUEUED", "RUNNING"):
            yield f"event: end\ndata: {json.dumps({'status': status})}\n\n"
            return
        if found:
            quiet_since = time.monotonic()
        elif time.monotonic() - quiet_since >= KEEP_ALIVE_SECONDS:
            quiet_since = time.monotonic()
            yield ": keep-alive\n\n"
        time.sleep(POLL_SECONDS)


@router.get("/executions/{execution_id}/events")
def events(
    execution_id: uuid.UUID, request: Request, context: Context = Depends(current_context)
) -> StreamingResponse:
    with workspace_session(context.workspace_id) as s:
        get_owned(s, Execution, execution_id, context.workspace_id)
    given = request.headers.get("last-event-id", "")
    return StreamingResponse(
        _stream(context.workspace_id, execution_id, int(given) if given.isdigit() else 0),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
