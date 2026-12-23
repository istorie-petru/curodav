"""Personal finance: accounts, transactions, transfers, labels and tags, filters, CSV and the pages."""

from __future__ import annotations

from datetime import datetime, timezone

from html import unescape

import pytest
from cd_tags import tag
from starlette.requests import Request

from src import clock, db, finance, finance_stats, tags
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


def _request(path="/finance"):
    return Request({"type": "http", "method": "GET", "path": path, "query_string": b"", "scheme": "http",
                    "server": ("testserver", 80), "root_path": "", "headers": []})


def account(conn, name="Cash", currency="RON", opening="100.00", on="2026-01-01", kind="cash"):
    clean, error = finance.validate_account(conn, dict(name=name, type=kind, currency=currency, opening_balance=opening, opening_date=on))
    assert error is None, error
    return finance.save_account(conn, clean)


def txn(conn, account_uid, day="2026-10-02", kind="expense", amount="10.00", **extra):
    clean, error = finance.validate_transaction(conn, dict(date=day, type=kind, amount=amount, account_uid=account_uid, **extra))
    assert error is None, error
    return finance.save_transaction(conn, clean)


def test_no_currency_or_type_is_imposed_on_a_new_account(conn):
    assert finance.default_currency(conn) == ""
    base = dict(name="X", opening_balance="0", opening_date="2026-01-01")
    assert finance.validate_account(conn, {**base, "type": "cash"})[1]["field"] == "currency"
    assert finance.validate_account(conn, {**base, "currency": "RON"})[1]["field"] == "type"


def test_the_account_modal_prefills_only_the_currency_chosen_in_settings(conn):
    body = router.new_account_modal(_request(), conn=conn).body.decode()
    assert 'name="opening_balance" value=""' in body or 'value="0.00"' not in body
    db.set_app_meta(conn, finance.DEFAULT_CURRENCY_KEY, "RON")
    assert router.new_account_modal(_request(), conn=conn).context["currency"] == "RON"


def test_the_transaction_modal_imposes_no_values(conn):
    account(conn)
    ctx = router.new_transaction_modal(_request(), conn=conn).context
    assert ctx["kind"] == "" and ctx["amount_text"] == "" and "today" not in ctx


def test_duplicating_a_transaction_opens_a_prefilled_create_form(conn):
    a = account(conn)
    uid = txn(conn, a, amount="42.00", description="Rent")
    resp = router.new_transaction_modal(_request(), copy=uid, conn=conn)
    ctx = resp.context
    assert ctx["form_action"] == "/finance/transactions" and ctx["copy"] and ctx["t"]["description"] == "Rent"
    assert ctx["status"] == "posted" and finance.get_transaction(conn, uid)["description"] == "Rent"
    assert len(finance.all_transactions(conn)) == 1


@pytest.mark.parametrize("data,field", [
    (dict(name=" ", opening_date="2026-01-01"), "name"),
    (dict(name="A", type="cash", currency="RON", opening_balance="abc", opening_date="2026-01-01"), "opening_balance"),
    (dict(name="A", type="cash", currency="RON", opening_balance="1", opening_date="soon"), "opening_date"),
    (dict(name="A", type="cash", currency="RON", opening_balance="", opening_date="2026-01-01"), "opening_balance"),
])
def test_invalid_accounts_report_the_field(conn, data, field):
    assert finance.validate_account(conn, data)[1]["field"] == field


def test_account_names_are_unique(conn):
    account(conn, "Cash")
    assert finance.validate_account(conn, dict(name="cash", type="cash", currency="RON", opening_balance="0", opening_date="2026-01-01"))[1]["field"] == "name"


def test_balance_is_derived_from_opening_balance_and_transactions(conn):
    a = account(conn, opening="100.00")
    txn(conn, a, kind="income", amount="50.00")
    txn(conn, a, kind="expense", amount="30.50")
    assert finance.list_accounts(conn)[0]["balance"] == 11950


def test_a_transfer_moves_money_between_accounts_without_changing_totals(conn):
    a, b = account(conn, "Checking", opening="1000.00"), account(conn, "Savings", opening="0")
    txn(conn, a, kind="transfer", amount="500.00", to_account_uid=b)
    balances = {x["name"]: x["balance"] for x in finance.list_accounts(conn)}
    assert balances == {"Checking": 50000, "Savings": 50000}
    totals = finance_stats.totals(finance.list_transactions(conn))
    assert totals == {"income": 0, "expenses": 0, "net": 0}


@pytest.mark.parametrize("extra,field", [
    (dict(kind="transfer"), "to_account_uid"),
    (dict(kind="transfer", to="same"), "to_account_uid"),
    (dict(kind="transfer", to="euro"), "to_amount"),  # between two currencies it says what arrives
    (dict(amount="0"), "amount"), (dict(amount="x"), "amount"), (dict(day="31/10/2026"), "date"),
    (dict(day="2025-12-31"), "date"),
])
def test_invalid_transactions_report_the_field(conn, extra, field):
    a, e = account(conn), account(conn, "Euro", currency="EUR")
    data = dict(date=extra.get("day", "2026-10-02"), type=extra.get("kind", "expense"), amount=extra.get("amount", "5"), account_uid=a)
    if "to" in extra:
        data["to_account_uid"] = a if extra["to"] == "same" else e
    assert finance.validate_transaction(conn, data)[1]["field"] == field


def _tags(conn, *names):
    for n in names:
        tags.add_tag(conn, n, "Personal", "green", "tag")


def test_tags_are_stored_with_the_transaction_as_tag_links(conn):
    _tags(conn, "transport", "bus")
    a = account(conn)
    uid = txn(conn, a, tags=["transport", "bus", "unknown"])
    row = finance.get_transaction(conn, uid)
    assert "label" not in row and row["tags"] == ["bus", "transport"]  # a tag is never made on the fly
    assert tags.tags_for_object(conn, "transaction", uid) == ["bus", "transport"]
    assert tags.get_tag(conn, "bus")["space"] == "Personal"


def test_tag_pills_use_the_tags_own_look(conn):
    _tags(conn, "food")
    assert tags.tag_styles(conn)["food"] == {"color": "green", "icon": "tag"}


def test_deleting_a_transaction_removes_its_tag_links(conn):
    _tags(conn, "old")
    a = account(conn)
    uid = txn(conn, a, tags=["old"])
    finance.delete_transaction(conn, uid)
    assert tags.tags_for_object(conn, "transaction", uid) == []


def test_filters_narrow_by_search_account_type_and_dates(conn):
    a, b = account(conn, "Cash"), account(conn, "Bank")
    txn(conn, a, "2026-10-01", "expense", "5", description="Coffee beans")
    txn(conn, a, "2026-09-01", "income", "9", description="Salary")
    txn(conn, b, "2026-10-03", "expense", "7", description="Train")
    names = lambda f: sorted(t["description"] for t in finance.list_transactions(conn, f))
    assert names({"q": "coffee"}) == ["Coffee beans"]
    assert names({"account_uid": b}) == ["Train"]
    assert names({"type": "income"}) == ["Salary"]
    assert names({"date_from": "2026-10-01"}) == ["Coffee beans", "Train"]
    assert [t["description"] for t in finance.list_transactions(conn, {"sort": "amount", "dir": "asc"})][0] == "Coffee beans"


def test_deleting_an_account_removes_its_transactions_and_their_transfers(conn):
    a, b = account(conn, "A"), account(conn, "B")
    txn(conn, a, kind="expense", amount="1")
    txn(conn, b, kind="transfer", amount="2", to_account_uid=a)
    finance.delete_account(conn, a)
    assert finance.list_transactions(conn) == [] and [x["name"] for x in finance.list_accounts(conn)] == ["B"]


def test_a_currency_cannot_change_once_the_account_has_transactions(conn):
    a = account(conn, currency="RON")
    txn(conn, a)
    error = finance.validate_account(conn, dict(name="Cash", type="cash", currency="EUR", opening_balance="0", opening_date="2026-01-01"), a)[1]
    assert error["field"] == "currency"


def test_csv_import_creates_rows_and_reports_unknown_accounts(conn):
    account(conn, "Cash")
    _tags(conn, "a", "b")
    rows, _ = finance_stats.parse_csv("date,account,amount,type,label,tags\n2026-10-01,Cash,5,expense,Food,a;b\n2026-10-02,Nope,5,expense,,\n")
    created, problems = finance.import_rows(conn, rows)
    assert created == 1 and problems == ["Line 3: there is no account named Nope"]
    assert finance.list_transactions(conn)[0]["tags"] == ["a", "b"]


def test_backup_round_trips_accounts_transactions_and_tags(conn, tmp_path):
    _tags(conn, "x")
    a = account(conn)
    txn(conn, a, tags=["x"], description="Lunch")
    payload = finance.backup_rows(conn)
    with db.connect(tmp_path / "other.sqlite") as other:
        finance.restore_rows(other, payload)
        row = finance.list_transactions(other)[0]
        assert row["description"] == "Lunch" and row["tags"] == ["x"]


def test_purge_all_data_clears_finance(conn):
    a = account(conn)
    txn(conn, a)
    db.purge_all_data(conn)
    assert finance.list_accounts(conn) == [] and finance.list_transactions(conn) == []


def test_pages_render_with_data(conn):
    a = account(conn)
    txn(conn, a, description="Lunch")
    for body in (
        router.accounts_page(_request('/settings/finance-accounts'), conn=conn).body,
        router.transactions(_request(), conn=conn).body, router.new_transaction_modal(_request(), conn=conn).body,
        router.new_account_modal(_request(), conn=conn).body,
    ):
        assert body
    assert "Lunch" in router.transactions(_request(), conn=conn).body.decode()


def test_the_save_route_returns_a_structured_error(conn):
    a = account(conn)
    import asyncio

    class FakeForm(dict):
        def getlist(self, key):
            return []

    class Req:
        async def form(self):
            return FakeForm(date="2026-10-02", type="expense", account_uid=a, amount="nope", status="posted")

    resp = asyncio.run(router.create_transaction(Req(), x_requested_with="fetch", conn=conn))
    assert resp.status_code == 422 and b"Amount must be a number above zero" in resp.body


def test_a_tag_on_an_unlabelled_transaction_survives_adding_a_label(conn):
    _tags(conn, "transport")
    a = account(conn)
    uid = txn(conn, a, tags=["transport"])
    clean, _ = finance.validate_transaction(conn, dict(date="2026-10-02", type="expense", amount="10", account_uid=a,
                                                       label="Personal", tags=["transport"]))
    finance.save_transaction(conn, clean, uid)
    assert finance.get_transaction(conn, uid)["tags"] == ["transport"]


def test_an_account_shows_its_abbreviation_and_falls_back_to_its_name(conn):
    clean, _ = finance.validate_account(conn, dict(name="Savings", abbreviation=" SAV ", type="savings", currency="RON", opening_balance="0", opening_date="2026-01-01"))
    uid = finance.save_account(conn, clean)
    other = account(conn, "Cash")
    txn(conn, uid, kind="transfer", to_account_uid=other)
    row = finance.list_transactions(conn)[0]
    assert (row["account_abbr"], row["to_account_abbr"]) == ("SAV", "Cash")
    assert {a["name"]: a["short"] for a in finance.list_accounts(conn)} == {"Savings": "SAV", "Cash": "Cash"}


def test_dates_and_types_are_shortened_for_the_table():
    assert finance_stats.short_date("2026-04-05") == "05 Apr"
    assert finance_stats.TYPE_ABBREVIATIONS["transfer"] == "Trf"


def test_finance_has_three_tabs_and_settings_keeps_only_the_currency(conn):
    from src.routers import settings as settings_router
    assert "/settings/finance" in {c["url"] for c in settings_router.HUB_CATEGORIES}
    body = router.transactions(_request(), conn=conn).body.decode()
    for tab in ('href="/finance/transactions"', 'href="/finance/accounts"', 'href="/finance/insights"'):
        assert tab in body
    assert 'href="/finance/transactions/new"' in body and "Import CSV" not in body
    settings = router.finance_settings(_request("/settings/finance"), conn=conn).body.decode()
    assert 'name="currency"' in settings and "finance-accounts-table" not in settings


def test_the_quick_add_modal_no_longer_offers_transactions(conn):
    from src.routers import dashboard
    account(conn)
    body = dashboard.quick_add_form(_request("/quick/add"), default_tab="transaction", conn=conn).body.decode()
    assert 'data-quick-add-tab="transaction"' not in body and 'id="finance-transaction-form"' not in body


def test_the_overview_page_is_gone_and_the_finance_tab_opens_transactions():
    assert router.finance_home().headers["location"] == "/finance/transactions"


def test_the_list_shows_one_month_as_income_then_expenses_with_their_totals(conn):
    a = account(conn, "Bank", kind="bank", opening="0")
    s = account(conn, "Pot", kind="savings", opening="0")
    txn(conn, a, "2026-10-01", "income", "100", description="Pay")
    txn(conn, a, "2026-10-02", "expense", "30", description="Food")
    txn(conn, a, "2026-10-03", "transfer", "20", to_account_uid=s, description="Save")
    txn(conn, a, "2026-09-30", "expense", "99", description="Last month")
    ctx = router.transactions(_request(), month="2026-10", conn=conn).context
    [section] = ctx["sections"]
    assert (section["income_total"], section["expenses_total"], section["profit"], section["savings"]) == (10000, 3000, 7000, 2000)
    body = router.transactions(_request(), month="2026-10", conn=conn).body.decode()
    # Laid out like Tasks: an Income section, then Expenses, each heading with its total; then Transfers, never counted.
    assert body.index(">Income<") < body.index("Pay") < body.index(">Expenses<") < body.index("Food") < body.index(">Transfers<") < body.index(">Save<")
    assert "100.00" in body and "-30.00" in body and "Bank → Pot" in body
    assert "Last month" not in body and ctx["prev_month"] == "2026-09" and ctx["next_month"] == "2026-11"


def test_savings_counts_money_leaving_a_savings_account_and_ignores_other_transfers(conn):
    bank, other = account(conn, "Bank", kind="bank", opening="0"), account(conn, "Other", kind="bank", opening="0")
    pot = account(conn, "Pot", kind="savings", opening="100")
    txn(conn, bank, "2026-10-03", "transfer", "20", to_account_uid=other)
    txn(conn, pot, "2026-10-04", "transfer", "5", to_account_uid=bank)
    [section] = router.transactions(_request(), month="2026-10", conn=conn).context["sections"]
    assert section["savings"] == -500


def test_currencies_get_their_own_block(conn):
    txn(conn, account(conn, "Lei", currency="RON", opening="0"), "2026-10-02", "income", "10")
    txn(conn, account(conn, "Euro", currency="EUR", opening="0"), "2026-10-02", "income", "20")
    sections = {s["currency"]: s for s in router.transactions(_request(), month="2026-10", conn=conn).context["sections"]}
    assert sections["RON"]["income_total"] == 1000 and sections["EUR"]["income_total"] == 2000


def test_the_header_has_only_the_month_mover_and_an_accounts_filter(conn):
    body = router.transactions(_request(), conn=conn).body.decode()
    header = tag(body, "cd-header-bar").inner
    assert "Previous month" in header and "Next month" in header
    # The account is a choice in the header's filter panel, not a dropdown beside the search (calm by default).
    assert '"name": "account"' in unescape(header) and 'id="finance-filter-form"' not in body
    for gone in ('name="range"', 'name="label"', 'name="group"', 'name="type"'):
        assert gone not in body
    # István 2026-12-09: the header bar's search is the one text field (it searches the month's transactions).
    assert 'name="q"' not in body and '"action": "/finance/transactions"' in unescape(header)



def test_the_header_search_keeps_only_matching_transactions_of_the_month(conn):
    cash = account(conn)
    txn(conn, cash, "2026-10-02", "expense", "10", description="Bread")
    txn(conn, cash, "2026-10-03", "expense", "20", description="Train ticket")
    [section] = router.transactions(_request(), month="2026-10", q="bread", conn=conn).context["sections"]
    assert [t["description"] for t in section["expenses"]] == ["Bread"]

def test_transfers_are_listed_under_their_own_heading_and_never_counted(conn):
    """István 2026-12-18: transfers show, as "from → to", in a section of their own that no total includes."""
    a, b = account(conn, "Bank", kind="bank", opening="0"), account(conn, "Pot", kind="savings", opening="0")
    txn(conn, a, "2026-10-02", "income", "100")
    txn(conn, a, "2026-10-03", "transfer", "40", to_account_uid=b, description="Monthly saving")
    response = router.transactions(_request(), month="2026-10", conn=conn)
    body = response.body.decode()
    assert "Monthly saving" in body and "Transfers" in body and "not counted" in body
    [section] = response.context["sections"]
    assert section["income_total"] == 10000 and section["expenses_total"] == 0 and section["savings"] == 4000
    balances = {x["name"]: x["balance"] for x in finance.list_accounts(conn)}
    assert balances == {"Bank": 6000, "Pot": 4000}


def test_quick_add_has_a_tab_for_a_task_and_an_event(conn):
    from src.routers import dashboard
    account(conn)
    body = dashboard.quick_add_form(_request("/quick/add"), default_tab="task", conn=conn).body.decode()
    for kind in ("task", "event"):
        assert f'data-qa-kind-btn="{kind}"' in body and f'id="{kind}-form"' in body


def test_a_limits_window_offers_its_own_tag_when_no_money_has_it(conn):
    """Without it the window showed no tag and could not be saved."""
    finance.save_limit(conn, "Books", "RON", 5000)
    items = router.edit_limit_modal(_request("/finance/limits/edit"), tag="Books", currency="RON", conn=conn).context["tag_items"]
    assert [i["uid"] for i in items if i["uid"]] == ["Books"]
