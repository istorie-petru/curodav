"""Teaching, read only. canon: 15. Teaching"""

from __future__ import annotations

from typing import Literal

from .common import Model, Number


class TeachingRecord(Model):
    """What every record of the module has. `parent` is the uid of the class it belongs to, `terms` its keywords by group."""

    uid: str
    module: str = ""
    kind: str
    parent: str
    title: str
    stage: str
    position: int
    created_at: str
    updated_at: str
    terms: dict[str, list[str]]


class TeachingYear(TeachingRecord):
    """`holidays` is the name of the holiday calendar the lessons skip."""

    start: str
    end: str
    holidays: str


class TeachingCourse(TeachingRecord):
    """A class; `year` and `programme` are uids."""

    class_name: str
    track: str
    summary: str
    tag: str
    space: str
    year: str
    programme: str


class TeachingSlot(TeachingRecord):
    weekday: str
    start: str
    end: str
    room: str
    weeks: str
    series_uid: str


class TeachingUnit(TeachingRecord):
    description: str
    hours: Number | None
    competences: list[str]
    contents: str


class TeachingEvaluation(TeachingRecord):
    """An examination; `exam` is a worksheet's uid, `plans` are the uids of notes. `weight` is a percent."""

    form: str
    weight: Number | None
    elimination: bool
    date: str
    start: str
    description: str
    exam: str
    plans: list[str]


class TeachingReading(TeachingRecord):
    author: str
    locator: str
    category: str


class TeachingStudent(TeachingRecord):
    name: str
    class_name: str
    school: str
    phone: str
    email: str
    notes: str


class TeachingSession(TeachingRecord):
    """What is written on one lesson or examination, `event_uid`."""

    event_uid: str
    date: str
    plans: list[str]
    exam: str
    note: str
    unit: str


class TeachingPlanLink(Model):
    uid: str
    title: str


class TeachingLesson(Model):
    uid: str
    kind: Literal["class"]
    date: str
    start: str
    end: str
    room: str
    number: int
    label: str


class TeachingCalendarRow(Model):
    """A lesson or an examination of the month; `end` and `number` come with a lesson only."""

    uid: str
    kind: Literal["class", "exam"]
    date: str
    start: str
    end: str = ""
    room: str
    number: int = 0
    label: str
    session: TeachingSession | None
    plan_items: list[TeachingPlanLink]


class TeachingCard(Model):
    """`planned` is how many of the `lessons` have a plan."""

    uid: str
    title: str
    class_name: str
    track: str
    tag: str
    students: int  # always 0 since the student list went (István 2026-12-23); kept for phones that read it (api_kept.py)
    lessons: int
    planned: int
    next_lesson: TeachingLesson | None
    next_exam: TeachingEvaluation | None


class TeachingNextLesson(Model):
    """`plans` are titles."""

    course: str
    row: TeachingLesson
    plans: list[str]


class TeachingNextExam(Model):
    course: str
    row: TeachingEvaluation
    worksheet: bool


class TeachingOverview(Model):
    """`plans` is how many notes the lessons link."""

    year: TeachingYear
    classes: list[TeachingCard]
    next_lesson: TeachingNextLesson | None
    next_exam: TeachingNextExam | None
    plans: int


class TeachingCourseDetail(Model):
    """`lessons` are those of `month` (YYYY-MM), examinations among them."""

    course: TeachingCourse
    year: TeachingYear
    month: str
    timetable: list[TeachingSlot]
    units: list[TeachingUnit]
    evaluations: list[TeachingEvaluation]
    readings: list[TeachingReading]
    students: list[TeachingStudent]  # always empty since 2026-12-23, kept for older phones
    lessons: list[TeachingCalendarRow]


class TeachingPlan(Model):
    """`linked` is how many lessons and examinations link the note."""

    uid: str
    title: str
    updated_at: str | None
    tags: list[str]
    linked: int


class TeachingPlans(Model):
    items: list[TeachingPlan]


class TeachingWorksheet(TeachingRecord):
    """`variants` is how many exams it prints, `total` the points of one."""

    subtitle: str
    variants: Number | None
    overlap: str
    shuffle: bool
    instructions: str
    minutes: Number | None
    total: Number | None
    single: bool
    duplex: bool
    answers: bool
    scores: bool
    fields: bool
    show_points: bool
    document: str


class TeachingWorksheets(Model):
    items: list[TeachingWorksheet]
