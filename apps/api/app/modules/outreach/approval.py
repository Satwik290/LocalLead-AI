"""Editing, approving and the simulated send. Nothing here can reach anyone."""

import hashlib
import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Activity, Approval, Draft, Lead
from app.modules.outreach.draft import current, newest_version


class Refused(Exception):
    pass


def content_hash(session: Session, draft: Draft) -> str:
    """What was approved: the words, who gets them, and the score they rested on."""
    score, _ = current(session, draft.lead_id)
    parts = [draft.subject, draft.body, draft.recipient, draft.channel, draft.version,
             str(draft.lead_id), str(score and score.id)]  # fmt: skip
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def _check_newest(session: Session, draft: Draft) -> None:
    """Lock the lead first, so versions, approvals and sends happen one at a time."""
    session.get(Lead, draft.lead_id, with_for_update=True)
    if draft.version != newest_version(session, draft.lead_id, draft.channel):
        raise Refused("A newer version of this draft exists")


def _check_evidence(session: Session, draft: Draft) -> None:
    _, rows = current(session, draft.lead_id)
    standing = {str(e.id) for e in rows if e.classification != "missing"}
    if not set(draft.evidence_ids) <= standing:
        raise Refused("The research changed since this draft was written. Generate a new one")


def edit(session: Session, draft: Draft, subject, body: str, recipient) -> Draft:
    _check_newest(session, draft)
    new = Draft(
        workspace_id=draft.workspace_id,
        lead_id=draft.lead_id,
        execution_id=draft.execution_id,
        channel=draft.channel,
        version=draft.version + 1,
        recipient=recipient,
        subject=subject if draft.channel == "email" else None,
        body=body,
        evidence_ids=draft.evidence_ids,
        service_name=draft.service_name,
    )
    session.add(new)
    session.flush()
    return new


def approval_of(session: Session, draft: Draft) -> Approval | None:
    """The approval, only while it still matches what would be sent."""
    row = session.scalars(select(Approval).where(Approval.draft_id == draft.id)).first()
    return row if row and row.content_hash == content_hash(session, draft) else None


def was_sent(session: Session, draft: Draft) -> bool:
    """Whether this version was ever sent, whatever has changed since."""
    query = select(Activity.id).join(Approval, Approval.id == Activity.approval_id)
    return session.scalars(query.where(Approval.draft_id == draft.id)).first() is not None


def approve(session: Session, draft: Draft, user_id: uuid.UUID) -> None:
    _check_newest(session, draft)
    if not draft.recipient:
        raise Refused("Add a recipient before approving")
    _check_evidence(session, draft)
    if approval_of(session, draft):
        return
    stamp = content_hash(session, draft)  # first: a query would save a half-made row
    row = session.scalars(select(Approval).where(Approval.draft_id == draft.id)).first()
    if row is None:
        session.add(
            Approval(
                workspace_id=draft.workspace_id,
                draft_id=draft.id,
                content_hash=stamp,
                approved_by=user_id,
            )
        )
    else:
        row.content_hash, row.approved_by = stamp, user_id


def send(session: Session, draft: Draft) -> None:
    """Every check a real send would need, then only a record that it happened."""
    _check_newest(session, draft)
    approval = approval_of(session, draft)
    if not draft.recipient or approval is None:
        raise Refused("Approve this draft before sending it")
    _check_evidence(session, draft)
    if session.scalars(select(Activity).where(Activity.approval_id == approval.id)).first():
        raise Refused("This approval has already been used")
    session.add(
        Activity(
            workspace_id=draft.workspace_id,
            lead_id=draft.lead_id,
            kind="simulated_send",
            approval_id=approval.id,
        )
    )
