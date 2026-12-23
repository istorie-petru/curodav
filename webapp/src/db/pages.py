"""Dashboard widgets, banners, page types and time blocks.

Part of the db package; src/db/__init__.py re-exports every name.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from typing import Any

from .core import _SEASON_DATE_FIELD, get_app_meta, set_app_meta
from .labels import GROUP_KEY_PREFIX, ensure_group, get_group, get_label_config, project_label_among, project_label_for


# --------------------------------------------------------------------- #
# Sleep Time / Leisure Time (see time_blocks' own CREATE TABLE comment) --
# same minimal shape as the schedule_holidays functions directly above
# (plain dict rows, upsert-by-uid, explicit commit).
# --------------------------------------------------------------------- #

TIME_BLOCK_KINDS = ("sleep", "leisure", "work")
TIME_BLOCK_DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


def upsert_time_block(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO time_blocks (uid, kind, label, start_time, end_time, days) VALUES (?, ?, ?, ?, ?, ?) "
        "ON CONFLICT(uid) DO UPDATE SET kind=excluded.kind, label=excluded.label, "
        "start_time=excluded.start_time, end_time=excluded.end_time, days=excluded.days",
        (row["uid"], row["kind"], row.get("label", ""), row["start_time"], row["end_time"], row.get("days", "")),
    )
    conn.commit()


def get_time_block(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM time_blocks WHERE uid = ?", (uid,)).fetchone()
    return dict(row) if row else None


def delete_time_block(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("DELETE FROM time_blocks WHERE uid = ?", (uid,))
    conn.commit()


def list_time_blocks(conn: sqlite3.Connection, kind: str | None = None) -> list[dict[str, Any]]:
    if kind:
        rows = conn.execute("SELECT * FROM time_blocks WHERE kind = ? ORDER BY start_time", (kind,)).fetchall()
    else:
        rows = conn.execute("SELECT * FROM time_blocks ORDER BY kind, start_time").fetchall()
    return [dict(r) for r in rows]


def time_block_days(row: dict[str, Any]) -> list[str]:
    """`row['days']` ("Monday,Wednesday,Friday") split back into a list --
    the one place both the settings table and the overlay/warning code
    parse this field, so they can't drift on the separator."""
    return [d.strip() for d in (row.get("days") or "").split(",") if d.strip()]


PAGE_TYPES = ("sections",)
PAGE_TYPE_LABELS = {"sections": "Sections"}


def page_types() -> dict[str, str]:
    """Every page type a shelf may use now: the built-in ones plus those of the enabled modules, key to label."""
    from .. import modules

    return {**PAGE_TYPE_LABELS, **modules.page_types()}
_LABEL_PAGE_TYPE_MIGRATED_KEY = "label_page_type_migrated_v1"


def migrate_label_page_type(conn: sqlite3.Connection) -> None:
    """Spaces have one page type, Sections: the widget dashboard and the Secretariat are gone as choices for them, so any space
    that stored either is set back to Sections. Safe to run on every start."""
    conn.execute("UPDATE label_config SET page_type = 'sections' WHERE page_type IN ('dashboard', 'secretariat')")
    conn.execute("UPDATE label_groups SET page_type = 'sections' WHERE page_type IN ('dashboard', 'secretariat')")
    set_app_meta(conn, _LABEL_PAGE_TYPE_MIGRATED_KEY, "1")


def get_group_page_type(conn: sqlite3.Connection, group: str) -> str:
    row = get_group(conn, group) or {}
    return row.get("page_type") if row.get("page_type") in page_types() else "sections"


def set_group_page_type(conn: sqlite3.Connection, group: str, page_type: str) -> None:
    if page_type in PAGE_TYPES or page_type in page_types():
        ensure_group(conn, group)
        conn.execute("UPDATE label_groups SET page_type = ? WHERE name = ?", (page_type, group.strip()))
        conn.commit()


def group_page_key(group: str) -> str:
    """The page key a group's dashboard is stored under. Groups are plain text (`label_config.label_group`)
        with no table of their own, so a group's dashboard widgets, "seeded"
        marker and banner reuse the same per-page storage a label's page uses
        (dashboard_widgets.label_name, app_meta), keyed "group:<name>". Label
        names can't start with this prefix (routers/labels.py's
        _reject_reserved_label_name), so the two can't collide.
    """
    return f"{GROUP_KEY_PREFIX}{group}"


def group_from_page_key(key: str | None) -> str | None:
    if key and key.startswith(GROUP_KEY_PREFIX):
        return key[len(GROUP_KEY_PREFIX):] or None
    return None


def _move_page_storage(conn: sqlite3.Connection, old_key: str, new_key: str) -> None:
    """Moves one page's per-page storage (dashboard widgets, the one-time
    "seeded" marker, the banner) from `old_key` to `new_key`, and repoints
    any widget anywhere whose own scope names `old_key`. Same moves
    migrate_spaces_to_groups makes for a Space -> group key, reused by
    rename_group. The caller commits."""
    rows = conn.execute("SELECT uid, label_name, config_json FROM dashboard_widgets").fetchall()
    for r in rows:
        try:
            cfg = json.loads(r["config_json"] or "{}")
        except (json.JSONDecodeError, TypeError):
            cfg = {}
        on_page = r["label_name"] == old_key
        scoped = cfg.get("label_name") == old_key
        if not (on_page or scoped):
            continue
        if scoped:
            cfg["label_name"] = new_key
        conn.execute(
            "UPDATE dashboard_widgets SET label_name = ?, config_json = ? WHERE uid = ?",
            (new_key if on_page else r["label_name"], json.dumps(cfg), r["uid"]),
        )
    for old_meta, new_meta in (
        (f"dashboard_label_{old_key}_seeded_v1", f"dashboard_label_{new_key}_seeded_v1"),
        (_page_banner_key(old_key), _page_banner_key(new_key)),
    ):
        value = get_app_meta(conn, old_meta)
        if value and not get_app_meta(conn, new_meta):
            set_app_meta(conn, new_meta, value)


# --------------------------------------------------------------------- #
# Dashboard widgets (Phase 8) -- local-only, see the `dashboard_widgets`
# CREATE TABLE comment above.
# --------------------------------------------------------------------- #


def upsert_dashboard_widget(conn: sqlite3.Connection, row: dict[str, Any]) -> None:
    data = dict(row)
    data["config_json"] = json.dumps(data.get("config") or {})
    # `label_name` (Phase 2, label-space rework) is the single page-scope
    # column that replaced `space_uid`/`project_uid` -- NULL means Home, a
    # set value is the label whose generated page this widget belongs to.
    # Accepts `space_uid`/`project_uid` as aliases (whichever is set wins)
    # so callers that haven't been renamed yet still work.
    if "label_name" not in data:
        data["label_name"] = data.get("project_uid") or data.get("space_uid")
    cols = ("uid", "type", "title", "config_json", "position", "created_at", "group_uid", "label_name")
    conn.execute(
        f"INSERT INTO dashboard_widgets ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
        f"ON CONFLICT(uid) DO UPDATE SET " + ", ".join(f"{c}=excluded.{c}" for c in cols if c != "uid"),
        [data.get(c) for c in cols],
    )
    conn.commit()


def _widget_row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    raw = d.pop("config_json", "{}")
    try:
        d["config"] = json.loads(raw) if raw is not None else {}
    except (json.JSONDecodeError, TypeError):
        d["config"] = {}
    d.setdefault("space_uid", d.get("label_name"))
    d.setdefault("project_uid", d.get("label_name"))
    return d


def get_dashboard_widget(conn: sqlite3.Connection, uid: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM dashboard_widgets WHERE uid = ?", (uid,)).fetchone()
    return _widget_row_to_dict(row) if row else None


def list_dashboard_widgets(
    conn: sqlite3.Connection, label_name: str | None = None,
    space_uid: str | None = None, project_uid: str | None = None,
) -> list[dict[str, Any]]:
    """Widgets for one page's grid -- Home (label_name=None, the default)
    or a specific label's generated page (label_name set). Includes both
    top-level widgets and stack members (callers that need to tell them
    apart filter on group_uid themselves -- see _build_widget_contexts).
    Use list_all_dashboard_widgets below instead when you need to look up
    a widget/stack by uid or group_uid without knowing which page it's on
    (e.g. dissolving a stack -- its uid is globally unique regardless of
    which page's grid it's in). `space_uid`/`project_uid` are accepted as
    aliases for `label_name` (pre-Phase-2 callers) -- whichever is set
    wins if more than one is passed."""
    label_name = label_name or project_uid or space_uid
    rows = conn.execute(
        "SELECT * FROM dashboard_widgets WHERE label_name IS ? ORDER BY position ASC", (label_name,)
    ).fetchall()
    return [_widget_row_to_dict(r) for r in rows]


def list_all_dashboard_widgets(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    """Every widget on every page (Home + every label's page), regardless
    of label_name -- see list_dashboard_widgets' docstring for when to
    reach for this instead."""
    rows = conn.execute("SELECT * FROM dashboard_widgets ORDER BY position ASC").fetchall()
    return [_widget_row_to_dict(r) for r in rows]


def next_dashboard_widget_position(
    conn: sqlite3.Connection, label_name: str | None = None, _legacy_project_uid: str | None = None
) -> float:
    # Scoped to top-level widgets (group_uid IS NULL) on this one page --
    # always "the position that puts a widget at the end of *this page's*
    # top-level order" (a brand-new widget via add_widget, or one just
    # popped out of a stack via unstack_widget), never a stack member's
    # own position or another page's ordering. `_legacy_project_uid`
    # accepts a second positional arg so a pre-Phase-2 call site passing
    # (space_uid, project_uid) keeps working -- only the first non-empty
    # of the two is used.
    label_name = label_name or _legacy_project_uid
    max_pos = conn.execute(
        "SELECT COALESCE(MAX(position), -1) FROM dashboard_widgets WHERE group_uid IS NULL AND label_name IS ?",
        (label_name,),
    ).fetchone()[0]
    return max_pos + 1


def delete_dashboard_widget(conn: sqlite3.Connection, uid: str) -> None:
    conn.execute("DELETE FROM dashboard_widgets WHERE uid = ?", (uid,))
    conn.commit()


def swap_dashboard_widget_positions(conn: sqlite3.Connection, uid_a: str, uid_b: str) -> None:
    """Same swap-with-neighbor reorder primitive the now-removed
    routers/databases.py's move_column used -- simplest correct "move up"/
    "move down" without renumbering the rest of the list."""
    a = get_dashboard_widget(conn, uid_a)
    b = get_dashboard_widget(conn, uid_b)
    if a is None or b is None:
        return
    conn.execute("UPDATE dashboard_widgets SET position = ? WHERE uid = ?", (b["position"], uid_a))
    conn.execute("UPDATE dashboard_widgets SET position = ? WHERE uid = ?", (a["position"], uid_b))
    conn.commit()
_PAGE_BANNER_PREFIX = "page_banner_"

PAGE_HEADER_BANNER_SCOPE = "__page_header__"
# The profile's banner (user_profile.py): since 2026-12-13 the one banner behind the header bar of every page and web app.
PROFILE_BANNER_SCOPE = "__profile__"


def header_banner(conn: sqlite3.Connection) -> dict[str, Any] | None:
    """The banner behind every header bar: the profile's, with its `scope` for the /banners/image URL; None when unset."""
    banner = get_page_banner(conn, PROFILE_BANNER_SCOPE)
    if banner:
        banner["scope"] = PROFILE_BANNER_SCOPE
    return banner


def fold_header_banner(conn: sqlite3.Connection) -> None:
    """The earlier Settings > Appearance header banner becomes the profile's banner when the profile has none, so one
    picture is left. Safe to run on every start."""
    old = get_page_banner(conn, PAGE_HEADER_BANNER_SCOPE)
    if old is None:
        return
    if get_page_banner(conn, PROFILE_BANNER_SCOPE) is None:
        set_page_banner(conn, PROFILE_BANNER_SCOPE, old)
    clear_page_banner(conn, PAGE_HEADER_BANNER_SCOPE)

def _page_banner_key(page_key: str) -> str:
    """app_meta key for one dashboard page's banner -- "" is Home, any
    other value is that label's generated page (/labels/{name}). Label
    names are opaque strings here (kept raw in the key itself); the
    routers own the page-key mapping, this is just key assembly."""
    return f"{_PAGE_BANNER_PREFIX}{page_key}"


def get_page_banner(conn: sqlite3.Connection, page_key: str) -> dict[str, Any] | None:
    """One dashboard page's banner, or None when unset. Stored as a single
        JSON blob; returns only well-formed {kind: 'remote'|'upload', ...}
        dicts -- anything corrupt (e.g. an interrupted write) reads as None
        rather than crashing the page render. See routers/banners.py for the
        two kinds; templates only read image_url/image_b64/image_type/alt/
        version, so the optional source_url attribution is harmless extra.
    """
    raw = get_app_meta(conn, _page_banner_key(page_key))
    if not raw:
        return None
    try:
        banner = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(banner, dict) or banner.get("kind") not in ("remote", "upload"):
        return None
    if banner.get("kind") == "upload" and not banner.get("version") and banner.get("image_b64"):
        b64 = banner.get("image_b64") or ""
        banner["version"] = hashlib.md5(b64.encode("ascii")).hexdigest()[:12]
        set_app_meta(conn, _page_banner_key(page_key), json.dumps(banner))
    return banner


def card_strip(conn: sqlite3.Connection, task: dict[str, Any], banners: dict[str, Any] | None = None) -> dict[str, Any]:
    """What a board card shows: the project pill, the labels whose icons sit by the title, and the strip on top
    (the project's banner, else the first label's, else none). A board passes one `banners` dict for all its cards, so each
    banner is read once."""
    if not task.get("uid"):
        project = None
    elif "tags" in task:  # a task from a list already carries its labels
        project = project_label_among(conn, task["tags"] or [])
    else:
        project = project_label_for(conn, "task", task["uid"])
    labels = [t for t in (task.get("tags") or []) if t != project]
    scope = project or (labels[0] if labels else None)
    banner = None
    if scope:
        if banners is None:
            banner = get_page_banner(conn, scope)
        else:
            if scope not in banners:
                banners[scope] = get_page_banner(conn, scope)
            banner = dict(banners[scope]) if banners[scope] else None
        if banner:
            banner["scope"] = scope
    return {"project": project, "labels": labels, "scope": scope, "banner": banner}


def banner_for_object(conn: sqlite3.Connection, object_type: str, obj: dict[str, Any]) -> dict[str, Any] | None:
    """No new storage: a label's banner
        already exists (get_page_banner/routers/banners.py, keyed by label
        name) as the image a label's own generated dashboard page shows --
        this just resolves which one of an object's several labels wins, the
        same banner data either way.

        `object_type` is whatever `object_labels`/`project_label_for` already
        key on ("task", "event", "contact" -- anything `set_object_labels` is
        called with). `obj` needs `uid` (to look up its Project label) and
        `tags` (every router's own dict-building helper already attaches
        both -- routers/tasks.py's task dicts, _attach_tags(conn, "event"/
        "contact", ...), db.list_tasks rows). Every tag but the project's own
        is tried in list order before falling through to the project/Space
        tiers -- an object with both a Project label and a more specific
        plain label (e.g. "Client call") should show the specific one, not
        the broader project's, which is why the project tag itself is skipped
        in this first pass rather than tried alongside its siblings.

        The returned dict carries one extra key beyond get_page_banner's own
        shape: `scope` -- the label name the banner actually came from. A
        template needs this to build the /banners/image?scope=... URL (an
        uploaded banner's bytes are served per-scope, and the winning scope
        here is whichever label/project/Space matched, not the object itself,
        which has no scope of its own). Safe to inject: this dict is a fresh
        json.loads() from get_page_banner, never written back through
        set_page_banner, so the extra key can't leak into storage.
    """
    tags = obj.get("tags") or []
    project = project_label_for(conn, object_type, obj["uid"]) if obj.get("uid") else None
    for tag in tags:
        if tag == project:
            continue
        banner = get_page_banner(conn, tag)
        if banner:
            banner["scope"] = tag
            return banner
    if project:
        banner = get_page_banner(conn, project)
        if banner:
            banner["scope"] = project
            return banner
        cfg = get_label_config(conn, project)
        group = ((cfg or {}).get("label_group") or "").strip()
        if group:
            key = group_page_key(group)
            banner = get_page_banner(conn, key)
            if banner:
                banner["scope"] = key
                return banner
    if object_type in _SEASON_DATE_FIELD:
        return header_banner(conn)
    return None


def set_page_banner(conn: sqlite3.Connection, page_key: str, banner: dict[str, Any]) -> None:
    set_app_meta(conn, _page_banner_key(page_key), json.dumps(banner))


def clear_page_banner(conn: sqlite3.Connection, page_key: str) -> None:
    set_app_meta(conn, _page_banner_key(page_key), "")
