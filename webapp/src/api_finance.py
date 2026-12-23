"""Finance over the REST API, for the Curodav Purse phone app: accounts are read and added, monthly limits set,
and transactions listed and changed, all under the web's own rules. Scheduled payments were removed (2026-12-09); the overview still answers an
empty "scheduled" list so older Purse builds keep working.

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
    return {k: row.get(k) for k in ("uid", "date", "description", "account_uid", "to_account_uid", "type", "amount", "to_amount", "tags", "created_at")}


def _account(a: dict[str, Any]) -> dict[str, Any]:
    return {k: a[k] for k in ("uid", "name", "short", "type", "currency", "balance", "opening_balance", "opening_date", "closed")}


def overview(conn: sqlite3.Connection) -> dict[str, Any]:
    """Everything that is not the ledger itself: accounts with their balances, the tags and the monthly limits."""
    _on()
    accounts = [_account(a) for a in finance.list_accounts(conn)]
    used = {r["label_name"]: r["n"] for r in conn.execute("SELECT label_name, COUNT(*) AS n FROM object_labels WHERE object_type = 'transaction' GROUP BY label_name")}
    # The tags already used on money come first, the most used leading.
    picked = sorted(tags.list_tags(conn), key=lambda t: (-used.get(t["name"], 0), t["name"].lower()))
    return {"currency": finance.default_currency(conn), "today": clock.today().isoformat(), "accounts": accounts,
            "tags": [{"name": t["name"], "color": t["color"]} for t in picked],
            "limits": finance.list_limits(conn), "scheduled": []}


def list_transactions(conn: sqlite3.Connection, since: str = "", offset: int = 0, limit: int = MAX_PAGE) -> dict[str, Any]:
    """Newest first from `since` on; `next` is the offset of the following page, or null."""
    _on()
    limit = max(1, min(limit, MAX_PAGE))
    offset = max(0, offset)
    rows = finance.list_transactions(conn, {"date_from": since} if since else None, limit=limit + 1, offset=offset)
    return {"items": [_transaction(r) for r in rows[:limit]], "next": offset + limit if len(rows) > limit else None}


def _minor(body: dict[str, Any], field: str, signed: bool = False) -> int:
    amount = body.get(field)
    if not isinstance(amount, int) or isinstance(amount, bool) or not -MAX_AMOUNT < amount < MAX_AMOUNT or (amount <= 0 and not signed):
        raise EditError("invalid", f"{field} must be a whole number of minor units" + ("" if signed else " above zero"))
    return amount


def _fields(body: dict[str, Any], had: dict[str, Any] | None = None) -> dict[str, Any]:
    """The body as the web's own validators take it. Only a balance correction (type adjustment) keeps a sign. A phone from before
    `to_amount` sends none: what `had` arrives as stays while neither the amount nor the accounts change."""
    amount = _minor(body, "amount", signed=body.get("type") == "adjustment")
    arrives = _minor(body, "to_amount") if body.get("to_amount") is not None else None
    if had and "to_amount" not in body and all(body.get(k) == had[k] for k in ("amount", "account_uid", "to_account_uid")):
        arrives = had["to_amount"]
    names = body.get("tags") or []
    if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
        raise EditError("invalid", "tags must be a list of names")
    return {"date": str(body.get("date") or ""), "type": str(body.get("type") or ""), "amount": finance_stats.amount_input(amount),
            "to_amount": "" if arrives is None else finance_stats.amount_input(arrives),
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
    had = finance.get_transaction(conn, uid)
    if had is None:
        raise EditError("not_found", f"No transaction with uid {uid}")
    finance.save_transaction(conn, _valid(finance.validate_transaction(conn, _fields(body, had))), uid)
    return _transaction(finance.get_transaction(conn, uid))


def delete_transaction(conn: sqlite3.Connection, uid: str) -> dict[str, Any]:
    """Deleting what is already gone is no error, so a repeated request is harmless."""
    _on()
    finance.delete_transaction(conn, uid)
    return {"uid": uid}


def add_account(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """Adds one under the phone's uid; a uid already there is answered as it is, untouched."""
    _on()
    uid = _uid(body.get("uid"))
    if finance.get_account(conn, uid) is None:
        fields = {k: str(body.get(k) or "") for k in ("name", "abbreviation", "type", "currency")}
        fields["currency"] = fields["currency"] or finance.default_currency(conn)
        fields["opening_date"] = str(body.get("opening_date") or clock.today().isoformat())
        fields["opening_balance"] = finance_stats.amount_input(_minor({"opening_balance": 0, **body}, "opening_balance", signed=True))
        finance.save_account(conn, _valid(finance.validate_account(conn, fields)), uid)
    return _account(next(a for a in finance.list_accounts(conn) if a["uid"] == uid))


def set_limit(conn: sqlite3.Connection, body: dict[str, Any]) -> dict[str, Any]:
    """The monthly limit of a tag in a currency (the default one when none is named): made, or changed when there is one."""
    _on()
    clean = _valid(finance.validate_limit({"tag": str(body.get("tag") or ""), "currency": str(body.get("currency") or "") or finance.default_currency(conn),
                                           "amount": finance_stats.amount_input(_minor(body, "amount"))}))
    finance.save_limit(conn, clean["tag"], clean["currency"], clean["amount"])
    return clean


def delete_limit(conn: sqlite3.Connection, tag: str, currency: str = "") -> dict[str, Any]:
    """Takes the tag's limit away, in one currency or in all. One already gone is no error."""
    _on()
    for limit in finance.list_limits(conn):
        if limit["tag"] == tag and currency in ("", limit["currency"]):
            finance.delete_limit(conn, tag, limit["currency"])
    return {"tag": tag}
