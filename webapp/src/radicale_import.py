"""Brings what an old Radicale server still holds into Curodav, once, when
Radicale is retired (5.4.1). `curodav-ctl update` runs it on a copy of
/srv/radicale/collections; Docker users run it by hand (see the wiki).

    python -m src.radicale_import COLLECTIONS_DIR [--db PATH] [--out DIR] [--dry-run]

Since 1.0.0 Curodav's own database has been where tasks, events and contacts
live; Radicale only held copies. So most of what it has is already here, and
what is missing was usually deleted in Curodav on purpose. The rules:

- Collections named `published-*` are skipped: they were Curodav's own pushed
  copies of Published Lists, and edits there were always overwritten.
- An item whose UID Curodav already has is skipped; Curodav's copy wins.
- An item Curodav deleted (a `deleted_at` tombstone) is not brought back.
- An item changed after `CUTOFF` (when Curodav took over, so the change came
  from a phone through DAVx5) is imported.
- Everything else that is missing is not imported but written to
  `radicale-leftovers.ics` / `.vcf` in `--out`, which Settings > Data >
  Import reads, so nothing is lost either way.

Prints one summary line and writes `radicale-import.txt` (what went where) to
`--out`. Never deletes or changes a row that exists.
"""

from __future__ import annotations

import argparse
import io
import os
import sqlite3
import sys
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from pathlib import Path

from . import db, ical_rows, vcard_rows

# The label-space rework (shipped in 1.0.0) moved tasks, events and contacts
# out of Radicale into Curodav's database on this day.
CUTOFF = datetime(2026, 8, 7, tzinfo=timezone.utc)

# One fixed query per kind, so no table name is ever pasted into SQL.
_EXISTS = {
    "event": "SELECT 1 FROM events WHERE uid = ?",
    "task": "SELECT 1 FROM tasks WHERE uid = ?",
    "contact": "SELECT 1 FROM contacts WHERE uid = ?",
}


@dataclass
class Result:
    imported: dict[str, int] = field(default_factory=lambda: {"event": 0, "task": 0, "contact": 0})
    present: int = 0
    deleted: int = 0
    left: dict[str, int] = field(default_factory=lambda: {"ics": 0, "vcf": 0})
    unreadable: int = 0
    lines: list[str] = field(default_factory=list)

    def summary(self) -> str:
        got = self.imported
        return (f"Radicale import: {got['event']} events, {got['task']} tasks and {got['contact']} contacts added; "
                f"{self.present} already in Curodav, {self.deleted} deleted in Curodav; "
                f"{self.left['ics'] + self.left['vcf']} older ones kept aside; {self.unreadable} unreadable files.")


def _item_files(root: Path):
    """Every .ics/.vcf in the collections, without Radicale's cache folders or published copies."""
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".Radicale") and not d.startswith("published-"))
        for name in sorted(filenames):
            if name.endswith((".ics", ".vcf")) and not name.startswith("."):
                yield Path(dirpath) / name


def _exists(conn: sqlite3.Connection, kind: str, uid: str) -> bool:
    return conn.execute(_EXISTS[kind], (uid,)).fetchone() is not None


def _tombstoned(conn: sqlite3.Connection, kind: str, uid: str) -> bool:
    return conn.execute("SELECT 1 FROM field_versions WHERE entity_type = ? AND entity_uid = ? AND field_name = 'deleted_at'",
                        (kind, uid)).fetchone() is not None


def _aware(value) -> datetime | None:
    if isinstance(value, datetime):
        return value if value.tzinfo else value.replace(tzinfo=timezone.utc)
    if isinstance(value, date):
        return datetime(value.year, value.month, value.day, tzinfo=timezone.utc)
    return None


def _ical_changed(component) -> datetime | None:
    prop = component.get("LAST-MODIFIED")
    return _aware(prop.dt) if prop is not None else None


def _vcard_changed(card) -> datetime | None:
    rev = getattr(card, "rev", None)
    text = str(rev.value).strip() if rev is not None else ""
    for pattern in ("%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ", "%Y%m%dT%H%M%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, pattern).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _decide(conn, result: Result, kind: str, uid: str, changed: datetime | None, where: Path) -> str:
    """'present', 'deleted', 'import' or 'aside'."""
    if _exists(conn, kind, uid):
        result.present += 1
        return "present"
    if _tombstoned(conn, kind, uid):
        result.deleted += 1
        result.lines.append(f"deleted in Curodav, not brought back: {kind} {uid} ({where.name})")
        return "deleted"
    return "import" if changed is not None and changed > CUTOFF else "aside"


def run(root: Path, conn: sqlite3.Connection, out: Path, dry_run: bool = False) -> Result:
    from icalendar import Calendar
    import vobject

    result = Result()
    aside_ics: list[bytes] = []
    aside_vcf: list[str] = []
    seen: set[tuple[str, str]] = set()
    for path in _item_files(root):
        try:
            text = path.read_text(encoding="utf-8")
            if path.suffix == ".ics":
                for component in Calendar.from_ical(text).walk():
                    if component.name not in ("VEVENT", "VTODO") or "UID" not in component:
                        continue
                    kind = "event" if component.name == "VEVENT" else "task"
                    uid = str(component.get("UID"))
                    if (kind, uid) in seen:
                        continue
                    seen.add((kind, uid))
                    verdict = _decide(conn, result, kind, uid, _ical_changed(component), path)
                    if verdict == "import" and "RECURRENCE-ID" not in component:
                        row = ical_rows.ical_to_event_row(component, one_time=True) if kind == "event" else ical_rows.ical_to_task_row(component)
                        if not dry_run:
                            (db.upsert_event if kind == "event" else db.upsert_task)(conn, row)
                        result.imported[kind] += 1
                        result.lines.append(f"imported: {kind} {row.get('title') or uid}")
                    elif verdict in ("import", "aside"):
                        aside_ics.append(component.to_ical())
                        result.left["ics"] += 1
                        result.lines.append(f"kept aside: {kind} {component.get('SUMMARY', uid)}")
            else:
                for card in vobject.readComponents(io.StringIO(text)):
                    row = vcard_rows.vcard_to_contact_row(card)
                    uid = row.get("uid") or ""
                    if not uid or ("contact", uid) in seen:
                        continue
                    seen.add(("contact", uid))
                    verdict = _decide(conn, result, "contact", uid, _vcard_changed(card), path)
                    if verdict == "import":
                        if not dry_run:
                            db.upsert_contact(conn, row)
                        result.imported["contact"] += 1
                        result.lines.append(f"imported: contact {row.get('full_name') or uid}")
                    elif verdict == "aside":
                        aside_vcf.append(card.serialize())
                        result.left["vcf"] += 1
                        result.lines.append(f"kept aside: contact {row.get('full_name') or uid}")
        except Exception as exc:  # one broken file must not stop the rest
            result.unreadable += 1
            result.lines.append(f"unreadable: {path.relative_to(root)} ({type(exc).__name__}: {exc})")

    if not dry_run:
        out.mkdir(parents=True, exist_ok=True)
        if aside_ics:
            body = b"".join(aside_ics)
            (out / "radicale-leftovers.ics").write_bytes(b"BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:-//Curodav//Radicale leftovers//EN\r\n" + body + b"END:VCALENDAR\r\n")
        if aside_vcf:
            (out / "radicale-leftovers.vcf").write_text("".join(aside_vcf), encoding="utf-8")
        (out / "radicale-import.txt").write_text(result.summary() + "\n\n" + "\n".join(result.lines) + "\n", encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    from .config import load_settings

    parser = argparse.ArgumentParser(prog="python -m src.radicale_import", description="Bring an old Radicale server's items into Curodav.")
    parser.add_argument("collections", type=Path, help="Radicale's collections folder (collection-root inside it is fine too)")
    parser.add_argument("--db", type=Path, default=None, help="the Curodav database; defaults to the app's own")
    parser.add_argument("--out", type=Path, default=None, help="where the report and the leftovers go; defaults to the backup folder")
    parser.add_argument("--dry-run", action="store_true", help="count only, write nothing")
    args = parser.parse_args(argv)
    if not args.collections.is_dir():
        sys.stderr.write(f"{args.collections} is not a folder\n")
        return 2
    settings = load_settings()
    db_path = args.db or settings.db_path
    if not db_path.exists():
        sys.stderr.write(f"No Curodav database at {db_path}\n")
        return 2
    out = args.out or settings.backup_dir
    with db.connect(db_path) as conn:
        result = run(args.collections, conn, out, dry_run=args.dry_run)
    sys.stdout.write(result.summary() + ("" if args.dry_run else f" Report: {out / 'radicale-import.txt'}") + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
