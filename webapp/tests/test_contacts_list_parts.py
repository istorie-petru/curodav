"""A long contacts list comes a part at a time (3,000 contacts made 4.3 MB of page): the first part ends in an empty marker
row that fetches the next, and a letter begun in one part shows no second heading in the next."""
from datetime import datetime, timezone

import pytest
from starlette.requests import Request

from src import db
from src.routers import contacts as router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "c.sqlite") as c:
        yield c


def _request(query: str = "") -> Request:
    return Request({"type": "http", "method": "GET", "path": "/contacts", "query_string": query.encode(), "scheme": "http",
                    "server": ("t", 80), "root_path": "", "headers": []})


def test_a_long_list_comes_a_part_at_a_time(conn):
    now = datetime.now(timezone.utc).isoformat()
    count = router.ROWS_AT_ONCE + 20
    for i in range(count):
        db.upsert_contact(conn, {"uid": f"c{i:04d}", "full_name": f"Ana {i:04d}", "created_at": now})
    first = router.list_contacts(_request(), tag=[], conn=conn).body.decode()
    assert first.count('class="contact-row-wrap"') == router.ROWS_AT_ONCE
    assert f'data-contacts-more="/contacts?start={router.ROWS_AT_ONCE}"' in first
    rest = router.list_contacts(_request(f"start={router.ROWS_AT_ONCE}"), tag=[], start=router.ROWS_AT_ONCE, conn=conn).body.decode()
    assert rest.count('class="contact-row-wrap"') == 20
    assert "data-contacts-more" not in rest and "<html" not in rest
    assert "section-row" not in rest  # every name starts with A: its heading came with the first part
