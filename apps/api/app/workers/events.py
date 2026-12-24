import uuid

from sqlalchemy.orm import Session

from app.models import RunEvent


def emit(
    session: Session,
    workspace_id: uuid.UUID,
    execution_id: uuid.UUID,
    lead_id: uuid.UUID | None,
    kind: str,
    **data,
) -> None:
    """Record something a person watching the run should see."""
    session.add(
        RunEvent(
            workspace_id=workspace_id,
            execution_id=execution_id,
            lead_id=lead_id,
            type=kind,
            data=data,
        )
    )
