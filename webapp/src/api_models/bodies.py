"""What the calls of /api/v1 take: the organiser, notes, files, money, feeds, documents and the calls every app makes. The library,
music and Pineart are in bodies_media.py, Captures in bodies_captures.py. canon: 23. Spheres and the ecosystem

A body model only describes (api_contract.takes): the handler gets the JSON as it was sent and checks it itself. A field without a
default must be sent; one with None may be left out, and for a change leaving it out keeps what is stored."""

from typing import Annotated, Any, Literal

from pydantic import Field

from ..api_contract import Body, Number

Text = str | None
Texts = list[str] | None
Flag = bool | None
Whole = int | None


# ---------------------------------------------------------------- tasks, events, habits

class TaskBody(Body):
    title: Text = Field(None, description="a new task needs one")
    description: Text = None
    status: Literal["active", "in_progress", "waiting", "done", "archived"] | None = None
    start_at: Text = Field(None, description="a date or a moment")
    due_at: Text = Field(None, description="a date or a moment")
    tags: Texts = Field(None, description="names of tags that exist")
    recurrence: Text = Field(None, description="the repeat rule, an RRULE such as FREQ=WEEKLY;BYDAY=MO,WE; \"\" for none (calendar.repeats)")
    reminders: list[int] | None = Field(None, description="minutes before the task is due, [] for none (calendar.repeats)")
    expected_updated: Text = Field(None, description="the task's updated_at as it was read, when If-Match does not say it: a 409 with the task as it is now when it changed since. Only on a change")


class EventBody(Body):
    title: Text = Field(None, description="a new event needs one")
    description: Text = None
    start_at: Text = None
    end_at: Text = None
    all_day: Flag = None
    location: Text = None
    meeting_url: Text = None
    tags: Texts = Field(None, description="names of tags that exist")
    recurrence: Text = Field(None, description="the series' repeat rule, an RRULE; \"\" stops the repeat. On a change it covers the dates the scope names (calendar.repeats)")
    reminders: list[int] | None = Field(None, description="minutes before the start (calendar.repeats)")
    expected_updated: Text = Field(None, description="the event's updated_at as it was read, when If-Match does not say it: a 409 with the event as it is now when it changed since. Only on a change")


class TimeAllocationBody(Body):
    kind: Literal["work", "leisure", "sleep", "transport"]
    day: str = Field(..., description="YYYY-MM-DD")
    start: str = Field(..., description="HH:MM")
    end: str = Field(..., description="HH:MM, after start")
    aim: Text = Field(None, description="Work and Leisure only")
    tasks: Texts = Field(None, description="uids of tasks; Work and Leisure only")


class HabitRepeatBody(Body):
    every: Literal["day", "days", "week", "month"]
    days: list[Literal["MO", "TU", "WE", "TH", "FR", "SA", "SU"]] | None = Field(None, description="with days")
    times: Whole = Field(None, description="with week or month: how many times in one")


class HabitBody(Body):
    title: Text = Field(None, description="a new habit needs one")
    description: Text = None
    repeat: HabitRepeatBody | None = None
    target: Number | None = None
    unit: Text = None
    avoid: Flag = None
    icon: Text = None
    color: Text = None
    reminder_time: Text = Field(None, description="HH:MM, empty for none")
    tags: Texts = None
    archived: Flag = Field(None, description="only in a change")


class HabitDayBody(Body):
    value: Number | None = None
    note: Text = None


class HabitPauseBody(Body):
    end: str
    start: Text = Field(None, description="today when left out")


class ReminderTypesBody(Body):
    types: list[str]


# ---------------------------------------------------------------- contacts

class ContactValueBody(Body):
    type: Text = None
    value: Text = None


class ContactUrlBody(Body):
    type: Text = None
    url: Text = None


class ContactAddressBody(Body):
    type: Text = None
    po_box: Text = None
    extended: Text = None
    street: Text = None
    city: Text = None
    region: Text = None
    postal_code: Text = None
    country: Text = None


class ContactBody(Body):
    full_name: Text = Field(None, description="a new contact needs one")
    pseudonym: Text = None
    title: Text = None
    role: Text = None
    org: Text = None
    kind: Literal["person", "org"] | None = None
    notes: Text = None
    birthday: Text = None
    phones: list[ContactValueBody] | None = None
    emails: list[ContactValueBody] | None = None
    websites: list[ContactUrlBody] | None = None
    addresses: list[ContactAddressBody] | None = None


# ---------------------------------------------------------------- money; every amount is whole minor units (cents)

class MoneyBody(Body):
    date: str
    type: str = Field(description="expense, income, transfer or adjustment")
    amount: int = Field(description="in minor units; only an adjustment may be below zero")
    account_uid: str
    uid: Text = Field(None, description="made by the phone, so sending twice makes one; not needed in a change")
    to_account_uid: Text = Field(None, description="with a transfer")
    to_amount: Whole = Field(None, description="what arrives, for a transfer between currencies")
    description: Text = None
    tags: Texts = None


class MoneyAccountBody(Body):
    uid: str
    name: str
    type: str = Field(description="cash, bank, savings or credit_card")
    currency: Text = None
    abbreviation: Text = None
    opening_balance: Whole = None
    opening_date: Text = None


class MoneyLimitBody(Body):
    tag: str
    amount: int
    currency: Text = None


# ---------------------------------------------------------------- notes, sources and entries

class NoteOpBody(Body):
    op: Literal["replace", "delete", "insert_before", "insert_after", "append", "replace_section", "delete_section"]
    find: Text = Field(None, description="text of the note, found once unless `all`")
    with_: Text = Field(None, alias="with", description="what `replace` puts there")
    markdown: Text = None
    heading: Text = None
    all: Flag = None


class SourceBody(Body):
    """A Notebook source's details; on a change, a detail left out keeps its value."""

    title: Text = Field(None, description="a new source needs one")
    type: Text = Field(None, description="book, article-journal, chapter, webpage, thesis, report, conference-paper, film, tv, anime, game, manga or other")
    handle: Text = Field(None, description="what notes cite it by; proposed from the first author and year when left out")
    authors: list[dict[str, str]] | None = Field(None, description="[{family, given}]")
    keywords: Texts = None
    subtitle: Text = None
    editors: Text = None
    year: Text = None
    container_title: Text = None
    edition: Text = None
    series: Text = None
    volume: Text = None
    issue: Text = None
    pages: Text = None
    publisher: Text = None
    place: Text = None
    isbn: Text = None
    issn: Text = None
    doi: Text = None
    url: Text = None
    accessed: Text = None
    institution: Text = None
    degree: Text = None
    note: Text = None
    language: Text = None


class NoteEditBody(Body):
    ops: list[NoteOpBody]
    summary: Text = None
    revision: Text = Field(None, description="the note's updated_at as it was read, when If-Match does not say it")


class NoteBlockBody(Body):
    """A block as older phone apps keep it."""

    type: str
    data: dict[str, Any] | None = None
    id: Text = None


class NoteBody(Body):
    title: Text = None
    markdown: Text = Field(None, description="the whole note; not together with blocks")
    blocks: list[NoteBlockBody] | None = None
    base: Text = Field(None, description="the updated_at the phone's copy was made from")
    note_type: Text = None
    tags: Texts = None
    pinned: Flag = None
    properties: dict[str, str | int | float | bool | None] | None = None
    journal_week: Text = None


class UidsBody(Body):
    uids: list[str]


class NoteSourcesBody(Body):
    sources: list[str]


class AuthorBody(Body):
    family: Text = None
    given: Text = None


Authors = list[str | AuthorBody] | None


class SourceFieldsBody(Body):
    title: Text = Field(None, description="a new source needs one")
    type: Text = None
    subtitle: Text = None
    authors: Authors = None
    year: str | int | None = None
    container_title: Text = None
    publisher: Text = None
    place: Text = None
    edition: str | int | None = None
    series: Text = None
    volume: str | int | None = None
    issue: str | int | None = None
    pages: str | int | None = None
    doi: Text = None
    isbn: Text = None
    issn: Text = None
    url: Text = None
    accessed: Text = None
    institution: Text = None
    degree: Text = None
    editors: Text = None
    note: Text = None
    summary: Text = None
    keywords: Texts = None


class SourceBody(Body):
    fields: SourceFieldsBody
    allow_duplicate: Flag = None


class EntrySectionBody(Body):
    title: Text = None
    text: Text = None
    body: Text = Field(None, description="the older name of text")


class EntryBody(Body):
    name: Text = Field(None, description="a new entry needs one")
    kind: Text = None
    subject: Text = None
    aliases: Texts = None
    definition: Text = None
    sections: list[EntrySectionBody] | None = None


# ---------------------------------------------------------------- files

class FileTextBody(Body):
    text: str
    expected_updated: Text = Field(None, description="the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. A new file compares nothing")


class FileNameBody(Body):
    path: str
    name: str
    expected_updated: Text = Field(None, description="the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. Only on a change")


class FileMoveBody(Body):
    path: str
    to: str
    expected_updated: Text = Field(None, description="the file's `modified` as it was read, when If-Match does not say it: a 409 with the file as it is now when it changed since. Only on a change")


class TrashBody(Body):
    id: str


# ---------------------------------------------------------------- feeds and links

class FeedBody(Body):
    title: Text = None
    keyword: Text = None
    importance: Literal["high", "medium", "low"] | None = None
    keep_limit: Whole = Field(None, description="10 to 5000 articles")


class NewFeedBody(FeedBody):
    url: str = Field(description="a feed, or a page that has one")


class FeedReadBody(Body):
    source: Text = Field(None, description="only this feed")
    before: Text = Field(None, description="only what came before this moment")


class FeedItemBody(Body):
    read: Flag = None
    starred: Flag = None


class LinkBody(Body):
    url: Text = Field(None, description="a new link needs one")
    title: Text = None
    note: Text = None
    keywords: list[str] | str | None = None


# ---------------------------------------------------------------- documents

DocumentSource = Annotated[str | dict[str, str], Field(description='"note:…", "tag:…", "space:…", "file:…" or {kind: name}')]
Choice = str | bool | None


class DocumentChoicesBody(Body):
    """The choices of a document; `documentsOptions` lists what each may be."""

    format: Text = None
    together: Choice = None
    doc_class: Text = None
    lang: Text = None
    notes: Text = None
    citations: Text = None
    sides: Text = None
    bibliography: Choice = None
    theme: Text = None
    cover: Text = None
    colophon: Choice = None
    endnotes: Text = None
    notenumbers: Text = None


class DocumentSpecBody(DocumentChoicesBody):
    sources: list[DocumentSource] | None = None
    title: Text = None
    text: Text = Field(None, description="the short form instead: --article a.md --tag x")
    class_: Text = Field(None, alias="class", description="the older name of doc_class")


class DocumentBody(DocumentSpecBody):
    recipe: Text = Field(None, description="a saved recipe; the other fields change it")


class DocumentFrontBody(Body):
    author: Text = None
    organization: Text = None
    department: Text = None
    role: Text = None
    contact: Text = None
    version: Text = None
    status: Text = None
    location: Text = None
    copyright: Text = None
    docid: Text = None
    address: Text = None
    phone: Text = None
    email: Text = None
    logo: Text = None
    signature: Text = None


class DocumentThemeBody(Body):
    colors: dict[str, str] | None = None
    base: Text = None


# ---------------------------------------------------------------- pictures, notifications and what went wrong

class ImageSlotBody(Body):
    uid: str
    box: list[Number] | None = Field(None, description="left, top, right and bottom as fractions; the middle when left out")


class NotificationReadBody(Body):
    id: Whole = Field(None, description="every one when left out")


class ProblemBody(Body):
    method: Text = None
    path: Text = None
    kind: Text = Field(None, description="network, timeout, unreadable, token, server or other")
    reason: Text = None
    times: Whole = None


class ProblemsBody(Body):
    problems: list[ProblemBody]


class CrashBody(Body):
    app: str
    trace: str
    version: Text = None
    device: Text = None
    at: Text = None


class CrashesBody(Body):
    reports: list[CrashBody]


# ---------------------------------------------------------------- what an app beside the hub tells it, and its phones' sign-in

class SignInBody(Body):
    """A phone signing in to an account local to an app beside the hub (src/apps/kit)."""

    username: str
    password: str
    code: Text = Field(None, description="with two-step on")
    device: Text = None


class AppLinkBody(Body):
    """An app's item in the hub's links registry. On a change, `tags` and `space` left out keep what is stored."""

    title: str
    url: str = Field(description="where the item opens, under the app's own path, such as /captures/ab12")
    day: Text = Field(None, description="the day the item belongs to, YYYY-MM-DD; \"\" or left out for none")
    tags: Texts = Field(None, description="tags that exist, all from one space; [] takes them all off")
    space: Text = Field(None, description="a space that exists; \"\" takes it off")


class AppLinkItemBody(AppLinkBody):
    kind: str
    item: str


class AppLinkKeyBody(Body):
    kind: str
    item: str


class AppLinksBody(Body):
    """Up to 500 links to keep and 500 to forget, of the app in the address."""

    items: list[AppLinkItemBody] | None = None
    gone: list[AppLinkKeyBody] | None = None


class AppNotificationBody(Body):
    """A bell notification from the app in the address. The key is the app's own: told twice, it is stored once."""

    key: str = Field(examples=["import:2026-12-23"])
    kind: str = Field(examples=["reminder"], description="reminder or problem")
    title: str = Field(examples=["The import from Immich is done"])
    body: str | None = None
    url: str | None = Field(default=None, examples=["/captures#/"], description="Opens inside the app; the app's start page when empty")
