"""The background process: takes one lead at a time from the queue and researches it."""

import logging
import os
import socket
import threading
import time
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

from sqlalchemy import text

from app.core.database import worker_engine, workspace_session
from app.integrations.llm.base import BudgetReached, QuotaExhausted, RateLimited
from app.integrations.llm.factory import make_llm
from app.models import Business, Execution, Job, Lead
from app.modules import runs
from app.modules.research.fetcher import SafeFetcher
from app.workers.events import emit
from app.workflows.lead_workflow import Deps, Stopped, run_lead

log = logging.getLogger("worker")

LEASE_SECONDS = 120
RENEW_SECONDS = 30
MAX_ATTEMPTS = 3
RETRY_SECONDS = (10, 60)  # the wait after the first failure, then the second
PAUSE_REASONS = {
    BudgetReached: "The campaign's AI budget would be passed. Raise it, then resume",
    QuotaExhausted: "The AI provider's free daily quota is used up. Resume after it resets",
    RateLimited: "The AI provider is refusing requests for now. Resume later",
}


@dataclass(frozen=True)
class Claim:
    id: uuid.UUID
    workspace_id: uuid.UUID
    attempts: int


def claim_job(worker_id: str) -> Claim | None:
    with worker_engine().begin() as c:
        row = c.execute(
            text("select * from claim_job(:w, :s)"), {"w": worker_id, "s": LEASE_SECONDS}
        ).first()
    return Claim(row.job_id, row.workspace_id, row.attempts) if row else None


def _keep_lease(claim: Claim, worker_id: str, done: threading.Event) -> None:
    while not done.wait(RENEW_SECONDS):
        try:
            with workspace_session(claim.workspace_id) as s:
                s.execute(
                    text(
                        "update jobs set lease_expires_at = now() + make_interval(secs => :s) "
                        "where id = :id and lease_owner = :w"
                    ),
                    {"s": LEASE_SECONDS, "id": claim.id, "w": worker_id},
                )
        except Exception:
            log.exception("could not renew the lease of job %s", claim.id)


def _name(session, lead_id: uuid.UUID) -> str:
    return session.get(Business, session.get(Lead, lead_id).business_id).name


def _fail(session, job: Job, error: str) -> None:
    emit(session, job.workspace_id, job.execution_id, job.lead_id, "lead_failed",
         key=f"{job.lead_id}:failed", name=_name(session, job.lead_id), error=error)  # fmt: skip
    runs.close_job(session, job, "FAILED", error)


def _should_stop(claim: Claim, worker_id: str) -> bool:
    with workspace_session(claim.workspace_id) as s:
        job = s.get(Job, claim.id)
        run = s.get(Execution, job.execution_id)
        return job.lease_owner != worker_id or run.status not in ("QUEUED", "RUNNING")


def process(claim: Claim, deps: Deps, worker_id: str) -> None:
    if claim.attempts > MAX_ATTEMPTS:
        with workspace_session(claim.workspace_id) as s:
            job = s.get(Job, claim.id)
            if runs.held(s, job, worker_id):
                _fail(s, job, "The worker stopped every time it tried this lead")
        return
    with workspace_session(claim.workspace_id) as s:
        run = s.get(Execution, s.get(Job, claim.id).execution_id, with_for_update=True)
        if run.status == "QUEUED":
            run.status, run.started_at = "RUNNING", datetime.now(UTC)

    done = threading.Event()
    threading.Thread(target=_keep_lease, args=(claim, worker_id, done), daemon=True).start()
    try:
        deps = replace(deps, should_stop=lambda: _should_stop(claim, worker_id))
        run_lead(claim.id, claim.workspace_id, deps)
    except Stopped:
        with workspace_session(claim.workspace_id) as s:
            runs.requeue(s, s.get(Job, claim.id), worker_id)
    except (BudgetReached, QuotaExhausted, RateLimited) as e:
        with workspace_session(claim.workspace_id) as s:
            runs.pause(s, s.get(Job, claim.id), worker_id, PAUSE_REASONS[type(e)])
    except Exception as e:
        # The type only: provider messages can carry request details.
        log.exception("job %s failed (attempt %s)", claim.id, claim.attempts)
        with workspace_session(claim.workspace_id) as s:
            job = s.get(Job, claim.id)
            if not runs.held(s, job, worker_id):
                pass  # cancelled, or another worker's now: nothing to retry or report
            elif claim.attempts >= MAX_ATTEMPTS:
                _fail(s, job, type(e).__name__)
            else:
                job.status, job.lease_owner, job.lease_expires_at = "QUEUED", None, None
                wait = RETRY_SECONDS[claim.attempts - 1]
                job.run_after = datetime.now(UTC) + timedelta(seconds=wait)
                emit(s, claim.workspace_id, job.execution_id, job.lead_id, "lead_retry",
                     key=f"{job.lead_id}:retry:{claim.attempts}",
                     name=_name(s, job.lead_id), error=type(e).__name__)  # fmt: skip
    else:
        with workspace_session(claim.workspace_id) as s:
            job = s.get(Job, claim.id)
            # A lead that finished just after a cancel is still done: its score exists.
            if runs.held(s, job, worker_id) or job.status == "CANCELLED":
                runs.close_job(s, job, "DONE")
    finally:
        done.set()


def run_once(deps: Deps, worker_id: str) -> bool:
    """Do one job if there is one."""
    claim = claim_job(worker_id)
    if claim is None:
        return False
    process(claim, deps, worker_id)
    return True


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    worker_id = f"{socket.gethostname()}-{os.getpid()}"
    try:
        llm = make_llm()
    except RuntimeError as e:
        log.error("%s. The worker is stopping", e)  # exit 0: nothing to retry
        return
    log.info("worker %s ready", worker_id)
    while True:
        try:
            # A new fetcher per job, so robots.txt answers are never stale.
            if not run_once(Deps(llm=llm, fetcher=SafeFetcher()), worker_id):
                time.sleep(1)
        except Exception:
            log.exception("could not take work from the queue")
            time.sleep(5)


if __name__ == "__main__":
    main()
