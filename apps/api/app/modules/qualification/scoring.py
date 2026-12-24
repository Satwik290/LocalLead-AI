"""Turns rubric answers into scores. No AI here: the same inputs give the same numbers."""

import uuid
from dataclasses import asdict, dataclass
from decimal import ROUND_HALF_UP, Decimal

from app.modules.qualification.rubric import POINTS, RUBRIC_VERSION, RubricAnswers

DEFAULT_WEIGHTS = {
    "fit": Decimal("0.30"),
    "opportunity": Decimal("0.35"),
    "relevance": Decimal("0.20"),
    "confidence": Decimal("0.15"),
}
FACTORS = {
    "fit": {"industry_match": "0.5", "location_match": "0.25", "size_match": "0.25"},
    "opportunity": {"need_visible": "0.6", "current_solution": "0.4"},
    "relevance": {"service_match": "0.6", "problem_match": "0.4"},
}
MIN_CONFIDENCE = 40
POTENTIAL_MARGIN = 15


@dataclass(frozen=True)
class Item:
    """The parts of a piece of evidence that affect a score."""

    id: uuid.UUID
    kind: str
    topic: str
    classification: str
    source: str

    @property
    def backing(self) -> int:
        if self.classification == "confirmed":
            return 100
        if self.classification == "inference":
            return 70 if self.kind == "absence" else 40
        return 0


@dataclass(frozen=True)
class ScoreResult:
    fit: Decimal
    opportunity: Decimal
    relevance: Decimal
    confidence: Decimal
    total: Decimal
    status: str
    snapshot: dict


def round_score(value: Decimal) -> Decimal:
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def total(fit, opportunity, relevance, confidence, weights=DEFAULT_WEIGHTS) -> Decimal:
    parts = {
        "fit": fit,
        "opportunity": opportunity,
        "relevance": relevance,
        "confidence": confidence,
    }
    return round_score(sum(Decimal(str(parts[k])) * weights[k] for k in weights))


def status(value, confidence, website_status: str, min_score: int) -> str:
    if confidence < MIN_CONFIDENCE or website_status in ("none_listed", "unreadable"):
        return "NEEDS_REVIEW"
    value = Decimal(str(value))
    if value >= min_score:
        return "QUALIFIED"
    return "POTENTIAL" if value >= min_score - POTENTIAL_MARGIN else "NOT_QUALIFIED"


def score(
    answers: RubricAnswers,
    evidence: list[Item],
    website_status: str,
    weights: dict[str, Decimal],
    min_score: int,
    *,
    location_covered: bool,
) -> ScoreResult:
    by_id = {item.id: item for item in evidence}
    choices: dict[str, str] = {}
    backing: dict[str, int] = {}

    for question, answer in answers:
        unknown = [i for i in answer.evidence_ids if i not in by_id]
        if unknown:
            raise ValueError(f"{question} cites evidence that does not exist")
        cited = [by_id[i].backing for i in answer.evidence_ids]
        # An answer with nothing to cite is a guess, so it counts as unclear.
        choices[question] = answer.choice if cited else "unclear"
        backing[question] = max(cited, default=0) if choices[question] != "unclear" else 0

    choices["location_match"] = "covered" if location_covered else "not_covered"
    backing["location_match"] = 100  # the city came from the user

    opportunity_questions = dict(FACTORS["opportunity"])
    if website_status in ("none_listed", "confirmed_none"):
        weight = opportunity_questions.pop("current_solution")
        opportunity_questions["website_presence"] = weight
        del choices["current_solution"], backing["current_solution"]
        choices["website_presence"] = "none"
        backing["website_presence"] = max(
            (i.backing for i in evidence if i.topic == "website_presence"), default=0
        )
    elif website_status == "unreadable":
        choices["current_solution"], backing["current_solution"] = "unclear", 0

    values = {}
    for factor, questions in {**FACTORS, "opportunity": opportunity_questions}.items():
        values[factor] = round_score(
            sum(POINTS[q][choices[q]] * Decimal(w) for q, w in questions.items())
        )
    values["confidence"] = round_score(Decimal(sum(backing.values())) / len(backing))
    value = total(**values, weights=weights)
    snapshot = {
        "rubric_version": RUBRIC_VERSION,
        "answers": answers.model_dump(mode="json"),
        "evidence": [{**asdict(i), "id": str(i.id)} for i in evidence],
        "location_covered": location_covered,
        "website_status": website_status,
        "weights": {k: str(v) for k, v in weights.items()},
        "min_score": min_score,
        "choices": choices,
        "backing": backing,
    }
    return ScoreResult(
        **values,
        total=value,
        status=status(value, values["confidence"], website_status, min_score),
        snapshot=snapshot,
    )


def rescore(snapshot: dict) -> ScoreResult:
    """Recalculate from what was stored with a score."""
    if snapshot["rubric_version"] != RUBRIC_VERSION:
        raise ValueError("this score used another rubric version")
    return score(
        RubricAnswers.model_validate(snapshot["answers"]),
        [Item(**{**i, "id": uuid.UUID(i["id"])}) for i in snapshot["evidence"]],
        snapshot["website_status"],
        {k: Decimal(v) for k, v in snapshot["weights"].items()},
        snapshot["min_score"],
        location_covered=snapshot["location_covered"],
    )
