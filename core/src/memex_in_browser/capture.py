"""Bound and filter page content before it reaches the memory store."""

from __future__ import annotations

import base64
import binascii
import ipaddress
import re
from dataclasses import dataclass
from io import BytesIO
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
_PRIVATE_QUERY_KEYS = {"token", "access_token", "auth_token", "id_token", "api_key", "apikey",
                       "session", "session_id", "sessionid", "signature", "password"}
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
    fragment_path, _, fragment_query = unquote(parts.fragment).partition("?")
    queries = (parts.query, fragment_query or fragment_path)
    if any(key.lower() in _SEARCH_KEYS or key.lower() in _PRIVATE_QUERY_KEYS
           for query in queries for key, _ in parse_qsl(query)):
        return False
    segments = unquote(parts.path).lower().split("/") + fragment_path.lower().split("/")
    return not _SEARCH_SEGMENTS.intersection(segments)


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


def _bounded_int(value: object, minimum: int, maximum: int) -> int | None:
    if type(value) is int and minimum <= value <= maximum:
        return value
    return None


def capture_reading(value: object) -> dict | None:
    if not isinstance(value, dict):
        return None
    dwell_ms = _bounded_int(value.get("dwell_ms"), 0, 86_400_000)
    if dwell_ms is None:
        return None

    regions = []
    for raw in value.get("regions", [])[:32] if isinstance(value.get("regions"), list) else ():
        if not isinstance(raw, dict):
            continue
        identifier = _bounded_int(raw.get("id"), 1, 32)
        kind = raw.get("type")
        milliseconds = _bounded_int(raw.get("ms"), 0, 86_400_000)
        if identifier and kind in ("h1", "h2", "h3", "p", "figure", "video", "blockquote", "div", "section", "article"):
            if milliseconds is not None:
                regions.append({"id": identifier, "type": kind, "ms": milliseconds})

    clicks = []
    for raw in value.get("clicks", [])[:80] if isinstance(value.get("clicks"), list) else ():
        if not isinstance(raw, dict):
            continue
        kind = raw.get("type")
        if kind not in ("a", "button", "img", "video", "div", "span", "li"):
            continue
        region = _bounded_int(raw.get("region"), 1, 32)
        when = _bounded_int(raw.get("at_ms"), 0, 86_400_000)
        if when is None:
            continue
        target = raw.get("url")
        safe_target = capture_history(target, "") if isinstance(target, str) else None
        if isinstance(target, str) and safe_target is None:
            continue  # A click on an excluded destination is not a recorded click.
        clicks.append({"type": kind, "url": safe_target.url if safe_target else None, "region": region, "at_ms": when})

    features = {}
    raw = value.get("features")
    if isinstance(raw, dict):
        for name in ("type", "language", "price"):
            field = raw.get(name)
            if isinstance(field, str) and 0 < len(field) <= 100 and not _SECRET.search(field):
                features[name] = field

    return {"dwell_ms": dwell_ms, "regions": regions, "clicks": clicks, "features": features}


@dataclass(frozen=True)
class CapturedImage:
    url: str
    alt: str
    thumbnail: bytes


def capture_images(items: object) -> list[CapturedImage]:
    if not isinstance(items, list):
        return []
    from PIL import Image

    images = []
    for item in items[:24]:
        if not isinstance(item, dict):
            continue
        url, alt, encoded = item.get("url"), item.get("alt"), item.get("jpeg")
        if not all(isinstance(field, str) for field in (url, alt, encoded)) or len(encoded) > 24_000:
            continue
        reference = capture_history(url, alt)
        if reference is None:
            continue
        try:
            thumbnail = base64.b64decode(encoded, validate=True)
            with Image.open(BytesIO(thumbnail), formats=["JPEG"]) as image:
                if not (32 <= image.width <= 256 and 32 <= image.height <= 256):
                    continue
                image.load()
        except (binascii.Error, OSError, ValueError, Image.DecompressionBombError):
            continue
        images.append(CapturedImage(reference.url, alt.strip(), thumbnail))
    return images
