"""Starting, finishing, pausing and resuming campaign runs."""

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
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


def _lock(session: Session, execution_id: uuid.UUID) -> Execution:
    """Every change to a run or its jobs takes this first, so two of them cannot cross."""
    return session.get(Execution, execution_id, with_for_update=True)


def close_job(session: Session, job: Job, status: str, error: str | None = None) -> None:
    """Finish one job, and the run with it if it was the last."""
    # Locking the run first means two workers finishing at once cannot both miss the end.
    run = _lock(session, job.execution_id)
    job.status, job.error = status, error
    job.lease_owner = job.lease_expires_at = None
    session.flush()
    if run.status == "CANCELLED":
        return  # the lead finished anyway; the run stays as the user left it
    counts = job_counts(session, run.id)
    if counts.get("QUEUED", 0) or counts.get("RUNNING", 0):
        return
    run.status = "COMPLETED" if counts.get("DONE") else "FAILED"
    run.pause_reason = None
    run.completed_at = datetime.now(UTC)
    emit(session, run.workspace_id, run.id, None, "run_finished", status=run.status)


def held(session: Session, job: Job, worker_id: str) -> bool:
    """Lock the run, then say whether this worker still holds the job.

    False once the user cancelled it, or another worker took over after the lease ran out.
    """
    _lock(session, job.execution_id)
    session.refresh(job)
    return job.lease_owner == worker_id


def requeue(session: Session, job: Job, worker_id: str) -> bool:
    """Put a job back without using up an attempt, if it is still ours."""
    if not held(session, job, worker_id):
        return False
    job.status, job.attempts = "QUEUED", max(job.attempts - 1, 0)
    job.lease_owner = job.lease_expires_at = None
    return True


def _pause(session: Session, run: Execution, reason: str) -> None:
    run.status, run.pause_reason = "PAUSED", reason
    emit(session, run.workspace_id, run.id, None, "run_paused", reason=reason)


def pause(session: Session, job: Job, worker_id: str, reason: str) -> None:
    """Stop the run for a reason that is not the lead's fault."""
    if requeue(session, job, worker_id):
        run = _lock(session, job.execution_id)
        if run.status in ("QUEUED", "RUNNING"):
            _pause(session, run, reason)


def _current(session: Session, campaign: Campaign, statuses: tuple, message: str) -> Execution:
    """The campaign's active run, locked, if it is in one of these states."""
    found = active_run(session, campaign.id)
    run = found and _lock(session, found.id)
    if run is None or run.status not in statuses:
        raise NothingToDo(message)
    return run


def pause_by_user(session: Session, campaign: Campaign) -> Execution:
    run = _current(
        session, campaign, ("QUEUED", "RUNNING"), "There is no running research to pause"
    )
    _pause(session, run, "Paused by you")
    return run


def cancel(session: Session, campaign: Campaign) -> Execution:
    run = _current(session, campaign, ACTIVE, "There is no run to cancel")
    run.status, run.pause_reason = "CANCELLED", None
    run.completed_at = datetime.now(UTC)
    # ponytail: a call in flight from a dead worker on a cancelled run is not charged.
    session.execute(
        update(Job)
        .where(Job.execution_id == run.id, Job.status.in_(("QUEUED", "RUNNING")))
        .values(status="CANCELLED", lease_owner=None, lease_expires_at=None)
    )
    emit(session, run.workspace_id, run.id, None, "run_cancelled")
    return run


def resume(session: Session, campaign: Campaign) -> Execution:
    run = _current(session, campaign, ("PAUSED",), "There is no paused run to resume")
    run.status, run.pause_reason = "RUNNING", None
    run.budget_usd = campaign.budget_usd  # the user may have raised it
    emit(session, run.workspace_id, run.id, None, "run_resumed")
    return run
