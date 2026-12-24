import uuid

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session


def get_owned(session: Session, model, row_id: uuid.UUID, workspace_id: uuid.UUID):
    """The row, only if it belongs to this workspace (also enforced by Row-Level Security)."""
    row = session.scalars(
        select(model).where(model.id == row_id, model.workspace_id == workspace_id)
    ).first()
    if row is None:
        raise HTTPException(404, "Not found")
    return row
