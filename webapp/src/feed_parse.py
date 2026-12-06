"""Reading a feed: RSS 2.0, RSS 1.0 and Atom into plain items, finding the feed behind a page, and OPML.

Pure functions, no network. Only the title and the first lines of each article are kept (features/rss-reader.md).
"""

from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin

SUMMARY = 400
_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\s+")
_LINK = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_ATTR = re.compile(r'([\w:-]+)\s*=\s*(?:"([^"]*)"|\'([^\']*)\')')
FEED_TYPES = ("application/rss+xml", "application/atom+xml", "application/feed+json", "application/xml", "text/xml")


@dataclass
class Item:
    guid: str
    title: str = ""
    link: str = ""
    author: str = ""
    published: str = ""
    summary: str = ""


@dataclass
class Feed:
    title: str = ""
    site_url: str = ""
    items: list[Item] = field(default_factory=list)


class FeedError(ValueError):
    pass


def plain(text: str | None, most: int = SUMMARY) -> str:
    """Text without tags, entities or runs of space, cut at a word boundary."""
    out = _SPACE.sub(" ", html.unescape(_TAGS.sub(" ", html.unescape(text or "")))).strip()
    if len(out) <= most:
        return out
    return out[:most].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def when(text: str | None) -> str:
    """A date from a feed as UTC text such as 2026-12-06T09:30:00; empty when it cannot be read."""
    text = (text or "").strip()
    if not text:
        return ""
    try:
        moment = parsedate_to_datetime(text)
    except (TypeError, ValueError):
        try:
            moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
        except ValueError:
            return ""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")


def _name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _children(node: ET.Element, name: str) -> list[ET.Element]:
    return [c for c in node if _name(c.tag) == name]


def _text(node: ET.Element, *names: str) -> str:
    for name in names:
        for child in _children(node, name):
            value = "".join(child.itertext()).strip()
            if value:
                return value
    return ""


def _atom_link(node: ET.Element) -> str:
    links = _children(node, "link")
    for link in links:
        if link.get("rel", "alternate") == "alternate" and link.get("href"):
            return link.get("href", "")
    return links[0].get("href", "") if links and links[0].get("href") else ""


def parse(data: bytes, base: str = "") -> Feed:
    """A feed read from its bytes; FeedError when it is none of the three kinds."""
    if re.search(rb"<!ENTITY", data[:4096], re.IGNORECASE):
        raise FeedError("The feed declares entities")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise FeedError("This is not a feed") from exc
    kind = _name(root.tag)
    if kind == "feed":
        feed = Feed(plain(_text(root, "title"), 200), urljoin(base, _atom_link(root)))
        for entry in _children(root, "entry"):
            link = urljoin(base, _atom_link(entry))
            author = next((_text(a, "name") for a in _children(entry, "author")), "")
            feed.items.append(Item(_text(entry, "id") or link, plain(_text(entry, "title"), 300), link, author,
                                   when(_text(entry, "published", "updated")), plain(_text(entry, "summary", "content"))))
        return feed
    if kind in ("rss", "rdf"):
        channel = next(iter(_children(root, "channel")), root)
        feed = Feed(plain(_text(channel, "title"), 200), urljoin(base, _text(channel, "link")))
        holders = [root] if kind == "rdf" else [channel]
        for holder in holders:
            for item in _children(holder, "item"):
                link = urljoin(base, _text(item, "link"))
                guid = _text(item, "guid") or link or _text(item, "title")
                feed.items.append(Item(guid, plain(_text(item, "title"), 300), link, plain(_text(item, "creator", "author"), 100),
                                       when(_text(item, "pubdate", "date", "published")), plain(_text(item, "description", "encoded", "summary"))))
        return feed
    raise FeedError("This is not a feed")


def discover(page: str, base: str) -> list[str]:
    """The feed addresses a web page points to."""
    found: list[str] = []
    for tag in _LINK.finditer(page):
        attrs = {m.group(1).lower(): m.group(2) if m.group(2) is not None else m.group(3) for m in _ATTR.finditer(tag.group(0))}
        if "alternate" in (attrs.get("rel") or "").lower() and (attrs.get("type") or "").lower() in FEED_TYPES and attrs.get("href"):
            url = urljoin(base, attrs["href"])
            if url not in found:
                found.append(url)
    return found


def guesses(base: str) -> list[str]:
    """Addresses where sites usually keep their feed, tried when a page names none."""
    return [urljoin(base, p) for p in ("/feed", "/rss", "/feed.xml", "/rss.xml", "/atom.xml", "/index.xml")]


def interval_minutes(published: list[str], failures: int = 0, now: datetime | None = None) -> int:
    """How long to wait before the next fetch: half the usual gap between articles, between 15 minutes and a day.
    A feed that failed waits longer each time."""
    moments = sorted((datetime.fromisoformat(p) for p in published if p), reverse=True)[:12]
    gaps = [(a - b).total_seconds() / 60 for a, b in zip(moments, moments[1:]) if a > b]
    base = 360.0
    if gaps:
        gaps.sort()
        base = gaps[len(gaps) // 2] / 2
    elif now and moments:
        base = 720.0
    base *= 2 ** min(failures, 6)
    return int(min(max(base, 15), 1440))


def opml_read(data: bytes) -> list[dict[str, str]]:
    """The feeds in an OPML file: title, address and the folder (used as the keyword)."""
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise FeedError("This is not an OPML file") from exc
    out: list[dict[str, str]] = []

    def walk(node: ET.Element, folder: str) -> None:
        for outline in node:
            if _name(outline.tag) != "outline":
                continue
            url = outline.get("xmlUrl") or outline.get("xmlurl") or ""
            name = outline.get("title") or outline.get("text") or ""
            if url:
                out.append({"title": name, "url": url, "keyword": folder})
            else:
                walk(outline, name or folder)

    body = next((c for c in root if _name(c.tag) == "body"), root)
    walk(body, "")
    return out


def opml_write(sources: list[dict[str, str]]) -> bytes:
    root = ET.Element("opml", version="2.0")
    ET.SubElement(ET.SubElement(root, "head"), "title").text = "Curodav feeds"
    body = ET.SubElement(root, "body")
    groups: dict[str, ET.Element] = {}
    for s in sources:
        parent = body
        if s.get("keyword"):
            parent = groups.setdefault(s["keyword"], ET.SubElement(body, "outline", text=s["keyword"], title=s["keyword"]))
        ET.SubElement(parent, "outline", type="rss", text=s["title"] or s["url"], title=s["title"] or s["url"], xmlUrl=s["url"], htmlUrl=s.get("site_url", ""))
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="utf-8")
