"""Taken-date fixes in Captures: a new date keeps each item's own time, a shift moves a wrong camera clock, and Undo puts back the
exact dates; the timeline follows, the files do not change."""

from __future__ import annotations

import pytest

from tests.captures_helpers import API, READ_TOKEN, bearer, cap, jpeg_bytes, upload  # noqa: F401


@pytest.fixture
def client(cap):  # noqa: F811
    cap.admin()  # the phone's token is the admin's
    return cap.client()


def _h(client, token=None):
    return bearer(token) if token else bearer()


def _send(client, h, name, data):
    return upload(client, data, name, prefix=API, headers=h)


def _jpeg(colour="red", taken="2026:05:04 10:20:30") -> bytes:
    return jpeg_bytes(colour, taken)


def _taken(client, h, uid):
    return client.get(f"{API}/{uid}", headers=h).json()["taken_at"]


def test_a_new_date_a_shift_and_undo(client):
    h = _h(client)
    a = _send(client, h, "a.jpg", _jpeg("red", "2026:05:04 10:20:30"))["uid"]
    b = _send(client, h, "b.jpg", _jpeg("blue", "2026:05:04 18:00:00"))["uid"]
    moved = client.post(f"{API}/items/date", json={"uids": [a, b], "day": "2025-12-31"}, headers=h).json()
    assert moved["changed"] == 2 and moved["before"] == {a: "2026-05-04T10:20:30", b: "2026-05-04T18:00:00"}
    assert (_taken(client, h, a), _taken(client, h, b)) == ("2025-12-31T10:20:30", "2025-12-31T18:00:00")
    assert client.get(f"{API}/days", headers=h).json()["days"][0]["day"] == "2025-12-31"
    assert client.post(f"{API}/items/date", json={"uids": [a], "day": "2025-12-31", "time": "9:05"}, headers=h).json()["changed"] == 1
    assert _taken(client, h, a) == "2025-12-31T09:05:00"
    shifted = client.post(f"{API}/items/date", json={"uids": [a, b], "shift_minutes": 6 * 60}, headers=h).json()
    assert shifted["changed"] == 2 and _taken(client, h, b) == "2026-01-01T00:00:00"
    client.post(f"{API}/items/date", json={"exact": shifted["before"]}, headers=h)
    client.post(f"{API}/items/date", json={"exact": moved["before"]}, headers=h)
    assert (_taken(client, h, a), _taken(client, h, b)) == ("2026-05-04T10:20:30", "2026-05-04T18:00:00")


def test_wrong_dates_are_refused(client):
    h = _h(client)
    a = _send(client, h, "a.jpg", _jpeg())["uid"]
    for body in ({"uids": [a], "day": "2026-02-30"}, {"uids": [a], "day": "2026-02-01", "time": "25:00"}, {"uids": [a], "shift_minutes": 0},
                 {"uids": [a], "shift_minutes": "soon"}, {"uids": []}, {"exact": {a: "yesterday"}}):
        assert client.post(f"{API}/items/date", json=body, headers=h).status_code == 422, body
    assert client.post(f"{API}/items/date", json={"uids": [a], "shift_minutes": 5}, headers=_h(client, READ_TOKEN)).status_code == 403
