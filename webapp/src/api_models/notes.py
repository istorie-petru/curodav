"""Notes and their versions, sources (citations) and the text of their books, notebook entries, and the phone's Notes app.
canon: 6. Notebook, 7. Library, reader and Plack"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import Field

from .common import Model, Number
from .media import MediaFile, MediaFoundSection


# ---- notes

class NoteLink(Model):
    uid: str
    title: str


class NoteSource(Model):
    """`display` is the source on one line, as the lists show it."""

    uid: str
    display: str


class NoteEntryLink(Model):
    uid: str
    kind: str
    name: str


class NoteBlock(Model):
    """A block of the editor; what `data` holds depends on `type`. `id` is the block's id where it has one: blocks read from a
    note's Markdown have none, so a phone keeps the ids it gave them (NoteBlockBody takes them back)."""

    type: str
    data: dict[str, Any]
    id: str = ""


class NoteSummary(Model):
    """`revision` is what an edit names; `journal_week` is "" for a note that is no journal entry."""

    uid: str
    title: str
    note_type: str
    tags: list[str]
    space: str | None
    pinned: bool
    journal_week: str
    created_at: str | None
    updated_at: str | None
    revision: str
    url: str


class NotePage(Model):
    """`next` is the cursor of the page after this one, "" at the end."""

    items: list[NoteSummary]
    next: str


class Note(NoteSummary):
    """`blocks` comes with include_blocks only."""

    properties: dict[str, str]
    markdown: str
    links_to: list[NoteLink]
    linked_from: list[NoteLink]
    citations: list[NoteSource]
    entries: list[NoteEntryLink]
    blocks: list[NoteBlock] = []


class NoteRestored(Model):
    """`version` is the uid under which the note as it was before is kept."""

    uid: str
    revision: str
    version: str


class NoteEdited(NoteRestored):
    """`blocks` is how many the note has now."""

    blocks: int


class NoteVersion(Model):
    """The note before a change. `source`: web, api or mcp."""

    uid: str
    title: str
    revision: str
    source: str
    summary: str
    created_at: str


class NoteVersions(Model):
    items: list[NoteVersion]


class NoteVersionText(NoteVersion):
    note_uid: str
    markdown: str


# ---- citations

class CitationAuthor(Model):
    family: str
    given: str


class CitationTracking(Model):
    """`rating` is in the user's scale, which `rating_scale` names. `progress` counts `unit`s."""

    kind: str
    verb: str
    unit: str
    status: str | None
    status_label: str | None
    progress: int
    progress_total: int
    season: int
    repeats: int
    started_on: str | None
    finished_on: str | None
    rating: Number | None
    rating_scale: str


class CitationTrackingDetail(CitationTracking):
    """`criteria` holds the ratings by the criterion's name."""

    criteria: dict[str, Number]
    summary: str


class TrackedCitation(Model):
    """A library entry. `cited_work`: there is no file behind it. `url` is its own link, `url_in_app` its page in Curodav."""

    uid: str
    type: str
    title: str
    subtitle: str
    authors: list[CitationAuthor]
    editors: str
    year: str
    container_title: str
    publisher: str
    place: str
    edition: str
    volume: str
    issue: str
    pages: str
    doi: str
    isbn: str
    issn: str
    url: str
    accessed: str
    institution: str
    degree: str
    keywords: list[str]
    note: str
    created_at: str | None
    updated_at: str | None
    display: str
    url_in_app: str
    cited_work: bool
    media: CitationTracking


class Citation(TrackedCitation):
    """`handle` is what a note cites it by, "" until it was cited."""

    handle: str


class Source(Model):
    """A Notebook source (5.9.0): `ref` names it (`uid`, or `uid@edition`), `handle` is what a note cites it by ([@handle, page]).
    `plack_uid` is the owned Plack book it opens, "" when there is none."""

    ref: str
    handle: str
    type: str
    title: str
    subtitle: str
    authors: list[CitationAuthor]
    editors: str
    year: str
    container_title: str
    edition: str
    series: str
    volume: str
    issue: str
    pages: str
    publisher: str
    place: str
    isbn: str
    issn: str
    doi: str
    url: str
    accessed: str
    institution: str
    degree: str
    note: str
    language: str
    keywords: list[str]
    display: str
    plack_uid: str
    url_in_app: str


class SourcePage(Model):
    items: list[Source]
    total: int


class SourceDetail(Source):
    notes: list[NoteLink]


class CitationPage(Model):
    """`next` is the cursor of the page after this one, "" at the end."""

    items: list[Citation]
    next: str
    total: int


class CitationEdition(Model):
    uid: str
    year: str
    publisher: str
    place: str
    edition: str
    isbn: str
    doi: str
    url: str
    file_label: str


class CitationDetail(TrackedCitation):
    media: CitationTrackingDetail
    handles: list[str]
    editions: list[CitationEdition]
    notes: list[NoteLink]


class CitationsNow(Model):
    """What is being read or watched now, on hold, planned, and finished lately."""

    current: list[TrackedCitation]
    paused: list[TrackedCitation]
    planned: list[TrackedCitation]
    finished: list[TrackedCitation]


class CitationForms(Model):
    """A source written in the user's style. The page goes in place of {page}, `chapter_prefix` and the chapter in place of {locator}."""

    style: str
    reference: str
    reference_html: str
    footnote: str
    footnote_html: str
    page_template: str
    page_template_html: str
    chapter_template: str
    chapter_template_html: str
    chapter_prefix: str


# ---- the text of a book

class BookPlace(Model):
    """`page` is null for a book without pages."""

    section: int
    title: str
    page: int | None


class BookHit(BookPlace):
    hit: int
    snippet: str


class BookHits(Model):
    format: str
    passages: int
    mode: Literal["words", "phrase", "regex"]
    hits: list[BookHit]


class BookSection(Model):
    section: int
    title: str
    passages: int


class BookContents(Model):
    """A book in chapters lists them in `items`; one in pages has `note` instead."""

    format: str
    kind: Literal["chapters", "pages"]
    sections: int
    passages: int
    note: str = ""
    items: list[BookSection] = []
    truncated: bool = False


class BookPassage(Model):
    """`next_hit` is where to read on, left out at the end of the book."""

    from_: BookPlace = Field(alias="from")
    text: str
    first_hit: int
    last_hit: int
    next_hit: int = 0


# ---- reading statistics

class ReadingFinished(Model):
    total: int
    by_kind: dict[str, int]


class ReadingBook(Model):
    uid: str
    title: str
    type: str
    seconds: int


class ReadingDay(Model):
    day: str
    seconds: int
    progress: int


class ReadingStreak(Model):
    current: int
    longest: int


class ReadingStats(Model):
    from_: str = Field(alias="from")
    to: str
    seconds: int
    progress: int
    days_read: int
    books_read: int
    average_seconds_per_day_read: int
    finished: ReadingFinished
    started: int
    top_books: list[ReadingBook]
    per_day: list[ReadingDay]
    streak: ReadingStreak


# ---- the library on the phone

class CatalogueEntry(Model):
    """`score` is 0 to 100 whatever the scale. `read_fraction` is 0 to 1, null when it was never opened. `cover` changes with the picture."""

    uid: str
    type: str
    kind_name: str
    verb: str
    unit: str
    title: str
    authors: list[str]
    year: str
    series: str
    volume: str
    tags: list[str]
    genres: list[str]
    status: str
    progress: int
    progress_total: int
    score: Number | None
    cover: str
    added_at: str
    updated_at: str
    started_on: str
    finished_on: str
    files: list[MediaFile]
    read_fraction: Number | None
    read_at: str | None


class Catalogue(Model):
    """Asked with `since=<cursor>` (feature changes.since), `items` holds only the entries new or changed since, `removed` the uids
    of those gone, and `partial` is true; a cursor that cannot be served gets every entry with `partial` false."""

    items: list[CatalogueEntry]
    cursor: str = ""
    partial: bool = False
    removed: list[str] = []


class BrowseLists(Model):
    """`note` says why there is nothing, or is "". `genres` are those the lists can be narrowed to."""

    sections: list[MediaFoundSection]
    note: str
    genres: list[str]


class LookupSource(Model):
    """`%s` in `url` takes the word."""

    name: str
    url: str


class LookupSources(Model):
    items: list[LookupSource]


class WordMeaning(Model):
    """`pos` is the part of speech."""

    pos: str
    defs: list[str]


class WordDefinition(Model):
    """A dictionary gives `entries`, Wikipedia a `summary`; both are empty when nothing was found."""

    title: str
    source: str
    url: str
    entries: list[WordMeaning]
    summary: str


class ReadingPlace(Model):
    """`fraction` is 0 to 1."""

    cfi: str
    fraction: Number
    updated_at: str


class ReadingPlaceSaved(Model):
    """`saved` is false when a newer place was stored already; `position` is the one stored."""

    saved: bool
    position: ReadingPlace


class BookHighlight(Model):
    uid: str
    section: int
    cfi: str
    quote: str
    note: str
    color: str
    created_at: str


class BookBookmark(Model):
    uid: str
    section: int
    cfi: str
    label: str
    fraction: Number
    created_at: str


class BookReading(Model):
    position: ReadingPlace | None
    highlights: list[BookHighlight]
    bookmarks: list[BookBookmark]


class ReadingTime(Model):
    """The seconds read on that day in all."""

    day: str
    seconds: int


# ---- entries

class Entry(Model):
    uid: str
    name: str
    kind: str
    subject: str | None
    aliases: list[str]
    url: str


class Entries(Model):
    items: list[Entry]


class EntrySection(Model):
    title: str
    text: str


class EntryDetail(Entry):
    definition: str
    sections: list[EntrySection]
    wiki_note_uid: str | None
    updated_at: str | None


class EntryKind(Model):
    """`fields` are the names of the texts an entry of the kind has beside its definition."""

    name: str
    icon: str
    color: str
    fields: list[str]


class EntryKinds(Model):
    items: list[EntryKind]


class EntrySubject(Model):
    """`entries` is how many are filed under it."""

    name: str
    color: str
    entries: int


class EntrySubjects(Model):
    items: list[EntrySubject]


# ---- the phone's Notes app

class NotebookNote(Model):
    uid: str
    title: str
    note_type: str
    template: bool
    journal_week: str
    pinned: bool
    tags: list[str]
    space: str
    created_at: str
    updated_at: str


class NotebookSpace(Model):
    name: str
    tags: list[str]
    color: str


class NotebookIndex(Model):
    """`tag_colors` goes by the tag's name; `journal_template` is a template's uid or ""."""

    notes: list[NotebookNote]
    spaces: list[NotebookSpace]
    tag_colors: dict[str, str]
    note_types: list[str]
    journal_template: str
    citation_style: str


class NotebookBody(Model):
    """`sources` are the uids of the sources attached to the note."""

    uid: str
    revision: str
    blocks: list[NoteBlock]
    markdown: str
    properties: dict[str, str]
    sources: list[str]


class NotebookBodies(Model):
    notes: list[NotebookBody]


class NotebookSaved(NotebookBody):
    """`merged_into` comes when the journal week was already started on the server: the uid of the note that holds both texts."""

    merged_into: str = ""


class NotebookNoteName(Model):
    title: str
    note_type: str


class NotebookNames(Model):
    """Every map goes from a uid: to a note's title and type, an entry's, a contact's or a task's name, an event's [title, date], and a
    source's (or source@edition's) citation handle."""

    notes: dict[str, NotebookNoteName]
    entries: dict[str, str]
    contacts: dict[str, str]
    tasks: dict[str, str]
    events: dict[str, list[str]]
    handles: dict[str, str]


class NotebookSource(Model):
    uid: str
    type: str
    title: str
    subtitle: str
    year: str
    container_title: str
    publisher: str
    place: str
    edition: str
    series: str
    volume: str
    issue: str
    pages: str
    doi: str
    isbn: str
    issn: str
    url: str
    accessed: str
    institution: str
    degree: str
    editors: str
    note: str
    summary: str
    authors: list[CitationAuthor]
    keywords: list[str]
    updated_at: str


class NotebookEntry(Model):
    uid: str
    name: str
    kind: str
    subject: str
    aliases: list[str]
    definition: str
    sections: list[EntrySection]
    updated_at: str


class NotebookLibrary(Model):
    """`types` goes from a source type's key to its name."""

    style: str
    sources: list[NotebookSource]
    types: dict[str, str]
    entries: list[NotebookEntry]
    entry_kinds: list[str]
    entry_subjects: list[str]


class NotebookSources(Model):
    uid: str
    sources: list[str]


class NotebookSourceSaved(Model):
    uid: str
    new: bool


class NotebookImage(Model):
    """`url` is what a note refers to the picture by."""

    id: str
    url: str
