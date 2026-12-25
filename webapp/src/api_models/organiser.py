"""Tasks, events, habits, time blocks, reminders, the bell, search, the profile and the server itself. canon: 12. Calendar, tasks, habits and contacts, 20. API and MCP"""

from __future__ import annotations

from typing import Literal

from .common import Model, Number


# ---- the server, the token, the account

class ServerInfo(Model):
    """`features` are what this server's API can do beyond version 1; `modules` the parts switched on."""

    name: str
    version: str
    title: str
    api: int
    modules: list[str]
    features: list[str]


class TokenInfo(Model):
    scopes: list[str]
    kind: str
    name: str


class Profile(Model):
    """`avatar` and `banner` are the pictures' versions, "" when there is none. `accent` is a hex colour, `language` the web interface's."""

    name: str
    bio: str
    avatar: str
    banner: str
    theme: str
    accent: str
    language: Literal["en", "ro"]


class AppTile(Model):
    """One app of the hub's "All apps": `href` is a path on the hub, `icon` a kit icon name."""

    key: str
    name: str
    icon: str
    href: str


class AppTileGroup(Model):
    title: str
    apps: list[AppTile]


class Apps(Model):
    """Every app that is on, under the headings of the sidebar's "All apps", for the apps that run on their own (Captures)."""

    groups: list[AppTileGroup]


# ---- search and organisation

class SearchHit(Model):
    """`status` and `date` are what the kind has: a task's status and due date, an entry's kind, a source's type and year, a file's type."""

    kind: Literal["note", "entry", "citation", "task", "event", "contact", "file", "song", "article", "link", "transaction", "picture", "photo"]
    uid: str
    title: str
    snippet: str
    status: str | None
    date: str | None
    updated_at: str | None
    url: str


class SearchResults(Model):
    results: list[SearchHit]


class OrganisationSpace(Model):
    name: str
    tags: list[str]


class OrganisationTag(Model):
    """`space` is "" for a tag in none."""

    name: str
    space: str


class Organisation(Model):
    spaces: list[OrganisationSpace]
    tags: list[OrganisationTag]


# ---- tasks and events

class Task(Model):
    """Dates are YYYY-MM-DD, with a time when one was set. `progress` is 0 to 100. `recurrence` is the repeat rule (an RRULE),
    null when the task does not repeat; `reminders` are minutes before it is due (feature calendar.repeats)."""

    uid: str
    title: str
    description: str
    status: str
    start_at: str | None
    due_at: str | None
    completed_at: str | None
    progress: Number | None
    recurring: bool
    tags: list[str]
    space: str | None
    updated_at: str | None
    url: str
    recurrence: str | None = None
    reminders: list[int] = []


class TaskPage(Model):
    """`next` is the cursor of the page after this one, "" at the end."""

    items: list[Task]
    next: str


class Event(Model):
    """`series_uid` is null for an event that does not repeat, `recurrence` its series' rule (an RRULE). `reminders` are minutes
    before the start, 0 at the start; an event with none is not told. `locked_series` is true for a University class or exam,
    whose dates follow the course sheet: it takes no new rule and no change to later or all dates (`source` is then
    "university")."""

    uid: str
    title: str
    description: str
    status: str
    start_at: str | None
    end_at: str | None
    all_day: bool
    location: str
    series_uid: str | None
    space: str | None
    tags: list[str]
    updated_at: str | None
    url: str
    reminders: list[int]
    recurrence: str | None = None
    locked_series: bool = False
    source: str | None = None


class AllocationTask(Model):
    uid: str
    title: str
    done: bool


class TimeAllocation(Model):
    """Time set aside for Work, Leisure, Sleep or Transport: not an event, not a task. `from_rule` is true for time from a weekly
    rule (Settings > Calendar > Time allocations); `uid` is null for a rule's day that was never changed. Hours are HH:MM."""

    from_rule: bool
    rule_uid: str | None
    uid: str | None
    day: str
    kind: Literal["work", "leisure", "sleep", "transport"]
    label: str
    aim: str
    start: str
    end: str
    tasks: list[AllocationTask]


class TimeAllocations(Model):
    items: list[TimeAllocation]


class EventPage(Model):
    """`next` is the cursor of the page after this one, "" at the end."""

    items: list[Event]
    next: str


class TaskChanged(Model):
    """`current` is the task as it is now; null for another reason (`message` says which)."""

    error: str
    message: str
    current: Task | None = None


class TaskConflict(Model):
    """The 409 of a change made from an older copy."""

    detail: TaskChanged


class EventChanged(Model):
    """`current` is the event as it is now; null for another reason (`message` says which)."""

    error: str
    message: str
    current: Event | None = None


class EventConflict(Model):
    """The 409 of a change made from an older copy."""

    detail: EventChanged


class CalendarDeleted(Model):
    """A task or an event that is gone."""

    uid: str
    deleted: bool


# ---- habits

class HabitWeekDay(Model):
    """`off_day`: nothing is due, by the habit's schedule, a pause or a holiday."""

    date: str
    value: Number
    done: bool
    partial: bool
    off_day: bool
    future: bool


class HabitDay(Model):
    date: str
    value: Number
    note: str


class Habit(Model):
    """`target` is the amount that keeps a day. Streaks count `streak_unit`s. `completion_rate` is 0 to 1 and `strength` 0 to 100, null
    before any day counted. An `is_avoid` habit logs relapses. `week` is the calendar week of `today`."""

    uid: str
    title: str
    is_quantity: bool
    target: Number
    unit: str
    today: str
    today_value: Number
    done_today: bool
    partial_today: bool
    current_streak: int
    longest_streak: int
    streak_unit: str
    completion_rate: Number | None
    strength: int | None
    due_today: bool
    period_done: int
    period_target: int
    is_period: bool
    is_avoid: bool
    relapsed_today: bool
    paused_today: bool
    paused_until: str | None
    recurrence_label: str
    icon: str | None
    color: str | None
    reminder_time: str | None
    tags: list[str]
    week: list[HabitWeekDay]


class HabitDetail(Habit):
    """`days` is every logged day, oldest first."""

    days: list[HabitDay]


class HabitList(Model):
    items: list[Habit]


class HabitSaved(Model):
    """The habit as HabitDetail gives it; one that is archived answers with `uid` and `archived` alone."""

    uid: str
    archived: bool = False
    title: str = ""
    is_quantity: bool = False
    target: Number = 1
    unit: str = ""
    today: str = ""
    today_value: Number = 0
    done_today: bool = False
    partial_today: bool = False
    current_streak: int = 0
    longest_streak: int = 0
    streak_unit: str = ""
    completion_rate: Number | None = None
    strength: int | None = None
    due_today: bool = False
    period_done: int = 0
    period_target: int = 1
    is_period: bool = False
    is_avoid: bool = False
    relapsed_today: bool = False
    paused_today: bool = False
    paused_until: str | None = None
    recurrence_label: str = ""
    icon: str | None = None
    color: str | None = None
    reminder_time: str | None = None
    tags: list[str] = []
    week: list[HabitWeekDay] = []
    days: list[HabitDay] = []


# ---- reminders and time blocks

class ReminderSettings(Model):
    """How the web is set to remind. Quiet hours are HH:MM, or "" when there are none; `handover`: phone apps make the reminders."""

    types: list[str]
    digest_time: str
    quiet_start: str
    quiet_end: str
    handover: bool


class TimeBlock(Model):
    """Sleep or leisure time; `days` are weekday names in English."""

    uid: str
    kind: str
    label: str
    start_time: str
    end_time: str
    days: list[str]


class TimeBlocks(Model):
    items: list[TimeBlock]


# ---- the bell

class NotificationNewest(Model):
    id: int
    kind: str
    title: str
    body: str
    url: str


class NotificationItem(NotificationNewest):
    """`key` stops a problem from being stored twice; null when it has none."""

    key: str | None
    created_at: str
    read_at: str | None


class ProcessEnded(Model):
    """`mark` grows with every run that ends."""

    id: int
    title: str
    state: str
    message: str
    finished_at: str
    mark: str


class ProcessItem(Model):
    """Work that runs for a while; `ref` names the job. `total` is 0 when its length is not known."""

    id: int
    ref: str
    kind: str
    title: str
    state: str
    done: int
    total: int
    note: str
    message: str
    url: str
    started_at: str
    finished_at: str | None
    stoppable: bool


class NotificationSummary(Model):
    """`newest` is one from the last minutes, for a toast; `ended` the last run that finished."""

    unread: int
    running: int
    newest: NotificationNewest | None
    ended: ProcessEnded | None


class Notifications(Model):
    summary: NotificationSummary
    items: list[NotificationItem]
    processes: list[ProcessItem]
