"""Which app each table of the hub's database belongs to (SP-1): the hub itself, or an app that will leave with its tables.

A table moves with its owner when that app gets a database of its own, so another app never reads it by SQL, only through /api/v1.
The core test tests/core/test_table_owners.py fails for a table that is missing here, so a migration that adds one names its owner.

FILES says which source files are an app's own. `reach` finds every other file whose SQL names an app's table: those are the joints
that still have to become API calls before the app can leave. tests/core/test_table_reach.py holds today's joints and fails on a
new one, so the list only shrinks; `curodav-ctl apps split <name> --dry-run` shows an app's joints too.
Captures already has its own database: every table in it is Captures' (src/apps/captures/schema.py).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

import re
from fnmatch import fnmatch
from pathlib import Path

OWNERS = ("hub", "plack", "sound", "pineart")

HUB = """
app_meta app_links change_feed schema_migrations module_migrations module_activity module_records module_record_terms perf_daily processes list_snapshots
api_activity api_changes api_tokens api_files_seen oauth_clients oauth_codes oauth_spent_refresh login_sessions
push_sent push_subscriptions notifications dashboard_widgets published_lists
field_versions sync_applied_ops sync_conflicts sync_devices
label_aliases label_config label_groups legacy_label_tags legacy_object_tags object_contacts object_labels object_spaces
contacts contact_addresses contact_emails contact_phones contact_social_profiles contact_websites contacts_fts
tasks tasks_fts task_checklist_items task_completions task_habit_settings habits habit_entries habit_pauses
events events_fts event_occurrence_overrides event_series event_task_relations schedule_holidays time_blocks time_allocations time_allocation_tasks
file_tree file_moves
notebook_documents notebook_citations notebook_field_config notebook_field_options notebook_folder_readmes notebook_glossary_excluded_terms
notebook_glossary_terms notebook_image_refs notebook_images notebook_json_archive notebook_links notebook_properties notebook_settings
note_files note_refs note_template_files sources note_versions notes_fts notes_fts_pending
glossary_terms glossary_term_references glossary_term_sections glossary_section_refs entry_kinds entry_kind_fields entry_subjects entries_fts
book_highlight_blocks book_highlight_notes book_highlight_optout
feed_items feed_links feed_sources
finance_accounts finance_limits finance_scheduled finance_transactions
texign_jobs
university_attendance university_grades university_milestones university_readings university_semesters university_sheet university_slots
university_topic_classes university_topics university_lessons
""".split()

PLACK = """
citations citation_editions citation_handles citation_ratings citations_fts rating_criteria
media_kinds media_progress_log plack_collections plack_collection_entries
book_annotations book_bookmarks book_found book_reading_state book_reading_time book_store book_store_files
video_files video_places
""".split()

SOUND = """
music_tracks music_favourites music_plays music_playlists music_playlist_tracks music_moves music_changes
music_album_lookups music_latin music_lyrics music_lyrics_state music_origins music_release_languages
""".split()

PINEART = """
art_items art_boards art_board_items art_board_tags art_categories art_item_tags art_tags art_kept art_links art_profile art_rules art_seen
""".split()

TABLES: dict[str, str] = {table: owner for owner, tables in zip(OWNERS, (HUB, PLACK, SOUND, PINEART)) for table in tables}

# SQLite makes these beside each full-text table; they belong to whoever owns it.
_FTS_PARTS = ("_config", "_content", "_data", "_docsize", "_idx")


def owner_of(table: str) -> str | None:
    """The app a table belongs to, or None when nobody has claimed it."""
    for part in _FTS_PARTS:
        if table.endswith("_fts" + part):
            table = table.removesuffix(part)
    return TABLES.get(table)


def tables_of(owner: str) -> list[str]:
    return sorted(t for t, o in TABLES.items() if o == owner)


# ---------------------------------------------------------------- whose files read whose tables

# An app's own files, as paths under src/ (fnmatch patterns). Everything else is the hub's.
FILES: dict[str, tuple[str, ...]] = {
    "sound": ("music*.py", "routers/sound.py", "routers/music.py", "routers/api_music*.py"),
    "pineart": ("art*.py", "routers/pineart.py", "routers/api_art.py"),
    "plack": ("book_*.py", "video*.py", "plack_*.py", "library_*.py", "media*.py", "calibre_*.py", "citation_*.py", "comic_info.py",
              "manga_folder.py", "db/media.py", "db/citation_library.py", "routers/plack.py", "routers/api_plack.py", "routers/api_video.py",
              "routers/media.py", "routers/opds.py"),
}
# Where a table is made or reshaped: these may name every table.
SCHEMA_FILES = ("migrations*.py", "db/schema.py", "table_owners.py")
_SQL = re.compile(r"\b(?:FROM|JOIN|INTO|UPDATE|TABLE(?:\s+IF\s+(?:NOT\s+)?EXISTS)?)\s+[\"`\[]?([a-z_][a-z0-9_]*)")


def file_owner(relative: str) -> str:
    """The app a source file (a path under src/, with forward slashes) belongs to; the hub for anything not listed."""
    for owner, patterns in FILES.items():
        if any(fnmatch(relative, p) for p in patterns):
            return owner
    return "hub"


def reach(src: Path | str | None = None) -> dict[str, list[str]]:
    """Every source file whose SQL names a table of an app it does not belong to: {path under src/: [tables]}.

    Only SQL written in capitals counts (FROM x, JOIN x, INTO x, UPDATE x, TABLE x), which is how every query here is written;
    the word in a sentence does not. The schema files are left out, and so is Captures, whose tables are in its own database."""
    root = Path(src) if src else Path(__file__).resolve().parent
    found: dict[str, set[str]] = {}
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root).as_posix()
        if relative.startswith("apps/") or any(fnmatch(relative, p) for p in SCHEMA_FILES):
            continue
        mine = file_owner(relative)
        for match in _SQL.finditer(path.read_text(encoding="utf-8")):
            owner = owner_of(match.group(1))
            if owner and owner != "hub" and owner != mine:
                found.setdefault(relative, set()).add(match.group(1))
    return {k: sorted(v) for k, v in found.items()}


def joints_of(owner: str, src: Path | str | None = None) -> dict[str, list[str]]:
    """The files outside `owner` that still read its tables by SQL."""
    return {f: tables for f, tables in ((f, [t for t in ts if owner_of(t) == owner]) for f, ts in reach(src).items()) if tables}
