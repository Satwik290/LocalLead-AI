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
CUT = "[page cut off here]"
MAX_MARKS = 1500
_CHATS = (
    "tawk.to", "intercom", "crisp.chat", "zendesk", "zopim", "tidio", "drift", "livechat",
    "freshchat", "wati.io", "interakt", "gallabox",
)  # fmt: skip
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


def _host(url: str) -> str:
    try:
        return urlsplit(url).hostname or ""
    except ValueError:
        return ""


def _marks(tree: LexborHTMLParser, home: str) -> str:
    """Plain notes about what the page does, not only what it says: forms, embeds, chat."""
    found: dict[str, None] = {}
    for script in tree.css("script[src]"):
        host = _host(script.attributes.get("src") or "")
        if any(name in host for name in _CHATS):
            found[f"[chat widget: {host}]"] = None
    for frame in tree.css("iframe[src]"):
        if host := _host(frame.attributes.get("src") or ""):
            found[f"[embedded: {host}]"] = None
    for form in tree.css("form"):
        parts = []
        for field in form.css("input, textarea, select"):
            a = field.attributes
            kind = (a.get("type") or "").lower()
            if kind in ("hidden", "checkbox", "radio"):
                continue
            # Only a button shows its value to a visitor.
            label = a.get("value") if kind in ("submit", "button") else None
            parts.append(
                a.get("placeholder") or a.get("aria-label") or label or a.get("name") or ""
            )
        parts += [b.text(separator=" ") for b in form.css("button")]
        found[f"[form: {', '.join(filter(None, map(_squash, parts)))[:200]}]"] = None
    for a in tree.css("a[href]"):
        host = _host(a.attributes.get("href") or "")
        if host and registered_domain(host) != home:
            label = _squash(a.text(separator=" "))[:60]
            found[f"[external link: {label} -> {host}]"] = None
    return " ".join(found)[:MAX_MARKS]


def read_page(html: str, url: str) -> PageContent:
    tree = LexborHTMLParser(html)
    has_script = tree.css_first("script") is not None
    title_node = tree.css_first("title")
    title = _squash(title_node.text()) if title_node else ""
    home = registered_domain(urlsplit(url).hostname or "")
    marks = _marks(tree, home)  # before the scripts and frames are removed
    for node in tree.css(_HIDDEN):
        node.decompose()
    body = tree.body
    text = _squash(body.text(separator=" ")) if body else ""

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
    # Notes go first so they are never cut off.
    shown = f"{marks} {text}".strip()
    if len(shown) > MAX_TEXT:
        shown = f"{shown[: MAX_TEXT - len(CUT) - 1]} {CUT}"
    return PageContent(title[:200], shown, list(links.values())[:MAX_LINKS], reason is None, reason)


def mask_contacts(text: str) -> str:
    """Hide email addresses and phone numbers before text is sent to an AI provider."""

    def mask(match: re.Match) -> str:
        found = match.group()
        digits = sum(c.isdigit() for c in found)
        is_phone = digits >= 10 or (found.startswith("+") and digits >= 8)
        return "[phone]" if is_phone else found

    return _NUMBER.sub(mask, _EMAIL.sub("[email]", text))
