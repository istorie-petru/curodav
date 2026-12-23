"""University, read only. canon: 14. University, 23. Spheres and the ecosystem"""

from __future__ import annotations

from typing import Literal

from .common import Model, Number


class NextClass(Model):
    title: str
    discipline: str
    kind: str
    start: str
    end: str
    room: str
    event_uid: str


class NextDue(Model):
    title: str
    discipline: str
    kind: Literal["exam", "deadline", "homework"]
    date: str
    start: str
    end: str
    room: str
    event_uid: str
    task_uid: str


class UniversityNext(Model):
    """Times are the server's own, YYYY-MM-DDTHH:MM for a class; `start` and `end` of an exam are HH:MM or empty."""

    semester: str | None
    next_class: NextClass | None
    next_due: NextDue | None


class UniversitySemester(Model):
    uid: str
    name: str
    start_date: str | None
    end_date: str | None
    class_end_date: str | None
    exam_start: str | None
    exam_end: str | None


class UniversityAttendance(Model):
    """The classes of one kind. `limit` is how many may be missed and `left` how many still may, null without a limit."""

    kind: Literal["lecture", "seminar", "lab"]
    label: str
    total: int
    held: int
    missed: int
    limit: int | None
    left: int | None
    over: bool
    at_risk: bool


class UniversityDiscipline(Model):
    """`grade` is the final one, null until every part has its grade; `grade_so_far` comes before it."""

    name: str
    teachers: list[str]
    attendance: list[UniversityAttendance]
    grade: Number | None
    grade_so_far: Number | None
    passed: bool | None
    url: str


class UniversityOverview(Model):
    semester: UniversitySemester | None
    semesters: list[UniversitySemester]
    disciplines: list[UniversityDiscipline]


class UniversityExam(Model):
    """An exam or another graded milestone. `date` is its day, or else its deadline `due`; `weight` is a percent of the grade. `status` is its
    task's, null without one."""

    uid: str
    discipline: str
    title: str
    way: str | None
    weight: Number | None
    date: str | None
    start: str | None
    end_day: str | None
    end: str | None
    location: str | None
    due: str | None
    notes: str | None
    status: str | None
    event_uid: str | None
    task_uid: str | None
    days_left: int | None


class UniversityExams(Model):
    items: list[UniversityExam]


class UniversitySlot(Model):
    """A weekly class; `weeks` says which weeks, `first` and `last` are dates."""

    series_uid: str
    kind: str
    weekday: str
    start: str
    end: str
    room: str
    weeks: str
    first: str
    last: str


class UniversityCondition(Model):
    """`met` is null while it cannot be known yet."""

    label: str
    met: bool | None


class UniversityEvaluation(Model):
    """A way of evaluating. `weight` is a percent of the grade, null for one that only has to be passed; `eligible` says whether its
    conditions are met."""

    id: str
    name: str
    weight: Number | None
    min_grade: Number | None
    grade: Number | None
    passed: bool | None
    eligible: bool | None
    conditions: list[UniversityCondition]


class UniversityReading(Model):
    """`citation_id` is the uid of its library entry, or ""."""

    task_uid: str
    title: str
    author: str
    locator: str
    category_label: str
    due: str
    status: str
    citation_id: str


class UniversityClass(Model):
    """One class; `number` counts those of its kind."""

    date: str
    start: str
    kind: str
    number: int
    status: str
    content: str


class UniversityDisciplineDetail(Model):
    """`course_sheet` holds every field of the sheet by its key."""

    name: str
    semester: UniversitySemester
    teachers: list[str]
    course_sheet: dict[str, str]
    timetable: list[UniversitySlot]
    evaluation: list[UniversityEvaluation]
    grade: Number | None
    grade_so_far: Number | None
    passing_grade: Number
    passed: bool | None
    exams: list[UniversityExam]
    readings: list[UniversityReading]
    attendance: list[UniversityAttendance]
    classes: list[UniversityClass]
    url: str
