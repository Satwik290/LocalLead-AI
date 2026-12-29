"""What may be stored as evidence. Code, not the AI, decides how much each item counts."""

import hashlib
import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel

from app.modules.research.page import CUT, Link

# Sources that mean "nobody read this on a page"; the second is for leads only OSM listed.
IMPORTED_SOURCES = ("provided by user", "from OpenStreetMap")

Topic = Literal[
    "offering",
    "online_booking",
    "online_store",
    "contact_form",
    "customer_chat",
    "customer_login",
    "business_size",
    "technology",
    "website_presence",
    "other",
]

# Features that can be "not seen", with the words that mark a page worth checking first.
FEATURES: dict[str, tuple[str, tuple[str, ...]]] = {
    "online_booking": ("Online booking", ("book", "reserv", "room", "table", "appoint")),
    "online_store": ("Online store", ("shop", "store", "product", "cart", "menu")),
    "contact_form": ("Contact form", ("contact",)),
    "customer_chat": ("Customer chat", ()),
    "customer_login": ("Customer login", ("login", "account", "portal")),
}
CONFIDENCE = {"confirmed": 100, "absence": 70, "inference": 40, "missing": 0}
_NEGATION = re.compile(
    r"\b(no|not|without|lacks?|missing|absent|cannot|can't|isn't|doesn't|don't)\b", re.IGNORECASE
)


class EvidenceDraft(BaseModel):
    kind: Literal["observation", "absence", "inference"]
    topic: Topic
    claim: str
    page_url: str | None = None
    excerpt: str | None = None
    based_on: list[uuid.UUID] = []


class Rejected(ValueError):
    pass


@dataclass(frozen=True)
class PageView:
    url: str
    text: str  # as the AI saw it, with contacts masked
    readable: bool
    links: list[Link]


@dataclass(frozen=True)
class ReportView:
    home_url: str | None
    pages: list[PageView]
    confirmed_ids: set[uuid.UUID]


@dataclass(frozen=True)
class Evidence:
    kind: str
    topic: str
    classification: str
    claim: str
    source: str
    source_url: str | None
    excerpt: str | None
    confidence: int
    pages_read: list[str] = field(default_factory=list)
    based_on: list[uuid.UUID] = field(default_factory=list)
    dedupe_key: str = ""


def comparable(text: str) -> str:
    """Ignore differences a person would not see: width, quote style, spacing, case."""
    text = unicodedata.normalize("NFKC", text)
    text = text.translate(str.maketrans("\u2018\u2019\u201c\u201d\u2013\u2014", "''\"\"--"))
    return " ".join(text.replace("\u200b", "").split()).casefold()


def _same_page(a: str, b: str) -> bool:
    return a.rstrip("/") == b.rstrip("/")


def _key(*parts: str) -> str:
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def accept(draft: EvidenceDraft, report: ReportView) -> Evidence:
    if draft.kind == "observation":
        return _observation(draft, report)
    if draft.kind == "absence":
        return _absence(draft, report)
    if not draft.based_on or not set(draft.based_on) <= report.confirmed_ids:
        raise Rejected("no_confirmed_basis")
    return Evidence(
        "inference", draft.topic, "inference", draft.claim[:300], "website", None, None,
        CONFIDENCE["inference"], based_on=list(draft.based_on),
        dedupe_key=_key("inference", draft.topic, comparable(draft.claim)),
    )  # fmt: skip


def _observation(draft: EvidenceDraft, report: ReportView) -> Evidence:
    page = next(
        (p for p in report.pages if draft.page_url and _same_page(p.url, draft.page_url)), None
    )
    if page is None:
        raise Rejected("unknown_page")
    excerpt = " ".join((draft.excerpt or "").split())
    if not 8 <= len(excerpt) <= 300:
        raise Rejected("bad_excerpt")
    if comparable(excerpt) not in comparable(page.text):
        raise Rejected("excerpt_not_found")
    if _NEGATION.search(comparable(draft.claim)) and not _NEGATION.search(comparable(excerpt)):
        raise Rejected("use_absence")
    return Evidence(
        "observation", draft.topic, "confirmed", draft.claim[:300], "website", page.url, excerpt,
        CONFIDENCE["confirmed"],
        dedupe_key=_key("observation", draft.topic, page.url.rstrip("/"), comparable(excerpt)),
    )  # fmt: skip


def _relevant(link: Link, words: tuple[str, ...]) -> bool:
    haystack = f"{link.label} {urlsplit(link.url).path}".casefold()
    return any(w in haystack for w in words)


def _absence(draft: EvidenceDraft, report: ReportView) -> Evidence:
    if draft.topic not in FEATURES:
        raise Rejected("not_a_feature")
    name, words = FEATURES[draft.topic]
    readable = [p for p in report.pages if p.readable]
    home_read = any(report.home_url and _same_page(p.url, report.home_url) for p in readable)
    wanted = [x.url for p in report.pages for x in p.links if _relevant(x, words)]
    checked = not wanted or any(_same_page(p.url, u) for p in readable for u in wanted)
    checked = checked and not any(p.text.endswith(CUT) for p in readable)
    paths = [urlsplit(p.url).path or "/" for p in readable]
    if home_read and checked:
        classification, confidence = "inference", CONFIDENCE["absence"]
        claim = f"{name} not seen on the pages read"
    else:
        classification, confidence = "missing", CONFIDENCE["missing"]
        claim = f"Could not check for {name.lower()}: the relevant pages were not read"
    return Evidence(
        "absence", draft.topic, classification, claim, "website", report.home_url, None,
        confidence, pages_read=paths, dedupe_key=_key("absence", draft.topic),
    )  # fmt: skip
