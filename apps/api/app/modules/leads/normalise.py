import re
import unicodedata
from dataclasses import dataclass
from typing import Literal
from urllib.parse import urlsplit, urlunsplit

import phonenumbers
import tldextract

# The bundled suffix list only (no download). Private suffixes keep a.wixsite.com and
# b.wixsite.com apart.
_extract = tldextract.TLDExtract(
    cache_dir=None, suffix_list_urls=(), include_psl_private_domains=True
)

# Sites where many businesses have a page: never a business's own website, never a duplicate key.
SHARED_DOMAINS = {
    "facebook.com", "fb.com", "instagram.com", "linkedin.com", "x.com", "twitter.com",
    "youtube.com", "youtu.be", "whatsapp.com", "wa.me", "justdial.com", "indiamart.com",
    "zomato.com", "swiggy.com", "booking.com", "makemytrip.com", "linktr.ee", "g.page",
    "goo.gl", "bit.ly", "fb.me", "t.me", "business.site", "oyorooms.com", "agoda.com",
    "goibibo.com", "sulekha.com",
}  # fmt: skip
SHARED_NAMES = {"google", "tripadvisor"}  # many country endings

_NOTHING = {"", "n/a", "na", "-", "none", "nil", "no", "null"}
_LEGAL = {"pvt", "private", "ltd", "limited", "llp", "co", "inc"}


@dataclass(frozen=True)
class Website:
    url: str | None
    domain: str | None
    kind: Literal["own", "none", "shared"]


NO_WEBSITE = Website(None, None, "none")


def registered_domain(host: str) -> str:
    """The part of a host name that someone registered: www.shop.co.in -> shop.co.in."""
    found = _extract(host)
    return f"{found.domain}.{found.suffix}" if found.domain and found.suffix else host


def normalise_name(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).casefold()
    # Keep letters, marks and digits: Odia and Hindi vowel signs are "marks".
    cleaned = "".join(c if unicodedata.category(c)[0] in "LMN" else " " for c in s)
    words = cleaned.split()
    return " ".join(w for w in words if w not in _LEGAL) or " ".join(words)


def normalise_phone(s: str, country: str) -> str | None:
    if re.search(r"\dE\+\d", s, re.IGNORECASE):  # a spreadsheet turned it into 9.19876E+11
        return None
    try:
        number = phonenumbers.parse(s, country)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(number):
        return None
    return phonenumbers.format_number(number, phonenumbers.PhoneNumberFormat.E164)


def normalise_website(s: str | None) -> Website:
    s = (s or "").strip()
    if s.casefold() in _NOTHING or any(c.isspace() for c in s):
        return NO_WEBSITE
    if "://" not in s:
        s = "https://" + s
    try:
        parts = urlsplit(s)
        host = (parts.hostname or "").rstrip(".")
        port = parts.port
    except ValueError:
        return NO_WEBSITE
    found = _extract(host)
    if parts.scheme.lower() not in ("http", "https") or not found.domain or not found.suffix:
        return NO_WEBSITE
    domain = f"{found.domain}.{found.suffix}"
    netloc = host if port is None else f"{host}:{port}"
    url = urlunsplit((parts.scheme.lower(), netloc, parts.path, parts.query, ""))
    # business.site is in the private suffix list, so it shows up as the suffix.
    if domain in SHARED_DOMAINS or found.suffix in SHARED_DOMAINS or found.domain in SHARED_NAMES:
        return Website(url, None, "shared")
    return Website(url, domain, "own")
