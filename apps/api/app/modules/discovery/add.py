"""Turn the loaded places that fit a campaign into its leads."""

import uuid

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.models import Campaign, CampaignLead, LeadScore, LeadSource, Place, Workspace
from app.modules.leads import importer

SOURCE = "openstreetmap:"


def _category(name: str) -> str:
    return name.strip().casefold().rstrip("s")  # "Hotels" means "hotel"


def discover(session: Session, campaign_id: uuid.UUID) -> dict:
    """Add matching places until the campaign's target are waiting. Safe to run again."""
    campaign = session.get(Campaign, campaign_id)
    ws = campaign.workspace_id
    # The same lock add_lead takes, so two clicks cannot both add a place.
    session.execute(text("select pg_advisory_xact_lock(hashtext(:w))"), {"w": str(ws)})
    wanted = {_category(c) for c in campaign.categories}
    in_city = session.scalars(
        select(Place).where(
            Place.country == session.get(Workspace, ws).country,
            func.lower(Place.city) == campaign.city.strip().lower(),
        )
    )
    places = sorted(
        (p for p in in_city if _category(p.category) in wanted),
        key=lambda p: (not p.website, not p.phone, p.name, p.osm_id),
    )
    members = set(
        session.scalars(select(CampaignLead.lead_id).where(CampaignLead.campaign_id == campaign_id))
    )
    known = dict(
        session.execute(
            select(LeadSource.source, LeadSource.lead_id).where(
                LeadSource.workspace_id == ws, LeadSource.source.startswith(SOURCE)
            )
        ).all()
    )
    # "Leads per run": the ones already researched do not take up room.
    scored = set(
        session.scalars(select(LeadScore.lead_id).where(LeadScore.campaign_id == campaign_id))
    )
    waiting = len(members - scored)
    counts = {"found": len(places), "added": 0, "merged": 0, "flagged": 0}
    counts["full"] = bool(places) and waiting >= campaign.target_count
    for place in places:
        if waiting >= campaign.target_count:
            break
        lead_id = known.get(SOURCE + place.osm_id)
        if lead_id is not None:
            if lead_id in members:
                continue
            importer.add_to_campaign(session, ws, campaign_id, lead_id)
            outcome = "merged"
        else:
            row = importer.LeadRow(
                **{f: getattr(place, f, "") for f in importer.FIELDS if f != "size"}
            )
            result = importer.add_lead(session, campaign_id, row, SOURCE + place.osm_id)
            lead_id = result.lead_id
            outcome = "added" if result.outcome == "created" else result.outcome
        counts[outcome] += 1
        waiting += lead_id not in members
        members.add(lead_id)
    return counts
