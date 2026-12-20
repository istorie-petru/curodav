"""Pure money maths for the finance module (features/finance.md): amounts, balances, monthly totals, chart geometry and CSV."""

from __future__ import annotations
from . import i18n

import csv
import io
import math
import re
from collections import defaultdict
from datetime import date, datetime

CURRENCIES = ["USD", "EUR", "RON", "GBP", "CHF", "CAD"]
ACCOUNT_TYPES = [("cash", "Cash"), ("bank", "Bank account"), ("savings", "Savings"), ("credit_card", "Credit card")]
TRANSACTION_TYPES = [("expense", "Expense"), ("income", "Income"), ("transfer", "Transfer")]
# "Set balance" makes an adjustment: a signed correction to one account, never income or spending. It is not offered as a type to pick.
ALL_TYPES = TRANSACTION_TYPES + [("adjustment", "Balance correction")]
ACCOUNT_GROUPS = [("everyday", "Everyday", ("bank", "cash")), ("savings", "Savings", ("savings",)), ("credit", "Credit", ("credit_card",))]
# Account dots: the tag palette, handed out in turn to accounts that have no colour of their own.
TAG_COLORS = ["red", "coral", "orange", "amber", "yellow", "lime", "sage", "green", "mint", "teal", "cyan", "sky",
              "blue", "indigo", "violet", "purple", "plum", "magenta", "rose", "pink", "sand", "brown", "gray", "slate"]
ACCOUNT_COLORS = ["blue", "green", "orange", "purple", "teal", "red", "indigo", "amber", "pink"]
CSV_COLUMNS = ["date", "description", "account", "type", "amount", "label", "tags", "to_account", "to_amount"]


def parse_amount(text: str) -> int | None:
    """'12.50', '12,50' and '1,234.56' to minor units; None when it is not a plain positive-or-negative number."""
    value = (text or "").strip().replace(" ", "")
    if not re.fullmatch(r"-?[\d.,]+", value):
        return None
    sign = -1 if value.startswith("-") else 1
    value = value.lstrip("-")
    match = re.fullmatch(r"([\d.,]*?)[.,](\d{1,2})", value)
    whole, cents = (match.group(1), match.group(2)) if match else (value, "")
    whole = re.sub(r"[.,]", "", whole)
    if not whole and not cents:
        return None
    return sign * (int(whole or 0) * 100 + int(cents.ljust(2, "0") or 0))


DECIMALS = ("always", "needed", "never")


def format_money(minor: int, currency: str = "", signed: bool = False, decimals: str = "always") -> str:
    """decimals: "always" shows 12.00, "needed" shows 12 but 12.50, "never" rounds to 13."""
    whole, cents = divmod(abs(minor), 100)
    if decimals == "never":
        whole, cents = (abs(minor) + 50) // 100, 0
    shown = whole * 100 + cents
    sign = "" if not shown else ("-" if minor < 0 else ("+" if signed else ""))
    text = f"{sign}{whole:,}" if decimals == "never" or (decimals == "needed" and not cents) else f"{sign}{whole:,}.{cents:02d}"
    return f"{text} {currency}".strip()


TYPE_ABBREVIATIONS = {"expense": "Exp", "income": "Inc", "transfer": "Trf", "adjustment": "Adj"}


def short_date(day: str) -> str:
    d = datetime.strptime(day, "%Y-%m-%d")
    return i18n.strftime(d, "%d %b")


def amount_input(minor: int) -> str:
    whole, cents = divmod(abs(minor), 100)
    return f"{'-' if minor < 0 else ''}{whole}.{cents:02d}"


def effect_on(account_uid: str, txn: dict) -> int:
    """Signed change a transaction makes to one account's balance."""
    if txn["type"] == "income" and txn["account_uid"] == account_uid:
        return txn["amount"]
    if txn["type"] == "expense" and txn["account_uid"] == account_uid:
        return -txn["amount"]
    if txn["type"] == "adjustment" and txn["account_uid"] == account_uid:
        return txn["amount"]  # signed
    if txn["type"] == "transfer":
        if txn["account_uid"] == account_uid:
            return -txn["amount"]
        if txn.get("to_account_uid") == account_uid:
            return arrives(txn)
    return 0


def arrives(txn: dict) -> int:
    """What a transfer puts into the account it goes to: its own amount, or the other currency's amount it became."""
    return txn.get("to_amount") or txn["amount"]


def balance_on(account: dict, txns: list[dict], on: str | None = None) -> int:
    """Opening balance plus every transaction from the opening date up to `on` (inclusive)."""
    total = account["opening_balance"]
    for t in txns:
        if t["date"] < account["opening_date"] or (on and t["date"] > on):
            continue
        total += effect_on(account["uid"], t)
    return total


def month_key(day: str) -> str:
    return day[:7]


def month_add(key: str, months: int) -> str:
    year, month = int(key[:4]), int(key[5:7])
    index = year * 12 + month - 1 + months
    return f"{index // 12:04d}-{index % 12 + 1:02d}"


def month_end(key: str) -> str:
    nxt = month_add(key, 1)
    last = date.fromisoformat(nxt + "-01").toordinal() - 1
    return date.fromordinal(last).isoformat()


def months_between(first: str, last: str) -> list[str]:
    keys, current = [], first
    while current <= last:
        keys.append(current)
        current = month_add(current, 1)
    return keys


def totals(txns: list[dict]) -> dict[str, int]:
    """Income, expenses and net for the given transactions; transfers never count."""
    income = sum(t["amount"] for t in txns if t["type"] == "income")
    expenses = sum(t["amount"] for t in txns if t["type"] == "expense")
    return {"income": income, "expenses": expenses, "net": income - expenses}


def month_title(key: str) -> str:
    return i18n.strftime(date.fromisoformat(key + "-01"), "%B %Y")


def month_title_short(key: str) -> str:
    return i18n.strftime(date.fromisoformat(key + "-01"), "%b %Y")


def month_sections(txns: list[dict], accounts: dict[str, dict], currency: str = "") -> list[dict]:
    """One ledger block per currency for a month's transactions: income, expenses, profit and savings.
    Savings is what moved into savings accounts minus what moved out of them (transfers between other accounts
    are neither). Currencies are never added together."""
    out: dict[str, dict] = {}

    def blank(c: str) -> dict:
        return {"currency": c, "income": [], "expenses": [], "transfers": [], "savings": 0}

    if currency:
        out[currency] = blank(currency)
    for t in txns:
        block = out.setdefault(t["currency"], blank(t["currency"]))
        if t["type"] == "income":
            block["income"].append(t)
        elif t["type"] == "expense":
            block["expenses"].append(t)
        else:
            block["transfers"].append(t)
            if t["type"] == "transfer" and not t.get("to_amount"):  # a change of currency is neither saved nor spent here
                if accounts.get(t["to_account_uid"], {}).get("type") == "savings":
                    block["savings"] += t["amount"]
                if accounts.get(t["account_uid"], {}).get("type") == "savings":
                    block["savings"] -= t["amount"]
    for block in out.values():
        block["income_total"] = sum(t["amount"] for t in block["income"])
        block["expenses_total"] = sum(t["amount"] for t in block["expenses"])
        block["profit"] = block["income_total"] - block["expenses_total"]
    return list(out.values())


def spark(values: list[int], width: int = 96, height: int = 24, pad: int = 2) -> str:
    """Points of a small line for a row: the values spread across the width, the lowest at the bottom."""
    if len(values) < 2:
        return ""
    low, high = min(values), max(values)
    span = (high - low) or 1
    step = (width - 2 * pad) / (len(values) - 1)
    return " ".join(f"{pad + i * step:.1f},{height - pad - (v - low) / span * (height - 2 * pad):.1f}" for i, v in enumerate(values))


def running(account_uid: str, txns: list[dict], start: int) -> list[dict]:
    """The account's rows oldest first, each with the balance after it (`after`) and its signed effect (`effect`)."""
    total, out = start, []
    for t in sorted(txns, key=lambda r: (r["date"], r.get("created_at") or "")):
        effect = effect_on(account_uid, t)
        total += effect
        out.append({**t, "effect": effect, "after": total})
    return out


def year_months(txns: list[dict], accounts: dict[str, dict], year: int, currency: str) -> list[dict]:
    """One row per month of the year in one currency: income, spent, what is left, and what moved into savings."""
    keys = [f"{year:04d}-{m:02d}" for m in range(1, 13)]
    rows = {k: {"month": k, "income": 0, "spent": 0, "saved": 0} for k in keys}
    for t in txns:
        row = rows.get(month_key(t["date"]))
        if row is None or t.get("currency") != currency:
            continue
        if t["type"] == "income":
            row["income"] += t["amount"]
        elif t["type"] == "expense":
            row["spent"] += t["amount"]
        elif t["type"] == "transfer" and not t.get("to_amount"):
            if accounts.get(t.get("to_account_uid"), {}).get("type") == "savings":
                row["saved"] += t["amount"]
            if accounts.get(t["account_uid"], {}).get("type") == "savings":
                row["saved"] -= t["amount"]
    top = max([max(r["income"], r["spent"]) for r in rows.values()] + [1])
    for r in rows.values():
        r["net"] = r["income"] - r["spent"]
        r["income_share"] = round(r["income"] / top * 100)
        r["spent_share"] = round(r["spent"] / top * 100)
        r["title"] = month_title(r["month"])
    return list(rows.values())


def tag_spending(txns: list[dict], currency: str, months: int) -> list[dict]:
    """Spending per tag in one currency, the largest first, with each tag's share and monthly average. A transaction with
    several tags counts under each; one with none counts under ''. The average is rounded to whole units ("about N a month")."""
    sums: dict[str, int] = defaultdict(int)
    for t in txns:
        if t["type"] != "expense" or t.get("currency") != currency:
            continue
        for tag in (t.get("tags") or [""]):
            sums[tag] += t["amount"]
    top = max(list(sums.values()) + [1])
    rows = [{"tag": k, "amount": v, "share": round(v / top * 100), "average": round(v / max(months, 1) / 100) * 100} for k, v in sums.items()]
    return sorted(rows, key=lambda r: (-r["amount"], r["tag"].lower()))


def limit_rows(limits: list[dict], txns: list[dict]) -> list[dict]:
    """Each monthly limit with what its tag spent in the given transactions (one month), in the limit's currency."""
    out = []
    for lim in limits:
        spent = sum(t["amount"] for t in txns if t["type"] == "expense" and t.get("currency") == lim["currency"] and lim["tag"] in (t.get("tags") or []))
        out.append({**lim, "spent": spent, "share": min(100, round(spent / lim["amount"] * 100)) if lim["amount"] else 0, "over": spent > lim["amount"]})
    return out


def balance_trend(accounts: list[dict], txns: list[dict], months: list[str]) -> list[dict]:
    """Total balance of `accounts` at the end of each month (one currency only)."""
    by_account: dict[str, list[dict]] = defaultdict(list)
    for t in txns:
        by_account[t["account_uid"]].append(t)
        if t.get("to_account_uid"):
            by_account[t["to_account_uid"]].append(t)
    return [
        {"month": m, "balance": sum(balance_on(a, by_account[a["uid"]], month_end(m)) for a in accounts)}
        for m in months
    ]


def monthly_flow(txns: list[dict], months: list[str]) -> list[dict]:
    """Income and expenses per month; transfers never count."""
    flow = {m: {"month": m, "income": 0, "expenses": 0} for m in months}
    for t in txns:
        row = flow.get(month_key(t["date"]))
        if row and t["type"] in ("income", "expense"):
            row["income" if t["type"] == "income" else "expenses"] += t["amount"]
    return list(flow.values())


def runway(cash: int, flow: list[dict]) -> dict:
    """Average monthly spending over the months so far and how many months the cash covers at that pace."""
    spent = [r["expenses"] for r in flow if r["expenses"]]
    average = round(sum(spent) / len(spent)) if spent else 0
    net = sum(r["income"] - r["expenses"] for r in flow) / max(len(flow), 1)
    months = round(cash / average, 1) if average and cash > 0 and net < 0 else None
    return {"average": average, "months": months}


def spending_by_label(expenses: list[dict]) -> list[dict]:
    sums: dict[str, int] = defaultdict(int)
    for t in expenses:
        sums[t.get("label") or ""] += t["amount"]
    total = sum(sums.values()) or 1
    rows = [{"label": k, "amount": v, "share": v / total} for k, v in sums.items()]
    return sorted(rows, key=lambda r: -r["amount"])


def _nice_ticks(low: int, high: int, count: int = 5) -> list[int]:
    span = max(high - low, 1)
    raw = span / count
    magnitude = 10 ** math.floor(math.log10(raw))
    step = next(m * magnitude for m in (1, 2, 2.5, 5, 10) if m * magnitude >= raw)
    step = max(int(step), 1)
    first = math.floor(low / step) * step
    ticks = [first]
    while ticks[-1] < high:
        ticks.append(ticks[-1] + step)
    return ticks


def short_amount(minor: int) -> str:
    """Axis label for an amount in minor units: 1.5k, -20k, 800."""
    whole = minor / 100
    if abs(whole) >= 1_000_000:
        return f"{whole / 1_000_000:g}M"
    if abs(whole) >= 1000:
        return f"{whole / 1000:g}k"
    return f"{whole:g}"


LINE_STYLES = {"savings": ("Savings", "blue"), "income": ("Income", "green"),
               "expenses": ("Expenses", "red"), "profit": ("Profit", "orange")}


def line_chart(series: dict[str, list[int]], months: list[str], width: int = 640, height: int = 280,
               left: int = 52, right: int = 52, pad: int = 28) -> dict:
    """SVG geometry for the trend chart: one line per series that has any non-zero value. Income, expenses and
    profit share the left axis; savings is on the right axis, since its size would flatten the other three."""
    shown = {k: v for k, v in series.items() if any(v)}
    flows = {k: v for k, v in shown.items() if k != "savings"}
    axes = {}
    if flows:
        axes["left"] = _nice_ticks(min(x for v in flows.values() for x in v), max(x for v in flows.values() for x in v))
    if "savings" in shown:
        axes["right"] = _nice_ticks(min(shown["savings"]), max(shown["savings"]))
    if not axes:
        return {"lines": [], "ticks": [], "months": [], "width": width, "height": height}
    if "left" not in axes:
        axes["left"], axes["right"] = axes["right"], None
    left_pad = left
    right_pad = right if axes.get("right") else pad
    step = (width - left_pad - right_pad) / max(len(months) - 1, 1)
    inner = height - 2 * pad

    def x_at(i: int) -> float:
        return round(left_pad + (i * step if len(months) > 1 else (width - left_pad - right_pad) / 2), 1)

    def y_at(ticks: list[int], value: int) -> float:
        low, high = ticks[0], ticks[-1]
        return round(height - pad - (value - low) / ((high - low) or 1) * inner, 1)

    lines = []
    for key, vals in shown.items():
        label, color = LINE_STYLES[key]
        ticks = axes["right"] if key == "savings" and axes.get("right") else axes["left"]
        dots = [{"x": x_at(i), "y": y_at(ticks, v), "month": months[i], "value": v} for i, v in enumerate(vals)]
        lines.append({"key": key, "label": label, "color": color, "dots": dots,
                      "path": " ".join(f"{d['x']},{d['y']}" for d in dots)})
    only_savings = list(shown) == ["savings"]
    return {"lines": lines, "width": width, "height": height, "left": left_pad, "right": width - right_pad,
            "ticks": [{"y": y_at(axes["left"], t), "label": short_amount(t), "zero": t == 0, "color": "blue" if only_savings else ""} for t in axes["left"]],
            "ticks_right": [{"y": y_at(axes["right"], t), "label": short_amount(t)} for t in axes["right"]] if axes.get("right") else [],
            "months": [{"x": x_at(i), "name": i18n.strftime(datetime.strptime(m + "-01", "%Y-%m-%d"), "%b")} for i, m in enumerate(months)]}


def doughnut(parts: list[dict], radius: float = 80, inner: float = 50, center: float = 100) -> list[dict]:
    """Arc paths for each part (`share` 0..1); a single full part is drawn as two half arcs."""
    out, angle = [], -math.pi / 2
    for part in parts:
        sweep = min(part["share"], 0.9999) * 2 * math.pi
        end = angle + sweep
        large = 1 if sweep > math.pi else 0

        def pt(r, a):
            return f"{center + r * math.cos(a):.2f} {center + r * math.sin(a):.2f}"

        path = (f"M {pt(radius, angle)} A {radius} {radius} 0 {large} 1 {pt(radius, end)} "
                f"L {pt(inner, end)} A {inner} {inner} 0 {large} 0 {pt(inner, angle)} Z")
        out.append({**part, "path": path})
        angle = end
    return out


def to_csv(rows: list[dict]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CSV_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({
            "date": row["date"], "description": row["description"], "account": row["account_name"],
            "type": row["type"], "amount": amount_input(row["amount"]), "label": row.get("label") or "",
            "to_amount": amount_input(row["to_amount"]) if row.get("to_amount") else "",
            "tags": ";".join(row.get("tags") or []), "to_account": row.get("to_account_name") or "",
        })
    return buf.getvalue()


def parse_csv(text: str) -> tuple[list[dict], list[str]]:
    """(rows, problems): each row is a dict with CSV_COLUMNS keys; a row that cannot be read is reported by line number."""
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    rows, problems = [], []
    if not reader.fieldnames or not {"date", "account", "amount"} <= {f.strip().lower() for f in reader.fieldnames}:
        return [], ["The file needs at least the columns date, account and amount."]
    for number, raw in enumerate(reader, start=2):
        row = {k.strip().lower(): (v or "").strip() for k, v in raw.items() if k}
        try:
            date.fromisoformat(row.get("date", ""))
        except ValueError:
            problems.append(f"Line {number}: the date must look like 2026-10-31")
            continue
        amount = parse_amount(row.get("amount", ""))
        if amount is None:
            problems.append(f"Line {number}: the amount is not a number")
            continue
        kind = (row.get("type") or ("income" if amount > 0 else "expense")).lower()
        if kind not in {k for k, _ in ALL_TYPES}:
            problems.append(f"Line {number}: the type must be income, expense or transfer")
            continue
        rows.append({**{c: row.get(c, "") for c in CSV_COLUMNS}, "type": kind, "amount": amount if kind == "adjustment" else abs(amount)})
    return rows, problems


def next_occurrence(rule: str, start: str, after: date) -> str | None:
    """The first date after `after` that an RRULE string produces, counting from `start` ('' when it never recurs again)."""
    from dateutil.rrule import rrulestr

    try:
        begin = datetime.fromisoformat((start or after.isoformat())[:10])
        found = rrulestr(rule.replace("RRULE:", ""), dtstart=begin).after(datetime.combine(after, datetime.max.time()))
    except (ValueError, TypeError):
        return None
    return found.date().isoformat() if found else ""


def valid_rule(rule: str) -> bool:
    from dateutil.rrule import rrulestr

    try:
        rrulestr(rule.replace("RRULE:", ""), dtstart=datetime(2026, 1, 1))
    except (ValueError, TypeError):
        return False
    return True
