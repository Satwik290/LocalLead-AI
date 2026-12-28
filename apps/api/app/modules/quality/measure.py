"""Compare the app's judgement with a person's. No database and no AI here."""

from collections import Counter
from dataclasses import dataclass
from decimal import Decimal

from app.modules.leads.importer import read_csv
from app.modules.quality.pairs import duplicates_left

LEVELS = ("low", "medium", "high")
STATUSES = ("QUALIFIED", "POTENTIAL", "NOT_QUALIFIED", "NEEDS_REVIEW")


@dataclass(frozen=True)
class Label:
    fit: str
    opportunity: str
    status: str


def read_labels(raw: bytes, ids: set[str] | None = None) -> dict[str, Label]:
    """Labels by business id. With ids, other rows are not even checked."""
    columns, rows = read_csv(raw)
    names = {c.strip().casefold(): c for c in columns}
    if not {"id", "fit", "opportunity", "status"} <= names.keys():
        raise ValueError("labels.csv needs the columns id, fit, opportunity and status")
    labels = {}
    for number, row in enumerate(rows, start=2):
        key = row[names["id"]]
        if ids is not None and key not in ids:
            continue
        fit, opportunity = (row[names[c]].lower() for c in ("fit", "opportunity"))
        status = row[names["status"]].upper()
        if fit not in LEVELS or opportunity not in LEVELS or status not in STATUSES:
            raise ValueError(f"labels.csv row {number} has a value that is not allowed")
        labels[key] = Label(fit, opportunity, status)
    return labels


def level(score: Decimal) -> str:
    return "low" if score < 40 else "medium" if score < 70 else "high"


def totals(labels: dict[str, Label], results: list[dict]) -> dict:
    """Every labelled business counts; one with no score is a miss."""
    by_id = {r["id"]: r for r in results}
    count = len(labels)
    confusion: dict[str, Counter] = {}
    scored = status = fit = opportunity = 0
    for key, label in labels.items():
        result = by_id.get(key) or {}
        app_status = result.get("status")
        confusion.setdefault(label.status, Counter())[app_status or "NO_SCORE"] += 1
        if app_status is None:
            continue
        scored += 1
        status += app_status == label.status
        fit += level(Decimal(result["fit"])) == label.fit
        opportunity += level(Decimal(result["opportunity"])) == label.opportunity
    steps = sum(r["steps"] for r in results)
    return {
        "businesses": count,
        "scored": scored,
        "status_agreement": status / count if count else 0,
        "fit_agreement": fit / count if count else 0,
        "opportunity_agreement": opportunity / count if count else 0,
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "valid_output": sum(r["valid_steps"] for r in results) / steps if steps else None,
        "cost_per_lead_usd": float(sum(Decimal(r["cost_usd"]) for r in results) / count)
        if count else 0,
        "seconds_per_lead": sum(r["seconds"] for r in results) / count if count else 0,
        "duplicates_left": duplicates_left(),
        "models": sorted({m for r in results for m in r["models"]}),
    }  # fmt: skip
