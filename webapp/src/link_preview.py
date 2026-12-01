"""The preview picture of a web page (its Open Graph or Twitter image), for Art's links; ported from Pineart.

The address comes from the user, so every address fetched, redirects included, must be a public web address. Any failure
gives None: a link without a picture is fine.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urljoin, urlparse

import httpx

MAX_HTML = 512 * 1024
MAX_IMAGE = 8 * 1024 * 1024
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; CurodavLinkPreview/1.0)"}
_META = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
_KEYS = {"og:image", "og:image:url", "og:image:secure_url", "twitter:image", "twitter:image:src"}


def public(url: str) -> bool:
    """Whether the address is http(s) and its host resolves only to public addresses."""
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    try:
        found = socket.getaddrinfo(parsed.hostname, None)
    except (socket.gaierror, UnicodeError):
        return False
    return bool(found) and all(ipaddress.ip_address(info[4][0]).is_global for info in found)


def image_url(html: str, base: str) -> str | None:
    for tag in _META.finditer(html):
        attrs = {m.group(1).lower(): m.group(2) if m.group(2) is not None else m.group(3) for m in _ATTR.finditer(tag.group(0))}
        if (attrs.get("property") or attrs.get("name") or "").lower() in _KEYS and attrs.get("content"):
            return urljoin(base, attrs["content"])
    return None


def _get(client: httpx.Client, url: str, most: int) -> tuple[bytes, str] | None:
    for _ in range(4):
        if not public(url):
            return None
        with client.stream("GET", url, headers=HEADERS) as response:
            if response.is_redirect:
                url = urljoin(url, response.headers.get("location", ""))
                continue
            if response.status_code != 200:
                return None
            data = b""
            for chunk in response.iter_bytes():
                data += chunk
                if len(data) > most:
                    break
            return data, url
    return None


def fetch(url: str) -> bytes | None:
    try:
        with httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0), follow_redirects=False) as client:
            page = _get(client, url, MAX_HTML)
            found = image_url(page[0].decode("utf-8", "replace"), page[1]) if page else None
            picture = _get(client, found, MAX_IMAGE) if found else None
            return picture[0] if picture and len(picture[0]) <= MAX_IMAGE else None
    except (httpx.HTTPError, ValueError):
        return None
