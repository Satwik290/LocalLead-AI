"""Rubric version 1: the fixed questions and options the AI chooses from."""

import uuid
from typing import Literal

from pydantic import BaseModel

RUBRIC_VERSION = "1"


class _Answer(BaseModel):
    evidence_ids: list[uuid.UUID] = []
    reason: str


class IndustryAnswer(_Answer):
    choice: Literal["target", "related", "unclear", "excluded"]


class SizeAnswer(_Answer):
    choice: Literal["match", "unclear", "mismatch"]


class NeedAnswer(_Answer):
    choice: Literal["strong", "some", "unclear", "none"]


class SolutionAnswer(_Answer):
    choice: Literal["none_seen", "basic", "unclear", "adequate", "strong"]


class MatchAnswer(_Answer):
    choice: Literal["direct", "partial", "unclear", "weak"]


class RubricAnswers(BaseModel):
    industry_match: IndustryAnswer
    size_match: SizeAnswer
    need_visible: NeedAnswer
    current_solution: SolutionAnswer
    service_match: MatchAnswer
    problem_match: MatchAnswer


MATCH_POINTS = {"direct": 100, "partial": 60, "unclear": 40, "weak": 10}
POINTS: dict[str, dict[str, int]] = {
    "industry_match": {"target": 100, "related": 60, "unclear": 40, "excluded": 0},
    "location_match": {"covered": 100, "not_covered": 20},
    "size_match": {"match": 100, "unclear": 50, "mismatch": 10},
    "need_visible": {"strong": 100, "some": 65, "unclear": 40, "none": 10},
    "current_solution": {"none_seen": 100, "basic": 70, "unclear": 40, "adequate": 25, "strong": 0},
    "website_presence": {"none": 100},
    "service_match": MATCH_POINTS,
    "problem_match": MATCH_POINTS,
}

QUESTIONS = """\
industry_match: is this business in an industry the service targets? target, related, unclear,
  excluded (it is on the excluded list).
size_match: does the business size fit the preferred size? match, unclear, mismatch.
need_visible: does the evidence show a problem this service solves? strong, some, unclear, none.
current_solution: how well is that problem already handled on their website? none_seen, basic,
  unclear, adequate, strong.
service_match: how directly does the service fit this business? direct, partial, unclear, weak.
problem_match: do the problems the service solves appear here? direct, partial, unclear, weak."""
