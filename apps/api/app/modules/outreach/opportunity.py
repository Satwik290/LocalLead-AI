"""What the stored research says is worth offering. Worked out, not asked of the AI."""

from dataclasses import dataclass

from app.modules.research.evidence import IMPORTED_SOURCES

QUESTIONS = ("need_visible", "current_solution", "problem_match")


@dataclass(frozen=True)
class Opportunity:
    service: str
    observed: list[str]
    inferred: list[str]


def opportunity(service: str, snapshot: dict, evidence: list) -> Opportunity:
    """Facts the score relied on for the need, apart from what was only inferred."""
    cited = {i for q in QUESTIONS for i in snapshot["answers"].get(q, {}).get("evidence_ids", [])}
    used = [e for e in evidence if str(e.id) in cited]
    return Opportunity(
        service,
        [
            str(e.id)
            for e in used
            if e.classification == "confirmed" and e.source not in IMPORTED_SOURCES
        ],
        [str(e.id) for e in used if e.classification == "inference"],
    )
