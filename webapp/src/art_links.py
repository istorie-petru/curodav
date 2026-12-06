"""Pineart's links as they are kept now: Feeds links with the keyword Pineart (plan-pineart-links-into-feeds-2026-12-06.md).

The Pineart pages and the Art API still speak of a title, an address, a description, a group and a cover. This turns a Feeds link into
that shape and back: the description is the note, the group is the first keyword that is neither Pineart nor NSFW, and NSFW is an
ordinary keyword. Clients that only know groups tell NSFW by the word in the group, so a link with the keyword NSFW is shown with
"NSFW" in its group name until they read `nsfw`.
"""

from __future__ import annotations

from typing import Any

MARK = "Pineart"
NSFW = "NSFW"
_PLAIN = (MARK.lower(), NSFW.lower())


def has(keywords: list[str], word: str) -> bool:
    return word.lower() in (k.lower() for k in keywords)


def group_of(keywords: list[str]) -> str:
    return next((k for k in keywords if k.lower() not in _PLAIN), "")


def shown_group(keywords: list[str]) -> str:
    """The group a client sees: the group, with NSFW added when the link has that keyword and the group does not say it."""
    group = group_of(keywords)
    if has(keywords, NSFW) and "nsfw" not in group.lower():
        return f"{group} {NSFW}".strip()
    return group


def keywords_for(old: list[str], fields: dict[str, Any]) -> list[str]:
    """The keywords after a save from a Pineart page: `group_name` replaces the group, and the keyword NSFW follows whether the group
    names NSFW (so a link can be marked and unmarked from Pineart)."""
    words = list(old) if old else [MARK]
    if "group_name" in fields and str(fields["group_name"] or "").strip() != shown_group(old):
        group = " ".join(str(fields["group_name"] or "").replace(",", " ").split())
        words = [w for w in words if w != group_of(old) and w.lower() != NSFW.lower()]
        if group and group.lower() != NSFW.lower():
            words.insert(0, group)
        if "nsfw" in group.lower():
            words.insert(1 if group.lower() != NSFW.lower() else 0, NSFW)
    if not has(words, MARK):
        words.append(MARK)
    return words


def payload(link: dict[str, Any]) -> dict[str, Any]:
    return {"uid": link["uid"], "title": link["title"], "url": link["url"], "description": link["note"], "group_name": shown_group(link["keywords"]),
            "icon": "", "cover": link["cover"], "keywords": link["keywords"], "nsfw": has(link["keywords"], NSFW)}
