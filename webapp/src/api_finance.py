"""Finance over the REST API, for the Curodav Purse phone app: accounts are read, transactions and scheduled payments
are listed and changed under the web's own rules.

Feature document: curodav-notes/documentation/features/api-and-mcp.md

Amounts are integer minor units both ways. The phone makes the uid of what it adds, so a request sent again after a
lost answer never makes a second copy.
"""

from __future__ import annotations

import sqlite3
import uuid
from datetime import datetime
from typing import Any

from . import clock, db, finance, finance_stats, modules, tags
from .api_write import EditError

MAX_PAGE = 500
MAX_AMOUNT = 10**12
MAX_TEXT = 500


def _on() -> None:
    if not modules.is_enabled("finance"):
        raise EditError("not_found", "Finance is switched off on this server.")


def _uid(value: str) -> str:
    try:
        return str(uuid.UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise EditError("invalid", "uid must be a UUID") from None


def _transaction(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in ("uid", "date", "description", "account_uid", "to_account_uid", "type", "amount", "tags", "created_at")}


def _scheduled(row: dict[str, Any]) -> dict[str, Any]:
    return {k: row.get(k) for k in ("uid", "date", "description", "account_uid", "to_account_uid", "type", "amount", "tags", "recurrence", "task_title")}


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """Everything that is not the ledger itself: accounts with their balances, the tags and what is scheduled."""
    _on()
    accounts = [{k: a[k] for k in ("uid", "name", "short", "type", "currency", "balance", "opening_date")} for a in finance.list_accounts(conn)]
    used = {r["label_name"]: r["n"] for r in conn.execute("SELECT label_name, COUNT(*) AS n FROM object_labels WHERE object_type = 'transaction' GROUP BY label_name")}
    # The tags already used on money come first, the most used leading.
    picked = sorted(tags.list_tags(conn), key=lambda t: (-used.get(t["name"], 0), t["name"].lower()))
    return {"currency": finance.default_currency(conn), "today": clock.today().isoformat(), "accounts": accounts,
            "tags": [{"name": t["name"], "color": t["color"]} for t in picked],
            "scheduled": [_scheduled(r) for r in finance.list_scheduled(conn)]}


def list_transactions(conn: sqlite3.Connection, since: str = "", offset: int = 0, limit: int = MAX_PAGE) -> dict[str, Any]:
    """Newest first from `since` on; `next` is the offset of the following page, or null."""
    _on()
    limit = max(1, min(limit, MAX_PAGE))
    offset = max(0, offset)
    rows = finance.list_transactions(conn, {"date_from": since} if since else None, limit=limit + 1, offset=offset)
    return {"items": [_transaction(r) for r in rows[:limit]], "next": offset + limit if len(rows) > limit else None}


def _fields(body: dict[str, Any]) -> dict[str, Any]:
    """The body as the web's own validators take it."""
    amount = body.get("amount")
    if not isinstance(amount, int) or isinstance(amount, bool) or not 0 < amount < MAX_AMOUNT:
        raise EditError("invalid", "amount must be a whole number of minor units above zero")
    names = body.get("tags") or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise EditError("invalid", "tags must be a list of names")
    return {"date": str(body.get("date") or ""), "type": str(body.get("type") or ""), "amount": finance_stats.amount_input(amount),
            "account_uid": str(body.get("account_uid") or ""), "to_account_uid": str(body.get("to_account_uid") or ""),
            "description": str(body.get("description") or "")[:MAX_TEXT], "tags": names}


def _valid(result: tuple[dict, dict | None]) -> dict:
    clean, error = result
    if error:
        raise EditError("invalid", f"{error['field']}: {error['message']}")
    return clean


def add_transaction(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """Adds one under the phone's uid; a uid already there is answered as it is, untouched."""
    _on()
    uid = _uid(body.get("uid"))
    found = finance.get_transaction(conn, uid)
    if found is None:
        finance.save_transaction(conn, _valid(finance.validate_transaction(conn, _fields(body))), uid)
        found = finance.get_transaction(conn, uid)
    return _transaction(found)


def change_transaction(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Replaces every field of one."""
    _on()
    if finance.get_transaction(conn, uid) is None:
        raise EditError("not_found", f"No transaction with uid {uid}")
    finance.save_transaction(conn, _valid(finance.validate_transaction(conn, _fields(body))), uid)
    return _transaction(finance.get_transaction(conn, uid))


def delete_transaction(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Deleting what is already gone is no error, so a repeated request is harmless."""
    _on()
    finance.delete_transaction(conn, uid)
    return {"uid": uid}


def post_scheduled(conn: sqlite3.Connection, uid: str, body: dict[str, Any]) -> dict[str, Any]:
    """Turns a scheduled payment into a real one. `date` is the date the phone saw on the row: when the row has since
    moved on or gone, it was already posted and nothing happens twice."""
    _on()
    row = finance.get_scheduled(conn, uid)
    if row is None or (row.get("date") or "") != str(body.get("date") or ""):
        raise EditError("conflict", "This payment was already posted or changed.")
    made = finance.post_scheduled(conn, uid, clock.today().isoformat())
    if made is None:
        raise EditError("invalid", "This payment cannot be posted as it stands; edit it on the web.")
    return _transaction(finance.get_transaction(conn, made))
