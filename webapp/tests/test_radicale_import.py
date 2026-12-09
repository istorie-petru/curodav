"""The one-time import of an old Radicale server's items when Radicale is retired (src/radicale_import.py)."""

from __future__ import annotations

import pytest

from src import db, radicale_import


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "curodav.sqlite") as c:
        yield c


def _event(uid: str, title: str, modified: str | None) -> str:
    changed = f"LAST-MODIFIED:{modified}\r\n" if modified else ""
    return ("BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//test//EN\r\nBEGIN:VEVENT\r\n"
            f"UID:{uid}\r\nDTSTAMP:20261201T100000Z\r\n{changed}DTSTART:20261210T090000\r\nDTEND:20261210T100000\r\nSUMMARY:{title}\r\n"
            "END:VEVENT\r\nEND:VCALENDAR\r\n")


def _card(uid: str, name: str, rev: str | None) -> str:
    stamp = f"REV:{rev}\r\n" if rev else ""
    return f"BEGIN:VCARD\r\nVERSION:3.0\r\nUID:{uid}\r\nFN:{name}\r\nN:{name};;;;\r\n{stamp}END:VCARD\r\n"


def _collections(tmp_path):
    root = tmp_path / "collections" / "collection-root" / "peter"
    for name in ("calendar", "contacts", "published-exams", "calendar/.Radicale.cache/item"):
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def test_new_phone_items_are_imported_and_old_ones_kept_aside(tmp_path, conn):
    root = _collections(tmp_path)
    (root / "calendar" / "a.ics").write_text(_event("phone-new", "Dentist", "20261120T080000Z"))
    (root / "calendar" / "b.ics").write_text(_event("old-gone", "Old thing", "20260301T080000Z"))
    (root / "calendar" / "c.ics").write_text(_event("no-stamp", "No date", None))
    (root / "calendar" / ".Radicale.cache" / "item" / "a.ics").write_text(_event("cache-copy", "Cache", "20261120T080000Z"))
    (root / "published-exams" / "x.ics").write_text(_event("published-copy", "Exam copy", "20261120T080000Z"))
    (root / "contacts" / "p.vcf").write_text(_card("card-new", "Ana Pop", "20261115T101010Z"))
    (root / "contacts" / "q.vcf").write_text(_card("card-old", "Ion Old", "20260101T000000Z"))
    out = tmp_path / "backups"

    result = radicale_import.run(tmp_path / "collections", conn, out)

    assert db.get_event(conn, "phone-new")["title"] == "Dentist"
    assert db.get_contact(conn, "card-new") is not None
    for uid in ("old-gone", "no-stamp", "cache-copy", "published-copy"):
        assert db.get_event(conn, uid) is None
    assert db.get_contact(conn, "card-old") is None
    assert result.imported == {"event": 1, "task": 0, "contact": 1}
    leftovers = (out / "radicale-leftovers.ics").read_text()
    assert "old-gone" in leftovers and "no-stamp" in leftovers and "published-copy" not in leftovers
    assert "card-old" in (out / "radicale-leftovers.vcf").read_text()
    assert "Radicale import: 1 events" in (out / "radicale-import.txt").read_text()


def test_curodavs_own_copy_wins_and_deleted_items_stay_deleted(tmp_path, conn):
    root = _collections(tmp_path)
    (root / "calendar" / "a.ics").write_text(_event("kept", "Phone title", "20261120T080000Z"))
    (root / "calendar" / "b.ics").write_text(_event("removed", "Removed here", "20261120T080000Z"))
    db.upsert_event(conn, {"uid": "kept", "title": "Curodav title", "description": "", "start_at": "2026-12-10T09:00:00",
                           "end_at": "2026-12-10T10:00:00", "all_day": 0, "status": "active", "created_at": "2026-12-01T00:00:00",
                           "updated_at": "2026-12-01T00:00:00", "tags": []})
    db.upsert_event(conn, {"uid": "removed", "title": "Removed here", "description": "", "start_at": "2026-12-10T09:00:00",
                           "end_at": "2026-12-10T10:00:00", "all_day": 0, "status": "active", "created_at": "2026-12-01T00:00:00",
                           "updated_at": "2026-12-01T00:00:00", "tags": []})
    db.delete_event(conn, "removed")

    result = radicale_import.run(tmp_path / "collections", conn, tmp_path / "out")

    assert db.get_event(conn, "kept")["title"] == "Curodav title"
    assert db.get_event(conn, "removed") is None
    assert (result.present, result.deleted) == (1, 1)


def test_a_dry_run_writes_nothing_and_a_broken_file_does_not_stop_the_rest(tmp_path, conn):
    root = _collections(tmp_path)
    (root / "calendar" / "broken.ics").write_text("BEGIN:VCALENDAR\r\nthis is not ical")
    (root / "calendar" / "a.ics").write_text(_event("phone-new", "Dentist", "20261120T080000Z"))

    result = radicale_import.run(tmp_path / "collections", conn, tmp_path / "out", dry_run=True)

    assert result.imported["event"] == 1 and result.unreadable == 1
    assert db.get_event(conn, "phone-new") is None
    assert not (tmp_path / "out").exists()
