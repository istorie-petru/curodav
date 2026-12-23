"""Which app each table of the hub's database belongs to (SP-1): the hub itself, or an app that will leave with its tables.

A table moves with its owner when that app gets a database of its own, so another app never reads it by SQL, only through /api/v1.
The core test tests/core/test_table_owners.py fails for a table that is missing here, so a migration that adds one names its owner.
Captures already has its own database: every table in it is Captures' (src/apps/captures/schema.py).
canon: 23. Spheres and the ecosystem
"""

from __future__ import annotations

OWNERS = ("hub", "plack", "sound", "pineart")

HUB = """
app_meta schema_migrations module_migrations module_activity module_records module_record_terms perf_daily processes list_snapshots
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
university_topic_classes university_topics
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
