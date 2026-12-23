"""The Finance rework of 2026-12-18 (canon 13): the Accounts tab and an account's panel, transfers shown and between two
currencies, Set balance, closing an account, monthly limits per tag and Insights."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timezone

import pytest
from starlette.requests import Request

from src import clock, db, finance, finance_pages, finance_stats, migrations, tags
from src.routers import finance as router


@pytest.fixture()
def conn(tmp_path):
    with db.connect(tmp_path / "cache.sqlite") as c:
        yield c


@pytest.fixture(autouse=True)
def fixed_today():
    clock.set_override(datetime(2026, 10, 15, 12, tzinfo=timezone.utc))
    yield
    clock.set_override(None)


TODAY = date(2026, 10, 15)


def _request(path="/finance"):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": b"", "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": []})


def account(conn, name="Cash", currency="RON", opening="100.00", on="2026-01-01", kind="cash", **extra):
    clean, error = finance.validate_account(conn, dict(name=name, type=kind, currency=currency, opening_balance=opening, opening_date=on, **extra))
    assert error is None, error
    return finance.save_account(conn, clean)


def txn(conn, account_uid, day="2026-10-02", kind="expense", amount="10.00", **extra):
    clean, error = finance.validate_transaction(conn, dict(date=day, type=kind, amount=amount, account_uid=account_uid, **extra))
    assert error is None, error
    return finance.save_transaction(conn, clean)


def balances(conn):
    return {a["name"]: a["balance"] for a in finance.list_accounts(conn)}


def test_the_migration_is_recorded_and_can_run_twice(conn):
    assert 180 in migrations.applied_numbers(conn)
    finance.add_rework_columns(conn)  # idempotent
    columns = {r[1] for r in conn.execute("PRAGMA table_info(finance_accounts)")}
    assert {"color", "closed_at", "goal", "credit_limit"} <= columns
    assert "to_amount" in {r[1] for r in conn.execute("PRAGMA table_info(finance_transactions)")}


def test_a_transfer_between_two_currencies_arrives_as_its_other_amount(conn):
    lei, euro = account(conn, "Lei", opening="1000"), account(conn, "Euro", currency="EUR", opening="0")
    clean, error = finance.validate_transaction(conn, dict(date="2026-10-03", type="transfer", amount="497", account_uid=lei, to_account_uid=euro))
    assert error["field"] == "to_amount"
    txn(conn, lei, "2026-10-03", "transfer", "497", to_account_uid=euro, to_amount="100")
    assert balances(conn) == {"Lei": 50300, "Euro": 10000}
    row = finance.list_transactions(conn)[0]
    assert (row["to_amount"], row["to_currency"]) == (10000, "EUR")


def test_a_transfer_in_one_currency_keeps_no_second_amount(conn):
    a, b = account(conn, "A"), account(conn, "B")
    txn(conn, a, "2026-10-03", "transfer", "20", to_account_uid=b, to_amount="999")
    assert finance.list_transactions(conn)[0]["to_amount"] is None
    assert balances(conn) == {"A": 8000, "B": 12000}


def test_set_balance_records_the_difference_as_a_correction_that_is_never_counted(conn):
    cash = account(conn, opening="100")
    txn(conn, cash, "2026-10-02", "expense", "30")
    uid, error = finance.set_balance(conn, cash, {"amount": "50", "date": "2026-10-10"})
    assert error is None
    row = finance.get_transaction(conn, uid)
    assert (row["type"], row["amount"]) == ("adjustment", -2000)
    assert balances(conn) == {"Cash": 5000}
    assert finance_stats.totals(finance.list_transactions(conn)) == {"income": 0, "expenses": 3000, "net": -3000}
    assert finance.set_balance(conn, cash, {"amount": "50", "date": "2026-10-10"}) == (None, None)  # already right
    body = router.transactions(_request(), month="2026-10", conn=conn).body.decode()
    assert "Balance correction" in body


def test_a_closed_account_leaves_the_list_and_the_pickers_but_keeps_its_history(conn):
    old, cash = account(conn, "Old bank", kind="bank"), account(conn)
    spent = txn(conn, old, "2026-10-02", "expense", "5")
    finance.set_closed(conn, old, "2026-10-15")
    page = finance_pages.accounts_page(conn, TODAY)
    assert [a["name"] for g in page["groups"] for a in g["rows"]] == ["Cash"] and page["closed_count"] == 1
    closed = finance_pages.accounts_page(conn, TODAY, closed=True)
    assert [a["name"] for g in closed["groups"] for a in g["rows"]] == ["Old bank"]
    new_form = router.transaction_form_context(_request(), conn, None, "/finance/transactions")
    assert old not in {i["uid"] for i in new_form["account_items"]}
    edit_form = router.transaction_form_context(_request(), conn, finance.get_transaction(conn, spent), "/x")
    assert old in {i["uid"] for i in edit_form["account_items"]}
    finance.set_closed(conn, old, None)
    assert finance_pages.accounts_page(conn, TODAY)["closed_count"] == 0


def test_accounts_are_grouped_with_their_month_and_a_total_per_currency(conn):
    bank = account(conn, "Bank", kind="bank", opening="1000")
    pot = account(conn, "Pot", kind="savings", opening="0", goal="400")
    card = account(conn, "Card", kind="credit_card", opening="0", credit_limit="1000")
    account(conn, "Euro", kind="savings", currency="EUR", opening="50")
    txn(conn, bank, "2026-10-02", "income", "200")
    txn(conn, bank, "2026-10-03", "transfer", "100", to_account_uid=pot)
    txn(conn, card, "2026-10-04", "expense", "250")
    page = finance_pages.accounts_page(conn, TODAY)
    assert [(g["key"], [a["name"] for a in g["rows"]]) for g in page["groups"]] == [
        ("everyday", ["Bank"]), ("savings", ["Euro", "Pot"]), ("credit", ["Card"])]
    rows = {a["name"]: a for g in page["groups"] for a in g["rows"]}
    assert (rows["Bank"]["month_in"], rows["Bank"]["month_out"]) == (20000, 10000)
    assert rows["Pot"]["goal_share"] == 25 and (rows["Card"]["owed"], rows["Card"]["limit_share"]) == (25000, 25)
    assert rows["Bank"]["spark"]
    totals = {t["currency"]: t for t in page["totals"]}
    assert totals["RON"]["net"] == 100000 + 20000 - 25000 and totals["RON"]["change"] == 20000 - 25000
    assert totals["EUR"]["net"] == 5000


def test_an_account_panel_lists_its_latest_rows_with_the_balance_after_each(conn):
    bank, pot = account(conn, "Bank", kind="bank", opening="100"), account(conn, "Pot", kind="savings", opening="0")
    txn(conn, bank, "2026-10-02", "income", "50", description="Pay")
    txn(conn, bank, "2026-10-03", "transfer", "30", to_account_uid=pot)
    txn(conn, bank, "2026-10-04", "expense", "20", description="Bread")
    panel = finance_pages.account_panel(conn, bank, TODAY)
    assert [(r["effect"], r["after"]) for r in panel["recent"]] == [(-2000, 10000), (-3000, 12000), (5000, 15000)]
    body = router.account_view(bank, _request(), conn=conn).body.decode()
    assert "Bread" in body and "→ Pot" in body and "Transfer from here" in body and "Close account" in body
    assert "← Bank" in router.account_view(pot, _request(), conn=conn).body.decode()


def test_the_accounts_page_and_old_settings_links(conn):
    account(conn, "Bank", kind="bank")
    body = router.accounts_page(_request("/finance/accounts"), conn=conn).body.decode()
    assert "Bank" in body and "Everyday" in body and "Net worth" in body and 'href="/finance/accounts/new"' in body
    assert router.old_new_account().headers["location"] == "/finance/accounts/new"
    assert router.old_edit_account("x").headers["location"] == "/finance/accounts/x"


def test_an_account_keeps_its_colour_goal_and_limit_when_the_form_leaves_them_out(conn):
    pot = account(conn, "Pot", kind="savings", opening="0", color="teal", goal="500")
    clean, error = finance.validate_account(conn, dict(name="Pot", type="savings", currency="RON", opening_balance="0", opening_date="2026-01-01"), pot)
    assert error is None
    finance.save_account(conn, clean, pot)
    saved = finance.get_account(conn, pot)
    assert (saved["color"], saved["goal"]) == ("teal", 50000)
    assert finance.validate_account(conn, dict(name="Pot", type="savings", currency="RON", opening_balance="0", opening_date="2026-01-01", color="neon"), pot)[1]["field"] == "color"
    clean, _ = finance.validate_account(conn, dict(name="Pot", type="savings", currency="RON", opening_balance="0", opening_date="2026-01-01", goal=""), pot)
    assert clean["goal"] is None


def _tags(conn, *names):
    for n in names:
        tags.add_tag(conn, n, "Personal", "green", "tag")


def test_monthly_limits_show_what_their_tag_spent_and_whether_it_is_over(conn):
    _tags(conn, "food", "books")
    cash = account(conn)
    txn(conn, cash, "2026-10-02", "expense", "120", tags=["food"])
    txn(conn, cash, "2026-10-03", "expense", "30", tags=["books"])
    txn(conn, cash, "2026-09-03", "expense", "999", tags=["food"])
    clean, error = finance.validate_limit({"tag": "food", "currency": "RON", "amount": "100"})
    assert error is None
    finance.save_limit(conn, **clean)
    finance.save_limit(conn, "books", "RON", 5000)
    page = finance_pages.month_page(conn, "2026-10")
    limits = {lim["tag"]: lim for lim in page["limits"]}
    assert (limits["food"]["spent"], limits["food"]["over"], limits["food"]["share"]) == (12000, True, 100)
    assert (limits["books"]["spent"], limits["books"]["over"]) == (3000, False)
    finance.save_limit(conn, "groceries", "RON", 9000, old=("food", "RON"))
    assert {lim["tag"] for lim in finance.list_limits(conn)} == {"books", "groceries"}
    finance.delete_limit(conn, "books", "RON")
    assert [lim["tag"] for lim in finance.list_limits(conn)] == ["groceries"]
    assert finance.validate_limit({"tag": "", "currency": "RON", "amount": "1"})[1]["field"] == "tag"


def test_insights_has_a_row_per_month_so_far_and_a_row_per_tag(conn):
    _tags(conn, "food")
    bank, pot = account(conn, "Bank", kind="bank", opening="0"), account(conn, "Pot", kind="savings", opening="0")
    txn(conn, bank, "2026-09-02", "income", "1000")
    txn(conn, bank, "2026-09-05", "expense", "200", tags=["food"])
    txn(conn, bank, "2026-10-05", "expense", "100", tags=["food"])
    txn(conn, bank, "2026-10-06", "expense", "50")
    txn(conn, bank, "2026-10-07", "transfer", "300", to_account_uid=pot)
    page = finance_pages.insights(conn, 2026, "RON", TODAY)
    assert len(page["months"]) == 10
    september, october = page["months"][8], page["months"][9]
    assert (september["income"], september["spent"], september["net"]) == (100000, 20000, 80000)
    assert (october["spent"], october["saved"]) == (15000, 30000)
    assert [(t["tag"], t["amount"], t["average"]) for t in page["tags"]] == [("food", 30000, 15000), ("", 5000, 2500)]
    body = router.insights(_request("/finance/insights"), year="2026", conn=conn).body.decode()
    assert "Where the money went" in body and "food" in body


def test_insights_month_share_with_no_or_tiny_income(conn):
    """A month without income has no share (it said 100%); a tiny income gives a capped label (it said 475400%)."""
    bank = account(conn, "Bank", kind="bank", opening="0")
    txn(conn, bank, "2026-04-02", "income", "0.01")
    txn(conn, bank, "2026-04-05", "expense", "47.54")
    txn(conn, bank, "2026-05-05", "expense", "164.05")
    txn(conn, bank, "2026-06-01", "income", "100")
    txn(conn, bank, "2026-06-05", "expense", "40")
    months = {m["month"]: m for m in finance_pages.insights(conn, 2026, "RON", TODAY)["months"]}
    assert (months["2026-04"]["used"], months["2026-04"]["used_label"]) == (475400, "999%+")
    assert (months["2026-05"]["used"], months["2026-05"]["used_label"]) == (None, "")
    assert (months["2026-06"]["used"], months["2026-06"]["used_label"]) == (40, "40%")
    assert months["2026-07"]["used"] == 0
    body = router.insights(_request("/finance/insights"), year="2026", conn=conn).body.decode()
    page = finance_pages.insights(conn, 2026, "RON", TODAY)
    assert page["earning"] and [c["label"] for c in page["cards"]] == ["Income", "Spent", "Left"]
    assert [c["args"].get("p") for c in page["cards"]][1:] == ["252%", "152%"]
    assert "252% of the income" in body and "152% more than came in" in body and "% kept" not in body
    assert "No income</span>" in body and ">999%+</span>" in body and ">475400%</span>" not in body


def test_insights_without_income_reads_the_year_against_itself(conn):
    """A year with almost no income (2026-12-22, István's own): months against an average month, cards about spending."""
    _tags(conn, "food")
    bank = account(conn, "Bank", kind="bank", opening="1000")
    txn(conn, bank, "2026-04-02", "income", "0.01")
    txn(conn, bank, "2026-08-05", "expense", "100", tags=["food"])
    txn(conn, bank, "2026-09-05", "expense", "300")
    txn(conn, bank, "2026-10-05", "expense", "50", tags=["food"])
    page = finance_pages.insights(conn, 2026, "RON", TODAY)
    assert not page["earning"]
    assert [c["label"] for c in page["cards"]] == ["Spent", "Most in a month", "Mostly on", "Balance", "Income"]
    months = {m["month"]: m for m in page["months"]}
    assert (months["2026-08"]["vs"], months["2026-09"]["vs"], months["2026-09"]["bar"]) == (-50, 50, 100)
    assert months["2026-10"]["vs"] == -75  # the month so far is compared too, but not counted in the average
    body = router.insights(_request("/finance/insights"), year="2026", conn=conn).body.decode()
    assert "against an average month" in body and "+50%" in body and "−75%" in body and "about 200.00 a month" in body
    assert "September 2026" in body and "lasts about 2 months at this rate" in body


def test_csv_and_backups_carry_the_new_fields(conn):
    lei, euro = account(conn, "Lei", opening="1000"), account(conn, "Euro", currency="EUR", opening="0", color="violet")
    txn(conn, lei, "2026-10-03", "transfer", "497", to_account_uid=euro, to_amount="100")
    finance.set_balance(conn, lei, {"amount": "400", "date": "2026-10-04"})
    finance.save_limit(conn, "food", "RON", 1000)
    text = finance_stats.to_csv(finance.list_transactions(conn))
    rows, problems = finance_stats.parse_csv(text)
    assert not problems and {r["type"] for r in rows} == {"transfer", "adjustment"}
    assert [r for r in rows if r["type"] == "adjustment"][0]["amount"] < 0
    payload = finance.backup_rows(conn)
    finance.purge(conn)
    finance.restore_rows(conn, payload)
    assert balances(conn) == {"Euro": 10000, "Lei": 40000}
    assert finance.get_account(conn, euro)["color"] == "violet" and finance.list_limits(conn)[0]["tag"] == "food"


def test_the_set_balance_and_limit_routes(conn):
    cash = account(conn)
    form = {"amount": "70", "date": "2026-10-10"}

    class Req:
        async def form(self):
            return form

    asyncio.run(router.set_balance(cash, Req(), x_requested_with="fetch", conn=conn))
    assert balances(conn) == {"Cash": 7000}
    form.update(tag="food", currency="RON", amount="10")
    asyncio.run(router.save_limit(Req(), x_requested_with="fetch", conn=conn))
    assert finance.get_limit(conn, "food", "RON")["amount"] == 1000
    router.delete_limit(tag="food", currency="RON", x_requested_with="fetch", conn=conn)
    assert finance.list_limits(conn) == []


def test_amounts_can_drop_empty_decimals_or_round(conn):
    assert finance_stats.format_money(120000, "RON") == "1,200.00 RON"
    assert finance_stats.format_money(120000, "RON", decimals="needed") == "1,200 RON"
    assert finance_stats.format_money(120050, "RON", decimals="needed") == "1,200.50 RON"
    assert finance_stats.format_money(-120050, "", True, decimals="never") == "-1,201"
    assert finance_stats.format_money(49, "", True, decimals="never") == "0"
    assert router._common(conn)["money"](120000) == "1,200.00"
    router.set_decimals("needed", conn)
    assert finance.decimals(conn) == "needed"
    assert router._common(conn)["money"](120000, "", True) == "+1,200"
    router.set_decimals("bogus", conn)
    assert finance.decimals(conn) == "always"
