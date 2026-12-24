from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import distinct_on

from app.core.database import workspace_session
from app.core.security import Context, current_context
from app.models import Campaign, Execution, Lead, LeadScore

router = APIRouter()


class RecentCampaign(BaseModel):
    id: str
    name: str
    city: str


class DashboardOut(BaseModel):
    leads: int
    researched: int
    by_status: dict[str, int]
    average_score: float | None
    ai_cost_usd: Decimal
    campaigns: list[RecentCampaign]


@router.get("/dashboard")
def dashboard(context: Context = Depends(current_context)) -> DashboardOut:
    ws = context.workspace_id
    # Each lead counts once, by its newest score.
    latest = (
        select(LeadScore.lead_id, LeadScore.total)
        .where(LeadScore.workspace_id == ws)
        .ext(distinct_on(LeadScore.lead_id))
        .order_by(LeadScore.lead_id, LeadScore.created_at.desc(), LeadScore.revision.desc())
        .subquery()
    )
    with workspace_session(ws) as s:
        by_status = dict(
            s.execute(
                select(Lead.qualification, func.count())
                .where(Lead.workspace_id == ws)
                .group_by(Lead.qualification)
            ).all()
        )
        researched, average = s.execute(select(func.count(), func.avg(latest.c.total))).one()
        cost = s.scalar(select(func.sum(Execution.spent_usd)).where(Execution.workspace_id == ws))
        recent = s.scalars(
            select(Campaign)
            .where(Campaign.workspace_id == ws)
            .order_by(Campaign.created_at.desc())
            .limit(5)
        ).all()
        return DashboardOut(
            leads=sum(by_status.values()),
            researched=researched,
            by_status=by_status,
            average_score=None if average is None else round(float(average), 2),
            ai_cost_usd=cost or Decimal(0),
            campaigns=[RecentCampaign(id=str(c.id), name=c.name, city=c.city) for c in recent],
        )
