"""Reads the component tags (<cd-window>, <cd-choice>, <cd-row>...) a page writes, so a test asks for a tag and its attributes,
not for the markup static/ui/kit draws from it in the browser."""

import json
import re
from html import unescape

_TAG = re.compile(r"<([a-zA-Z][\w-]*)((?:\s+[^\s=>/\"']+(?:\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>\"']+))?)*)\s*/?>")
_ATTR = re.compile(r"([^\s=>/\"']+)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s>\"']+)))?")


class Tag(dict):
    """The attributes of one tag (a bare attribute is ''), with its name, its inner markup and its place in the page."""

    name = ""
    inner = ""
    start = 0


def tags(html: str, name: str, /, **wanted) -> list[Tag]:
    """Every <name> tag whose attributes are `wanted`; an underscore in a name stands for a hyphen, True means "there at all"."""
    found = []
    for m in _TAG.finditer(html):
        if m.group(1).lower() != name:
            continue
        tag = Tag({k: unescape(a or b or c or "") for k, a, b, c in _ATTR.findall(m.group(2))})
        tag.name, tag.start, tag.inner = name, m.start(), _inner(html, name, m.end())
        if all((k.replace("_", "-") in tag) if v is True else tag.get(k.replace("_", "-")) == str(v) for k, v in wanted.items()):
            found.append(tag)
    return found


def tag(html: str, name: str, /, **wanted) -> Tag:
    """The one tag that matches; none or several is an error that names what the page has."""
    found = tags(html, name, **wanted)
    assert len(found) == 1, f"{len(found)} <{name}> with {wanted}; the page has {[dict(t) for t in tags(html, name)][:20]}"
    return found[0]


def chosen(choice: Tag) -> list[str]:
    """The values picked in a <cd-choice>."""
    return [o["value"] for o in tags(choice.inner, "cd-option") if "checked" in o]


def options(choice: Tag) -> dict[str, str]:
    """{value: text} of a <cd-choice>'s options."""
    return {o.get("value", ""): unescape(re.sub(r"<[^>]+>", "", o.inner)).strip() for o in tags(choice.inner, "cd-option")}


def slot(html: str, name: str) -> str:
    """The markup of the part a window or a menu names with slot="name"; '' without one."""
    for m in _TAG.finditer(html):
        if f'slot="{name}"' in m.group(2):
            return m.group(0) + _inner(html, m.group(1), m.end())
    return ""


def _inner(html: str, name: str, at: int) -> str:
    depth = 1
    for m in re.finditer(rf"<(/?){re.escape(name)}\b", html[at:]):
        depth += -1 if m.group(1) else 1
        if not depth:
            return html[at:at + m.start()]
    return ""


def header_search(html: str) -> dict:
    """What the page's <cd-header-bar> searches and filters (static/ui/kit/header.js): label, keep, filters, more..."""
    return json.loads(tag(html, "template", slot="search-spec")["data-hb"])
