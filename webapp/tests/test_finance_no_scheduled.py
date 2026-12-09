"""Scheduled payments are gone (decided 2026-12-09): rows made before are kept in the database and in backups, but no page,
form, task or API shows, makes or posts them."""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

import pytest

from src import db, finance


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


def account(conn, name="Cash"):
    clean, error = finance.validate_account(conn, dict(name=name, type="cash", currency="RON", opening_balance="100", opening_date="2026-01-01"))
    assert error is None
    return finance.save_account(conn, clean)


def task(conn, uid="t1", status="todo"):
    now = datetime.now(timezone.utc).isoformat()
    db.upsert_task(conn, {"uid": uid, "title": "Renew the bus subscription", "description": "", "status": status, "created_at": now,
                          "updated_at": now, "tags": []})


def old_scheduled_row(conn, account_uid, **extra):
    """A row as an earlier version made it."""
    clean, error = finance.validate_scheduled(conn, dict(type="expense", amount="80", account_uid=account_uid, description="Old bus pass",
                                                         date="2026-10-05", **extra))
    assert error is None, error
    return finance.save_scheduled(conn, clean)


def _request(path="/finance/transactions"):
    from starlette.requests import Request
    return Request({"type": "http", "method": "GET", "path": path, "query_string": b"", "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": []})


def _form(**values):
    class Form(dict):
        def getlist(self, key):
            return []

    class Req:
        async def form(self):
            return Form(values)

    return Req()


def test_old_rows_stay_in_the_database_and_in_backups(conn, tmp_path):
    a = account(conn)
    old_scheduled_row(conn, a)
    payload = finance.backup_rows(conn)
    with db.connect(tmp_path / "other.sqlite") as other:
        finance.restore_rows(other, payload)
        assert len(finance.list_scheduled(other)) == 1


def test_the_ledger_does_not_show_old_rows(conn):
    from src.routers import finance as router
    a = account(conn)
    old_scheduled_row(conn, a)
    body = router.transactions(_request(), month="2026-10", conn=conn).body.decode()
    assert "Old bus pass" not in body and "/finance/scheduled/" not in body


def test_a_form_that_still_says_scheduled_saves_a_real_transaction(conn):
    from src.routers import finance as router
    a = account(conn)
    resp = asyncio.run(router.create_transaction(_form(status="scheduled", type="expense", amount="5", account_uid=a, date="2026-10-02"),
                                                 x_requested_with="fetch", conn=conn))
    assert resp.status_code == 201
    assert [t["amount"] for t in finance.list_transactions(conn)] == [500] and finance.list_scheduled(conn) == []


def test_completing_a_task_linked_to_an_old_row_posts_nothing(conn):
    a = account(conn)
    task(conn)
    old_scheduled_row(conn, a, task_uid="t1")
    task(conn, status="done")
    assert finance.list_transactions(conn) == [] and len(finance.list_scheduled(conn)) == 1


def test_the_task_form_has_no_payments_section(conn):
    from src.routers import tasks as tasks_router
    a = account(conn)
    task(conn)
    old_scheduled_row(conn, a, task_uid="t1")
    body = tasks_router.edit_task_form("t1", _request("/tasks/t1/edit"), conn=conn).body.decode()
    assert "Change payments" not in body and 'name="pt_account"' not in body
