import re
from dataclasses import dataclass
from urllib.parse import urldefrag, urljoin, urlsplit

from selectolax.lexbor import LexborHTMLParser

from app.modules.leads.normalise import registered_domain

MIN_TEXT = 200
MAX_TEXT = 20_000
MAX_LINKS = 60
PARKED = (
    "this domain is for sale",
    "buy this domain",
    "domain is parked",
    "parked free",
    "domain may be for sale",
)
_HIDDEN = (
    "script, style, noscript, template, svg, iframe, [hidden], [aria-hidden='true'], "
    "[style*='display:none'], [style*='display: none'], "
    "[style*='visibility:hidden'], [style*='visibility: hidden']"
)
_FILES = (".pdf", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".zip", ".doc", ".docx", ".mp4")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_NUMBER = re.compile(r"\+?\(?\d[\d\s().-]{6,}\d")


@dataclass(frozen=True)
class Link:
    url: str
    label: str


@dataclass(frozen=True)
class PageContent:
    title: str
    text: str
    links: list[Link]
    readable: bool
    reason: str | None


def _squash(s: str) -> str:
    return " ".join(s.split())


def read_page(html: str, url: str) -> PageContent:
    tree = LexborHTMLParser(html)
    has_script = tree.css_first("script") is not None
    title_node = tree.css_first("title")
    title = _squash(title_node.text()) if title_node else ""
    for node in tree.css(_HIDDEN):
        node.decompose()
    body = tree.body
    text = _squash(body.text(separator=" ")) if body else ""

    home = registered_domain(urlsplit(url).hostname or "")
    links: dict[str, Link] = {}
    for a in tree.css("a[href]"):
        href = (a.attributes.get("href") or "").strip()
        if not href or href.startswith("#"):
            continue
        try:
            target = urldefrag(urljoin(url, href)).url
            parts = urlsplit(target)
            host = parts.hostname or ""
        except ValueError:
            continue
        if parts.scheme not in ("http", "https") or registered_domain(host) != home:
            continue
        if parts.path.lower().endswith(_FILES) or target.rstrip("/") == url.rstrip("/"):
            continue
        label = _squash(a.text(separator=" ") or a.attributes.get("aria-label") or "")
        links.setdefault(target, Link(target, label[:80]))

    lowered = f"{title} {text}".casefold()
    if any(phrase in lowered for phrase in PARKED):
        reason = "parked"
    elif len(text) < MIN_TEXT:
        reason = "needs_scripts" if has_script else "too_little_text"
    else:
        reason = None
    return PageContent(
        title[:200], text[:MAX_TEXT], list(links.values())[:MAX_LINKS], reason is None, reason
    )


def mask_contacts(text: str) -> str:
    """Hide email addresses and phone numbers before text is sent to an AI provider."""

    def mask(match: re.Match) -> str:
        found = match.group()
        digits = sum(c.isdigit() for c in found)
        is_phone = digits >= 10 or (found.startswith("+") and digits >= 8)
        return "[phone]" if is_phone else found

    return _NUMBER.sub(mask, _EMAIL.sub("[email]", text))
