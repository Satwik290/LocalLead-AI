import uuid

from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import RunEvent


def emit(
    session: Session,
    workspace_id: uuid.UUID,
    execution_id: uuid.UUID,
    lead_id: uuid.UUID | None,
    kind: str,
    *,
    key: str | None = None,
    **data,
) -> None:
    """Record something a person watching the run should see.

    Give a key to anything a replayed step could say again: the second time is ignored.
    """
    session.execute(
        insert(RunEvent)
        .values(
            id=uuid.uuid4(),
            workspace_id=workspace_id,
            execution_id=execution_id,
            lead_id=lead_id,
            type=kind,
            data=data,
            key=key,
        )
        .on_conflict_do_nothing(index_elements=["execution_id", "key"])
    )
