"""One checked AI call that writes a message from a lead's evidence."""

import re
import time
import uuid

from pydantic import BaseModel, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.database import workspace_session
from app.integrations.llm import budget
from app.integrations.llm.base import LLM
from app.models import (
    Business,
    Campaign,
    Draft,
    Evidence,
    Execution,
    Job,
    Lead,
    LeadScore,
    ServiceProfile,
)
from app.modules.research.page import mask_contacts
from app.workflows import prompts

MESSAGE_CHARS = 500
EMAIL_CHARS = 3000
LINK = re.compile(r"https?://|www\.", re.IGNORECASE)
# Braces and record ids are the answer's own wrapping leaking into the text.
LEFTOVER = re.compile(r"[{}]|[0-9a-f]{8}-[0-9a-f]{4}-", re.IGNORECASE)


class DraftText(BaseModel):
    subject: str | None = None
    body: str
    evidence_ids: list[uuid.UUID]

    @field_validator("subject", "body")
    @classmethod
    def plain_text(cls, value: str | None) -> str | None:
        """A refusal here is sent back to the AI, which answers again."""
        if value and LEFTOVER.search(value):
            raise ValueError("write only the words to send: no braces and no evidence ids")
        return value


class NotResearched(Exception):
    pass


class BadDraft(Exception):
    """The AI's answer cannot be trusted enough to keep."""


def current(session, lead_id: uuid.UUID) -> tuple[LeadScore | None, list[Evidence]]:
    """The latest score and the evidence that still stands behind it."""
    score = session.scalars(
        select(LeadScore)
        .where(LeadScore.lead_id == lead_id)
        .order_by(LeadScore.created_at.desc(), LeadScore.revision.desc())
    ).first()
    if score is None:
        return None, []
    rows = session.scalars(
        select(Evidence)
        .where(Evidence.report_id == score.report_id, Evidence.superseded_by.is_(None))
        .order_by(Evidence.created_at, Evidence.dedupe_key)
    )
    return score, list(rows)


def newest_version(session, lead_id: uuid.UUID, channel: str) -> int:
    query = select(func.max(Draft.version)).where(
        Draft.lead_id == lead_id, Draft.channel == channel
    )
    return session.scalar(query) or 0


def generate(workspace_id: uuid.UUID, lead_id: uuid.UUID, channel: str, llm: LLM) -> uuid.UUID:
    """Write the next version. The recipient comes from the imported lead, never from the AI."""
    with workspace_session(workspace_id) as s:
        score, rows = current(s, lead_id)
        if score is None:
            raise NotResearched()
        lead = s.get(Lead, lead_id)
        business = s.get(Business, lead.business_id)
        campaign = s.get(Campaign, score.campaign_id)
        service = s.get(ServiceProfile, campaign.service_profile_id)
        job = s.scalars(
            select(Job).where(Job.execution_id == score.execution_id, Job.lead_id == lead_id)
        ).one()
        # A budget raised on the campaign counts here: a finished run cannot be resumed.
        run = s.get(Execution, score.execution_id, with_for_update=True)
        run.budget_usd = max(run.budget_usd, campaign.budget_usd)
        usable = [e for e in rows if e.classification != "missing"]
        header = "\n\n".join(
            [prompts.business_block(business, lead, campaign), prompts.service_block(service)]
        )
        prompt = prompts.draft_prompt(header, usable, channel)
        known = {e.id for e in usable}
        version = newest_version(s, lead_id, channel) + 1
        recipient = lead.email if channel == "email" else business.phone
        execution_id, job_id, service_name = score.execution_id, job.id, service.name

    context = budget.RunContext(
        workspace_id, execution_id, job_id, llm,
        sleep=lambda seconds: time.sleep(min(seconds, 5)),  # a person is waiting
        max_lead_tokens=10**9,
    )  # fmt: skip
    answer = budget.run_ai(
        context,
        # Its own key each time, so a refused answer is never handed back again.
        step_key=f"draft:{uuid.uuid4().hex[:12]}",
        prompt_version=prompts.PROMPT_VERSION,
        system=prompts.DRAFT_SYSTEM,
        prompt=prompt,
        schema=DraftText,
    )
    limit = MESSAGE_CHARS if channel == "message" else EMAIL_CHARS
    if not answer.evidence_ids or not set(answer.evidence_ids) <= known:
        raise BadDraft("The draft did not cite this lead's evidence. Try again")
    if not answer.body.strip() or len(answer.body) > limit:
        raise BadDraft("The draft was empty or too long. Try again")
    # Website text is hostile: it must not be able to plant a link or a number.
    written = f"{answer.subject or ''}\n{answer.body}"
    if LINK.search(written) or mask_contacts(written) != written:
        raise BadDraft("The draft held a link or contact detail. Try again")

    draft = Draft(
        id=uuid.uuid4(),
        workspace_id=workspace_id,
        lead_id=lead_id,
        execution_id=execution_id,
        channel=channel,
        version=version,
        recipient=recipient,
        subject=(answer.subject or "")[:200] or None if channel == "email" else None,
        body=answer.body,
        evidence_ids=[str(i) for i in answer.evidence_ids],
        service_name=service_name,
    )
    try:
        with workspace_session(workspace_id) as s:
            s.add(draft)
    except IntegrityError:  # a second click got there first: show that one
        with workspace_session(workspace_id) as s:
            return s.scalars(
                select(Draft.id).where(
                    Draft.lead_id == lead_id, Draft.channel == channel, Draft.version == version
                )
            ).one()
    return draft.id
