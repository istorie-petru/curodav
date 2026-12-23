"""What the Finance pages show (canon section 13): the Accounts list, one account's panel, a month's ledger and the year's
Insights. Reads through src/finance.py and does the sums with src/finance_stats.py, so the router only hands values on."""

from __future__ import annotations

import sqlite3
from datetime import date

from . import finance, finance_stats
from .i18n import N_

TREND_MONTHS = 6
CHART_MONTHS = 12
RECENT_ROWS = 12


def _month_ends(today: date, count: int) -> list[str]:
    this = today.isoformat()[:7]
    return [finance_stats.month_add(this, i - count + 1) for i in range(count)]


def _flow(account: dict, month: str) -> tuple[int, int]:
    """Money into and out of one account in a month, transfers included (they move its balance)."""
    into = out = 0
    for t in account["txns"]:
        if t["date"][:7] != month:
            continue
        effect = finance_stats.effect_on(account["uid"], t)
        if effect > 0:
            into += effect
        else:
            out -= effect
    return into, out


def _trend(account: dict, months: list[str], today: date) -> list[int]:
    last = today.isoformat()
    return [finance_stats.balance_on(account, account["txns"], min(finance_stats.month_end(m), last)) for m in months]


def accounts_page(conn: sqlite3.Connection, today: date, closed: bool = False, q: str = "") -> dict:
    """Open (or closed) accounts grouped as Everyday, Savings and Credit, each with its balance, this month's in and out and a
    six-month line; and one quiet total per currency."""
    everything = finance.list_accounts(conn)
    month = today.isoformat()[:7]
    months = _month_ends(today, TREND_MONTHS)
    needle = q.strip().lower()
    shown = [a for a in everything if a["closed"] == closed and (not needle or needle in (a["name"] + " " + a["short"]).lower())]
    for a in shown:
        a["month_in"], a["month_out"] = _flow(a, month)
        a["spark"] = finance_stats.spark(_trend(a, months, today))
        if a.get("goal"):
            a["goal_share"] = max(0, min(100, round(a["balance"] / a["goal"] * 100)))
        if a.get("credit_limit"):
            a["owed"] = max(0, -a["balance"])
            a["limit_share"] = min(100, round(a["owed"] / a["credit_limit"] * 100))
    groups = []
    for key, title, types in finance_stats.ACCOUNT_GROUPS:
        rows = [a for a in shown if a["type"] in types]
        if rows:
            groups.append({"key": key, "title": title, "rows": rows})
    totals: dict[str, dict] = {}
    month_start = finance_stats.month_add(month, -1)
    for a in everything:
        if a["closed"]:
            continue
        row = totals.setdefault(a["currency"], {"currency": a["currency"], "net": 0, "change": 0})
        row["net"] += a["balance"]
        row["change"] += a["balance"] - finance_stats.balance_on(a, a["txns"], finance_stats.month_end(month_start))
    return {"groups": groups, "totals": list(totals.values()), "closed_count": sum(1 for a in everything if a["closed"]),
            "has_accounts": bool(everything)}


def account_panel(conn: sqlite3.Connection, uid: str, today: date) -> dict | None:
    """One account: its balance, a year's line, and its latest rows, newest first, each with the balance after it."""
    account = next((a for a in finance.list_accounts(conn) if a["uid"] == uid), None)
    if account is None:
        return None
    months = _month_ends(today, CHART_MONTHS)
    values = _trend(account, months, today)
    chart = finance_stats.spark(values, width=360, height=96, pad=4)
    ledger = finance_stats.running(uid, [t for t in account["txns"] if t["date"] >= account["opening_date"]], account["opening_balance"])
    by_uid = {t["uid"]: t for t in finance.list_transactions(conn, {"account_uid": uid})}
    recent = []
    for row in reversed(ledger[-RECENT_ROWS:]):
        full = by_uid.get(row["uid"], row)
        recent.append({**full, "effect": row["effect"], "after": row["after"]})
    return {"account": account, "chart": chart, "chart_first": finance_stats.month_title_short(months[0]),
            "chart_last": finance_stats.month_title_short(months[-1]), "recent": recent, "more": len(ledger) > RECENT_ROWS}


def month_page(conn: sqlite3.Connection, month: str, account: str = "", q: str = "") -> dict:
    """One month: a block per currency with income, expenses and transfers (with corrections), the month's sums, and the
    monthly limits with what their tags spent."""
    accounts = finance.list_accounts(conn)
    rows = finance.list_transactions(conn, {"account_uid": account, "q": q.strip(), "date_from": month + "-01",
                                            "date_to": finance_stats.month_end(month), "sort": "date", "dir": "asc"})
    sections = finance_stats.month_sections(rows, {a["uid"]: a for a in accounts}, accounts[0]["currency"] if accounts else "")
    dots = {a["uid"]: a["dot"] for a in accounts}
    whole = rows if not (account or q.strip()) else finance.list_transactions(
        conn, {"date_from": month + "-01", "date_to": finance_stats.month_end(month)})
    limits = finance_stats.limit_rows(finance.list_limits(conn), whole)
    return {"sections": sections, "dots": dots, "limits": limits, "has_accounts": bool(accounts),
            "open_accounts": [a for a in accounts if not a["closed"]]}


def _pct_label(pct: int) -> str:
    """A share as shown: a tiny income makes a huge share, so it stops at 999%+."""
    return "999%+" if pct > 999 else f"{pct}%"


def insights(conn: sqlite3.Connection, year: int, currency: str, today: date) -> dict:
    """A year in one currency: a row per month and a row per tag."""
    accounts = finance.list_accounts(conn)
    currencies = sorted({a["currency"] for a in accounts})
    if currency not in currencies:
        currency = finance.default_currency(conn) if finance.default_currency(conn) in currencies else (currencies[0] if currencies else "")
    rows = finance.list_transactions(conn, {"date_from": f"{year:04d}-01-01", "date_to": f"{year:04d}-12-31"})
    months = finance_stats.year_months(rows, {a["uid"]: a for a in accounts}, year, currency)
    if year == today.year:
        months = [m for m in months if m["month"] <= today.isoformat()[:7]]
    counted = max(1, len([m for m in months if m["income"] or m["spent"]]))
    totals = {k: sum(m[k] for m in months) for k in ("income", "spent", "net", "saved")}
    limits = {lim["tag"]: lim["amount"] for lim in finance.list_limits(conn) if lim["currency"] == currency}
    tags = finance_stats.tag_spending(rows, currency, counted)
    spent_all = sum(t["amount"] for t in tags) or 1
    for t in tags:
        t["limit"] = limits.get(t["tag"])
        t["pct"] = round(t["amount"] / spent_all * 100)
    so_far = today.isoformat()[:7]
    for m in months:
        # How much of the month's income was spent: the bar in its row (over 100 when it spent more than came in).
        # No income at all: there is no share to show (None, the row says "No income"); a tiny income makes a huge share,
        # so the label stops at "999%+" (2026-12-22: months without income read 100%, one with 0.01 income 475400%).
        m["used"] = round(m["spent"] / m["income"] * 100) if m["income"] > 0 else (None if m["spent"] else 0)
        m["used_label"] = "" if m["used"] is None else _pct_label(m["used"])
        m["so_far"] = m["month"] == so_far
    # Adaptive (István 2026-12-22): a year that earned is read against its income; a year with (almost) no income recorded
    # is read against itself: the months against an average month, the cards about spending, the biggest tag, the balance.
    earning = totals["income"] > 0 and totals["income"] * 10 >= totals["spent"]
    full = [m["spent"] for m in months if m["spent"] and not m["so_far"]] or [m["spent"] for m in months if m["spent"]]
    average = round(sum(full) / len(full)) if full else 0
    if not earning:
        top = max([m["spent"] for m in months] + [1])
        for m in months:
            m["bar"] = round(m["spent"] / top * 100)
            m["vs"] = round((m["spent"] - average) / average * 100) if average and m["spent"] else None
    last = finance_stats.year_months(finance.list_transactions(conn, {"date_from": f"{year - 1:04d}-01-01", "date_to": f"{year - 1:04d}-12-31"}),
                                     {a["uid"]: a for a in accounts}, year - 1, currency)
    last_income = sum(m["income"] for m in last)
    cards = _cards(totals, months, tags, accounts, currency, year, earning, average, last_income, year == today.year)
    return {"currency": currency, "currencies": currencies, "months": months, "totals": totals, "tags": tags,
            "has_accounts": bool(accounts), "cards": cards, "earning": earning}


def _card(label: str, value=None, text: str = "", signed: bool = False, sub: str = "", **args) -> dict:
    """One card: a label, a sum (or a short text), and the quiet line under it (translated in the template with args)."""
    return {"label": label, "value": value, "text": text, "signed": signed, "sub": sub, "args": args}


def _cards(totals, months, tags, accounts, currency, year, earning, average, last_income, this_year) -> list[dict]:
    """The cards above the months. They change with the year: against the income when money came in, about the spending
    itself when it did not. Each line under a sum says only what is true for this year's numbers."""
    cards = []
    if not totals["spent"] and not totals["income"]:
        return [_card(N_("Spent"), 0, sub=N_("Nothing yet in %(y)s"), y=year)]
    if earning:
        income, net = totals["income"], totals["net"]
        if last_income > 0:
            change = round((income - last_income) / last_income * 100)
            cards.append(_card(N_("Income"), income, sub=N_("%(p)s vs %(y)s"), p=("+" if change > 0 else "") + _pct_label(change) if change <= 999 else "999%+", y=year - 1))
        else:
            cards.append(_card(N_("Income"), income, sub=N_("in %(y)s"), y=year))
        cards.append(_card(N_("Spent"), totals["spent"], sub=N_("%(p)s of the income"), p=_pct_label(round(totals["spent"] / income * 100))))
        if net >= 0:
            cards.append(_card(N_("Left"), net, signed=True, sub=N_("%(p)s kept"), p=_pct_label(round(net / income * 100))))
        else:
            cards.append(_card(N_("Left"), net, signed=True, sub=N_("%(p)s more than came in"), p=_pct_label(round(-net / income * 100))))
    else:
        cards.append(_card(N_("Spent"), totals["spent"], sub=N_("about %(a)s a month"), a=round(average, -2), money=True))  # whole units, like the tag rows
        spending = [m for m in months if m["spent"]]
        if len(spending) > 1:
            top = max(spending, key=lambda m: m["spent"])
            cards.append(_card(N_("Most in a month"), top["spent"], sub=top["title"]))
        tagged = [t for t in tags if t["tag"]]
        if tagged:
            cards.append(_card(N_("Mostly on"), text=tagged[0]["tag"], sub=N_("%(p)s of the spending"), p=_pct_label(tagged[0]["pct"])))
        if this_year:
            mine = [a for a in accounts if a["currency"] == currency and not a["closed"]]
            balance = sum(a["balance"] for a in mine)
            if mine and balance > 0 and average > 0:
                cards.append(_card(N_("Balance"), balance, sub=N_("lasts about %(n)s months at this rate"), n=balance // average))
            elif mine:
                cards.append(_card(N_("Balance"), balance, signed=True, sub=N_("across %(n)s accounts") if len(mine) > 1 else N_("in one account"), n=len(mine)))
        if totals["income"] > 0:
            cards.append(_card(N_("Income"), totals["income"], sub=N_("in %(y)s"), y=year))
    if totals["saved"]:
        cards.append(_card(N_("Into savings"), totals["saved"], signed=True, sub=N_("moved, not spent")))
    return cards
