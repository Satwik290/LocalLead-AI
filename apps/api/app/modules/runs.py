"""Starting, finishing, pausing and resuming campaign runs."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Campaign, CampaignLead, Execution, Job, LeadScore
from app.workers.events import emit

ACTIVE = ("QUEUED", "RUNNING", "PAUSED")


class NothingToDo(ValueError):
    pass


def active_run(session: Session, campaign_id: uuid.UUID) -> Execution | None:
    return session.scalars(
        select(Execution).where(Execution.campaign_id == campaign_id, Execution.status.in_(ACTIVE))
    ).first()


def start_run(session: Session, campaign: Campaign) -> Execution:
    scored = select(LeadScore.lead_id).where(LeadScore.campaign_id == campaign.id)
    lead_ids = session.scalars(
        select(CampaignLead.lead_id)
        .where(CampaignLead.campaign_id == campaign.id, CampaignLead.lead_id.not_in(scored))
        .order_by(CampaignLead.created_at, CampaignLead.lead_id)
        .limit(campaign.target_count)
    ).all()
    if not lead_ids:
        raise NothingToDo("Add leads first: every lead here is already researched")
    run = Execution(
        workspace_id=campaign.workspace_id,
        campaign_id=campaign.id,
        budget_usd=campaign.budget_usd,
        total=len(lead_ids),
    )
    session.add(run)
    session.flush()
    session.add_all(
        Job(workspace_id=campaign.workspace_id, execution_id=run.id, lead_id=i) for i in lead_ids
    )
    session.flush()
    return run


def job_counts(session: Session, execution_id: uuid.UUID) -> dict[str, int]:
    rows = session.execute(
        select(Job.status, func.count())
        .where(Job.execution_id == execution_id)
        .group_by(Job.status)
    )
    return dict(rows.all())


def close_job(session: Session, job: Job, status: str, error: str | None = None) -> None:
    """Finish one job, and the run with it if it was the last."""
    # Locking the run first means two workers finishing at once cannot both miss the end.
    run = session.get(Execution, job.execution_id, with_for_update=True)
    job.status, job.error = status, error
    job.lease_owner = job.lease_expires_at = None
    session.flush()
    counts = job_counts(session, run.id)
    if counts.get("QUEUED", 0) or counts.get("RUNNING", 0):
        return
    run.status = "COMPLETED" if counts.get("DONE") else "FAILED"
    run.pause_reason = None
    run.completed_at = datetime.now(UTC)
    emit(session, run.workspace_id, run.id, None, "run_finished", status=run.status)


def pause(session: Session, job: Job, reason: str) -> None:
    """Stop the run for a reason that is not the lead's fault."""
    run = session.get(Execution, job.execution_id, with_for_update=True)
    job.status, job.attempts = "QUEUED", max(job.attempts - 1, 0)
    job.lease_owner = job.lease_expires_at = None
    if run.status != "PAUSED":
        run.status, run.pause_reason = "PAUSED", reason
        emit(session, run.workspace_id, run.id, None, "run_paused", reason=reason)


def resume(session: Session, campaign: Campaign) -> Execution:
    run = active_run(session, campaign.id)
    if run is None or run.status != "PAUSED":
        raise NothingToDo("There is no paused run to resume")
    run.status, run.pause_reason = "RUNNING", None
    run.budget_usd = campaign.budget_usd  # the user may have raised it
    emit(session, run.workspace_id, run.id, None, "run_resumed")
    return run
