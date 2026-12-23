"""2026-09-26 (Peter's mockup): date and time fields -- a typed text box
with a small button that opens a calendar (date) or a time list (time);
a date field holds only a date, a time field only a time; the event form's
"Date & time" block has All day in its header, which only hides the time
boxes. Replaces _datetime_picker.html / datetime_picker.js everywhere."""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest
from cd_tags import tag, tags
from starlette.requests import Request

from src import db, deps
from src.routers import habits as habits_router
from src.routers import settings as settings_router
from src.routers import tasks as tasks_router

SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def _req(path="/"):
    return Request({"type": "http", "method": "GET", "path": path, "headers": [], "query_string": b"",
                    "scheme": "http", "server": ("testserver", 80), "root_path": ""})


def _now():
    return datetime.now(timezone.utc).isoformat()


class TestFilter:
    @pytest.mark.parametrize("value,expected", [
        ("2026-09-26", "Sat, Sep 26, 2026"), ("2026-09-26T15:30", "Sat, Sep 26, 2026"),
        ("", ""), (None, ""), ("nope", ""),
    ])
    def test_dtf_date(self, value, expected):
        assert deps._dtf_date(value) == expected


class TestRendering:
    def test_event_form_has_the_mockup_block(self, conn):
        from src.routers import calendar as calendar_router

        body = calendar_router.new_event_form(_req("/events/new"), conn=conn).body.decode()
        assert {t["name"]: t["part"] for t in tags(body, "cd-date-time-field")} == {"start_at": "start", "end_at": "end"}
        assert 'name="all_day"' in body and "data-dtr" in body
        assert 'type="date"' not in body and "data-dtp" not in body

    def test_task_form_dates_are_date_only(self, conn):
        body = tasks_router.new_task_form(_req("/tasks/new"), conn=conn).body.decode()
        assert {t["name"] for t in tags(body, "cd-date-field")} == {"start_at", "due_at"} and "<cd-time-field" not in body


    def test_time_block_modal_has_two_time_fields(self, conn):
        body = settings_router.new_time_block_modal(_req("/settings/time-blocks/new"), kind="sleep", conn=conn).body.decode()
        assert {t["name"] for t in tags(body, "cd-time-field")} == {"start_time", "end_time"}

    def test_habit_pauses_use_date_fields(self, conn):
        body = habits_router.new_pause_modal(_req("/habits/pauses/new"), conn=conn).body.decode()
        assert 'type="date"' not in body and len(tags(body, "cd-date-field")) == 2



_NODE = r"""
globalThis.window = globalThis; Object.assign(globalThis, { addEventListener() {} });
global.document = { addEventListener() {}, body: {}, documentElement: { dataset: {} } };
global.HTMLElement = class {};
global.HTMLFormElement = function () {};
global.customElements = { define() {}, get() {} };
global.Event = function () {};
const fs = require("fs");
for (const file of ["core.js", "place.js", "dates.js"]) (0, eval)(fs.readFileSync(process.argv[2] + "/" + file, "utf8"));
const F = window.cd.dates;
const today = new Date();
const pad = (n) => String(n).padStart(2, "0");
const iso = (d) => d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
const out = {
  dmY: F.parseDate("29/09/2023"), dots: F.parseDate("29.09.2023"), short: F.parseDate("1/2/24"),
  isoIn: F.parseDate("2023-09-29"), compact: F.parseDate("29092023"), noYear: F.parseDate("29/09"),
  bad: F.parseDate("31/02/2026"), junk: F.parseDate("banana"), empty: F.parseDate(""),
  display: F.parseDate("Sat, Sep 26, 2026"), today: F.parseDate("today") === iso(today),
  t1: F.parseTime("15:30"), t2: F.parseTime("1530"), t3: F.parseTime("3pm"), t4: F.parseTime("3:30 PM"),
  t5: F.parseTime("12am"), t6: F.parseTime("9"), t7: F.parseTime("25:00"), t8: F.parseTime("15.30"),
  m1: F.parseMoment("20/01/2027 9:30", ""), m2: F.parseMoment("1530", "2026-09-26T09:00"), m3: F.parseMoment("27/09/2026", "2026-09-26T15:30"),
  m4: F.parseMoment("26/09/2026 3:30 pm", ""), m5: F.parseMoment("banana", "2026-09-26T09:00"), m6: F.parseMoment("", "2026-09-26T09:00"),
  d0: F.fmtDay(iso(today)), d1: F.fmtDay(iso(new Date(today.getFullYear(), today.getMonth(), today.getDate() + 1))), dw: F.parseDate("Today") === iso(today),
  fmt: F.fmtDate("2026-09-26"), year: today.getFullYear(),
};
console.log(JSON.stringify(out));
"""


def test_parsing_in_node(tmp_path):
    script = tmp_path / "run.js"
    script.write_text(_NODE)
    res = subprocess.run(["node", str(script), str(SRC / "static" / "ui" / "kit")],
                         capture_output=True, text=True, check=True)
    r = json.loads(res.stdout)
    assert r["dmY"] == "2023-09-29" and r["dots"] == "2023-09-29" and r["short"] == "2024-02-01"
    assert r["isoIn"] == "2023-09-29" and r["compact"] == "2023-09-29"
    assert r["noYear"] == f"{r['year']}-09-29"
    assert r["bad"] is None and r["junk"] is None and r["empty"] == ""
    assert r["display"] == "2026-09-26" and r["today"] is True
    assert (r["t1"], r["t2"], r["t3"], r["t4"], r["t5"], r["t6"], r["t7"], r["t8"]) == (
        "15:30", "15:30", "15:00", "15:30", "00:00", "09:00", None, "15:30")
    # A day with its time in one box: what is left out stays as it was.
    assert (r["m1"], r["m2"], r["m3"], r["m4"], r["m5"], r["m6"]) == (
        "2027-01-20T09:30", "2026-09-26T15:30", "2026-09-27T15:30", "2026-09-26T15:30", None, "")
    # The box says a day as the closed row does (deps._day), and reads its own words back.
    assert (r["d0"], r["d1"], r["dw"]) == ("Today", "Tomorrow", True)
    assert r["fmt"] == "Sat, Sep 26, 2026"
