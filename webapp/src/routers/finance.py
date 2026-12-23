"""Finance pages (canon section 13): Transactions (one month), Accounts (a list by kind, an account in the right panel),
Insights (a year), monthly limits per tag, and the default currency in Settings."""

from __future__ import annotations
from .. import i18n

from datetime import date
from functools import partial
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, Header, Request
from fastapi.responses import JSONResponse, RedirectResponse

from .. import clock, db, finance, finance_pages, finance_stats, tags
from ..deps import get_db, respond, templates, wants_json
from .labels import COLORS

router = APIRouter(prefix="/finance", tags=["finance"])
settings_router = APIRouter(prefix="/settings/finance", tags=["finance-settings"])
old_settings_router = APIRouter(prefix="/settings/finance", tags=["finance-settings"])


@old_settings_router.get("/new")
def old_new_account():
    """Accounts moved from Settings into Finance (2026-12-18)."""
    return RedirectResponse("/finance/accounts/new", status_code=307)


@old_settings_router.get("/{uid}/edit")
def old_edit_account(uid: str):
    return RedirectResponse(f"/finance/accounts/{uid}", status_code=307)


def _month(value: str, today: date) -> str:
    """The month shown, as YYYY-MM; anything unusable falls back to the current month."""
    try:
        date.fromisoformat(value + "-01")
        return value
    except ValueError:
        return today.isoformat()[:7]


_NONE = {"uid": "", "name": i18n.N_("None")}


def _error_response(error: dict, x_requested_with, back: str):
    if wants_json(x_requested_with):
        return JSONResponse({"detail": [{"loc": ["body", error["field"]], "msg": error["message"]}]}, status_code=422)
    return RedirectResponse(url=f"{back}?{urlencode({'error': error['message']})}", status_code=303)



def _views(active: str) -> list[dict]:
    """Finance's three header tabs."""
    return [{"label": i18n.N_("Transactions"), "url": "/finance/transactions", "active": active == "transactions"},
            {"label": i18n.N_("Accounts"), "url": "/finance/accounts", "active": active == "accounts"},
            {"label": i18n.N_("Insights"), "url": "/finance/insights", "active": active == "insights"}]


def _common(conn) -> dict:
    return {"money": partial(finance_stats.format_money, decimals=finance.decimals(conn)), "short_date": finance_stats.short_date, "tag_styles": tags.tag_styles(conn),
            "active_tab": "finance"}


@router.get("")
def finance_home():
    return RedirectResponse(url="/finance/transactions", status_code=303)


@router.get("/transactions")
def transactions(request: Request, month: str = "", account: str = "", q: str = "", conn=Depends(get_db)):
    """One month at a time, laid out like a ledger: income, expenses, then transfers and corrections (never counted)."""
    today = clock.today()
    month = _month(month, today)
    page = finance_pages.month_page(conn, month, account, q)
    accounts = finance.list_accounts(conn)
    return templates.TemplateResponse("finance_transactions.html", {
        "request": request, **_common(conn), **page, "views": _views("transactions"),
        "month": month, "month_label": finance_stats.month_title(month), "month_label_short": finance_stats.month_title_short(month),
        "prev_month": finance_stats.month_add(month, -1), "next_month": finance_stats.month_add(month, 1), "account": account, "q": q,
        "account_items": [{"value": "", "name": i18n.N_("All accounts")}] + [{"value": a["uid"], "name": a["short"]} for a in accounts],
    })


def _account_items(accounts: list[dict], keep: tuple = ()) -> list[dict]:
    """Open accounts to pick from, and a closed one only where the transaction already uses it."""
    return [_NONE] + [{"uid": a["uid"], "name": f"{a['short']} ({a['currency']})"} for a in accounts if not a["closed"] or a["uid"] in keep]


def transaction_form_context(request: Request, conn, txn: dict | None, action: str, copy: bool = False, preset: dict | None = None) -> dict:
    accounts = finance.list_accounts(conn)
    txn = txn or None
    kind = (txn or preset or {}).get("type", "")
    types = list(finance_stats.TRANSACTION_TYPES) + ([("adjustment", "Balance correction")] if kind == "adjustment" else [])
    keep = ((txn or {}).get("account_uid"), (txn or {}).get("to_account_uid"))
    return {
        "request": request, "t": txn, "copy": copy, "form_action": action, "kind": kind, "preset": preset or {},
        "status": "posted",
        "account_items": _account_items(accounts, keep),
        "currencies": {a["uid"]: a["currency"] for a in accounts},
        "type_items": [_NONE] + [{"uid": k, "name": n} for k, n in types],
        "amount_text": finance_stats.amount_input((txn or {}).get("amount", 0)) if txn else "",
        "to_amount_text": finance_stats.amount_input(txn["to_amount"]) if txn and txn.get("to_amount") else "",
        "tag_type": "transaction", "tag_uid": (txn or {}).get("uid", ""), "tag_old": list((txn or {}).get("tags", [])),
    }


@router.get("/transactions/new")
def new_transaction_modal(request: Request, copy: str = "", type: str = "", account: str = "", conn=Depends(get_db)):
    """`copy` (Duplicate): a transaction whose values fill the create form; nothing is saved until Save. `type` and `account`
    start a new one as a transfer, or from an account."""
    source = finance.get_transaction(conn, copy) if copy else None
    preset = {"type": type if type in dict(finance_stats.TRANSACTION_TYPES) else "", "account_uid": account}
    return templates.TemplateResponse("finance_transaction_view.html",
                                      transaction_form_context(request, conn, source, "/finance/transactions", copy=bool(source), preset=preset))


@router.get("/transactions/{uid}/edit")
def edit_transaction_modal(uid: str, request: Request, conn=Depends(get_db)):
    txn = finance.get_transaction(conn, uid)
    if txn is None:
        return RedirectResponse(url="/finance/transactions", status_code=303)
    return templates.TemplateResponse("finance_transaction_view.html",
                                      transaction_form_context(request, conn, txn, f"/finance/transactions/{uid}/update"))


async def _form_values(request: Request) -> dict:
    form = await request.form()
    data = {k: form.get(k, "") for k in ("date", "type", "account_uid", "to_account_uid", "amount", "description", "to_amount")}
    data["tags"] = form.getlist("item_tags")
    data["contacts"] = form.getlist("contacts") if form.get("contacts_present") == "1" else None
    return data


def _save_contacts(conn, object_type: str, uid: str, data: dict) -> None:
    if data.get("contacts") is not None:
        db.set_object_contacts(conn, object_type, uid, db.resolve_contact_entries(conn, data["contacts"]))


def _save_transaction(conn, data: dict, x_requested_with, uid: str | None):
    clean, error = finance.validate_transaction(conn, data)
    if error:
        return _error_response(error, x_requested_with, "/finance/transactions")
    new_uid = finance.save_transaction(conn, clean, uid)
    _save_contacts(conn, "transaction", new_uid, data)
    return respond(x_requested_with, "/finance/transactions", status_code=200 if uid else 201, uid=new_uid)


@router.post("/transactions")
async def create_transaction(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    return _save_transaction(conn, await _form_values(request), x_requested_with, None)


@router.post("/transactions/{uid}/update")
async def update_transaction(uid: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    if finance.get_transaction(conn, uid) is None:
        return RedirectResponse(url="/finance/transactions", status_code=303)
    return _save_transaction(conn, await _form_values(request), x_requested_with, uid)


@router.post("/transactions/{uid}/delete")
def delete_transaction(uid: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    finance.delete_transaction(conn, uid)
    return respond(x_requested_with, "/finance/transactions")


# Accounts

@router.get("/accounts")
def accounts_page(request: Request, show: str = "", q: str = "", conn=Depends(get_db)):
    """Every open account as a row, grouped as Everyday, Savings and Credit; closed ones behind the Filters panel."""
    page = finance_pages.accounts_page(conn, clock.today(), closed=show == "closed", q=q)
    return templates.TemplateResponse("finance_accounts.html", {
        "request": request, **_common(conn), **page, "views": _views("accounts"), "show": show, "q": q,
        "type_names": dict(finance_stats.ACCOUNT_TYPES),
    })


def _account_context(request: Request, conn, uid: str | None, action: str) -> dict:
    panel = finance_pages.account_panel(conn, uid, clock.today()) if uid else None
    account = panel["account"] if panel else None
    return {
        "request": request, "a": account, "panel": panel, "form_action": action, **_common(conn),
        "type_items": [_NONE] + [{"uid": k, "name": n} for k, n in finance_stats.ACCOUNT_TYPES],
        "currency_items": [_NONE] + [{"uid": c, "name": c} for c in finance_stats.CURRENCIES],
        "currency": (account or {}).get("currency") or finance.default_currency(conn),
        "opening_text": finance_stats.amount_input(account["opening_balance"]) if account else "",
        "opening_date": (account or {}).get("opening_date") or clock.today().isoformat(),  # a new account starts today
        "goal_text": finance_stats.amount_input(account["goal"]) if account and account.get("goal") else "",
        "limit_text": finance_stats.amount_input(account["credit_limit"]) if account and account.get("credit_limit") else "",
        "colors": finance_stats.TAG_COLORS,
        "locked_currency": bool(account) and finance.transactions_exist(conn, account["uid"]),
        "type_names": dict(finance_stats.ACCOUNT_TYPES),
    }


@router.get("/accounts/new")
def new_account_modal(request: Request, conn=Depends(get_db)):
    return templates.TemplateResponse("finance_account_view.html", _account_context(request, conn, None, "/finance/accounts"))


@router.get("/accounts/{uid}")
def account_view(uid: str, request: Request, conn=Depends(get_db)):
    if finance.get_account(conn, uid) is None:
        return RedirectResponse(url="/finance/accounts", status_code=303)
    return templates.TemplateResponse("finance_account_view.html", _account_context(request, conn, uid, f"/finance/accounts/{uid}/update"))


async def _account_form(request: Request) -> dict:
    """Only the fields the form sent: an account's colour, goal and limit stay as they are when their row is not there."""
    form = await request.form()
    keys = ("name", "abbreviation", "type", "currency", "opening_balance", "opening_date", "color", "goal", "credit_limit")
    return {k: form.get(k) for k in keys if k in form}


def _save_account(conn, form: dict, x_requested_with, uid: str | None):
    clean, error = finance.validate_account(conn, form, uid)
    if error:
        return _error_response(error, x_requested_with, "/finance/accounts")
    new_uid = finance.save_account(conn, clean, uid)
    return respond(x_requested_with, "/finance/accounts", status_code=200 if uid else 201, uid=new_uid)


@router.post("/accounts")
async def create_account(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    return _save_account(conn, await _account_form(request), x_requested_with, None)


@router.post("/accounts/{uid}/update")
async def update_account(uid: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    if finance.get_account(conn, uid) is None:
        return RedirectResponse(url="/finance/accounts", status_code=303)
    return _save_account(conn, await _account_form(request), x_requested_with, uid)


@router.post("/accounts/{uid}/delete")
def delete_account(uid: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    finance.delete_account(conn, uid)
    return respond(x_requested_with, "/finance/accounts")


@router.post("/accounts/{uid}/close")
def close_account(uid: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    finance.set_closed(conn, uid, clock.today().isoformat())
    return respond(x_requested_with, "/finance/accounts")


@router.post("/accounts/{uid}/reopen")
def reopen_account(uid: str, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    finance.set_closed(conn, uid, None)
    return respond(x_requested_with, f"/finance/accounts?show=closed")


@router.get("/accounts/{uid}/balance")
def set_balance_modal(uid: str, request: Request, conn=Depends(get_db)):
    account = finance.get_account(conn, uid)
    if account is None:
        return RedirectResponse(url="/finance/accounts", status_code=303)
    return templates.TemplateResponse("finance_set_balance.html", {"request": request, "a": account, "today": clock.today().isoformat()})


@router.post("/accounts/{uid}/balance")
async def set_balance(uid: str, request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    _, error = finance.set_balance(conn, uid, {"amount": form.get("amount", ""), "date": form.get("date", "")})
    if error:
        return _error_response(error, x_requested_with, "/finance/accounts")
    return respond(x_requested_with, "/finance/accounts")


# Monthly limits per tag

def _limit_context(request: Request, conn, limit: dict | None) -> dict:
    accounts = finance.list_accounts(conn)
    currencies = sorted({a["currency"] for a in accounts}) or list(finance_stats.CURRENCIES)
    return {"request": request, "lim": limit, "tag_items": [_NONE] + [{"uid": t, "name": t} for t in dict.fromkeys(finance.used_tags(conn) + ([limit["tag"]] if limit else []))],
            "currency_items": [{"uid": c, "name": c} for c in currencies],
            "currency": (limit or {}).get("currency") or finance.default_currency(conn) or currencies[0],
            "amount_text": finance_stats.amount_input(limit["amount"]) if limit else ""}


@router.get("/limits/new")
def new_limit_modal(request: Request, conn=Depends(get_db)):
    return templates.TemplateResponse("finance_limit_view.html", _limit_context(request, conn, None))


@router.get("/limits/edit")
def edit_limit_modal(request: Request, tag: str = "", currency: str = "", conn=Depends(get_db)):
    limit = finance.get_limit(conn, tag, currency)
    if limit is None:
        return RedirectResponse(url="/finance/transactions", status_code=303)
    return templates.TemplateResponse("finance_limit_view.html", _limit_context(request, conn, limit))


@router.post("/limits")
async def save_limit(request: Request, x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    form = await request.form()
    clean, error = finance.validate_limit({k: form.get(k, "") for k in ("tag", "currency", "amount")})
    if error:
        return _error_response(error, x_requested_with, "/finance/transactions")
    old = (form.get("old_tag"), form.get("old_currency")) if form.get("old_tag") else None
    finance.save_limit(conn, clean["tag"], clean["currency"], clean["amount"], old)
    return respond(x_requested_with, "/finance/transactions")


@router.post("/limits/delete")
def delete_limit(tag: str = "", currency: str = "", x_requested_with: str | None = Header(default=None), conn=Depends(get_db)):
    finance.delete_limit(conn, tag, currency)
    return respond(x_requested_with, "/finance/transactions")


# Insights

@router.get("/insights")
def insights(request: Request, year: str = "", currency: str = "", conn=Depends(get_db)):
    """A year in one currency, as two tables: the months, and the tags money went to."""
    today = clock.today()
    try:
        shown = int(year) if year else today.year
    except ValueError:
        shown = today.year
    page = finance_pages.insights(conn, shown, currency, today)
    return templates.TemplateResponse("finance_insights.html", {
        "request": request, **_common(conn), **page, "views": _views("insights"), "year": shown,
        "currency_options": [{"value": c, "name": c} for c in page["currencies"]],
    })


# Settings: the default currency and how amounts show their cents.

@settings_router.get("")
def finance_settings(request: Request, conn=Depends(get_db)):
    return templates.TemplateResponse("finance_settings.html", {
        "request": request, "crumbs": [{"url": "/settings", "name": "Settings"}], "active_tab": "settings_finance_accounts",
        "current_default_currency": finance.default_currency(conn),
        "current_decimals": finance.decimals(conn),
        "decimals_options": [{"uid": "always", "name": i18n.N_("Always")}, {"uid": "needed", "name": i18n.N_("Only when not .00")},
                             {"uid": "never", "name": i18n.N_("Never, rounded")}],
        "currency_options": [{"uid": "", "name": i18n.N_("None")}] + [{"uid": c, "name": c} for c in finance_stats.CURRENCIES],
    })


@settings_router.post("/decimals")
def set_decimals(decimals: str = Form("always"), conn=Depends(get_db)):
    db.set_app_meta(conn, finance.DECIMALS_KEY, decimals if decimals in finance_stats.DECIMALS else "always")
    return RedirectResponse(url="/settings/finance", status_code=303)
