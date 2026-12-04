"""Bound and filter page content before it reaches the memory store."""

from __future__ import annotations

import ipaddress
import re
from dataclasses import dataclass
from urllib.parse import parse_qsl, unquote, urlsplit

MAX_URL = 4096
MAX_TITLE = 300
MAX_BODY = 64_000

DEFAULT_EXCLUDED_DOMAINS = (
    "bankofamerica.com", "chase.com", "wellsfargo.com", "citi.com",
    "kbfg.com", "kbstar.com", "shinhan.com", "wooribank.com",
    "hanabank.com", "kakaobank.com", "tossbank.com", "nhbank.com",
    "paypal.com", "fidelity.com", "schwab.com", "vanguard.com",
    "mayoclinic.org", "mychart.com", "nhs.uk", "hira.or.kr",
    "nhis.or.kr", "1339.or.kr",
)
_SEARCH_KEYS = {"q", "query", "search_query", "keyword", "keywords", "wd"}
_SEARCH_SEGMENTS = {"search", "search.php", "search.cgi", "search.aspx", "results"}
_SECRET = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----"
    r"|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b"
    r"|\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}\b"
    r"|\bsk-(?:proj-)?[A-Za-z0-9_-]{20,}\b"
    r"|\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{16,}\b"
)


@dataclass(frozen=True)
class CapturedPage:
    url: str
    title: str
    body: str


def _allowed_url(url: str) -> bool:
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").rstrip(".").lower()
        parts.port  # rejects non-numeric or out-of-range ports
    except ValueError:
        return False
    if parts.scheme not in {"http", "https"} or not host or parts.username is not None:
        return False
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        if "." not in host or host.endswith((".local", ".localhost", ".internal", ".lan", ".home")):
            return False
    else:
        if not address.is_global:
            return False
    if any(host == domain or host.endswith("." + domain) for domain in DEFAULT_EXCLUDED_DOMAINS):
        return False
    if any(key.lower() in _SEARCH_KEYS for key, _ in parse_qsl(parts.query)):
        return False
    return not _SEARCH_SEGMENTS.intersection(unquote(parts.path).lower().split("/"))


def capture_history(url: str, title: str) -> CapturedPage | None:
    url, title = url.strip(), title.strip()
    if not (0 < len(url) <= MAX_URL and len(title) <= MAX_TITLE):
        return None
    if any(ch.isspace() or ord(ch) < 32 for ch in url) or "\\" in url:
        return None
    if not _allowed_url(url) or _SECRET.search(unquote(url)) or _SECRET.search(title):
        return None
    return CapturedPage(url, title or url, "")


def capture_page(url: str, title: str, body: str) -> CapturedPage | None:
    body = body.strip()
    if not 0 < len(body) <= MAX_BODY or _SECRET.search(body):
        return None
    history = capture_history(url, title)
    if history is None:
        return None
    return CapturedPage(history.url, history.title, body)
