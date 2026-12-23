"""Finance, for Purse. Amounts are integer minor units. canon: 13. Finance, Purse and the vault"""

from __future__ import annotations

from typing import Any

from .common import Model


class Account(Model):
    uid: str
    name: str
    short: str
    type: str
    currency: str
    balance: int
    opening_balance: int
    opening_date: str
    closed: bool


class MonthlyLimit(Model):
    """What a tag may cost in a month, in one currency."""

    tag: str
    currency: str
    amount: int


class MoneyTag(Model):
    name: str
    color: str | None


class FinanceOverview(Model):
    currency: str
    today: str
    accounts: list[Account]
    tags: list[MoneyTag]
    limits: list[MonthlyLimit]
    scheduled: list[Any]


class Transaction(Model):
    """`amount` is above zero but for a balance correction (type adjustment), which keeps its sign. `to_amount` is what a transfer
    between two currencies arrives as, in the other account's currency; null for everything else."""

    uid: str
    date: str
    description: str
    account_uid: str
    to_account_uid: str | None
    type: str
    amount: int
    to_amount: int | None
    tags: list[str]
    created_at: str | None


class Transactions(Model):
    items: list[Transaction]
    next: int | None


class LimitGone(Model):
    tag: str
